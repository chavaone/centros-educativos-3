import hashlib, json, math
from django.contrib.gis.geos import Point
from django.contrib.gis.measure import D
from django.db.models import Prefetch, Q, Exists, OuterRef
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import HttpResponse, HttpResponseNotModified
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError
from .models import (AcademicYear, Center, CenterFeature, CenterEducation, Feature, Province, Municipality, CenterType, Ownership, EducationLevel,
                     EducationOption, FPFamily, FPProgram, AnnualEducationOffer, AnnualEducationLevel, AnnualEducationOption, AnnualFPProgram, AnnualFPFamily, TeachingBody, TeachingSpecialty)

from .teaching import attributions_for, match_centers

def source_data(source):
    return {'name':source.name,'url':source.url} if source else None

def year_for(request):
    value = request.query_params.get('year')
    if value is None: return AcademicYear.objects.filter(is_current=True).first()
    try: start = int(value)
    except ValueError: raise ValidationError({'year':'Use o ano de inicio, por exemplo 2026.'})
    return get_object_or_404(AcademicYear,start_year=start)

def center_queryset(year):
    features = CenterFeature.objects.filter(feature__public=True).filter(Q(year__isnull=True) | Q(year=year) if year else Q(year__isnull=True)).select_related('feature')
    offers = AnnualEducationOffer.objects.filter(year=year).select_related('source', 'year').prefetch_related(
        Prefetch('levels', queryset=AnnualEducationLevel.objects.select_related('level', 'source').order_by('level__code')),
        Prefetch('options', queryset=AnnualEducationOption.objects.select_related('option__level','source').order_by('option__code')),
        Prefetch('fp_programs', queryset=AnnualFPProgram.objects.select_related('program__family','source').order_by('program__code')),
        Prefetch('fp_families_only', queryset=AnnualFPFamily.objects.select_related('family').order_by('family__code')),
    ) if year else AnnualEducationOffer.objects.none()
    return Center.objects.filter(active=True).select_related('municipality__province','center_type','ownership').prefetch_related(
        Prefetch('education',queryset=CenterEducation.objects.select_related('level').order_by('level__code')),
        Prefetch('features',queryset=features,to_attr='public_values'),
        Prefetch('annual_offers',queryset=offers,to_attr='public_offer'))

def named(obj):
    return {'code':obj.code,'name':obj.name} if obj else None

def feature_data(feature):
    return {key:getattr(feature,key) for key in ['code','name','name_es','description','group','kind','choices','per_year','filterable','show_on_card','order']}

def program_data(program):
    return dict(named(program), family=named(program.family), grade=program.grade, grade_label=program.get_grade_display())


def option_data(option):
    return dict(named(option), level=option.level.code)


def offer_data(c):
    if not c.public_offer:
        return None  # absence is unknown, never an empty confirmed offer
    offer = c.public_offer[0]
    options = {}
    for row in offer.options.all():
        options.setdefault(row.option.level_id, []).append(dict(named(row.option), source=source_data(row.source)))
    programs = [dict(program_data(row.program), source=source_data(row.source)) for row in offer.fp_programs.all()]
    family_only = {row.family.code: named(row.family) for row in offer.fp_families_only.all()}
    families = {p['family']['code']: p['family'] for p in programs}
    explicit = {code: family for code, family in family_only.items() if code not in families}
    families.update(explicit)
    return {'academic_year': offer.year.label, 'status': offer.status,
            'source': {'name': offer.source.name, 'url': offer.source.url} if offer.source else None,
            'updated_at': offer.updated_at.isoformat(),
            'levels': [dict(named(row.level), options=options.get(row.level_id, []), source=source_data(row.source)) for row in offer.levels.all()],
            'fp_families': [dict(families[code], cycles_unknown=code in explicit) for code in sorted(families)],
            'fp_programs': programs}


def center_data(c):
    return {'code':c.code,'name':c.name,'short_name':c.short_name,'province':named(c.municipality.province),'municipality':named(c.municipality),'center_type':named(c.center_type),'ownership':named(c.ownership),'locality':c.locality,'address':c.address,'postal_code':c.postal_code,'phone':c.phone,'email':c.email,'website':c.website,'location':{'lat':c.location.y,'lon':c.location.x} if c.location else None,'education':[{'code':e.level.code,'name':e.level.name,'details':e.details} for e in c.education.all()],'education_offer':offer_data(c),'features':{f.feature.code:f.value for f in c.public_values},'public_notes':c.public_notes,'verified_at':c.verified_at.isoformat() if c.verified_at else None}

