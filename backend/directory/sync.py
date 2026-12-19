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
from concurrent.futures import ThreadPoolExecutor
from http.cookiejar import CookieJar
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit, urlunsplit
from urllib.request import build_opener, HTTPCookieProcessor, urlopen
from html.parser import HTMLParser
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
# Teaching destinations (Education), not merely public ownership. Mixed types
# require an independently verified code. Artistic codes: DOG 211, 04/11/2026,
# annexes V-VII. CP exceptions: documented CADP/education-specific placements.
SYNC_SCOPE = 'teaching'
TEACHING_TYPES = frozenset(('EPAPU', 'CIFP', 'CEIP', 'IES', 'CEE', 'CPI', 'EEI', 'CEP', 'CRA', 'EOI'))
TEACHING_CODES = {
    'CMUS': frozenset(('15026492', '15032303', '15027617', '15032418', '27016558', '32016443', '36019700', '36016085', '36024471')),
    'CDAN': frozenset(('27020707',)),
    'ESAD': frozenset(('36024586',)),
    'EASD': frozenset(('15005506', '15015834', '27006589', '32016030')),
    'ES': frozenset(('36019621',)),
    'CP': frozenset(('27011615', '36006511')),
}
OUT_OF_SCOPE_TYPES = frozenset(('ESMU', 'ESDA', 'ESCO', 'INSTITUTO', 'IGAFA', 'CPR', 'CEMU'))
REVIEW_TYPES = frozenset(('CFEA', 'EFOG'))
TYPES = TEACHING_TYPES | TEACHING_CODES.keys() | OUT_OF_SCOPE_TYPES | REVIEW_TYPES
OUT_OF_SCOPE_CODES = frozenset(('15032777', '15032789', '36024951'))
OWNERSHIP = {'publico': 'public', 'publica': 'public', 'centropublico': 'public', 'centropublica': 'public', 'titularidadepublica': 'public', 'titularidadpublica': 'public', 'public': 'public', 'publicos': 'public', 'publicas': 'public', 'privado': 'private', 'privada': 'private', 'concertado': 'concerted', 'concertada': 'concerted', 'privadoconcertado': 'concerted', 'privadaconcertada': 'concerted', 'privadononconcertado': 'private', 'privadonoconcertado': 'private', 'privadanonconcertada': 'private', 'privadanoconcertada': 'private'}
MAX_BYTES = 2_000_000


def normal(value):
    return re.sub(r'[^a-z0-9]', '', unicodedata.normalize('NFKD', value.casefold()).encode('ascii', 'ignore').decode())

def normalized_type(value):
    key = normal(value)
    if key in ('cenpub', 'centropublico', 'cp'):
        return 'CP'
    return next((kind for kind in TYPES if normal(kind) == key), None)


def name_type(name):
    if re.match(r'^Cen\.\s*Pub\.(?:\s|$)', name, re.I):
        return 'CP'
    return normalized_type(name.split()[0]) if name.split() else None


def teaching_exclusion(row):
    kind = row.get('center_type')
    if (kind in OUT_OF_SCOPE_TYPES or row['code'] in OUT_OF_SCOPE_CODES
            or re.search(r'\bmunicipal\b', row['name'], re.I)):
        return 'Fóra do ámbito dos corpos docentes de Educación.'
    if kind in TEACHING_TYPES or row['code'] in TEACHING_CODES.get(kind, ()):
        return None
    if kind in REVIEW_TYPES or kind in TEACHING_CODES:
        return 'Require verificar se admite destinos do persoal docente de Educación.'
    return 'Tipo non recoñecido; require revisión antes de importar.'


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
    'ownership': ('Titularidade', 'Titularidad', 'Titularidade do centro', 'Titularidad del centro'),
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
        raw_type = row.get('center_type', '')
        kind = normalized_type(raw_type) if raw_type else name_type(row['name'])
        if kind:
            data['center_type'] = kind
        else:
            warnings.append(f'tipo de centro non recoñecido: {raw_type or row["name"].split()[0]}')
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


def public_rows(rows, *, verified_public_export=False):
    """Use explicit ownership; only a verified public-filtered export may fill missing ownership."""
    result = []
    for row in rows:
        ownership = row.get('ownership')
        if verified_public_export:
            if ownership and ownership != 'public':
                raise ValueError(f'{row["code"]}: titularidade incompatible coa exportación pública.')
            record = dict(row, ownership='public')
            if record.get('warnings'):
                record['warnings'] = [w for w in record['warnings'] if w != 'titularidade non recoñecida']
                if not record['warnings']:
                    del record['warnings']
            result.append(record)
        elif ownership == 'public':
            result.append(row)
        elif ownership not in ('private', 'concerted'):
            raise ValueError('O ficheiro non identifica a titularidade de todos os centros. Use unha exportación oficial filtrada por titularidade pública.')
    if not result:
        raise ValueError('Non se atoparon centros de titularidade pública.')
    return result


