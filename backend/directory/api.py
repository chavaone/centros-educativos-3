"""Public read-only API v1. The catalog is the frontend's coherent snapshot."""
import hashlib
import json
import re
import unicodedata
from contextlib import contextmanager
from django.db import OperationalError, connection, transaction
from django.db.models import Prefetch, Q, Exists, OuterRef
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import HttpResponse, HttpResponseNotModified
from django.shortcuts import get_object_or_404
from django.utils.http import parse_etags
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError
from rest_framework.views import exception_handler as default_exception_handler
from .models import (AcademicYear, Center, CenterFeature, CenterEducation, Feature, FeatureGroup, Province, Municipality,
                     CenterType, Ownership, EducationLevel, EducationOption, FPFamily, FPProgram, AnnualEducationOffer,
                     AnnualEducationLevel, AnnualEducationOption, AnnualFPProgram, AnnualFPFamily, AnnualFPVariant,
                     TeachingBody, TeachingSpecialty, AnnualEducationAuthorization, StaffingCatalog, StaffingPosition)
from .sync import TEACHING_TYPES, TEACHING_CODES, OUT_OF_SCOPE_CODES, PROVINCES
from .teaching import attributions_for, match_centers, specialty_code

FILTERS = frozenset('year q province municipality type ownership education offered_education education_option fp_family fp_program fp_grade offer_status body specialty feature include_authorized documented_posts'.split())


def error_handler(exc, context):
    if isinstance(exc, OperationalError):
        return Response({'error':{'code':'unavailable','message':'Servizo temporalmente non dispoñible.','fields':{}}},status=503)
    response = default_exception_handler(exc, context)
    if response is None:
        return None
    status = response.status_code
    code = {400:'invalid_filter',404:'not_found',405:'method_not_allowed',503:'unavailable'}.get(status,'request_error')
    message = {400:'Filtro non válido.',404:'Recurso non atopado.',405:'Método non permitido.',503:'Servizo temporalmente non dispoñible.'}.get(status,'Petición non válida.')
    data = response.data
    fields = {}
    if status == 400 and isinstance(data, dict):
        fields = {k:[str(x) for x in (v if isinstance(v,list) else [v])] for k,v in data.items()}
    response.data = {'error':{'code':code,'message':message,'fields':fields}}
    return response


def check_params(request, allowed=()):
    for key, values in request.query_params.lists():
        if key not in allowed:
            raise ValidationError({'query':'Parámetro non admitido.'})
        if key != 'feature' and len(values)!=1:
            raise ValidationError({key:'Non se pode repetir este parámetro.'})
        if key != 'q' and any(not v or len(v)>1000 for v in values):
            raise ValidationError({key:'Valor non válido.'})
    p=request.query_params
    for key,pattern in {'year':r'\d{4}','province':r'15|27|32|36','municipality':r'\d{5}',
                        'body':r'\d{3}','specialty':r'\d{6}|5980\d{3}'}.items():
        if key in p and not re.fullmatch(pattern,p[key]):
            raise ValidationError({key:'Formato non válido.'})
    for key in ('include_authorized','documented_posts'):
        if key in p and p[key] not in ('true','false'):
            raise ValidationError({key:'Use true ou false.'})
    if 'body' in p and 'specialty' in p and not specialty_code(p['specialty']).startswith(p['body']):
        raise ValidationError({'specialty':'A especialidade non pertence ao corpo.'})


def source_data(source):
    return {'name':source.name,'url':source.url} if source else None


def year_for(request):
    value = request.query_params.get('year')
    if value is None:
        return AcademicYear.objects.filter(is_current=True).first()
    start = int(value)
    if not 1900<=start<=2200:
        raise ValidationError({'year':'Ano de inicio non válido.'})
    return get_object_or_404(AcademicYear,start_year=start)


def public_centers():
    scope = Q(center_type__code__in=TEACHING_TYPES)
    for kind,codes in TEACHING_CODES.items():
        scope |= Q(center_type__code=kind,code__in=codes)
    return Center.objects.filter(active=True, ownership__code='public', municipality__province__code__in=PROVINCES).filter(scope).exclude(code__in=OUT_OF_SCOPE_CODES).exclude(name__iregex=r'(^|[^a-zA-Z0-9_])municipal($|[^a-zA-Z0-9_])').filter(code__regex=r'^(15|27|32|36)[0-9]{6}$')


