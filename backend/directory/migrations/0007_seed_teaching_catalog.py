"""Initial participation catalogue and documented, non-exhaustive attributions for 2026/27."""
import csv
from pathlib import Path
from django.db import migrations

BODIES = {'590':'Profesorado de ensino secundario', '592':'Profesorado de escolas oficiais de idiomas',
          '593':'Catedráticos de música e artes escénicas', '594':'Profesorado de música e artes escénicas',
          '595':'Profesorado de artes plásticas e deseño', '596':'Mestres de taller de artes plásticas e deseño',
          '597':'Mestres', '598':'Profesorado especialista en sectores singulares de FP'}
DATA = Path(__file__).resolve().parents[1] / 'data'


def seed(apps, schema_editor):
    db = schema_editor.connection.alias
    def manager(model): return apps.get_model('directory', model).objects.using(db)
    def source(name, url): return manager('DataSource').get_or_create(name=name, defaults={'url': url})[0]
    catalog = source('DOG 04/11/2026 — CXT, anexos IX–XVI', 'https://www.xunta.gal/dog/Publicados/2026/20261104/AnuncioG0761-191026-0001_gl.pdf')
    sources = {key: source(f'BOE {law} — atribución docente', f'https://www.boe.es/buscar/doc.php?id=BOE-A-{key}') for key,law in [('2024-10684','RD 499/2024'),('2024-10685','RD 500/2024'),('2023-9553','RD 286/2023'),('2011-17630','RD 1594/2011')]}
    bodies = {code: manager('TeachingBody').get_or_create(code=code, defaults={'name':name})[0] for code,name in BODIES.items()}
    with (DATA/'teaching_specialties_2026.csv').open(encoding='utf-8',newline='') as f:
        specialties = {row['code']: manager('TeachingSpecialty').get_or_create(code=row['code'], defaults={'name':row['name'],'body_id':bodies[row['code'][:3]].pk,'source_id':catalog.pk})[0] for row in csv.DictReader(f,delimiter=';')}
    levels = {x.code:x for x in manager('EducationLevel').all()}
    options = {x.code:x for x in manager('EducationOption').all()}
    # The ordinary PDF has two remaining LOGSE cycles not matched by the LOE codes in 0.3.
    family = manager('FPFamily').get(code='SAN')
    for code,name,grade in [('M19001','Coidados auxiliares de enfermaría','medium'),('S19003','Dietética','higher')]:
        manager('FPProgram').get_or_create(code=code,defaults={'name':name,'grade':grade,'family_id':family.pk})
    programs = {x.code:x for x in manager('FPProgram').all()}
    def attr(spec, src, *, level=None, option=None, module=None, subject=''):
        manager('TeachingAttribution').get_or_create(specialty_id=specialties[spec].pk, level_id=level, option_id=option, module_id=module, subject=subject, first_year=2026, defaults={'last_year':2026,'source_id':src.pk})
    modules = {}
    with (DATA/'fp_attributions_2026.csv').open(encoding='utf-8',newline='') as f:
        for row in csv.DictReader(f,delimiter=';'):
            key = row['program'],row['module']
            if key not in modules:
                modules[key] = manager('FPModule').get_or_create(program_id=programs[key[0]].pk, code=key[1], defaults={'name':row['name']})[0]
            attr(row['specialty'],sources[row['source']],module=modules[key].pk)
    with (DATA/'general_attributions_2026.csv').open(encoding='utf-8',newline='') as f:
        for row in csv.DictReader(f,delimiter=';'):
            attr(row['specialty'],sources['2023-9553'],level=levels[row['level']].pk,subject=row['subject'])
    # Primary ordinary teaching (RD 1594/2011 art. 3). PT/AL specific posts are not inferred.
    for code,level in [('031','inf'),('032','prim'),('033','prim'),('034','prim'),('035','prim'),('036','prim'),('037','prim'),('038','prim')]:
        attr('597'+code,sources['2011-17630'],level=levels[level].pk)
    for code in ('036','037'):
        attr('597'+code,sources['2011-17630'],level=levels['eso'].pk,subject='Atención á diversidade (DA cuarta)')
    # EOI: language specialization in the CXT catalogue matched to the same named language option.
    for code,lang in [('001','de'),('002','ar'),('004','zh'),('006','es'),('008','fr'),('009','gl'),('011','en'),('012','it'),('013','ja'),('015','pt'),('017','ru')]:
        attr('592'+code,catalog,option=options['idiomas-'+lang].pk)
    # Definitions only; never assume any center has these characteristics.
    definitions = [
        ('xornada','Xornada lectiva','choice',['Continua','Partida','Mixta'],'Organización',True,True),
        ('horario','Horario do centro','text',[],'Organización',True,True),
        ('quendas-docencia','Quendas de docencia','choice',['Mañá','Tarde','Mañá e tarde','Nocturna','Outras'],'Organización',True,True),
        ('plurilingue','Centro plurilingüe','boolean',[],'Programas',True,True),
        ('especial_dificultade','Centro cualificado de especial dificultade','boolean',[],'Destinos',True,True),
        ('accesibilidade','Accesibilidade do edificio','text',[],'Infraestrutura',False,False),
    ]
    for code,name,kind,choices,group,per_year,filterable in definitions:
        manager('Feature').get_or_create(code=code,defaults={'name':name,'kind':kind,'choices':choices,'group':group,'per_year':per_year,'filterable':filterable,'description':'Só información comprobada. A ausencia de valor é descoñecida.'})


class Migration(migrations.Migration):
    dependencies = [('directory','0006_teaching_and_education_sync')]
    operations = [migrations.RunPython(seed,migrations.RunPython.noop)]
