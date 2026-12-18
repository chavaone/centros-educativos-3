"""Conservative importer for the provincial Xunta Open Data CSV exports.

Never fetch user-supplied URLs. Preview is a saved immutable snapshot; applying
recomputes the plan under locks and refuses if any proposed change has drifted.
"""
import csv
import hashlib
import io
import json
import re
import unicodedata
from urllib.request import urlopen
from django.contrib.gis.geos import Point
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator, validate_email
from django.db import transaction, connection
from django.utils import timezone
from .audit import audit_as
from .models import Center, CenterType, Ownership, Province, Municipality, DataSource, DirectorySync, ImportRun

SOURCE_URL = 'https://abertos.xunta.gal/gl/catalogo/ensino-formacion/-/dataset/0257/centros-educativos-galicia'
BASE = 'https://abertos.xunta.gal/catalogo/ensino-formacion/-/dataset/0257/centros-educativos-galicia'
FILES = {'15': '001', '27': '003', '32': '005', '36': '007'}
PROVINCES = {'15': 'A Coruña', '27': 'Lugo', '32': 'Ourense', '36': 'Pontevedra'}
TYPES = ('EPAPU', 'CIFP', 'CEIP', 'CMUS', 'CFEA', 'EASD', 'ESAD', 'CDAN', 'IES', 'CEE', 'CPI', 'EEI', 'CEP', 'CRA', 'EOI', 'CPR', 'CEMU')
OWNERSHIP = {'publico': 'public', 'publica': 'public', 'privado': 'private', 'privada': 'private', 'concertado': 'concerted', 'concertada': 'concerted', 'privadoconcertado': 'concerted'}
MAX_BYTES = 2_000_000


def normal(value):
    return re.sub(r'[^a-z0-9]', '', unicodedata.normalize('NFKD', value.casefold()).encode('ascii', 'ignore').decode())

ALIASES = {
    'code': ('Código', 'Código centro', 'codCentro', 'cod'),
    'name': ('Nome', 'Nombre', 'Denominación', 'Nome centro'),
    'province': ('Provincia', 'Nome provincia'),
    'municipality': ('Concello', 'Municipio', 'Nome concello'),
    'address': ('Enderezo', 'Dirección', 'Domicilio'),
    'postal_code': ('Cód. postal', 'Código postal', 'CP'),
    'phone': ('Teléfono', 'Telefono', 'Tlf'),
    'locality': ('Localidade', 'Localidad'),
    'website': ('Web', 'Páxina web', 'WWW', 'Sitio web'),
    'email': ('Correo electrónico', 'Email', 'Correo'),
    'ownership': ('Titularidade', 'Titularidad'),
    'center_type': ('Tipo de centro', 'Tipo centro', 'Tipo'),
    'lat': ('Latitude', 'Latitud', 'Lat'), 'lon': ('Lonxitude', 'Longitud', 'Lon', 'Lng'),
    'x': ('COORDENADA_X', 'Coordenada X'), 'y': ('COORDENADA_Y', 'Coordenada Y'),
}
ALIASES = {normal(alias): field for field, aliases in ALIASES.items() for alias in aliases}


