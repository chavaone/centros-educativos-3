"""Versioned, dependency-free public API description. The API remains read-only."""
from django.http import JsonResponse
from django.views.decorators.http import require_GET


def ref(name): return {'$ref':f'#/components/schemas/{name}'}
def array(items): return {'type':'array','items':items}
def obj(properties,required=None): return {'type':'object','properties':properties,'required':list(properties) if required is None else required}
def nullable(schema): return {'anyOf':[schema,{'type':'null'}]}
S={'type':'string'}; I={'type':'integer'}; B={'type':'boolean'}; N={'type':'number'}
YEAR={'name':'year','in':'query','schema':I,'description':'Start year (2026 for 2026/27). Defaults to current configured year.'}
def param(name,description,schema=S): return {'name':name,'in':'query','description':description,'schema':schema}
def output(schema,params=None,description=''):
    return {'get':{'description':description,'parameters':params or [],'responses':{'200':{'description':'OK','content':{'application/json':{'schema':schema}}},'400':{'description':'Invalid filter'},'404':{'description':'Unknown resource or year'}}}}
SCHEMAS={
    'Named':obj({'code':nullable(S),'name':S}),
    'Source':obj({'name':S,'url':S}),
    'Program':obj({'code':S,'name':S,'family':ref('Named'),'grade':S,'grade_label':S}),
    'EducationOffer':obj({'academic_year':S,'status':{'type':'string','enum':['partial','complete']},'source':nullable(ref('Source')),'updated_at':S,
        'levels':array(obj({'code':S,'name':S,'options':array(obj({'code':S,'name':S,'source':nullable(ref('Source'))})),'source':nullable(ref('Source'))})),
        'fp_families':array(obj({'code':S,'name':S,'cycles_unknown':B})),
        'fp_programs':array({'allOf':[ref('Program'),obj({'source':nullable(ref('Source'))})]})}),
    'Center':obj({'code':S,'name':S,'short_name':S,'province':ref('Named'),'municipality':ref('Named'),'center_type':nullable(ref('Named')),'ownership':nullable(ref('Named')),
        **{k:S for k in ('locality','address','postal_code','phone','email','website','public_notes')},'location':nullable(obj({'lat':N,'lon':N})),
        'education':array(obj({'code':S,'name':S,'details':{}})),'education_offer':nullable(ref('EducationOffer')),'features':{'type':'object','additionalProperties':{}},'verified_at':nullable(S)}),
    'Feature':obj({'code':S,'name':S,'name_es':S,'description':S,'group':S,'kind':S,'choices':array(S),'per_year':B,'filterable':B,'show_on_card':B,'order':I}),
    'Attribution':obj({'specialty':obj({'code':S,'name':S,'body':S}),'level':nullable(S),'option':nullable(S),'subject':S,'module':nullable(obj({'code':S,'name':S,'program':S})),'source':ref('Source'),'first_year':I,'last_year':nullable(I)}),
}
FILTERS=[YEAR]+[param(k,d) for k,d in [('q','Name, center code or municipality'),('province','Province code'),('municipality','INE municipality code'),('type','Center type code'),('ownership','Ownership code'),('education','Legacy level (not year-specific)'),('offered_education','Annual level'),('education_option','Annual option'),('fp_family','Family; with program/grade/specialty, requires same specific programme'),('fp_program','Programme code'),('fp_grade','Grade code'),('offer_status','missing, partial or complete'),('body','Teaching participation body code, potential matches only'),('specialty','Teaching specialty code, potential matches only; incomplete coverage')]]
FILTERS += [param('feature','Repeat code:JSON value; e.g. edixgal:true or xornada:"Continua". AND; unknown is distinct from false.', array(S)), param('lat','Latitude, used together with lon and radius',N),param('lon','Longitude',N),param('radius','Radius in kilometers (0–500)',N)]
PATHS={
    '/api/v1/centers/':output(array(ref('Center')),FILTERS,'Active centers; filters combined with AND. Potential teaching matches do not establish posts or vacancies.'),
    '/api/v1/centers/{code}/':output(ref('Center'),[{'name':'code','in':'path','required':True,'schema':S},YEAR]),
    '/api/v1/catalog/':output(obj({'academic_year':nullable(S),'features':array(ref('Feature')),'centers':array(ref('Center')),'version':S}),[YEAR],'Bulk catalog; ETag/If-None-Match supported.'),
    '/api/v1/metadata/':output({'type':'object','properties':{**{k:array(ref('Named')) for k in ('provinces','municipalities','center_types','ownerships','education_levels','education_options','fp_families','fp_grades','teaching_bodies','teaching_specialties')},'academic_years':array(obj({'start_year':I,'label':S,'is_current':B})),'fp_programs':array(ref('Program')),'features':array(ref('Feature'))}}),
    '/api/v1/attributions/':output(obj({'academic_year':nullable(S),'scope':S,'complete':B,'attributions':array(ref('Attribution'))}),[YEAR,param('specialty','Specialty code'),param('body','Body code'),param('fp_program','Specific FP programme')],'Documented, non-exhaustive curriculum relationships; not staffing.'),
    '/api/v1/health/':output(obj({'status':S})),
}
PATHS['/api/v1/catalog/']['get']['responses']['304']={'description':'Not modified'}

@require_GET
def schema(request):
    return JsonResponse({'openapi':'3.1.0','info':{'title':'PortalCentros API','version':'0.4.0','description':'Read-only public directory. Annual offer and teaching matches may be incomplete.'},'paths':PATHS,'components':{'schemas':SCHEMAS}})