SEARCH_URL = 'https://www.edu.xunta.gal/centroseducativos/BuscaCentros.do'


def official_url(url):
    parts = urlsplit(url)
    if parts.scheme != 'https' or parts.netloc != 'www.edu.xunta.gal' or not parts.path.startswith('/centroseducativos/'):
        raise ValueError('Ligazón de exportación non recoñecida no directorio oficial.')
    return url


def read_search(opener, url):
    with opener.open(official_url(url), timeout=8) as response:
        official_url(response.geturl())
        data = response.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValueError('Resposta do directorio demasiado grande.')
        return data, response.geturl()


class SearchHTML(HTMLParser):
    """Extract only the public search form, select options and export anchors."""
    def __init__(self, raw):
        super().__init__(convert_charrefs=True)
        self.forms, self.selects, self.anchors, self.text = [], [], [], []
        self.form = self.select = self.option = self.anchor = None
        try:
            html = raw.decode('utf-8-sig')
        except UnicodeDecodeError:
            html = raw.decode('cp1252', errors='replace')
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'form':
            self.form = {'action': attrs.get('action'), 'hidden': {}}
            self.forms.append(self.form)
        elif tag == 'select':
            self.select = {'name': attrs.get('name'), 'form': self.form, 'options': []}
            self.selects.append(self.select)
        elif tag == 'option' and self.select is not None:
            self.option = {'value': attrs.get('value'), 'selected': 'selected' in attrs, 'text': []}
            self.select['options'].append(self.option)
        elif tag == 'input' and self.form is not None and attrs.get('type', '').lower() == 'hidden' and attrs.get('name'):
            self.form['hidden'][attrs['name']] = attrs.get('value', '')
        elif tag == 'a' and attrs.get('href'):
            self.anchor = {'href': attrs['href'], 'text': []}
            self.anchors.append(self.anchor)

    def handle_endtag(self, tag):
        if tag == 'form': self.form = None
        elif tag == 'select': self.select = self.option = None
        elif tag == 'option': self.option = None
        elif tag == 'a': self.anchor = None

    def handle_data(self, data):
        self.text.append(data)
        if self.option is not None: self.option['text'].append(data)
        if self.anchor is not None: self.anchor['text'].append(data)


def public_option(page):
    selects = [s for s in page.selects if s['name'] == 'titularidade']
    if len(selects) != 1:
        raise ValueError('Non se atopou o filtro de titularidade na Xunta.')
    select = selects[0]
    options = [opt for opt in select['options'] if OWNERSHIP.get(normal(' '.join(opt['text']))) == 'public']
    if len(options) != 1 or not options[0]['value']:
        raise ValueError('Non se puido verificar a opción de titularidade pública.')
    return select, options[0]


def public_export_link(html, base_url, province, public_code):
    """Verify the selected filter, result count and CSV link before trusting its rows."""
    page = SearchHTML(html)
    _, opt = public_option(page)
    if opt['value'] != public_code or not opt['selected']:
        raise ValueError('A Xunta non confirmou que a busca estea filtrada por centros públicos.')
    links = []
    for anchor in page.anchors:
        if normal(' '.join(anchor['text'])) != 'csv':
            continue
        url = official_url(urljoin(base_url, anchor['href']))
        query = parse_qs(urlsplit(url).query)
        if query.get('titularidade') == [public_code] and query.get('provincia') == [province]:
            links.append(url)
    if len(links) != 1:
        raise ValueError('Non se atopou a exportación CSV coa titularidade e provincia solicitadas.')
    count = re.search(r'(\d+)\s+elementos\s+atopados', ' '.join(page.text), flags=re.IGNORECASE)
    if not count or int(count.group(1)) <= 0:
        raise ValueError('Non se puido verificar o número de centros públicos da busca.')
    return links[0], int(count.group(1))