def parse_csv(raw, expected_province=None):
    if not raw or len(raw) > MAX_BYTES:
        raise ValueError('Ficheiro baleiro ou superior a 2 MB.')
    for encoding in ('utf-8-sig', 'cp1252'):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError('Codificación non recoñecida.')
    try:
        dialect = csv.Sniffer().sniff(text[:8192], delimiters=';,\t')
        reader = csv.reader(io.StringIO(text, newline=''), dialect, strict=True)
        headers = next(reader)
        lines = list(reader)
    except (csv.Error, StopIteration) as exc:
        raise ValueError('Non se recoñeceu un CSV do directorio.') from exc
    fields = [ALIASES.get(normal(h)) for h in headers]
    required = {'code', 'name', 'province', 'municipality'}
    if not required.issubset(fields) or len([f for f in fields if f]) != len(set(f for f in fields if f)):
        raise ValueError(f'Cabeceiras non recoñecidas ou duplicadas: {headers!r}')
    rows = []
    seen = set()
    for number, line in enumerate(lines, 2):
        if not any(x.strip() for x in line):
            continue
        if len(line) != len(headers):
            raise ValueError(f'Fila {number}: número de columnas incorrecto.')
        row = {f: value.strip() for f, value in zip(fields, line) if f}
        code = row['code']
        if not re.fullmatch(r'[0-9]{8}', code) or code in seen:
            raise ValueError(f'Fila {number}: código incorrecto ou duplicado: {code!r}')
        seen.add(code)
        province = next((p for p, name in PROVINCES.items() if normal(row['province']) in (p, normal(name))), None)
        if not province or province != code[:2] or (expected_province and province != expected_province):
            raise ValueError(f'{code}: provincia incoherente.')
        if not row['name'] or not row['municipality'] or len(row['name']) > 250 or len(row['municipality']) > 150:
            raise ValueError(f'{code}: falta nome ou concello válido.')
        data = dict(code=code, name=row['name'], province=province, municipality=row['municipality'])
        warnings = []
        for field, max_length in (('address', 300), ('phone', 80), ('locality', 150), ('postal_code', 5), ('email', 254), ('website', 500)):
            val = row.get(field, '')
            if not val:
                continue  # never erase data because of an empty export cell
            try:
                if field == 'website':
                    if not val.startswith(('http://', 'https://')):
                        val = 'https://' + val
                    URLValidator(schemes=['http', 'https'])(val)
                if field == 'email':
                    validate_email(val)
                if field == 'postal_code' and not re.fullmatch(r'[0-9]{5}', val):
                    raise ValidationError('invalid postal code')
                if len(val) > max_length:
                    raise ValidationError('too long')
            except ValidationError:
                warnings.append(field + ': valor non válido')
                continue
            data[field] = val
        kind = row.get('center_type', '').upper()
        if kind in TYPES:
            data['center_type'] = kind
        elif kind:
            warnings.append('tipo de centro non recoñecido')
        else:
            kind = row['name'].split()[0].upper()
            if kind in TYPES:
                data['center_type'] = kind
        if row.get('ownership'):
            ownership = OWNERSHIP.get(normal(row['ownership']))
            if ownership:
                data['ownership'] = ownership
            else:
                warnings.append('titularidade non recoñecida')
        # Historic exports used X as latitude and Y as longitude. Accept either
        # axis ordering only if the resulting point is plausibly in Galicia.
        coords = (row.get('lat'), row.get('lon')) if 'lat' in row or 'lon' in row else (row.get('x'), row.get('y'))
        if any(coords):
            try:
                a, b = [float(v.replace(',', '.')) for v in coords]
                if 'lat' not in row and 'lon' not in row and -10 <= a <= -5 and 40 <= b <= 45:
                    a, b = b, a
                if not (40 <= a <= 45 and -10 <= b <= -5):
                    raise ValueError()
                data['location'] = [b, a]
            except (ValueError, AttributeError):
                warnings.append('coordenadas non válidas ou CRS descoñecido')
        if warnings:
            data['warnings'] = warnings
        rows.append(data)
    if not rows:
        raise ValueError('O ficheiro non contén centros.')
    return rows


def download_rows():
    rows = []
    for province, file_id in FILES.items():
        url = f'{BASE}/{file_id}/descarga-directa-ficheiro.csv'
        with urlopen(url, timeout=8) as response:
            raw = response.read(MAX_BYTES + 1)
        rows.extend(parse_csv(raw, province))
    return rows


def current_value(center, field):
    value = getattr(center, field)
    if field == 'municipality':
        return {'province': value.province.code, 'name': value.name}
    if field in ('center_type', 'ownership'):
        return value.code if value else None
    if field == 'location':
        return [value.x, value.y] if value else None
    return value


