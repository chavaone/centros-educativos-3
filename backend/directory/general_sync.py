"""Live, public-filtered Xunta directory queries for non-FP annual offers.

The directory has no academic-year field. The operator must confirm its
current offer; the comparison never invents historical or authorized-only data.
"""
import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from http.cookiejar import CookieJar
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit, urlunsplit
from urllib.request import build_opener, HTTPCookieProcessor, HTTPRedirectHandler
from .sync import SearchHTML, SEARCH_URL, official_url, read_search, public_option, parse_csv, public_rows, teaching_exclusion, normal

# Reviewed live values (Xunta Ensinanza.do, checked 19/12/2026). Confirm the
# code, label, parent, plan and regime against the live reference response.
LEVELS = {
    'inf':('22','140','1','Educación infantil'), 'prim':('25','140','1','Educación primaria'),
    'eso':('24','140','1','Educación secundaria obrigatoria'), 'bac':('29','140','1','Bacharelato'),
    'baca':('29','140','3','Bacharelato'), 'esa':('49','140','3','Educación secundaria para persoas adultas - ESPA'),
    'ebi':('48','140','3','Ensinanzas iniciais'), 'esp':('81','120','1','Educacion Especial'),
    'idiomas':('7034','120','2','Ensinanzas de idiomas'), 'mus':('8018','120','2','Ensinanzas de música'),
    'danza':('8016','100','2','Ensinanzas de danza'), 'mus-sup':('259','120','2','Ensinanzas superiores de música'),
    'prof-art-des':('8017','120','2','Ensinanzas Profesionais de Artes plásticas e deseño'),
    'sup-desenho':('218','120','2','Ensinanzas superiores de deseño'), 'sup-drama':('41820','120','2','Ensinanzas superiores de arte dramática'),
    'conservacion':('79','120','2','Conservación e Restauración de Bens Culturais'),
    'deport':('30300','120','2','Ensinanzas técnico deportivas'),
}
BAC = {'ciencias':('101183','Ciencias e tecnoloxía'),'humanidades':('72','Humanidades e ciencias sociais'),
       'xeral':('101184','Xeral'),'artes-plasticas':('100465','Artes Plásticas, Imaxe e Deseño'),
       'artes-musica':('100464','Música e Artes Escénicas')}
LANG = {'de':('27460','Alemán'),'zh':('100162','Chinés'),'es':('100883','Español como lingua estranxeira'),
        'fr':('27462','Francés'),'gl':('27463','Galego'),'en':('27464','Inglés'),'it':('27465','Italiano'),
        'pt':('27466','Portugués'),'ru':('27467','Ruso'),'ja':('28002','Xaponés'),'ar':('28001','Árabe')}
OPTIONS = {**{f'{level}-{k}':(level,*v) for level in ('bac','baca') for k,v in BAC.items()},
           **{f'idiomas-{k}':('idiomas',*v) for k,v in LANG.items()}}
TARGETS = {**LEVELS,**OPTIONS}


class SafeRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        official_url(newurl)
        return super().redirect_request(req,fp,code,msg,headers,newurl)


class ReferenceLink(HTMLParser):
    def __init__(self,html,base):
        super().__init__(convert_charrefs=True)
        self.links=[];self.base=base
        self.feed(html.decode('utf-8',errors='replace'))
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag=='a' and attrs.get('id')=='urlEnsinanza' and attrs.get('href'):
            self.links.append(official_url(urljoin(self.base,attrs['href'])))


def with_params(url,fields):
    p=urlsplit(url)
    query=parse_qs(p.query,keep_blank_values=True);query.update(fields)
    return urlunsplit((p.scheme,p.netloc,p.path,urlencode(query,doseq=True),''))


def reference(opener,link,root,plan,regime,option=None):
    raw,_=read_search(opener,with_params(link,{'codPai':root if option else '0','codPlan':plan,'codRexime':regime,'codEnsinoPrincipal':root if option else ''}))
    data=json.loads(raw)
    if not isinstance(data,list) or any(not isinstance(x,dict) for x in data):
        raise ValueError('Catálogo de ensinanzas da Xunta non recoñecido.')
    return data


def assert_reference(data,code,plan,regime,parent,label):
    matches=[x for x in data if str(x.get('codigo'))==code and str(x.get('plan'))==plan and str(x.get('rexime'))==regime and str(x.get('pai'))==parent and normal(str(x.get('nome','')))==normal(label)]
    if len(matches)!=1:
        raise ValueError(f'Non se puido verificar a ensinanza «{label}» no catálogo oficial.')