def center_queryset(year):
    features = CenterFeature.objects.filter(feature__public=True).filter(Q(year__isnull=True) | Q(year=year) if year else Q(year__isnull=True)).select_related('feature','source','year')
    offers = AnnualEducationOffer.objects.filter(year=year).select_related('source', 'year').prefetch_related(
        Prefetch('levels', queryset=AnnualEducationLevel.objects.select_related('level', 'source').order_by('level__code')),
        Prefetch('options', queryset=AnnualEducationOption.objects.select_related('option__level','source').order_by('option__code')),
        Prefetch('fp_programs', queryset=AnnualFPProgram.objects.select_related('program__family','source').prefetch_related(Prefetch('variants',queryset=AnnualFPVariant.objects.select_related('source'))).order_by('program__code')),
        Prefetch('fp_families_only', queryset=AnnualFPFamily.objects.select_related('family').order_by('family__code')),
    ) if year else AnnualEducationOffer.objects.none()
    authorizations=AnnualEducationAuthorization.objects.filter(year=year).select_related('option__level','source')
    staffing=StaffingCatalog.objects.filter(year=year).select_related('source','year').prefetch_related(Prefetch('positions',queryset=StaffingPosition.objects.select_related('specialty__body')))
    return public_centers().select_related('municipality__province','center_type','ownership','source').prefetch_related(
        Prefetch('education',queryset=CenterEducation.objects.select_related('level').order_by('level__code')),
        Prefetch('features',queryset=features,to_attr='public_values'),
        Prefetch('annual_offers',queryset=offers,to_attr='public_offer'),
        Prefetch('education_authorizations',queryset=authorizations,to_attr='public_authorizations'),
        Prefetch('staffing_catalogs',queryset=staffing,to_attr='public_staffing')).order_by('name','code')


def named(obj):
    return {'code':obj.code or None,'name':obj.name} if obj else None


def feature_data(feature):
    data = {key:getattr(feature,key) for key in ['code','name','name_es','description','kind','choices','per_year','filterable','show_on_card','order']}
    data.update(group=feature.category.name if feature.category else 'Outras',group_code=feature.category.code if feature.category else 'outras')
    return data


def program_data(program):
    return dict(named(program), family=named(program.family), grade=program.grade, grade_label=program.get_grade_display())


def option_data(option):
    return dict(named(option), level=option.level.code,kind=option.kind,stage=option.stage)


def offer_data(c):
    if not c.public_offer:
        return None
    offer=c.public_offer[0]
    options={}
    for row in offer.options.all():
        options.setdefault(row.option.level_id,[]).append(dict(named(row.option),source=source_data(row.source)))
    programs=[dict(program_data(row.program),source=source_data(row.source),variants=[{'modality':v.modality,'dual':v.dual,'shift':v.shift,'source':source_data(v.source)} for v in row.variants.all()]) for row in offer.fp_programs.all()]
    families={p['family']['code']:p['family'] for p in programs}
    explicit={row.family.code:named(row.family) for row in offer.fp_families_only.all() if row.family.code not in families}
    families.update(explicit)
    return {'academic_year':offer.year.label,'status':offer.status,'source':source_data(offer.source),'updated_at':offer.updated_at.isoformat(),
            'levels':[dict(named(row.level),options=options.get(row.level_id,[]),source=source_data(row.source)) for row in offer.levels.all()],
            'fp_families':[dict(families[code],cycles_unknown=code in explicit) for code in sorted(families)],'fp_programs':programs}


def staffing_data(c):
    if not c.public_staffing:
        return None
    catalog=c.public_staffing[0]
    return {'academic_year':catalog.year.label,'complete':catalog.complete,'source':source_data(catalog.source),
            'positions':[{'category_code':p.category_code,'category_name':p.category_name,
                          'specialty':dict(named(p.specialty),body=p.specialty.body.code) if p.specialty else None,
                          'count':p.count} for p in catalog.positions.all()]}


def center_data(c):
    # Raw pre-annual legacy JSON is not a public field contract; retain level codes only.
    return {'code':c.code,'name':c.name,'short_name':c.short_name,'province':named(c.municipality.province),'municipality':named(c.municipality),
            'center_type':named(c.center_type),'ownership':named(c.ownership),'locality':c.locality,'address':c.address,'postal_code':c.postal_code,
            'phone':c.phone,'email':c.email,'website':c.website,'location':{'lat':c.location.y,'lon':c.location.x} if c.location else None,
            'education':[{'code':e.level.code,'name':e.level.name,'details':{}} for e in c.education.all()],
            'education_offer':offer_data(c),
            'authorized_education':[{'level':a.option.level.code,'option':named(a.option),'source':source_data(a.source),'official_label':a.official_label,'plan':a.plan} for a in c.public_authorizations],
            'staffing_catalog':staffing_data(c),'features':{f.feature.code:f.value for f in c.public_values},
            'feature_evidence':{f.feature.code:{'source':source_data(f.source),'updated_at':f.updated_at.isoformat(),'year':f.year.start_year if f.year else None} for f in c.public_values},
            'public_notes':c.public_notes,'source':source_data(c.source),'verified_at':c.verified_at.isoformat() if c.verified_at else None,'updated_at':c.updated_at.isoformat()}


