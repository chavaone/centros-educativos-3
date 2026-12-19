"""Preserve existing data. Add reference categories and documented 2026/27 attributions."""
import csv
import hashlib
from pathlib import Path
from django.db import migrations
from django.utils.text import slugify

DATA=Path(__file__).resolve().parents[1]/'data'


def seed(apps,schema_editor):
    db=schema_editor.connection.alias
    def manager(model): return apps.get_model('directory',model).objects.using(db)
    groups=manager('FeatureGroup')
    definitions=[
        ('organizacion','Organización','Organización',10),('destinos','Destinos docentes','Destinos docentes',20),
        ('programas','Programas','Programas',30),('fp','Formación profesional','Formación profesional',40),
        ('servizos','Servizos','Servicios',50),('infraestrutura','Infraestrutura','Infraestructura',60),('outras','Outras','Otras',100),
    ]
    by_label={}
    for code,name,es,order in definitions:
        g,_=groups.get_or_create(code=code,defaults={'name':name,'name_es':es,'order':order});by_label[name]=g
    by_label['Destinos']=by_label['Destinos docentes']
    features=manager('Feature')
    for f in features.all():
        label=f.group.strip() or 'Outras'
        group=by_label.get(label)
        if not group:
            code=slugify(label)[:30] or 'outras'
            if groups.filter(code=code).exclude(name=label).exists():code+='-'+hashlib.sha256(label.encode()).hexdigest()[:8]
            group,_=groups.get_or_create(code=code,defaults={'name':label});by_label[label]=group
        features.filter(pk=f.pk).update(category_id=group.pk,group=group.name)
    defaults=[
        ('edixgal','E-Dixgal','Programas',True,'boolean'),('bilingual','Sección bilingüe','Programas',True,'boolean'),
        ('itinerancia','Posible itinerancia docente','Destinos docentes',True,'boolean'),
        ('singularidades','Singularidades do destino','Destinos docentes', True,'text'),
        ('nocturno','Ensinanzas en horario nocturno','Organización',True,'boolean'),
        ('fp-dual','Oferta FP dual intensiva','Formación profesional',True,'boolean'),
        ('fp-modular','Oferta modular','Formación profesional',True,'boolean'),
        ('comedor','Comedor escolar','Servizos',True,'boolean'),('transporte','Transporte escolar','Servizos',True,'boolean'),
        ('residencia','Residencia escolar','Servizos',True,'boolean'),
        ('aparcamento','Aparcadoiro','Infraestrutura',False,'boolean'),('pavillon','Pavillón deportivo','Infraestrutura',False,'boolean'),
        ('transporte-publico','Acceso mediante transporte público','Infraestrutura',False,'text'),
    ]
    for code,name,label,year,kind in defaults:
        features.get_or_create(code=code,defaults={'name':name,'group':label,'category_id':by_label[label].pk,'per_year':year,'kind':kind,'filterable':kind!='text','description':'Só información comprobada. A ausencia de valor é descoñecida.'})
    def source(name,url):return manager('DataSource').get_or_create(name=name,defaults={'url':url})[0]
    sources={law:source(f'BOE RD {num}/2024 — atribución docente',f'https://www.boe.es/buscar/doc.php?id=BOE-A-{law}') for law,num in [('2024-10682',497),('2024-10683',498)]}
    specs={x.code:x for x in manager('TeachingSpecialty').all()}
    programs={x.code:x for x in manager('FPProgram').all()}
    levels={x.code:x for x in manager('EducationLevel').all()}
    manager('EducationLevel').get_or_create(code='deport',defaults={'name':'Ensinanzas técnico deportivas','name_es':'Enseñanzas técnico deportivas'})
    with (DATA/'fp_attributions_extra_2026.csv').open(encoding='utf-8',newline='') as f:
        for row in csv.DictReader(f,delimiter=';'):
            module,_=manager('FPModule').get_or_create(program_id=programs[row['program']].pk,code=row['module'],defaults={'name':row['name']})
            conditional=row['source']=='2024-10682'
            manager('TeachingAttribution').get_or_create(specialty_id=specs[row['specialty']].pk,module_id=module.pk,subject='',first_year=2026,defaults={'last_year':2026,'source_id':sources[row['source']].pk,'match_kind':'conditional' if conditional else 'ordinary','conditions':'Require acreditar coñecementos suficientes sobre os módulos segundo o RD do curso.' if conditional else ''})
    # Existing support attributions are conditional, not ordinary guaranteed posts.
    manager('TeachingAttribution').filter(specialty__code__in=['597036','597037']).update(match_kind='conditional',conditions='Depende das necesidades de apoio e da dotación do posto específico.')
    galego=source('RD 1834/2008 art. 2.3 e currículo galego — lingua cooficial','https://www.boe.es/buscar/act.php?id=BOE-A-2008-19174')
    bach=source('DOG 27/02/2023 — optativas de Bacharelato, anexo II','https://www.edu.xunta.gal/portal/sites/web/files/anunciog0655-140223-0001_gl.pdf')
    eso=source('Decreto 156/2022 — optativas de ESO, DA quinta','https://www.edu.xunta.gal/centros/iescotobade/system/files/DECRETO%20156%202022%20do%2015%20de%20setembro%2C%20polo%20que%20se%20establecen%20a%20ordenaci%C3%B3n%20e%20o%20curr%C3%ADculo%20da%20educaci%C3%B3n%20secundaria%20obrigatoria%20na%20Comunidade%20Aut%C3%B3noma%20de%20Galicia._compressed.pdf')
    def attr(spec,level,subject,src,conditions=''):
        if spec not in specs:return
        manager('TeachingAttribution').get_or_create(specialty_id=specs[spec].pk,level_id=levels[level].pk,subject=subject,first_year=2026,defaults={'last_year':2026,'source_id':src.pk,'match_kind':'conditional' if conditions else 'ordinary','conditions':conditions})
    for level in ('eso','bac'):attr('590053',level,'Lingua e literatura galega',galego)
    opt='Só se o centro oferta e imparte esta materia optativa.'
    for subject,codes in [('Cultura clásica',['590002','590003']),('Filosofía',['590001']),('Oratoria',['590004','590053']),('Segunda lingua estranxeira',['590010','590011','590012','590015'])]:
        for code in codes:attr(code,'eso',subject,eso,opt)
    for subject,codes in [('Anatomía aplicada',['590008','590017']),('Antropoloxía',['590001','590005']),('Cultura científica',['590008','590007']),('Métodos estatísticos e numéricos',['590006']),('Literatura galega do século XX e da actualidade',['590053']),('Psicoloxía',['590001']),('Segunda lingua estranxeira',['590010','590011','590012','590015']),('Tecnoloxías da información e da comunicación',['590107','590227','590019']),('Xeografía, historia, arte e patrimonio de Galicia',['590005'])]:
        for code in codes:attr(code,'bac',subject,bach,opt)
    music=source('RD 428/2013 — Música e Danza, anexo I','https://www.boe.es/buscar/act.php?id=BOE-A-2013-6485')
    sup=source('RD 427/2013 — Música superior, anexo I','https://www.boe.es/diario_boe/txt.php?id=BOE-A-2013-6484')
    cond='Depende de que o centro imparta a especialidade, instrumento ou materia concreta e da dotación do posto.'
    # Explicit reviewed music and dance catalog codes only; no generic body-to-center link.
    for n in list(range(401,415))+list(range(416,435))+[460,461,462,463]:
        code='594'+str(n);attr(code,'mus',specs[code].name,music,cond)
    for n in [435,436,437,439,464]:
        code='594'+str(n);attr(code,'danza',specs[code].name,music,cond)
    for n in [1,3,6,8,9,10,12,14,20,23,25,30,31,32,33,35,36,39,45,46,47,48,50,51,52,53,58,59,61,66,72,74,75,76,77,78,79,80,81,82,83,84,85,86,87,88,89,90,91,92,93,94,95,96,97,100,101,102]:
        code=f'593{n:03}';attr(code,'mus-sup',specs[code].name,sup,cond)


class Migration(migrations.Migration):
    dependencies=[('directory','0008_v05_catalog_contract')]
    operations=[migrations.RunPython(seed,migrations.RunPython.noop)]
