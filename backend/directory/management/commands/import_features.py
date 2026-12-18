"""Import typed feature values from a simple, long-format UTF-8 CSV."""
import csv
import io
import json
from pathlib import Path
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from directory.audit import audit_as
from directory.models import AcademicYear, Center, Feature, CenterFeature, DataSource

class Command(BaseCommand):
    help = 'Import CSV code,feature,value[,year,source]. JSON value; empty means unknown. Dry-run by default.'
    def add_arguments(self, parser):
        parser.add_argument('filename')
        parser.add_argument('--year', type=int)
        parser.add_argument('--apply', action='store_true')
    def handle(self, *args, **opts):
        try:
            raw = Path(opts['filename']).read_bytes()
            if not raw or len(raw) > 5_000_000:
                raise ValueError('Ficheiro baleiro ou superior a 5 MB.')
            with transaction.atomic(), audit_as('import_features / shell'):
                reader = csv.DictReader(io.StringIO(raw.decode('utf-8-sig'), newline=''), strict=True)
                if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames) or not {'code', 'feature', 'value'} <= set(reader.fieldnames) <= {'code', 'feature', 'value', 'year', 'source'}:
                    raise ValueError('Cabeceiras: code,feature,value[,year,source]')
                seen = set()
                stats = dict(created=0, updated=0, deleted=0, unchanged=0)
                for n, row in enumerate(reader, 2):
                    if None in row or any(v is None for v in row.values()):
                        raise ValueError(f'Fila {n}: columnas incompletas.')
                    try:
                        center = Center.objects.select_for_update().get(code=row['code'].strip())
                        feature = Feature.objects.get(code=row['feature'].strip())
                        requested_year = row.get('year', '').strip()
                        year_number = int(requested_year) if requested_year else opts['year'] if feature.per_year else None
                        if feature.per_year != (year_number is not None):
                            raise ValueError('Curso incompatible coa característica.')
                        year = AcademicYear.objects.get(start_year=year_number) if feature.per_year else None
                        key = (center.pk, feature.pk, year.pk if year else None)
                        if key in seen:
                            raise ValueError('Valor duplicado no ficheiro.')
                        seen.add(key)
                        lookup = dict(center=center, feature=feature, year=year)
                        old = CenterFeature.objects.filter(**lookup).first()
                        source_name = row.get('source', '').strip()
                        source = DataSource.objects.get(name=source_name) if source_name else None
                        value = row['value'].strip()
                        if not value:
                            if old:
                                old.delete(); stats['deleted'] += 1
                            else:
                                stats['unchanged'] += 1
                        else:
                            value = json.loads(value)
                            feature.validate_value(value)
                            if old and old.value == value and old.source_id == (source.pk if source else None):
                                stats['unchanged'] += 1
                            else:
                                _, created = CenterFeature.objects.update_or_create(**lookup, defaults=dict(value=value, source=source))
                                stats['created' if created else 'updated'] += 1
                    except (Center.DoesNotExist, Feature.DoesNotExist, AcademicYear.DoesNotExist, DataSource.DoesNotExist, ValueError, ValidationError, OverflowError) as exc:
                        raise ValueError(f'Fila {n}: {exc}') from exc
                if not seen:
                    raise ValueError('Non hai valores no ficheiro.')
                if not opts['apply']:
                    transaction.set_rollback(True)
            self.stdout.write(str(stats))
            self.stdout.write('Aplicado.' if opts['apply'] else 'Simulación: non se modificaron datos.')
        except (OSError, UnicodeError, csv.Error, ValueError) as exc:
            raise CommandError(str(exc)) from exc
