"""Reviewable, positive-only annual education sync. Never changes the directory itself."""
import hashlib
import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from urllib.request import build_opener, HTTPRedirectHandler
from urllib.parse import urlsplit
from django.db import transaction
from django.utils import timezone
from .audit import audit_as
from .models import (AcademicYear, Center, EducationLevel, EducationOption, FPProgram, DataSource,
                     AnnualEducationOffer, AnnualEducationLevel, AnnualEducationOption, AnnualFPProgram, AnnualFPVariant,
                     EducationSync, ImportRun, AnnualEducationAuthorization)
from .sync import parse_csv, public_rows, teaching_exclusion, normalized_type

FP_SOURCES = {2026: (
    ('special', 'Cursos de especialización', 'https://www.edu.xunta.gal/fp/webfm_send/11789'),
    ('basic', 'Programas formativos básicos', 'https://www.edu.xunta.gal/fp/webfm_send/11783'),
    ('ordinary', 'Oferta ordinaria', 'https://www.edu.xunta.gal/fp/webfm_send/11784'),
)}
DIRECTORY_URL = 'https://www.edu.xunta.gal/centroseducativos/BuscaCentros.do'
MAX_PDF = 4_000_000
PROGRAM_RE = re.compile(r'^(?:Presencial\s+|Distancia\s+)?((?:D[123]|E[23]|P1)[A-Z]{3}[A-Z0-9]{6}|[MS]\d{5})\b')
CENTER_RE = re.compile(r'(?<!\d)((?:15|27|32|36)\d{6})\s+(\S+)')
PUBLIC_FP_TYPES = {'IES','CIFP','CEE'}
OTHER_FP_TYPES = {'CPR','EFAG','CFEA','ESCO','IGAFA','INSTITUTO'}


def parse_fp_text(text, year, section, include_variants=False):
    """Poppler layout extraction of the official *by programme* PDF. A page may continue a programme."""
    labels = {'ordinary':'Oferta ordinaria', 'special':'Oferta de cursos de especialización', 'basic':'Oferta de programas formativos básicos'}
    if f'{labels[section]}. Curso {year}-{year+1}' not in text[:600] or 'Clasificada por familia profesional' not in text[:600]:
        raise ValueError('O título, curso ou clasificación do PDF non coincide coa fonte configurada.')
    pages = [(int(a),int(b)) for a,b in re.findall(r'Páxina\s+(\d+)\s+de\s+(\d+)',text)]
    if not pages or pages != [(i,pages[0][1]) for i in range(1,pages[0][1]+1)]:
        raise ValueError('O documento de FP parece incompleto ou cambiou de formato.')
    current, in_offer, modality = None, False, None
    pairs = set()
    for line in text.splitlines():
        line = line.strip()
        if re.fullmatch(r'(?:Ensinanzas|Cursos de especialización|Ciclos formativos) autorizad[ao]s',line):
            current, in_offer = None, False
        elif line == 'Oferta':
            current, in_offer = None, True
        elif match := PROGRAM_RE.match(line):
            if in_offer:
                current = match[1]
                modality='onsite' if line.startswith('Presencial ') else 'distance' if line.startswith('Distancia ') else None
        if match := CENTER_RE.search(line):
            code, kind = match.groups()
            if not current or not in_offer or kind not in PUBLIC_FP_TYPES | OTHER_FP_TYPES:
                raise ValueError(f'Fila de oferta non recoñecida ({code}). Revise o PDF antes de importar.')
            if include_variants:
                shift_match=re.search(r'\b(Mañá|Tarde|Nocturna|Nocturno|Mixta)\s+\d+\s',line)
                shift={'Mañá':'morning','Tarde':'afternoon','Nocturna':'evening','Nocturno':'evening','Mixta':'mixed'}.get(shift_match[1]) if shift_match else None
                pairs.add((code,current,kind,modality,shift))
            else:
                pairs.add((code,current,kind))
    if not pairs:
        raise ValueError('O documento non contén oferta recoñecible.')
    return sorted(pairs,key=lambda row:tuple(x or "" for x in row))


class OfficialPDFRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        p = urlsplit(newurl)
        if p.scheme != 'https' or p.netloc != 'www.edu.xunta.gal' or not p.path.startswith('/fp/'):
            raise ValueError('Redirección da fonte FP non recoñecida.')
        return super().redirect_request(req,fp,code,msg,headers,newurl)


