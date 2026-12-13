from django.core.management.base import BaseCommand
from django.db import transaction
from directory.models import AcademicYear, Feature, Ownership, Province, CenterType
class Command(BaseCommand):
    help='Create initial reference data without overwriting existing definitions.'
    def add_arguments(self,p): p.add_argument('--year',type=int,required=True);p.add_argument('--current',action='store_true')
    @transaction.atomic
    def handle(self,*args,**o):
        year,_=AcademicYear.objects.get_or_create(start_year=o['year']);year.full_clean()
        if o['current']:
            AcademicYear.objects.exclude(pk=year.pk).update(is_current=False);year.is_current=True;year.save()
        for code,name in [('15','A Coruña'),('27','Lugo'),('32','Ourense'),('36','Pontevedra')]: Province.objects.get_or_create(code=code,defaults={'name':name})
        for code in ['IES','CEE','CEIP','CPI','EPAPU','CIFP','EEI','CEP','CRA','CFEA','CMUS','EASD','ESAD','CDAN','EOI']: CenterType.objects.get_or_create(code=code,defaults={'name':code})
        for code,name in [('public','Público'),('private','Privado'),('concerted','Concertado')]: Ownership.objects.get_or_create(code=code,defaults={'name':name})
        for code,name,es,group in [('edixgal','E-Dixgal','E-Dixgal','Programas'),('bilingual','Sección bilingüe','Sección bilingüe','Programas'),('comedor','Comedor escolar','Comedor escolar','Servizos'),('transporte','Transporte escolar','Transporte escolar','Servizos')]:
            Feature.objects.get_or_create(code=code,defaults={'name':name,'name_es':es,'group':group})
        self.stdout.write(self.style.SUCCESS('Reference data ready; no feature participation assumed.'))
