"""Aggregate teaching post catalogue; no person, vacancy or unit records."""
import csv
import hashlib
import io
import re
from collections import defaultdict
from html.parser import HTMLParser
from urllib.request import build_opener, HTTPRedirectHandler
from django.db import transaction
from django.core.validators import URLValidator
from django.core.exceptions import ValidationError
from .api import public_centers
from .models import Center, DataSource, StaffingCatalog, StaffingPosition, TeachingSpecialty, ImportRun

DOG_URL='https://www.xunta.gal/dog/Publicados/2026/20260825/AnuncioG0761-290726-0001_gl.html'
DOG_NAME='DOG 160, 25/08/2026 — Orde do 27 de xullo, postos docentes'
DOG_CODES={
    'EI':('Educación infantil','597031'),'EP':('Educación primaria','597038'),
    'FI':('Lingua estranxeira: inglés','597032'),'FF':('Lingua estranxeira: francés','597033'),
    'EM':('Música','597035'),'EF':('Educación física','597034'),
    'AL':('Audición e linguaxe','597037'),'PT':('Pedagoxía terapéutica','597036'),
    'DO':('DO (categoría do DOG)',None),'ALC':('ALC (categoría do DOG)',None),
    'PTC':('PTC (categoría do DOG)',None),'OC':('OC (categoría do DOG)',None),
}
HEADERS={
    'I':(['EI','EP','EE','Total','EI','EP','FI','FF','EM','EF','AL','PT','DO','ALC','PTC','OC','Total'],4,True),
    'II':(['EM','EF','PT','AL','DO'],1,False),
    'III':(['EI','EP','EI','EP','EF','FI','PT','AL','EM','DO','Total'],2,True),
}
CSV_FIELDS=['center_code','category_code','category_name','specialty_code','count']


class Tables(HTMLParser):
    def __init__(self,raw):
        super().__init__(convert_charrefs=True)
        self.stack=[];self.tables=[];self.text=[]
        self.feed(raw.decode('utf-8-sig'));self.close()
    def handle_starttag(self,tag,attrs):
        if tag=='table':self.stack.append({'rows':[],'row':None,'cell':None})
        if not self.stack:return
        t=self.stack[-1]
        if tag=='tr':t['row']=[]
        elif tag in ('td','th') and t['row'] is not None:t['cell']=[]
    def handle_data(self,data):
        self.text.append(data)
        if self.stack and self.stack[-1]['cell'] is not None:self.stack[-1]['cell'].append(data)
    def handle_endtag(self,tag):
        if not self.stack:return
        t=self.stack[-1]
        if tag in ('td','th') and t['cell'] is not None:
            t['row'].append(' '.join(' '.join(t['cell']).split()));t['cell']=None
        elif tag=='tr' and t['row'] is not None:t['rows'].append(t['row']);t['row']=None
        elif tag=='table':self.tables.append(self.stack.pop()['rows'])


def parse_dog_2026(raw):
    page=Tables(raw)
    text=' '.join(' '.join(page.text).split())
    if not re.search(r'ORDE do 27 de xullo de 2026 pola que se modifican as unidades e os postos de traballo docentes',text,re.I):
        raise ValueError('Non se recoñeceu a orde oficial de 2026.')
    results=[];seen=set();annexes=set()
    for table in page.tables:
        layout=None
        for row in table:
            for name,(header,units,total) in HEADERS.items():
                if row[-len(header):]==header:
                    layout=(name,header,units,total);annexes.add(name);break
            else:
                if not layout:continue
                match=[i for i,v in enumerate(row) if re.fullmatch(r'(15|27|32|36)\d{6}',v)]
                if not match:continue # CRA's schools are units, not posts.
                if len(match)!=1:raise ValueError('Código de centro ambiguo no DOG.')
                index=match[0];code=row[index]
                if code in seen:raise ValueError(f'Centro duplicado no DOG: {code}.')
                name,header,units,total=layout
                values=row[index+2:]
                expected=len(header)+(1 if name=='II' else 0)
                if len(values)!=expected or any(not re.fullmatch(r'\d+',v) for v in values):
                    raise ValueError(f'Formato de columnas descoñecido no DOG: {code}.')
                counts=list(map(int,values))
                if total and sum(counts[units:-1])!=counts[-1]:
                    raise ValueError(f'Os postos non cadran co total do DOG: {code}.')
                keys=header[(0 if name=='II' else units):(-1 if total else None)]
                posts=counts[units:(-1 if total else None)]
                for category,count in zip(keys,posts,strict=True):
                    label,specialty=DOG_CODES[category]
                    # CEE may have distinct habilitations: preserve raw PT/AL
                    # categories where source does not identify a specialty code.
                    if name=='II' and category in ('PT','AL'): specialty=None
                    results.append(dict(center_code=code,category_code=category,category_name=label,specialty_code=specialty or '',count=count))
                seen.add(code)
    if annexes!={'I','II','III'} or not results:
        raise ValueError('Non se puideron verificar os tres anexos de postos.')
    return results


class DogRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if newurl!=DOG_URL:raise ValueError('Redirección inesperada do DOG.')
        return super().redirect_request(req,fp,code,msg,headers,newurl)


def fetch_dog_2026():
    with build_opener(DogRedirect()).open(DOG_URL,timeout=20) as response:
        if response.geturl()!=DOG_URL:raise ValueError('Fonte inesperada do DOG.')
        raw=response.read(5_000_001)
    if len(raw)>5_000_000:raise ValueError('Documento DOG demasiado grande.')
    return parse_dog_2026(raw),hashlib.sha256(raw).hexdigest()


def read_csv(raw):
    if not raw or len(raw)>5_000_000:raise ValueError('CSV baleiro ou superior a 5 MB.')
    reader=csv.DictReader(io.StringIO(raw.decode('utf-8-sig')),delimiter=';',strict=True)
    if reader.fieldnames!=CSV_FIELDS:raise ValueError('Cabeceira esperada: '+';'.join(CSV_FIELDS))
    rows=[]
    for row in reader:
        if None in row or any(v is None for v in row.values()):raise ValueError('Fila CSV incompleta.')
        rows.append(row)
    return rows


@transaction.atomic
def import_catalog(year,rows,source_name,url,checksum,*,apply=False,replace=False,complete=False,skip_missing=False):
    if not source_name.strip() or len(source_name)>200 or len(url)>500:
        raise ValueError('Indique unha fonte e URL válidos.')
    try:URLValidator(schemes=['https','http'])(url)
    except ValidationError as exc:raise ValueError('URL da fonte non válida.') from exc
    groups=defaultdict(list);seen=set()
    specialty_codes=set(TeachingSpecialty.objects.values_list('code',flat=True))
    for row in rows:
        center,category,label,specialty=(str(row[k]).strip() for k in CSV_FIELDS[:-1])
        count=str(row['count']).strip()
        if not re.fullmatch(r'(15|27|32|36)\d{6}',center) or not re.fullmatch(r'[A-Za-z0-9_-]{1,40}',category) or not label or len(label)>200:
            raise ValueError(f'Fila de posto non válida: {center}/{category}.')
        if specialty and specialty not in specialty_codes:raise ValueError(f'Especialidade non recoñecida: {specialty}.')
        if not re.fullmatch(r'\d{1,5}',count) or int(count)>10000:raise ValueError(f'Número de postos non válido: {center}/{category}.')
        if (center,category) in seen:raise ValueError(f'Categoría duplicada: {center}/{category}.')
        seen.add((center,category))
        groups[center].append((category,label,specialty,int(count)))
    if not groups:raise ValueError('Non hai postos no ficheiro.')
    active=set(public_centers().filter(code__in=groups).values_list('code',flat=True))
    absent=sorted(set(groups)-active)
    if absent and not skip_missing:raise ValueError('Centros non públicos ou non rexistrados: '+', '.join(absent))
    for code in absent:groups.pop(code)
    if not groups:raise ValueError('Ningún centro do ficheiro está no ámbito público.')
    centers={c.code:c for c in Center.objects.select_for_update().filter(code__in=groups).order_by('pk')}
    source=DataSource.objects.filter(name=source_name).first()
    if source and source.url!=url:raise ValueError('O nome de fonte xa ten outra URL.')
    existing={c.center.code:c for c in StaffingCatalog.objects.filter(year=year,center__code__in=groups).select_related('center','source').prefetch_related('positions__specialty')}
    summary={'centers':len(groups),'categories':sum(map(len,groups.values())),'new':0,'unchanged':0,'conflicts':[],'excluded':absent}
    writes=[]
    for code,positions in groups.items():
        old=existing.get(code)
        if not old:summary['new']+=1;writes.append(code);continue
        before=sorted((p.category_code,p.category_name,p.specialty.code if p.specialty else '',p.count) for p in old.positions.all())
        if before==sorted(positions) and old.source.name==source_name and old.complete==complete:
            summary['unchanged']+=1;continue
        summary['conflicts'].append(code)
        if replace:writes.append(code)
    if not apply:return summary
    if summary['conflicts'] and not replace:raise ValueError('Hai catálogos existentes diferentes. Revise e use --replace se corresponde.')
    if not set(groups)<=set(public_centers().filter(code__in=groups).values_list('code',flat=True)):
        raise ValueError('O ámbito público cambiou durante a importación.')
    src=source or DataSource.objects.create(name=source_name,url=url)
    ids=dict(TeachingSpecialty.objects.values_list('code','pk'))
    for code in writes:
        catalog,_=StaffingCatalog.objects.update_or_create(center=centers[code],year=year,defaults={'source':src,'complete':complete})
        catalog.positions.all().delete()
        StaffingPosition.objects.bulk_create([StaffingPosition(catalog=catalog,category_code=category,category_name=label,specialty_id=ids.get(spec),count=count) for category,label,spec,count in groups[code]])
    ImportRun.objects.create(kind='staffing_catalog',source=src,checksum=checksum,summary=dict(summary,year=year.start_year,written=len(writes)))
    return dict(summary,written=len(writes))