def download_public_export(province):
    """Session-local filtered search used when Open Data CSV lacks ownership."""
    opener = build_opener(HTTPCookieProcessor(CookieJar()))
    html, base_url = read_search(opener, SEARCH_URL)
    page = SearchHTML(html)
    select, option = public_option(page)
    public_code = option['value']
    form = select['form']
    if form is None:
        raise ValueError('Non se atopou o formulario do directorio oficial.')
    action = official_url(urljoin(base_url, form.get('action') or base_url))
    # Use the session's fresh hidden inputs (including CSRF), not old tokens or
    # hard-coded titularidade values. The directory's public search uses GET.
    fields = dict(form['hidden'])
    fields.update({'DIALOG-EVENT-buscar': 'Buscar', 'campoDeControl': 'S', 'provincia': province, 'titularidade': public_code, 'resultadosPaxina': '10'})
    parts = urlsplit(action)
    query = dict(parse_qs(parts.query, keep_blank_values=True))
    query.update(fields)
    search_url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query, doseq=True), ''))
    html, result_url = read_search(opener, search_url)
    csv_url, count = public_export_link(html, result_url, province, public_code)
    raw, _ = read_search(opener, csv_url)
    rows = parse_csv(raw, province)
    if len(rows) != count:
        raise ValueError(f'Provincia {province}: a exportación pública non coincide coa busca ({len(rows)} / {count}).')
    return public_rows(rows, verified_public_export=True)


def download_province(province, file_id):
    url = f'{BASE}/{file_id}/descarga-directa-ficheiro.csv'
    with urlopen(url, timeout=8) as response:
        raw = response.read(MAX_BYTES + 1)
    all_rows = parse_csv(raw, province)
    if all(r.get('ownership') for r in all_rows):
        return public_rows(all_rows)
    # The bulk export historically omitted ownership. Cross-reference the
    # verified public-filtered export instead of guessing from CEIP/IES/etc.
    filtered = download_public_export(province)
    full = {row['code']: row for row in all_rows}
    codes = {row['code'] for row in filtered}
    if not codes.issubset(full) or any(row.get('ownership') in ('private', 'concerted') for code, row in full.items() if code in codes):
        raise ValueError(f'Provincia {province}: non coinciden os directorios públicos e xerais.')
    if any(row.get('ownership') == 'public' and code not in codes for code, row in full.items()):
        raise ValueError(f'Provincia {province}: faltan centros públicos na exportación filtrada.')
    return public_rows([full[code] for code in sorted(codes)], verified_public_export=True)


def download_rows():
    # Keep independent provincial sessions and avoid serial HTTP timeouts.
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = [executor.submit(download_province, province, file_id) for province, file_id in FILES.items()]
        return [row for future in futures for row in future.result()]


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
    rows = public_rows(rows)
    codes = [r['code'] for r in rows]
    if len(codes) != len(set(codes)) or not rows:
        raise ValueError('Hai códigos duplicados ou non hai centros.')
    existing = {c.code: c for c in Center.objects.select_related('municipality__province', 'center_type', 'ownership')}
    provinces = {r['province'] for r in rows}
    for province in provinces:
        old_count = sum(c.code.startswith(province) and (c.ownership is None or c.ownership.code == 'public') for c in existing.values())
        new_count = sum(r['province'] == province for r in rows)
        if old_count >= 50 and new_count < old_count * 0.6:
            raise ValueError(f'Provincia {province}: exportación posiblemente incompleta ({new_count} fronte a {old_count}).')
    plan = dict(scope=SYNC_SCOPE, new=[], modified=[], protected=[], missing=[], excluded=[], warnings=[], unchanged=0, provinces=sorted(provinces))
    for row in sorted(rows, key=lambda x: x['code']):
        code = row['code']
        c = existing.get(code)
        reason = teaching_exclusion(row)
        if reason:
            plan['excluded'].append({'code': code, 'name': row['name'], 'type': row.get('center_type', ''), 'reason': reason, 'existing': c is not None, 'warnings': row.get('warnings', [])})
            continue
        base = {k: v for k, v in row.items() if k not in ('code', 'province', 'warnings')}
        base['municipality'] = {'province': row['province'], 'name': row['municipality']}
        if row.get('warnings'):
            plan['warnings'].append({'code': code, 'warnings': row['warnings']})
        if c is None:
            plan['new'].append({'code': code, 'name': row['name'], 'values': base})
            continue
        # An official public row also verifies legacy centers with unknown
        # ownership. Persist this as a selectable change: the public API must
        # keep excluding unconfirmed centers until the change is applied.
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
        if c.active and (c.ownership is None or c.ownership.code == 'public') and code[:2] in provinces and code not in codes:
            plan['missing'].append({'code': code, 'name': c.name})
    return plan


def summarize(plan):
    return {k: len(v) if isinstance(v, list) else v for k, v in plan.items()}


