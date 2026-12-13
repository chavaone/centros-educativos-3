import hashlib, json, math
from django.contrib.gis.geos import Point
from django.contrib.gis.measure import D
from django.db.models import Prefetch, Q
from django.http import HttpResponse, HttpResponseNotModified
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError
from .models import AcademicYear, Center, CenterFeature, CenterEducation, Feature, Province, Municipality, CenterType, Ownership, EducationLevel

def year_for(request):
    value = request.query_params.get('year')
    if value is None: return AcademicYear.objects.filter(is_current=True).first()
    try: start = int(value)
    except ValueError: raise ValidationError({'year':'Use o ano de inicio, por exemplo 2026.'})
    return get_object_or_404(AcademicYear,start_year=start)

def center_queryset(year):
    features = CenterFeature.objects.filter(feature__public=True).filter(Q(year__isnull=True) | Q(year=year) if year else Q(year__isnull=True)).select_related('feature')
    return Center.objects.filter(active=True).select_related('municipality__province','center_type','ownership').prefetch_related(Prefetch('education',queryset=CenterEducation.objects.select_related('level').order_by('level__code')),Prefetch('features',queryset=features,to_attr='public_values'))

def named(obj):
    return {'code':obj.code,'name':obj.name} if obj else None

def feature_data(feature):
    return {key:getattr(feature,key) for key in ['code','name','name_es','description','group','kind','choices','per_year','filterable','show_on_card','order']}

def center_data(c):
    return {'code':c.code,'name':c.name,'short_name':c.short_name,'province':named(c.municipality.province),'municipality':named(c.municipality),'center_type':named(c.center_type),'ownership':named(c.ownership),'locality':c.locality,'address':c.address,'postal_code':c.postal_code,'phone':c.phone,'email':c.email,'website':c.website,'location':{'lat':c.location.y,'lon':c.location.x} if c.location else None,'education':[{'code':e.level.code,'name':e.level.name,'details':e.details} for e in c.education.all()],'features':{f.feature.code:f.value for f in c.public_values},'public_notes':c.public_notes,'verified_at':c.verified_at.isoformat() if c.verified_at else None}

def filtered(qs,request):
    p = request.query_params
    for param,field in [('province','municipality__province__code'),('municipality','municipality__code'),('type','center_type__code'),('ownership','ownership__code'),('education','education__level__code')]:
        if p.get(param): qs=qs.filter(**{field:p[param]})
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
    qs=filtered(center_queryset(year),request)
    return Response([center_data(c) for c in qs])

@api_view(['GET'])
def center_detail(request,code):
    return Response(center_data(get_object_or_404(center_queryset(year_for(request)),code=code)))

@api_view(['GET'])
def metadata(request):
    return Response({'provinces':[named(x) for x in Province.objects.all()],'municipalities':[dict(named(x),province=x.province.code) for x in Municipality.objects.select_related('province')],'center_types':[named(x) for x in CenterType.objects.all()],'ownerships':[named(x) for x in Ownership.objects.all()],'education_levels':[dict(named(x),name_es=x.name_es) for x in EducationLevel.objects.all()],'academic_years':[{'start_year':x.start_year,'label':x.label,'is_current':x.is_current} for x in AcademicYear.objects.all()],'features':[feature_data(x) for x in Feature.objects.filter(public=True)]})

@api_view(['GET'])
def health(request):
    return Response({'status':'ok'})
