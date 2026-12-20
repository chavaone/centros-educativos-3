"""Verified per-centre *authorizations*, never inferred actual teaching."""
import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import build_opener
from django.db.models import Q
from django.utils.text import slugify
from .general_sync import SafeRedirect
from .sync import read_search, normal

URL='https://www.edu.xunta.gal/centroseducativos/CargarOfertaCentro.do'
HEADINGS={
    normal('Ensinanzas de música'):'mus',
    normal('Ensinanzas de danza'):'danza',
    normal('Ensinanzas superiores de música'):'mus-sup',
    normal('Ensinanzas Profesionais de Artes plásticas e deseño'):'prof-art-des',
    normal('Ensinanzas superiores de deseño'):'sup-desenho',
    normal('Ensinanzas superiores de arte dramática'):'sup-drama',
    normal('Conservación e Restauración de Bens Culturais'):'conservacion',
    normal('Ensinanzas técnico deportivas'):'deport',
    normal('Ensinanzas de idiomas'):'idiomas',
    normal('Ensinanzas Oficiais de Master'):'masters-art',
}
DETAIL_LEVELS=frozenset(HEADINGS.values())
SPECIAL_TYPES=('CMUS','CDAN','EASD','ESAD','EOI','ES')
OPTIONS=json.loads((Path(__file__).parent/'data'/'education_options_v07.json').read_text(encoding='utf-8'))['options']
ALIASES={}
for row in OPTIONS:
    for label in row['aliases']:
        key=(row['level'],row['stage'] if row['level'] in ('mus','danza','deport') else '',normal(label))
        if key in ALIASES and ALIASES[key]['code']!=row['code']:
            raise ValueError('Alias duplicado no catálogo de ensinanzas.')
        ALIASES[key]=row
for code,name in [('de','Alemán'),('zh','Chinés'),('es','Español como lingua estranxeira'),('fr','Francés'),('gl','Galego'),('en','Inglés'),('it','Italiano'),('pt','Portugués'),('ru','Ruso'),('ja','Xaponés'),('ar','Árabe')]:
    ALIASES[('idiomas','',normal(name))]={'code':'idiomas-'+code,'level':'idiomas','name':name,'kind':'language','stage':''}


def clean_text(value):
    return ' '.join(value.split())


def canonical_option(level, label):
    label=clean_text(label)
    if not label or len(label)>180:
        raise ValueError('Denominación de ensinanza non recoñecida.')
    stage=''
    name=label
    kind={'mus':'instrument','danza':'specialization','mus-sup':'specialization','deport':'sport','prof-art-des':'qualification','idiomas':'language','masters-art':'programme'}.get(level,'specialization')
    if level in ('mus','danza'):
        match=re.fullmatch(r'Grao\s+(elemental|profesional)\s+(?:de\s+)?(?:m[úu]sica|danza)\s*(?:-\s*(.*))?',label,re.I)
        if not match:
            raise ValueError('Grao de música ou danza non detallado.')
        stage='elementary' if match[1].casefold()=='elemental' else 'professional'
        name=(match[2] or '').strip(' -')
    elif level=='deport':
        match=re.fullmatch(r'Ciclo\s+(Inicial|Final|Superior)\s*-\s*(.+)',label,re.I)
        if not match:
            raise ValueError('Ciclo deportivo non detallado.')
        stage={'inicial':'initial','final':'final','superior':'higher'}[match[1].casefold()]
        name=match[2].strip(' -')
    known=ALIASES.get((level,stage if level in ('mus','danza','deport') else '',normal(name)))
    if known:
        return {k:known[k] for k in ('code','level','name','kind','stage')}
    if not name or normal(name) in HEADINGS or normal(name) in ('cursodemaster','ensinanzasdemusica','ensinanzasdedanza'):
        raise ValueError('Só figura a ensinanza xenérica, non unha opción concreta.')
    # New verified labels enter the catalogue only when the operator accepts
    # the proposed authorization. A stable key prevents duplicates/reimports.
    digest=hashlib.sha256(f'{level}:{stage}:{normal(name)}'.encode()).hexdigest()[:10]
    prefix=level[:15]
    code=f'{prefix}-{slugify(name)[:12]}-{digest}'[:40]
    display=({'elementary':'Grao elemental','professional':'Grao profesional','initial':'Ciclo inicial','final':'Ciclo final','higher':'Ciclo superior'}.get(stage,'')+' · '+name) if stage else name
    return {'code':code,'level':level,'name':display,'kind':kind,'stage':stage}