def prepare(rows, username):
    rows = public_rows(rows)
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
            value, _ = CenterType.objects.get_or_create(code=value, defaults={'name': {'ES': 'Escola superior', 'CP': 'Centro público'}.get(value, value)})
        elif field == 'ownership':
            code = value
            value, _ = Ownership.objects.get_or_create(code=code, defaults={'name': {'public': 'Público', 'private': 'Privado', 'concerted': 'Concertado'}[code]})
        elif field == 'location':
            value = Point(*value, srid=4326)
        setattr(center, field, value)


def allowed_selection(plan):
    return {
        'new': [item['code'] for item in plan['new']],
        'modified': [f'{item["code"]}:{field}' for item in plan['modified'] for field in sorted(item['changes'])],
    }


def ownership_confirmation_selection(plan):
    """Select only previously unknown ownership confirmed by the public export."""
    return {
        'new': [],
        'modified': [
            f'{item["code"]}:ownership'
            for item in plan['modified']
            if item['changes'].get('ownership') == {'before': None, 'after': 'public'}
        ],
    }


def checked_selection(plan, selection):
    allowed = allowed_selection(plan)
    if selection is None:  # explicit shell --apply, no per-field UI
        selection = allowed
    if not isinstance(selection, dict) or set(selection) != set(allowed):
        raise ValueError('Selección de cambios non válida.')
    result = {}
    for key, values in allowed.items():
        chosen = selection[key]
        if not isinstance(chosen, list) or any(not isinstance(v, str) for v in chosen) or not set(chosen).issubset(values):
            raise ValueError('A selección contén cambios que non pertencen á proposta.')
        result[key] = sorted(set(chosen))
    if not result['new'] and not result['modified']:
        raise ValueError('Seleccione polo menos un cambio antes de aplicar.')
    return result


def review_rows(plan, selection):
    chosen_new = set(selection.get('new', []))
    chosen_modified = set(selection.get('modified', []))
    new = [dict(item, selected=item['code'] in chosen_new) for item in plan['new']]
    modified = [dict(code=item['code'], name=item['name'], field=field, token=f'{item["code"]}:{field}', selected=f'{item["code"]}:{field}' in chosen_modified, **change)
                for item in plan['modified'] for field, change in sorted(item['changes'].items())]
    return new, modified


@transaction.atomic
def apply(batch_id, username, selection=None):
    # Serialize sync batches, including inserts for codes that do not yet exist.
    with connection.cursor() as cursor:
        cursor.execute('SELECT pg_advisory_xact_lock(%s)', [31003201])
    batch = DirectorySync.objects.select_for_update().get(pk=batch_id)
    if batch.applied_at:
        raise ValueError('Esta sincronización xa se aplicou.')
    if batch.plan.get('scope') != SYNC_SCOPE:
        raise ValueError('A proposta pertence á versión anterior. Prepare unha nova sincronización de destinos docentes.')
    list(Center.objects.select_for_update().order_by('pk').values_list('pk', flat=True))
    plan = make_plan(batch.rows)
    if plan != batch.plan:
        raise ValueError('Os datos cambiaron despois da revisión. Prepare unha nova sincronización.')
    selection = checked_selection(plan, selection)
    selected_new, selected_modified = set(selection['new']), set(selection['modified'])
    source, _ = DataSource.objects.get_or_create(name='Xunta de Galicia — directorio oficial', defaults={'url': SOURCE_URL, 'notes': 'Datos abertos, licenza CC BY-SA 4.0. CSV provinciais.'})
    now = timezone.now()
    modified_count = 0
    with audit_as(f'Xunta / {username}'):
        for item in plan['new']:
            if item['code'] not in selected_new:
                continue
            # New public centers are still reviewed before publication.
            center = Center(code=item['code'], active=False, source=source)
            assign(center, item['values'])
            center.full_clean()
            center.save()
        for item in plan['modified']:
            changes = {k: v['after'] for k, v in item['changes'].items() if f'{item["code"]}:{k}' in selected_modified}
            if not changes:
                continue
            center = Center.objects.get(code=item['code'])
            assign(center, changes)
            if center.source_id is None:
                center.source = source
            center.full_clean()
            center.save()
            modified_count += 1
    batch.applied_at = now
    batch.applied_by = username[:150]
    batch.applied_selection = selection
    batch.save(update_fields=['applied_at', 'applied_by', 'applied_selection'])
    ImportRun.objects.create(source=source, kind='xunta', filename='CSV provinciais públicos', checksum=batch.checksum, summary={**summarize(plan), 'applied_new': len(selected_new), 'applied_modified': modified_count, 'applied_fields': len(selected_modified)})
    return batch