def fold(text):
    return ''.join(x for x in unicodedata.normalize('NFKD',text.casefold()) if not unicodedata.combining(x))


def filtered(qs,request,year):
    p=request.query_params
    if p.get('ownership') and p['ownership']!='public':
        raise ValidationError({'ownership':'Só se publican centros públicos.'})
    for param,field in [('province','municipality__province__code'),('municipality','municipality__code'),('type','center_type__code'),('education','education__level__code')]:
        if p.get(param): qs=qs.filter(**{field:p[param]})
    level,option=(p.get(k) for k in ('offered_education','education_option'))
    if option and level:
        parent=EducationOption.objects.filter(code=option).values_list('level__code',flat=True).first()
        if parent and parent!=level:
            raise ValidationError({'education_option':'A opción non pertence á ensinanza.'})
    include_authorized=p.get('include_authorized')=='true'
    if level or option:
        if option:
            actual=AnnualEducationOption.objects.filter(offer__center=OuterRef('pk'),offer__year=year,option__code=option)
            if level: actual=actual.filter(option__level__code=level)
        else:
            actual=AnnualEducationLevel.objects.filter(offer__center=OuterRef('pk'),offer__year=year,level__code=level)
        condition=Q(Exists(actual))
        if include_authorized:
            auth=AnnualEducationAuthorization.objects.filter(center=OuterRef('pk'),year=year)
            if level: auth=auth.filter(option__level__code=level)
            if option: auth=auth.filter(option__code=option)
            condition |= Q(Exists(auth))
        qs=qs.filter(condition)
    family,program,grade=(p.get(k) for k in ('fp_family','fp_program','fp_grade'))
    if grade and grade not in FPProgram.Grade.values:
        raise ValidationError({'fp_grade':'Grao de FP non válido.'})
    if (family or program or grade) and (level and level!='fp' or option):
        raise ValidationError({'offered_education':'Os filtros de FP requiren a ensinanza FP.'})
    if program:
        item=FPProgram.objects.filter(code=program).select_related('family').first()
        if item and (family and item.family.code!=family or grade and item.grade!=grade):
            raise ValidationError({'fp_program':'O ciclo non pertence á familia ou grao.'})
    if family or program or grade:
        matches=AnnualFPProgram.objects.filter(offer__center=OuterRef('pk'),offer__year=year)
        if family: matches=matches.filter(program__family__code=family)
        if program: matches=matches.filter(program__code=program)
        if grade: matches=matches.filter(program__grade=grade)
        condition=Q(Exists(matches))
        if family and not program and not grade:
            condition |= Q(Exists(AnnualFPFamily.objects.filter(offer__center=OuterRef('pk'),offer__year=year,family__code=family)))
        qs=qs.filter(condition)
    if p.get('documented_posts')=='true':
        posts=StaffingPosition.objects.filter(catalog__center=OuterRef('pk'),catalog__year=year,count__gt=0)
        if p.get('body'): posts=posts.filter(specialty__body__code=p['body'])
        if p.get('specialty'): posts=posts.filter(specialty__code=specialty_code(p['specialty']))
        qs=qs.filter(Exists(posts))
    elif p.get('specialty') or p.get('body'):
        qs=match_centers(qs,year,p.get('specialty'),p.get('body'),family,program,grade,level,option,include_authorized)
    status=p.get('offer_status')
    if status:
        if status not in ('missing',*AnnualEducationOffer.Status.values):
            raise ValidationError({'offer_status':'Estado non válido.'})
        annual=AnnualEducationOffer.objects.filter(center=OuterRef('pk'),year=year)
        qs=qs.filter(~Exists(annual) if status=='missing' else Exists(annual.filter(status=status)))
    for expression in p.getlist('feature'):
        code,sep,raw=expression.partition(':')
        feature=Feature.objects.filter(code=code,public=True,filterable=True).first() if sep else None
        if not feature: raise ValidationError({'feature':'Use código:valor JSON dunha característica pública filtrable.'})
        try:
            value=json.loads(raw);feature.validate_value(value)
        except (ValueError,TypeError,OverflowError,DjangoValidationError):
            raise ValidationError({'feature':'Valor da característica non válido.'})
        qs=qs.filter(Exists(CenterFeature.objects.filter(center=OuterRef('pk'),feature=feature,year=year if feature.per_year else None,value=value))) if year or not feature.per_year else qs.none()
    return qs.distinct()