class OfferHTML(HTMLParser):
    """Read semantic headings and tables; tolerate omitted rowspan cells."""
    def __init__(self,raw):
        super().__init__(convert_charrefs=True)
        self.text=[];self.tables=[];self.stack=[];self.section=None
        self.in_listing=False;self.ignored=0;self.heading=None
        try: html=raw.decode('utf-8-sig')
        except UnicodeDecodeError: html=raw.decode('cp1252')
        self.feed(html);self.close()
    def handle_starttag(self,tag,attrs):
        if tag in ('script','style','select'):self.ignored+=1
        if self.ignored:return
        if tag in ('h1','h2','h3','h4','h5','h6','caption'):
            self.heading=[]
        if tag=='table':self.stack.append({'level':self.section,'rows':[],'row':None,'cell':None})
        if not self.stack:return
        table=self.stack[-1]
        if tag=='tr':table['row']=[]
        elif tag in ('td','th') and table['row'] is not None:table['cell']=[]
    def label(self,value):
        value=normal(value)
        if value==normal('Listaxe de ensinos autorizados no centro'):
            self.in_listing=True;self.section=None
        elif self.in_listing and value in HEADINGS:
            self.section=HEADINGS[value]
            if self.stack and not self.stack[-1]['rows']:
                self.stack[-1]['level']=self.section
        elif self.in_listing and (value.startswith('ensinanzas') or value.startswith('educacion') or value=='bacharelato'):
            self.section=None
    def handle_data(self,value):
        if self.ignored:return
        self.text.append(value)
        if self.heading is not None:self.heading.append(value)
        self.label(value)
        if self.stack and self.stack[-1]['cell'] is not None:self.stack[-1]['cell'].append(value)
    def handle_endtag(self,tag):
        if tag in ('script','style','select'):
            self.ignored=max(0,self.ignored-1);return
        if self.ignored:return
        if tag in ('h1','h2','h3','h4','h5','h6','caption') and self.heading is not None:
            self.label(' '.join(self.heading));self.heading=None
        if not self.stack:return
        table=self.stack[-1]
        if tag in ('td','th') and table['cell'] is not None:
            table['row'].append(clean_text(' '.join(table['cell'])));table['cell']=None
        elif tag=='tr' and table['row'] is not None:
            row=table['row'];table['rows'].append(row);table['row']=None
        elif tag=='table':
            self.stack.pop()
            if self.in_listing and table['level']:self.tables.append(table)


def parse_center(raw,code,year,center_type):
    page=OfferHTML(raw)
    text=clean_text(' '.join(page.text))
    years=set(re.findall(r'Curso acad[ée]mico\s*:\s*(\d{4})\s*[/–-]\s*(\d{4})',text,re.I))
    codes=set(re.findall(r'Centro\s*:\s*(\d{8})\b',text,re.I))
    if years!={(str(year),str(year+1))} or codes!={code} or not page.in_listing:
        raise ValueError('A ficha non confirma o centro, o curso ou a listaxe de autorizacións.')
    if not page.tables:
        raise ValueError('Non se recoñeceu ningunha táboa de ensinanzas especiais na ficha.')
    rows={};warnings=[]
    for table in page.tables:
        header=None;level=table['level']
        for values in table['rows']:
            normalized=[normal(v) for v in values]
            if {'edificio','plan','rexime','nivel','asistencia'}<=set(normalized):
                header=normalized
                continue
            if header is None or not any(values):continue
            if len(values)==len(header)-1 and header[0]=='edificio':
                values=['']+values
            if len(values)!=len(header):
                warnings.append({'code':code,'reason':f'Táboa de {level}: fila de formato non recoñecido.'});continue
            data=dict(zip(header,values))
            if normal(data.get('rexime',''))!='reximeespecial' or not normal(data.get('plan','')).startswith('plan'):
                warnings.append({'code':code,'reason':f'Táboa de {level}: plan ou réxime non recoñecido.'});continue
            label=data['nivel']
            try: option=canonical_option(level,label)
            except ValueError as exc:
                warnings.append({'code':code,'reason':f'{level}: {label[:180]} — {exc}'});continue
            source={'name':f'Xunta — autorizacións {year}/{year+1} ({code})','url':center_url(code)}
            item={'center':code,'kind':'authorization','code':option['code'],'center_type':center_type,'section':'authorized-'+level,'source':source,
                  'option_spec':option,'official_label':label,'plan':data['plan'][:100]}
            existing=rows.get(option['code'])
            if existing and existing['plan']!=item['plan']:
                plans=sorted(set(existing['plan'].split(' / ')+[item['plan']]))
                existing['plan']=' / '.join(plans)[:100]
            else:rows[option['code']]=item
        if header is None:warnings.append({'code':code,'reason':f'Táboa de {level}: cabeceira non recoñecida.'})
    if not rows and not warnings:raise ValueError('A ficha non forneceu ningunha autorización detallada.')
    return list(rows.values()),warnings


def center_url(code):
    if not re.fullmatch(r'(15|27|32|36)\d{6}',code):
        raise ValueError('Código de centro non válido.')
    return URL+'?'+urlencode({'codigo':code,'procedencia':'detalleCentro'})


def fetch_one(code,year,kind):
    raw,_=read_search(build_opener(SafeRedirect()),center_url(code))
    rows,warnings=parse_center(raw,code,year,kind)
    return rows,warnings,hashlib.sha256(raw).hexdigest()


def fetch_details(year,general_rows=()):
    from .api import public_centers
    discovered={row['center'] for row in general_rows if row.get('section','').removeprefix('general-') in DETAIL_LEVELS}
    candidates=public_centers().filter(Q(code__in=discovered)|Q(center_type__code__in=SPECIAL_TYPES)|
        Q(annual_offers__year__start_year=year,annual_offers__levels__level__code__in=DETAIL_LEVELS)|
        Q(education__level__code__in=DETAIL_LEVELS)).distinct().values_list('code','center_type__code').order_by('code')
    candidates=list(candidates)
    rows,skipped,hashes=[],[],{}
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures=[executor.submit(fetch_one,code,year,kind) for code,kind in candidates]
        for (code,_),future in zip(candidates,futures):
            try:found,warnings,digest=future.result()
            except (OSError,ValueError) as exc:
                skipped.append({'code':code,'reason':str(exc) if isinstance(exc,ValueError) else 'Ficha oficial temporalmente non dispoñible.'});continue
            rows.extend(found);skipped.extend(warnings);hashes['authorized-'+code]=digest
    if not candidates:skipped.append({'code':'autorizacións','reason':'Non se identificaron centros con ensinanzas especiais no directorio local.'})
    return rows,skipped,hashes
