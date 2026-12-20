import hashlib
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from directory.models import AcademicYear
from directory.staffing import import_catalog, fetch_dog_2026, read_csv, DOG_NAME, DOG_URL


class Command(BaseCommand):
    help='Preview/import aggregate documented teaching posts, never names or vacancies.'
    def add_arguments(self,p):
        p.add_argument('--year',required=True,type=int)
        source=p.add_mutually_exclusive_group(required=True)
        source.add_argument('--dog-2026',action='store_true')
        source.add_argument('--csv',type=Path)
        p.add_argument('--source-name')
        p.add_argument('--source-url')
        p.add_argument('--complete',action='store_true',help='CSV only: explicitly certify complete center snapshots.')
        p.add_argument('--apply',action='store_true')
        p.add_argument('--replace',action='store_true',help='Replace existing snapshots only for centers listed.')
        p.add_argument('--skip-missing',action='store_true',help='Explicitly exclude centers outside verified public scope.')
    def handle(self,*args,**o):
        year=AcademicYear.objects.filter(start_year=o['year']).first()
        if not year:raise CommandError('Configure o curso académico primeiro.')
        try:
            if o['dog_2026']:
                if year.start_year!=2026 or o['complete']:raise ValueError('A orde é parcial e só corresponde ao curso 2026/27.')
                rows,checksum=fetch_dog_2026();name,url=DOG_NAME,DOG_URL
            else:
                raw=o['csv'].read_bytes();rows=read_csv(raw);checksum=hashlib.sha256(raw).hexdigest()
                name,url=o['source_name'] or '',o['source_url'] or ''
            summary=import_catalog(year,rows,name,url,checksum,apply=o['apply'],replace=o['replace'],complete=o['complete'],skip_missing=o['skip_missing'])
        except (ValueError,OSError) as exc:raise CommandError(str(exc)) from exc
        self.stdout.write(str(summary))
        if not o['apply']:self.stdout.write('Só previsualización. Revise as exclusións e conflitos antes de usar --apply.')