def make_plan(rows):
    codes = [r['code'] for r in rows]
    if len(codes) != len(set(codes)) or not rows:
        raise ValueError('Hai códigos duplicados ou non hai centros.')
    existing = {c.code: c for c in Center.objects.select_related('municipality__province', 'center_type', 'ownership')}
    provinces = {r['province'] for r in rows}
    for province in provinces:
        old_count = sum(c.code.startswith(province) for c in existing.values())
        new_count = sum(r['province'] == province for r in rows)
        if old_count >= 50 and new_count < old_count * 0.6:
            raise ValueError(f'Provincia {province}: exportación posiblemente incompleta ({new_count} fronte a {old_count}).')
    plan = dict(new=[], modified=[], protected=[], missing=[], warnings=[], unchanged=0, provinces=sorted(provinces))
    for row in sorted(rows, key=lambda x: x['code']):
        code = row['code']
        c = existing.get(code)
        base = {k: v for k, v in row.items() if k not in ('code', 'province', 'warnings')}
        base['municipality'] = {'province': row['province'], 'name': row['municipality']}
        if row.get('warnings'):
            plan['warnings'].append({'code': code, 'warnings': row['warnings']})
        if c is None:
            plan['new'].append({'code': code, 'name': row['name'], 'values': base})
            continue
        changes = {}
        for field, val in base.items():
            previous = current_value(c, field)
            if field == 'municipality' and previous['province'] == val['province'] and normal(previous['name']) == normal(val['name']):
                continue
            if previous != val:
                change = {'before': previous, 'after': val}
                if field in c.locked_fields:
                    plan['protected'].append({'code': code, 'field': field, **change})
                else:
                    changes[field] = change
        if changes:
            plan['modified'].append({'code': code, 'name': c.name, 'changes': changes})
        else:
            plan['unchanged'] += 1
    for code, c in sorted(existing.items()):
        if c.active and code[:2] in provinces and code not in codes:
            plan['missing'].append({'code': code, 'name': c.name})
    return plan


def summarize(plan):
    return {k: len(v) if isinstance(v, list) else v for k, v in plan.items()}


def prepare(rows, username):
    plan = make_plan(rows)
    checksum = hashlib.sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return DirectorySync.objects.create(created_by=username[:150], rows=rows, plan=plan, checksum=checksum)


def assign(center, values):
    for field, value in values.items():
        if field == 'municipality':
            province, _ = Province.objects.get_or_create(code=value['province'], defaults={'name': PROVINCES[value['province']]})
            candidates = [m for m in Municipality.objects.filter(province=province) if normal(m.name) == normal(value['name'])]
            if len(candidates) > 1:
                raise ValueError(f'{center.code}: concello ambiguo: {value["name"]}')
            value = candidates[0] if candidates else Municipality.objects.create(province=province, name=value['name'])
        elif field == 'center_type':
            value, _ = CenterType.objects.get_or_create(code=value, defaults={'name': value})
        elif field == 'ownership':
            code = value
            value, _ = Ownership.objects.get_or_create(code=code, defaults={'name': {'public': 'Público', 'private': 'Privado', 'concerted': 'Concertado'}[code]})
        elif field == 'location':
            value = Point(*value, srid=4326)
        setattr(center, field, value)


@transaction.atomic
def apply(batch_id, username):
    # Serialize sync batches, including inserts for codes that do not yet exist.
    with connection.cursor() as cursor:
        cursor.execute('SELECT pg_advisory_xact_lock(%s)', [31003201])
    batch = DirectorySync.objects.select_for_update().get(pk=batch_id)
    if batch.applied_at:
        raise ValueError('Esta sincronización xa se aplicou.')
    list(Center.objects.select_for_update().order_by('pk').values_list('pk', flat=True))
    plan = make_plan(batch.rows)
    if plan != batch.plan:
        raise ValueError('Os datos cambiaron despois da revisión. Prepare unha nova sincronización.')
    source, _ = DataSource.objects.get_or_create(name='Xunta de Galicia — directorio oficial', defaults={'url': SOURCE_URL, 'notes': 'Datos abertos, licenza CC BY-SA 4.0. CSV provinciais.'})
    now = timezone.now()
    with audit_as(f'Xunta / {username}'):
        for item in plan['new']:
            # New centers require an explicit editorial decision before publication.
            center = Center(code=item['code'], active=False, source=source)
            assign(center, item['values'])
            center.full_clean()
            center.save()
        for item in plan['modified']:
            center = Center.objects.get(code=item['code'])
            assign(center, {k: v['after'] for k, v in item['changes'].items()})
            if center.source_id is None:
                center.source = source
            center.full_clean()
            center.save()
    batch.applied_at = now
    batch.applied_by = username[:150]
    batch.save(update_fields=['applied_at', 'applied_by'])
    ImportRun.objects.create(source=source, kind='xunta', filename='CSV provinciais', checksum=batch.checksum, summary=summarize(plan))
    return batch