def fetch_pdf(source, year):
    section,label,url = source
    with build_opener(OfficialPDFRedirect()).open(url, timeout=12) as response:
        raw = response.read(MAX_PDF+1)
    if len(raw)>MAX_PDF or not raw.startswith(b'%PDF-'):
        raise ValueError('Resposta PDF non válida ou demasiado grande.')
    try:
        process = subprocess.run(['pdftotext','-layout','-','-'],input=raw,capture_output=True,timeout=12,check=True)
        text = process.stdout.decode('utf-8')
    except (OSError,subprocess.SubprocessError,UnicodeError) as exc:
        raise ValueError('Non se puido extraer o texto do PDF oficial.') from exc
    if len(text)>2_000_000:
        raise ValueError('Texto PDF demasiado grande.')
    pairs = parse_fp_text(text,year,section,include_variants=True)
    return (section,label,url,hashlib.sha256(raw).hexdigest(),pairs)


def fetch_fp(year):
    sources = FP_SOURCES.get(year)
    if not sources: raise ValueError('Non hai fontes de FP verificadas para este curso.')
    with ThreadPoolExecutor(max_workers=3) as executor:
        documents = list(executor.map(lambda source: fetch_pdf(source,year),sources))
    rows, by_pair, excluded = [], {}, set()
    for section,label,url,digest,pairs in documents:
        for pair in pairs:
            center,program,kind=pair[:3]
            modality,shift=pair[3:] if len(pair)>3 else (None,None)
            if kind not in PUBLIC_FP_TYPES:
                excluded.add((center,kind)); continue
            source={'name':f'Xunta FP {year}/{year+1} — {label}', 'url':url}
            row=by_pair.get((center,program))
            if row is None:
                row={'center':center,'kind':'program','code':program,'center_type':kind,'section':section,'source':source,'variants':[]}
                by_pair[(center,program)]=row;rows.append(row)
            if (modality or shift) and not any(v['modality']==modality and v['shift']==shift for v in row['variants']):
                row['variants'].append({'modality':modality,'dual':None,'shift':shift,'source':source})
    return rows, [{'code':code,'reason':f'Tipo {kind}: fóra do ámbito seleccionado de destinos docentes.'} for code,kind in sorted(excluded)], {d[0]:d[3] for d in documents}


def csv_offer(raw, year, level, option=None, verified_public=False):
    """An operator chooses the filter used for an official exported list; no inference from center type."""
    rows = parse_csv(raw)
    public = public_rows(rows, verified_public_export=verified_public)
    codes = {x['code'] for x in public}
    excluded = [{'code':r['code'],'reason':'Centro non público.'} for r in rows if r['code'] not in codes]
    result = []
    for row in public:
        reason = teaching_exclusion(row)
        if reason:
            excluded.append({'code':row['code'],'reason':reason}); continue
        result.append({'center':row['code'], 'kind':'option' if option else 'level', 'code':option.code if option else level.code,
                       'center_type':row['center_type'], 'section':'directory',
                       'source':{'name':f'Xunta — directorio filtrado {year}/{year+1}', 'url':DIRECTORY_URL}})
    return result, excluded, {'directory':hashlib.sha256(raw).hexdigest()}


def offer_baseline(center, year, include_authorizations=False):
    offer = center.annual_offers.filter(year=year).first()
    result = {'center_pk':center.pk, 'active':center.active, 'type':center.center_type.code if center.center_type else None,
            'ownership':center.ownership.code if center.ownership else None,
            'offer': None if not offer else {'pk':offer.pk,'status':offer.status,'sync_locked':offer.sync_locked,'updated_at':offer.updated_at.isoformat(),
                'levels':sorted(offer.levels.values_list('level__code',flat=True)), 'options':sorted(offer.options.values_list('option__code',flat=True)),
                'programs':sorted(offer.fp_programs.values_list('program__code',flat=True)), 'families':sorted(offer.fp_families_only.values_list('family__code',flat=True)), 'variants':sorted([list(v) for v in AnnualFPVariant.objects.filter(program__offer=offer).values_list('program__program__code','modality','dual','shift')],key=str)}}
    if include_authorizations:
        result['authorizations'] = sorted([list(v) for v in center.education_authorizations.filter(year=year).values_list('option__code','official_label','plan','source_id')])
    return result


