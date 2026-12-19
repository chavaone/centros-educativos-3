from django.core.management.base import BaseCommand, CommandError
from django.utils.timezone import localdate
from directory.models import AcademicYear
from directory.general_sync import TARGETS, fetch_general
from directory.education_sync import prepare

class Command(BaseCommand):
    help='Prepare a reviewable current-year general education synchronization. No data are applied automatically.'
    def add_arguments(self,p):
        p.add_argument('--year',required=True,type=int)
        p.add_argument('--target',action='append',choices=sorted(TARGETS))
        p.add_argument('--all',action='store_true')
        p.add_argument('--confirm-current-offer',action='store_true')
    def handle(self,*args,**o):
        today=localdate()
        year=AcademicYear.objects.filter(start_year=o['year'],is_current=True).first()
        if not year or year.start_year!=(today.year if today.month>=9 else today.year-1) or not o['confirm_current_offer']:
            raise CommandError('Confirm the effective offer of the current configured academic year.')
        if bool(o['all'])==bool(o['target']):
            raise CommandError('Use --all or one or more --target.')
        try:
            rows,excluded,checksums=fetch_general(year.start_year,list(TARGETS) if o['all'] else o['target'])
            batch=prepare(year,rows,excluded,checksums,'shell')
        except (ValueError,OSError) as exc:raise CommandError(str(exc)) from exc
        self.stdout.write(f'Prepared comparison {batch.pk}: /gestion/oferta/{batch.pk}/ ({len(batch.plan["changes"])} changes).')
