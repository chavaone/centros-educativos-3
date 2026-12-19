"""Reference catalogues only: no center is assigned an offer by this migration."""
import csv
from pathlib import Path
from django.db import migrations

LEVELS = {
    'inf': 'Educación infantil', 'prim': 'Educación primaria', 'eso': 'Educación secundaria obrigatoria',
    'bac': 'Bacharelato', 'esa': 'Educación secundaria de adultos', 'baca': 'Bacharelato de adultos',
    'esp': 'Educación especial', 'fp': 'Formación profesional', 'mus': 'Ensinanzas de música',
    'mus-sup': 'Ensinanzas superiores de música', 'prof-art-des': 'Artes plásticas e deseño',
    'sup-desenho': 'Ensinanzas superiores de deseño', 'idiomas': 'Idiomas', 'danza': 'Danza',
    'sup-drama': 'Arte dramática', 'ebi': 'Ensinanzas básicas iniciais',
    'conservacion': 'Conservación e restauración de bens culturais',
}
FAMILIES = {
    'AFD': 'Actividades físicas e deportivas', 'ADG': 'Administración e xestión', 'AGA': 'Agraria',
    'ART': 'Artes e artesanías', 'ARG': 'Artes gráficas', 'COM': 'Comercio e márketing',
    'EOC': 'Edificación e obra civil', 'ELE': 'Electricidade e electrónica', 'ENA': 'Enerxía e auga',
    'FME': 'Fabricación mecánica', 'HOT': 'Hostalaría e turismo', 'IMS': 'Imaxe e son',
    'IMP': 'Imaxe persoal', 'INA': 'Industrias alimentarias', 'IEX': 'Industrias extractivas',
    'IFC': 'Informática e comunicacións', 'IMA': 'Instalación e mantemento', 'IAD': 'Intelixencia artificial e data',
    'MAM': 'Madeira, moble e cortiza', 'MAP': 'Marítimo-pesqueira', 'QUI': 'Química', 'SAN': 'Sanidade',
    'SEA': 'Seguridade e medio ambiente', 'SSC': 'Servizos socioculturais e á comunidade',
    'TCP': 'Téxtil, confección e pel', 'TMV': 'Transporte e mantemento de vehículos', 'VIC': 'Vidro e cerámica',
}
GRADES = {'D1':'basic', 'D2':'medium', 'D3':'higher', 'E2':'special_medium', 'E3':'special_higher', 'P1':'training_basic'}
BACH = {'ciencias':'Ciencias e tecnoloxía', 'humanidades':'Humanidades e ciencias sociais', 'xeral':'Xeral',
        'artes-plasticas':'Artes — Artes plásticas, imaxe e deseño', 'artes-musica':'Artes — Música e artes escénicas'}
LANGUAGES = {'de':'Alemán','ar':'Árabe','zh':'Chinés','es':'Español para persoas estranxeiras','fr':'Francés',
             'gl':'Galego','en':'Inglés','it':'Italiano','ja':'Xaponés','pt':'Portugués','ru':'Ruso'}


def seed(apps, schema_editor):
    db = schema_editor.connection.alias
    Level = apps.get_model('directory', 'EducationLevel').objects.using(db)
    Family = apps.get_model('directory', 'FPFamily').objects.using(db)
    Program = apps.get_model('directory', 'FPProgram').objects.using(db)
    Option = apps.get_model('directory', 'EducationOption').objects.using(db)
    levels = {code: Level.get_or_create(code=code, defaults={'name': name})[0] for code, name in LEVELS.items()}
    families = {code: Family.get_or_create(code=code, defaults={'name': name})[0] for code, name in FAMILIES.items()}
    with (Path(__file__).resolve().parents[1] / 'data' / 'fp_catalog_2026.csv').open(encoding='utf-8', newline='') as f:
        for row in csv.DictReader(f, delimiter=';'):
            code = row['code']
            Program.get_or_create(code=code, defaults={'name': row['name'], 'grade': GRADES[code[:2]], 'family_id': families[code[2:5]].pk})
    for level, choices in [('bac', BACH), ('baca', BACH), ('idiomas', LANGUAGES)]:
        for code, name in choices.items():
            Option.get_or_create(code=f'{level}-{code}', defaults={'level_id': levels[level].pk, 'name': name})


class Migration(migrations.Migration):
    dependencies = [('directory', '0004_annual_education')]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