def allowed_center(center, row):
    if not center: return 'Non existe no directorio local; sincronice o directorio primeiro.'
    if not center.active: return 'Centro inactivo no directorio local.'
    if row['kind']=='authorization' and (not center.ownership_id or center.ownership.code!='public'):
        return 'A titularidade pública debe estar confirmada no directorio local.'
    if center.ownership_id and center.ownership.code != 'public': return 'Titularidade local non pública.'
    if center.center_type_id and normalized_type(center.center_type.code) != row['center_type']:
        return 'O tipo do centro non coincide co directorio local.'
    return teaching_exclusion({'code':center.code,'name':center.name,'center_type':row['center_type']})


@transaction.atomic
def prepare(year, rows, excluded, checksums, actor):
    centers = {c.code:c for c in Center.objects.filter(code__in={r['center'] for r in rows}).select_related('center_type','ownership')}
    targets = {'level':EducationLevel.objects.in_bulk(field_name='code'),'option':EducationOption.objects.select_related('level').in_bulk(field_name='code'),'program':FPProgram.objects.in_bulk(field_name='code')}
    changes, baseline, skipped, seen = [], {}, list(excluded), set()
    auth_centers={r['center'] for r in rows if r['kind']=='authorization'}
    unchanged = 0
    for row in rows:
        key = f"{row['center']}:{row['kind']}:{row['code']}"
        if key in seen: continue
        seen.add(key)
        c = centers.get(row['center'])
        obj = targets['option' if row['kind']=='authorization' else row['kind']].get(row['code'])
        reason = allowed_center(c,row)
        if row['kind']=='authorization':
            spec=row['option_spec']
            if spec['level'] not in targets['level'] or (obj and obj.level.code!=spec['level']):
                reason='O catálogo non coincide coa ensinanza autorizada.'
        elif not obj: reason = f"Código de ensinanza non recoñecido: {row['code']}. Engádao ao catálogo e volva preparar."
        if reason:
            skipped.append({'code':row['center'],'reason':reason}); continue
        if c.code not in baseline: baseline[c.code] = offer_baseline(c,year,c.code in auth_centers)
        before = baseline[c.code]['offer'] or {}
        if before.get('sync_locked'):
            skipped.append({'code':c.code,'reason':'Oferta protexida contra sincronizacións.'});continue
        if row['kind']=='authorization':
            previous=next((x for x in baseline[c.code]['authorizations'] if x[0]==row['code']),None)
            if previous:
                if previous[1:3]!=[row['official_label'],row['plan']]:
                    skipped.append({'code':c.code,'reason':f"Autorización existente con outra denominación ou plan: {row['official_label']}. Revise a ficha."})
                else:unchanged+=1
                continue
            changes.append(dict(row,token=key,name=c.name,label=obj.name if obj else spec['name'],complete=False))
            continue
        field = {'level':'levels','option':'options','program':'programs'}[row['kind']]
        variants=[v for v in row.get('variants',[]) if [row['code'],v['modality'],v['dual'],v['shift']] not in before.get('variants',[])]
        if row['code'] in before.get(field,[]) and not variants: unchanged+=1; continue
        label=obj.name
        if variants:
            labels={'morning':'Mañá','afternoon':'Tarde','evening':'Nocturna','mixed':'Mixta','onsite':'Presencial','distance':'A distancia'}
            label += ' · ' + '; '.join(', '.join(labels[x] for x in (v['modality'],v['shift']) if x in labels) for v in variants)
        changes.append(dict(row, variants=variants, token=key, name=c.name, label=label, complete=before.get('status')=='complete'))
    # Advisory only: previously imported FP records absent from all three new documents.
    absent=[]
    if {'ordinary','basic','special'} <= set(checksums):
        fetched={(r['center'],r['code']) for r in rows if r['kind']=='program'}
        previous=AnnualFPProgram.objects.filter(offer__year=year, source__name__startswith=f'Xunta FP {year.label} — ').select_related('offer__center','program')
        for entry in previous:
            if (entry.offer.center.code,entry.program.code) not in fetched:
                absent.append({'center':entry.offer.center.code,'name':entry.offer.center.name,'program':entry.program.code,'label':entry.program.name})
    # Compact snapshots to centers with selectable changes only.
    relevant = {r['center'] for r in changes}
    plan={'schema':2,'changes':changes,'baseline':{k:v for k,v in baseline.items() if k in relevant},'skipped':skipped,'unchanged':unchanged,'checksums':checksums,'absent':absent}
    digest = hashlib.sha256(json.dumps(plan,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
    return EducationSync.objects.create(year=year,created_by=actor,checksum=digest,plan=plan)


@transaction.atomic
def apply(batch_id, actor, selection):
    batch = EducationSync.objects.select_for_update().select_related('year').get(pk=batch_id)
    if batch.applied_at or batch.plan.get('schema')!=2: raise ValueError('A proposta xa foi aplicada ou non é compatible.')
    if not selection or len(set(selection))!=len(selection): raise ValueError('Seleccione cambios válidos, sen duplicados.')
    rows = {r['token']:r for r in batch.plan['changes']}
    if not set(selection)<=rows.keys(): raise ValueError('Selección non válida.')
    selected = [rows[token] for token in selection]
    codes = {r['center'] for r in selected}
    # Same lock as the individual editor. Lock only centers, not nullable related tables.
    locked = list(Center.objects.select_for_update().filter(code__in=codes).order_by('pk'))
    centers = {c.code:c for c in locked}
    for code in codes:
        center = centers.get(code)
        baseline=batch.plan['baseline'][code]
        if not center or offer_baseline(center,batch.year,'authorizations' in baseline)!=baseline:
            raise ValueError(f'{code}: a oferta cambiou desde a revisión. Prepare outra comparación.')
    for row in selected:
        if reason := allowed_center(centers[row['center']],row): raise ValueError(reason)
    groups = {}
    for row in selected: groups.setdefault(row['center'],[]).append(row)
    with audit_as(actor):
        for code,items in groups.items():
            c=centers[code]
            offer=None
            if any(row['kind']!='authorization' for row in items):
                offer,_=AnnualEducationOffer.objects.get_or_create(center=c,year=batch.year)
                # Authorized-only changes never create or reopen an effective offer.
                offer.status=AnnualEducationOffer.Status.PARTIAL
                offer.save()
            for row in items:
                src,_=DataSource.objects.get_or_create(name=row['source']['name'],defaults={'url':row['source']['url']})
                kind,code=row['kind'],row['code']
                if kind=='authorization':
                    spec=row['option_spec']
                    level=EducationLevel.objects.get(code=spec['level'])
                    option,_=EducationOption.objects.get_or_create(code=code,defaults={'level':level,'name':spec['name'],'kind':spec['kind'],'stage':spec['stage']})
                    if option.level_id!=level.pk:
                        raise ValueError('O catálogo cambiou desde a revisión. Prepare outra comparación.')
                    AnnualEducationAuthorization.objects.create(center=c,year=batch.year,option=option,source=src,official_label=row['official_label'],plan=row['plan'])
                    continue
                if kind=='program':
                    program=FPProgram.objects.get(code=code)
                    level=EducationLevel.objects.get(code='fp')
                elif kind=='option':
                    option=EducationOption.objects.select_related('level').get(code=code); level=option.level
                else: level=EducationLevel.objects.get(code=code)
                AnnualEducationLevel.objects.get_or_create(offer=offer,level=level,defaults={'source':src})
                if kind=='program':
                    annual_program,_=AnnualFPProgram.objects.get_or_create(offer=offer,program=program,defaults={'source':src})
                    for variant in row.get('variants',[]):
                        vsrc,_=DataSource.objects.get_or_create(name=variant['source']['name'],defaults={'url':variant['source']['url']})
                        AnnualFPVariant.objects.get_or_create(program=annual_program,modality=variant['modality'],dual=variant['dual'],shift=variant['shift'],defaults={'source':vsrc})
                elif kind=='option': AnnualEducationOption.objects.get_or_create(offer=offer,option=option,defaults={'source':src})
    batch.applied_selection=sorted(selection); batch.applied_at=timezone.now(); batch.applied_by=actor
    batch.save(update_fields=['applied_selection','applied_at','applied_by'])
    ImportRun.objects.create(kind='education_sync',checksum=batch.checksum,summary={'year':batch.year.start_year,'batch':batch.pk,'added':len(selection)})
    return batch