def verified_link(html,base,filters):
    page=SearchHTML(html)
    _,public=public_option(page)
    if public['value']!=filters['titularidade'] or not public['selected']:
        raise ValueError('A busca non confirmou a titularidade pública.')
    for key in ('provincia','plan'):
        selects=[s for s in page.selects if s['name']==key]
        if len(selects)!=1 or [o['value'] for o in selects[0]['options'] if o['selected']]!=[filters[key]]:
            raise ValueError('A busca non confirmou a provincia ou plan.')
    forms=[f for f in page.forms if 'ensinoPrincipal' in f['hidden']]
    if len(forms)!=1 or any(forms[0]['hidden'].get(k)!=filters[k] for k in ('rexime','ensinoPrincipal','ensinoModalidade','ensinoEspecialidade','codAsistencia','concello','tipoCentro','codigo')):
        raise ValueError('A busca non confirmou os filtros de ensinanza.')
    counts={int(x) for x in re.findall(r'(\d+)\s+elementos?\s+atopados?',' '.join(page.text),flags=re.I)}
    # Empty result is explicitly stated, not inferred from a failed export.
    if not counts and 'non se atoparon elementos' in ' '.join(page.text).casefold():
        return None,0
    if len(counts)!=1 or min(counts)<=0:
        raise ValueError('Non se puido verificar o número de resultados da busca.')
    urls=[]
    for a in page.anchors:
        if normal(' '.join(a['text']))!='csv':continue
        url=official_url(urljoin(base,a['href']));q=parse_qs(urlsplit(url).query,keep_blank_values=True)
        if all(q.get(k)==[v] for k,v in filters.items()):
            urls.append(url)
    if len(urls)!=1:
        raise ValueError('A ligazón CSV non reproduce os filtros solicitados.')
    return urls[0],counts.pop()


def fetch_target(target,year):
    if target not in TARGETS:raise ValueError('Ensinanza non configurada.')
    level,modal,label=(OPTIONS[target] if target in OPTIONS else (target,'',LEVELS[target][3]))
    root,plan,regime,root_label=LEVELS[level]
    opener=build_opener(SafeRedirect(),HTTPCookieProcessor(CookieJar()))
    html,base=read_search(opener,SEARCH_URL)
    page=SearchHTML(html);select,public=public_option(page); form=select['form']
    link=ReferenceLink(html,base).links
    if len(link)!=1 or not form:raise ValueError('Formulario ou catálogo oficial non recoñecido.')
    refs=reference(opener,link[0],root,plan,regime)
    assert_reference(refs,root,plan,regime,'0',root_label)
    if modal:
        refs=reference(opener,link[0],root,plan,regime,option=modal)
        assert_reference(refs,modal,plan,regime,root,label)
    filters={'provincia':'','titularidade':public['value'],'plan':plan,'rexime':regime,'ensinoPrincipal':root,
             'ensinoModalidade':modal,'ensinoEspecialidade':'','codAsistencia':'','concello':'','tipoCentro':'','codigo':''}
    action=official_url(urljoin(base,form['action'] or base))
    fields=dict(form['hidden']);fields.update(filters)
    fields.update({'DIALOG-EVENT-buscar':'Buscar','campoDeControl':'S','resultadosPaxina':'10'})
    html,base=read_search(opener,with_params(action,fields))
    csv_url,count=verified_link(html,base,filters)
    if count==0:return [],[{'code':target,'reason':'Consulta sen resultados; non se deduce ausencia de ensinanza.'}],hashlib.sha256(f'{target}:empty'.encode()).hexdigest()
    raw,_=read_search(opener,csv_url);records=parse_csv(raw)
    if len(records)!=count:raise ValueError(f'{label}: a exportación non coincide co resultado ({len(records)}/{count}).')
    records=public_rows(records,verified_public_export=True)
    rows=[];skipped=[]
    for row in records:
        reason=teaching_exclusion(row)
        if reason:skipped.append({'code':row['code'],'reason':reason});continue
        rows.append({'center':row['code'],'kind':'option' if modal else 'level','code':target,'center_type':row['center_type'],
                     'section':'general-'+level,'source':{'name':f'Xunta — directorio {year}/{year+1} ({level})','url':SEARCH_URL}})
    return rows,skipped,hashlib.sha256(raw).hexdigest()


def fetch_general(year,targets,progress=None):
    targets=list(dict.fromkeys(targets))
    if not targets or any(t not in TARGETS for t in targets):raise ValueError('Seleccione ensinanzas válidas.')
    # Each filter is independently verified. An unavailable filter contributes
    # no rows; retain other verified results and display the failed section.
    rows,skipped,checksums=[],[],{}
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures=[executor.submit(fetch_target,target,year) for target in targets]
        for target,future in zip(targets,futures):
            try:
                found,warnings,digest=future.result()
            except (OSError,ValueError) as exc:
                # Do not expose session tokens or raw URLs to the review.
                message=str(exc) if isinstance(exc,ValueError) else 'Fonte temporalmente non dispoñible; volva comparar.'
                skipped.append({'code':target,'reason':message})
            else:
                rows.extend(found);skipped.extend(warnings);checksums[f'general-{target}']=digest
            if progress is not None:
                progress()
    if not checksums:raise ValueError('Non se puido verificar ningunha das ensinanzas solicitadas. '+ '; '.join(x['code']+': '+x['reason'] for x in skipped))
    return rows,skipped,checksums
