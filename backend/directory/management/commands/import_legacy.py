from pathlib import Path
from urllib.request import urlopen
import hashlib, math
from django.core.management.base import BaseCommand, CommandError
from django.contrib.gis.geos import Point
from django.core.exceptions import ValidationError
from django.db import transaction
from directory.legacy import parse_legacy
from directory.models import *
URL='https://raw.githubusercontent.com/chavaone/centros-galicia-2/master/static/db.min.js'
PROVINCES={'A Coruña':'15','Lugo':'27','Ourense':'32','Pontevedra':'36'}
TYPES=['EPAPU','CIFP','CEIP','CMUS','CFEA','EASD','ESAD','CDAN','IES','CEE','CPI','EEI','CEP','CRA','EOI']
LEVELS={'inf':'Educación infantil','prim':'Educación primaria','eso':'Educación secundaria obrigatoria','bac':'Bacharelato','esa':'Educación secundaria de adultos','baca':'Bacharelato de adultos','esp':'Educación especial','fp':'Formación profesional','mus':'Ensinanzas de música','mus-sup':'Ensinanzas superiores de música','prof-art-des':'Artes plásticas e deseño','sup-desenho':'Ensinanzas superiores de deseño','idiomas':'Idiomas','danza':'Danza','sup-drama':'Arte dramática','ebi':'Ensinanzas básicas iniciais'}

def text(value): return '' if value is None else str(value).strip()

class Command(BaseCommand):
    help='Import historical center data from db.js or db.min.js (dry-run by default).'
    def add_arguments(self,p):
        g=p.add_mutually_exclusive_group(required=True);g.add_argument('--file');g.add_argument('--download',action='store_true')
        p.add_argument('--apply',action='store_true');p.add_argument('--update-existing',action='store_true',help='Explicitly replace historical core fields and educational offer; not manual notes or features.')
    def handle(self,*args,**o):
        try:
            if o['download']:
                with urlopen(URL,timeout=30) as f: raw=f.read(8_000_001)
                filename='db.min.js'
            else: raw=Path(o['file']).read_bytes();filename=Path(o['file']).name
            if len(raw)>8_000_000: raise ValueError('File exceeds 8 MB')
            rows=parse_legacy(raw.decode('utf-8-sig'))
        except Exception as e: raise CommandError(str(e)) from e
        stats={'created':0,'updated':0,'skipped':0,'warnings':0}
        with transaction.atomic():
            source,_=DataSource.objects.get_or_create(name='Centros Galicia v2 (datos históricos)',defaults={'url':URL,'notes':'Datas históricas non verificadas para o curso actual.'})
            for row in rows:
                code=str(row['cod']); old=Center.objects.filter(code=code).first()
                if old and not o['update_existing']: stats['skipped']+=1; continue
                try:
                    name=text(row.get('nome')); province_name=text(row.get('provincia')); municipality_name=text(row.get('concello'))
                    if not name or not municipality_name or province_name not in PROVINCES: raise ValueError('Incomplete name or geography')
                    prov,_=Province.objects.get_or_create(code=PROVINCES[province_name],defaults={'name':province_name})
                    muni,_=Municipality.objects.get_or_create(province=prov,name=municipality_name)
                    kind=next((x for x in TYPES if name==x or name.startswith(x+' ')),None)
                    typ=CenterType.objects.get_or_create(code=kind,defaults={'name':kind})[0] if kind else None
                    coord=row.get('coordenadas') or {}; location=None
                    try:
                        lat,lon=float(coord['lat']),float(coord['lon'])
                        if not math.isfinite(lat) or not math.isfinite(lon) or not 40<=lat<=45 or not -10<=lon<=-5: raise ValueError()
                        location=Point(lon,lat,srid=4326)
                    except (KeyError,ValueError,TypeError):
                        stats['warnings']+=1;self.stderr.write(f'{code}: invalid/missing Galician coordinates; left blank')
                    cp=text(row.get('cp')); cp=cp if len(cp)==5 and cp.isdigit() else ''
                    website=text(row.get('web'))
                    if website and not website.startswith(('http://','https://')): website='https://'+website
                    center=old or Center(code=code)
                    for k,v in dict(name=name,municipality=muni,center_type=typ,address=text(row.get('enderezo')),postal_code=cp,phone=text(row.get('tlf')),website=website,location=location,source=source,legacy_data=row,verified_at=None).items(): setattr(center,k,v)
                    try: center.full_clean()
                    except ValidationError as e:
                        if set(e.message_dict)=={'website'}:
                            center.website='';stats['warnings']+=1;self.stderr.write(f'{code}: invalid website; original preserved in legacy_data');center.full_clean()
                        else: raise
                    center.save()
                    education=row.get('ensinanzas') or {}
                    if not isinstance(education,dict): raise ValueError('Invalid education object')
                    wanted=[]
                    for level,details in education.items():
                        level='prim' if level=='pri' else level
                        if len(level)>40: raise ValueError('Education code too long')
                        obj,_=EducationLevel.objects.get_or_create(code=level,defaults={'name':LEVELS.get(level,level)})
                        CenterEducation.objects.update_or_create(center=center,level=obj,defaults={'details':details});wanted.append(obj.pk)
                    if old: center.education.exclude(level_id__in=wanted).delete()
                    stats['updated' if old else 'created']+=1
                except (ValueError,ValidationError,TypeError,KeyError) as e: raise CommandError(f'{code}: {e}; import rolled back') from e
            if o['apply']: ImportRun.objects.create(source=source,kind='legacy',filename=filename,checksum=hashlib.sha256(raw).hexdigest(),summary=stats)
            else: transaction.set_rollback(True)
        self.stdout.write(self.style.SUCCESS(f"{'Applied' if o['apply'] else 'Dry run (no changes)'}: {stats}"))