def metadata_data():
    features=[feature_data(f) for f in Feature.objects.filter(public=True).select_related('category')]
    return {'provinces':[named(x) for x in Province.objects.filter(code__in=PROVINCES).order_by('code')],
            'municipalities':[dict(named(x),province=x.province.code) for x in Municipality.objects.filter(province__code__in=PROVINCES).select_related('province').order_by('province__code','name','code','pk')],
            'center_types':[named(x) for x in CenterType.objects.all().order_by('code')],
            'ownerships':[named(x) for x in Ownership.objects.filter(code='public')],
            'education_levels':[dict(named(x),name_es=x.name_es) for x in EducationLevel.objects.order_by('code')],
            'education_options':[option_data(x) for x in EducationOption.objects.select_related('level').order_by('code')],
            'fp_families':[named(x) for x in FPFamily.objects.order_by('code')],
            'fp_programs':[program_data(x) for x in FPProgram.objects.select_related('family').order_by('code')],
            'fp_grades':[{'code':k,'name':v} for k,v in FPProgram.Grade.choices],
            'teaching_bodies':[named(x) for x in TeachingBody.objects.order_by('code')],
            'teaching_specialties':[dict(named(x),body=x.body.code) for x in TeachingSpecialty.objects.select_related('body').order_by('code')],
            'academic_years':[{'start_year':x.start_year,'label':x.label,'is_current':x.is_current} for x in AcademicYear.objects.all()],
            'feature_groups':[dict(named(x),name_es=x.name_es,order=x.order) for x in FeatureGroup.objects.filter(Q(code__in=['organizacion','destinos','programas','fp','servizos','infraestrutura','outras'])|Q(features__public=True)).distinct()],
            'features':features}


def attribution_data(year,specialty=None,body=None,program=None):
    attrs=attributions_for(year,specialty,body).select_related('specialty__body','level','option__level','module__program','source')
    if program: attrs=attrs.filter(module__program__code=program)
    return {'academic_year':year.label if year else None,'scope':'potential_only','complete':False,'attributions':[
        {'specialty':dict(named(a.specialty),body=a.specialty.body.code),'level':a.level.code if a.level else None,
         'option':a.option.code if a.option else None,'subject':a.subject,
         'module':dict(code=a.module.code,name=a.module.name,program=a.module.program.code) if a.module else None,
         'source':source_data(a.source),'first_year':a.first_year,'last_year':a.last_year,'match_kind':a.match_kind,'conditions':a.conditions} for a in attrs]}


@contextmanager
def coherent_read():
    # Normal requests have no enclosing DB transaction. Tests may supply one.
    outer=connection.in_atomic_block
    with transaction.atomic():
        if connection.vendor=='postgresql' and not outer:
            with connection.cursor() as cursor:
                cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        yield


@api_view(['GET'])
def catalog(request):
    check_params(request,('year',))
    with coherent_read():
        year=year_for(request)
        meta=metadata_data()
        data={'schema_version':'1.0','year':year.start_year if year else None,'academic_year':year.label if year else None,'metadata':meta,
              'features':meta['features'],'attributions':attribution_data(year),'centers':[center_data(c) for c in center_queryset(year)]}
    raw=json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
    version=hashlib.sha256(raw).hexdigest()
    etag='"'+version+'"'
    tags=parse_etags(request.headers.get('If-None-Match',''))
    if '*' in tags or any(t.removeprefix('W/')==etag for t in tags):
        response=HttpResponseNotModified()
    else:
        data['version']=version
        response=HttpResponse(json.dumps(data,ensure_ascii=False,separators=(',',':')),content_type='application/json; charset=utf-8')
    response['ETag']=etag
    response['Cache-Control']='public, max-age=60'
    return response


@api_view(['GET'])
def centers(request):
    check_params(request,FILTERS)
    year=year_for(request)
    qs=filtered(center_queryset(year),request,year)
    query=fold(request.query_params.get('q','').strip())
    if query:
        qs=[c for c in qs if query in fold(' '.join([c.name,c.code,c.short_name,c.municipality.name,c.locality]))]
    return Response([center_data(c) for c in qs])


@api_view(['GET'])
def center_detail(request,code):
    check_params(request,('year',))
    return Response(center_data(get_object_or_404(center_queryset(year_for(request)),code=code)))


@api_view(['GET'])
def metadata(request):
    check_params(request)
    return Response(metadata_data())


@api_view(['GET'])
def health(request):
    check_params(request)
    return Response({'status':'ok'})


@api_view(['GET'])
def teaching_attributions(request):
    check_params(request,('year','specialty','body','fp_program'))
    return Response(attribution_data(year_for(request),request.query_params.get('specialty'),request.query_params.get('body'),request.query_params.get('fp_program')))
