"""Normative catalog only; never assigns a center an offer or a staff post."""
import json
from pathlib import Path
from django.db import migrations


def seed(apps,schema_editor):
    db=schema_editor.connection.alias
    def model(name):return apps.get_model('directory',name).objects.using(db)
    levels=model('EducationLevel')
    options=model('EducationOption')
    attrs=model('TeachingAttribution')
    source=model('DataSource')
    specs=model('TeachingSpecialty')
    levels.get_or_create(code='masters-art',defaults={'name':'Mestrados de ensinanzas artísticas','name_es':'Másteres de enseñanzas artísticas'})
    options.filter(level__code__in=['bac','baca'],kind='').update(kind='modality')
    options.filter(level__code='idiomas',kind='').update(kind='language')
    data=json.loads((Path(__file__).resolve().parents[1]/'data'/'education_options_v07.json').read_text(encoding='utf-8'))
    for row in data['options']:
        level=levels.get(code=row['level'])
        option,created=options.get_or_create(code=row['code'],defaults={k:row[k] for k in ('name','kind','stage')}|{'level_id':level.pk})
        if option.level_id!=level.pk:
            raise ValueError(f"Colisión de catálogo: {row['code']}")
    sources={key:source.get_or_create(name=val[0],defaults={'url':val[1]})[0] for key,val in data['sources'].items()}
    # Remove only the previous seeded, overly broad instrument matches. Other
    # documented and manually created attributions are not touched.
    for row in data['retire_level_attributions']:
        attrs.filter(specialty__code=row['specialty'],level__code=row['level'],
                     source__name=row['source'],first_year=2026,last_year=2026,
                     match_kind='conditional',conditions='Depende de que o centro imparta a especialidade, instrumento ou materia concreta e da dotación do posto.').delete()
    for row in data['attributions']:
        option=options.get(code=row['option']) if row['option'] else None
        level=levels.get(code=row['level']) if row['level'] else None
        attrs.get_or_create(specialty_id=specs.get(code=row['specialty']).pk,
            option_id=option.pk if option else None,level_id=level.pk if level else None,
            subject=row['subject'],first_year=2026,
            defaults={'last_year':2026,'source_id':sources[row['source']].pk,
                      'match_kind':'conditional' if row['conditions'] else 'ordinary','conditions':row['conditions']})


class Migration(migrations.Migration):
    dependencies=[('directory','0012_authorized_education_and_staffing')]
    operations=[migrations.RunPython(seed,migrations.RunPython.noop)]