def filtered(qs,request,year):
    p = request.query_params
    for param,field in [('province','municipality__province__code'),('municipality','municipality__code'),('type','center_type__code'),('ownership','ownership__code'),('education','education__level__code')]:
        if p.get(param): qs=qs.filter(**{field:p[param]})
    # New filters are year-specific. Combine FP constraints against the SAME program.
    if p.get('offered_education'):
        qs = qs.filter(Exists(AnnualEducationLevel.objects.filter(offer__center=OuterRef('pk'), offer__year=year, level__code=p['offered_education'])))
    if p.get('education_option'):
        qs = qs.filter(Exists(AnnualEducationOption.objects.filter(offer__center=OuterRef('pk'), offer__year=year, option__code=p['education_option'])))
    family, program, grade = (p.get(key) for key in ('fp_family', 'fp_program', 'fp_grade'))
    if grade and grade not in FPProgram.Grade.values:
        raise ValidationError({'fp_grade': 'Grao de FP non válido.'})
    if family or program or grade:
        matches = AnnualFPProgram.objects.filter(offer__center=OuterRef('pk'), offer__year=year)
        if family: matches = matches.filter(program__family__code=family)
        if program: matches = matches.filter(program__code=program)
        if grade: matches = matches.filter(program__grade=grade)
        condition = Q(Exists(matches))
        if family and not program and not grade:
            condition |= Q(Exists(AnnualFPFamily.objects.filter(offer__center=OuterRef('pk'), offer__year=year, family__code=family)))
        qs = qs.filter(condition)
    if p.get('specialty') or p.get('body'):
        qs = match_centers(qs,year,p.get('specialty'),p.get('body'),family,program,grade)
    status = p.get('offer_status')
    if status:
        if status not in ('missing',*AnnualEducationOffer.Status.values):
            raise ValidationError({'offer_status':'Estado non válido.'})
        annual = AnnualEducationOffer.objects.filter(center=OuterRef('pk'),year=year)
        qs = qs.filter(~Exists(annual) if status=='missing' else Exists(annual.filter(status=status)))
    for expression in p.getlist('feature'):
        code,sep,raw = expression.partition(':')
        feature = Feature.objects.filter(code=code,public=True,filterable=True).first() if sep else None
        if not feature:
            raise ValidationError({'feature':'Use código:valor JSON dunha característica pública filtrable.'})
        try:
            value=json.loads(raw);feature.validate_value(value)
        except (ValueError,TypeError,OverflowError,DjangoValidationError):
            raise ValidationError({'feature':'Valor da característica non válido.'})
        qs = qs.filter(Exists(CenterFeature.objects.filter(center=OuterRef('pk'),feature=feature,year=year if feature.per_year else None,value=value))) if year or not feature.per_year else qs.none()
    if p.get('q'): qs=qs.filter(Q(name__icontains=p['q'])|Q(code__icontains=p['q'])|Q(municipality__name__icontains=p['q']))
    if any(x in p for x in ('lat','lon','radius')):
        try: lat,lon,radius=(float(p[x]) for x in ('lat','lon','radius'))
        except (ValueError,KeyError): raise ValidationError('lat, lon e radius (km) son obrigatorios e numéricos.')
        if not all(map(math.isfinite,(lat,lon,radius))) or not -90<=lat<=90 or not -180<=lon<=180 or not 0<radius<=500: raise ValidationError('Coordenadas ou raio non válidos (0–500 km).')
        qs=qs.filter(location__dwithin=(Point(lon,lat,srid=4326),D(km=radius)))
    return qs.distinct()

@api_view(['GET'])
def catalog(request):
    year=year_for(request)
    data={'academic_year':year.label if year else None,'features':[feature_data(f) for f in Feature.objects.filter(public=True)],'centers':[center_data(c) for c in center_queryset(year)]}
    raw=json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
    version=hashlib.sha256(raw).hexdigest()
    etag='"'+version+'"'
    if etag in request.headers.get('If-None-Match','').split(', ') or request.headers.get('If-None-Match')=='*': response=HttpResponseNotModified()
    else:
        data['version']=version
        response=HttpResponse(json.dumps(data,ensure_ascii=False,separators=(',',':')),content_type='application/json; charset=utf-8')
    response['ETag']=etag
    response['Cache-Control']='public, max-age=60'
    return response

@api_view(['GET'])
def centers(request):
    year=year_for(request)
    qs=filtered(center_queryset(year),request,year)
    return Response([center_data(c) for c in qs])

@api_view(['GET'])
def center_detail(request,code):
    return Response(center_data(get_object_or_404(center_queryset(year_for(request)),code=code)))

@api_view(['GET'])
def metadata(request):
    return Response({'provinces':[named(x) for x in Province.objects.all()],'municipalities':[dict(named(x),province=x.province.code) for x in Municipality.objects.select_related('province')],'center_types':[named(x) for x in CenterType.objects.all()],'ownerships':[named(x) for x in Ownership.objects.all()],'education_levels':[dict(named(x),name_es=x.name_es) for x in EducationLevel.objects.all()], 'education_options':[option_data(x) for x in EducationOption.objects.select_related('level')], 'fp_families':[named(x) for x in FPFamily.objects.all()], 'fp_programs':[program_data(x) for x in FPProgram.objects.select_related('family').order_by('code')], 'fp_grades':[{'code':k,'name':v} for k,v in FPProgram.Grade.choices], 'teaching_bodies':[named(x) for x in TeachingBody.objects.all()], 'teaching_specialties':[dict(named(x), body=x.body.code) for x in TeachingSpecialty.objects.select_related('body')],'academic_years':[{'start_year':x.start_year,'label':x.label,'is_current':x.is_current} for x in AcademicYear.objects.all()],'features':[feature_data(x) for x in Feature.objects.filter(public=True)]})

@api_view(['GET'])
def health(request):
    return Response({'status':'ok'})


@api_view(['GET'])
def teaching_attributions(request):
    year = year_for(request)
    attrs = attributions_for(year, request.query_params.get('specialty'), request.query_params.get('body')).select_related('specialty__body','level','option__level','module__program','source')
    if request.query_params.get('fp_program'):
        attrs=attrs.filter(module__program__code=request.query_params['fp_program'])
    return Response({'academic_year':year.label if year else None,'scope':'potential_only','complete':False,'attributions':[
        {'specialty':dict(named(a.specialty),body=a.specialty.body.code),'level':a.level.code if a.level else None,
         'option':a.option.code if a.option else None,'subject':a.subject,
         'module':dict(code=a.module.code,name=a.module.name,program=a.module.program.code) if a.module else None,
         'source':source_data(a.source),'first_year':a.first_year,'last_year':a.last_year} for a in attrs]})
