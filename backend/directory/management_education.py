"""Staff interfaces for annual offer sync, teaching catalog and data quality."""
from django import forms
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import ValidationError, PermissionDenied, ObjectDoesNotExist
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Q, Exists, OuterRef, Count
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from . import education_sync, general_sync, education_jobs
from .models import (AcademicYear, Center, EducationLevel, EducationOption, EducationSync, DirectorySync,
                     AnnualEducationOffer, AnnualFPProgram, AnnualEducationAuthorization, StaffingCatalog, TeachingBody, TeachingSpecialty, FPModule, TeachingAttribution, EducationSyncJob)
from .teaching import attributions_for
from .management_views import require

READ_OFFER = ('view_center','view_annualeducationoffer','view_annualeducationlevel','view_annualeducationoption','view_annualfpprogram','view_annualfpfamily','view_educationoption','view_fpprogram')
APPLY = ('change_educationsync','change_center','add_annualeducationoffer','change_annualeducationoffer','add_annualeducationlevel','add_annualeducationoption','add_annualfpprogram','add_annualfpvariant','add_datasource')


class FPDownloadForm(forms.Form):
    year = forms.ModelChoiceField(label='Curso académico',queryset=AcademicYear.objects.filter(start_year__in=education_sync.FP_SOURCES),empty_label=None)


class CurrentOfferForm(forms.Form):
    year = forms.ModelChoiceField(label='Curso académico actual',queryset=AcademicYear.objects.filter(is_current=True),empty_label=None)
    confirmed = forms.BooleanField(label='Confirmo que consulto a oferta do curso actual. O buscador non identifica o curso; excluirei as ensinanzas só autorizadas na revisión.')

    def clean_year(self):
        year = self.cleaned_data['year']
        if not education_jobs.is_current_year(year):
            raise forms.ValidationError('O buscador só fornece a oferta actual, non a histórica.')
        return year


class GeneralDownloadForm(CurrentOfferForm):
    targets = forms.MultipleChoiceField(label='Ensinanzas',choices=[],widget=forms.SelectMultiple(attrs={'size':12}))

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        levels={x.code:x.name for x in EducationLevel.objects.all()}
        options={x.code:x.name for x in EducationOption.objects.all()}
        self.fields['targets'].choices=[(k,levels.get(k,v[3])) for k,v in general_sync.LEVELS.items()]+[(k,levels.get(v[0],v[0])+' — '+options.get(k,v[2])) for k,v in general_sync.OPTIONS.items()]
        self.order_fields(['year','targets','confirmed'])


class CSVOfferForm(forms.Form):
    year = forms.ModelChoiceField(label='Curso académico',queryset=AcademicYear.objects.all(),empty_label=None)
    level = forms.ModelChoiceField(label='Ensinanza filtrada no directorio',queryset=EducationLevel.objects.exclude(code='fp'))
    option = forms.ModelChoiceField(label='Modalidade, idioma ou outra opción (se se filtrou por ela)',queryset=EducationOption.objects.exclude(level__code='fp').select_related('level'),required=False)
    file = forms.FileField(label='CSV exportado da Xunta',allow_empty_file=False)
    confirmed = forms.BooleanField(label='Confirmo que a exportación corresponde á ensinanza, opción e curso seleccionados e está filtrada por titularidade pública.')
    def clean(self):
        data=super().clean()
        if data.get('option') and data.get('level') and data['option'].level_id!=data['level'].pk:
            self.add_error('option','A opción non pertence á ensinanza seleccionada.')
        if data.get('file') and data['file'].size>2_000_000: self.add_error('file','O límite é 2 MB.')
        return data


@staff_member_required
@never_cache
@require_http_methods(['GET','POST'])
def offer_sync(request):
    require(request,'view_educationsync',*READ_OFFER)
    action=request.POST.get('action') if request.method=='POST' else None
    current=AcademicYear.objects.filter(is_current=True).first()
    full=CurrentOfferForm(request.POST if action=='full' else None,initial={'year':current},auto_id='full_%s')
    detail=CurrentOfferForm(request.POST if action=='detail' else None,initial={'year':current},auto_id='detail_%s')
    detail.fields['confirmed'].label='Confirmo que consulto as ensinanzas autorizadas no curso actual (non equivalen a oferta efectiva).'
    download=FPDownloadForm(request.POST if action=='fp' else None,initial={'year':current},auto_id='fp_%s')
    general=GeneralDownloadForm(request.POST if action=='general' else None,initial={'year':current,'targets':[]},auto_id='general_%s')
    upload=CSVOfferForm(request.POST if action=='csv' else None,request.FILES if action=='csv' else None,initial={'year':current},auto_id='csv_%s')
    if request.method=='POST':
        require(request,'add_educationsync')
        form={'full':full,'detail':detail,'fp':download,'csv':upload,'general':general}.get(action)
        if not form: raise PermissionDenied
        if form.is_valid():
            d=form.cleaned_data; year=d['year']
            try:
                if action != 'csv':
                    job=education_jobs.enqueue(year,action,d.get('targets',[]),request.user.get_username())
                    return redirect('management:offer_sync_job',pk=job.pk)
                rows,excluded,checksums=education_sync.csv_offer(d['file'].read(),year.start_year,d['level'],d['option'],verified_public=d['confirmed'])
                batch=education_sync.prepare(year,rows,excluded,checksums,request.user.get_username())
                return redirect('management:offer_sync_detail',pk=batch.pk)
            except (OSError,ValueError,ValidationError) as exc:
                form.add_error(None,f'Non se puido preparar a comparación: {exc}')
    batches=EducationSync.objects.defer('plan','applied_selection').select_related('year')[:30]
    jobs=EducationSyncJob.objects.select_related('year','batch').defer('batch__plan','batch__applied_selection')[:15]
    return render(request,'management/offer_sync.html',{'full':full,'detail':detail,'download':download,'general':general,'upload':upload,'batches':batches,'jobs':jobs,'targets_count':len(general_sync.TARGETS)})


@staff_member_required
@never_cache
@require_http_methods(['GET'])
def offer_sync_job(request,pk):
    require(request,'view_educationsync',*READ_OFFER)
    job=get_object_or_404(EducationSyncJob.objects.select_related('year'),pk=pk)
    if job.status==EducationSyncJob.Status.DONE and job.batch_id:
        return redirect('management:offer_sync_detail',pk=job.batch_id)
    return render(request,'management/offer_sync_job.html',{'job':job,'pending':job.status in ('queued','running')})


@staff_member_required
@never_cache
@require_http_methods(['GET','POST'])
def offer_sync_detail(request,pk):
    require(request,'view_educationsync',*READ_OFFER)
    batch=get_object_or_404(EducationSync.objects.select_related('year'),pk=pk)
    allowed=request.user.has_perms(['directory.'+p for p in APPLY])
    selection=batch.applied_selection if batch.applied_at else []
    if request.method=='POST':
        require(request,*APPLY)
        selection=request.POST.getlist('changes')
        auth_tokens={r['token'] for r in batch.plan.get('changes',[]) if r['kind']=='authorization'}
        if auth_tokens.intersection(selection):require(request,'add_annualeducationauthorization','add_educationoption')
        try:
            education_sync.apply(pk,request.user.get_username(),selection)
            messages.success(request,f'Aplicáronse {len(selection)} cambios seleccionados. A oferta efectiva modificada queda parcial; as autorizacións mantéñense separadas.')
            return redirect('management:offer_sync_detail',pk=pk)
        except (ValueError,ValidationError,IntegrityError,ObjectDoesNotExist) as exc:
            messages.error(request,'Non se aplicaron cambios. '+(str(exc) if isinstance(exc,(ValueError,ValidationError)) else 'Datos modificados; prepare outra comparación.'))
            batch.refresh_from_db()
            if batch.applied_at: selection=batch.applied_selection
    groups={}
    for r in batch.plan.get('changes',[]): groups.setdefault(r['section'],[]).append(dict(r,selected=r['token'] in selection))
    sections=[{'label':label,'rows':groups[key]} for key,label in [('ordinary','FP ordinaria'),('special','Cursos de especialización'),('basic','Programas formativos básicos'),('directory','Outras ensinanzas')] if key in groups]
    names={x.code:x.name for x in EducationLevel.objects.all()}
    sections += [{'label':names.get(key.removeprefix('general-'),key),'rows':groups[key]} for key in sorted(groups) if key.startswith('general-')]
    sections += [{'label':'Autorizadas · '+names.get(key.removeprefix('authorized-'),key),'rows':groups[key],'authorization':True} for key in sorted(groups) if key.startswith('authorized-')]
    auth_allowed=request.user.has_perms(['directory.add_annualeducationauthorization','directory.add_educationoption'])
    for section in sections:section['selectable']=allowed and not batch.applied_at and (not section.get('authorization') or auth_allowed)
    return render(request,'management/offer_sync_detail.html',{'batch':batch,'sections':sections,'can_apply':allowed and not batch.applied_at,'count':sum(len(s['rows']) for s in sections)})


def selected_year(request):
    val=request.GET.get('year')
    if val and val.isdigit() and len(val)==4: return AcademicYear.objects.filter(start_year=int(val)).first()
    return AcademicYear.objects.filter(is_current=True).first()


@staff_member_required
@never_cache
@require_http_methods(['GET'])
def specialties(request):
    require(request,'view_teachingbody','view_teachingspecialty','view_teachingattribution','view_fpmodule')
    q=request.GET.get('q','').strip()[:200]; body=request.GET.get('body',''); year=selected_year(request)
    attrs=attributions_for(year)
    queryset=TeachingSpecialty.objects.select_related('body').annotate(coverage=Count('attributions',filter=Q(attributions__pk__in=attrs.values('pk')))).order_by('code')
    if q: queryset=queryset.filter(Q(code__icontains=q)|Q(name__icontains=q))
    if body: queryset=queryset.filter(body__code=body)
    page=Paginator(queryset,50).get_page(request.GET.get('page')); query=request.GET.copy();query.pop('page',None)
    return render(request,'management/specialties.html',{'page':page,'q':q,'body':body,'bodies':TeachingBody.objects.order_by('code'),'year':year,'years':AcademicYear.objects.all(),'query':query.urlencode()})


@staff_member_required
@never_cache
@require_http_methods(['GET'])
def specialty(request,code):
    require(request,'view_teachingbody','view_teachingspecialty','view_teachingattribution','view_fpmodule')
    spec=get_object_or_404(TeachingSpecialty.objects.select_related('body','source'),code=code)
    year=selected_year(request)
    attrs=attributions_for(year,specialty=code).select_related('module__program','level','option__level','source')
    page=Paginator(attrs,100).get_page(request.GET.get('page'))
    return render(request,'management/specialty.html',{'specialty':spec,'year':year,'years':AcademicYear.objects.all(),'page':page})


class AttributionForm(forms.ModelForm):
    class Meta:
        model=TeachingAttribution
        fields=['specialty','level','option','module','subject','source','first_year','last_year','match_kind','conditions']
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['module'].queryset=FPModule.objects.select_related('program')
        self.fields['module'].help_text='Un módulo dun ciclo concreto. Escolla só etapa, opción ou módulo.'


@staff_member_required
@never_cache
@require_http_methods(['GET','POST'])
def attribution_edit(request,code,pk=None):
    require(request,'view_teachingspecialty','view_teachingattribution','view_fpmodule','view_datasource','add_teachingattribution' if pk is None else 'change_teachingattribution')
    spec=get_object_or_404(TeachingSpecialty,code=code)
    record=get_object_or_404(TeachingAttribution,pk=pk,specialty=spec) if pk else None
    year=selected_year(request)
    form=AttributionForm(request.POST if request.method=='POST' else None,instance=record,initial={'specialty':spec,'first_year':year.start_year if year else None,'last_year':year.start_year if year else None})
    form.fields['specialty'].disabled=True
    if request.method=='POST' and form.is_valid():
        try:
            with transaction.atomic(): form.save()
            messages.success(request,'Atribución gardada.')
            return redirect('management:specialty',code=code)
        except IntegrityError: form.add_error(None,'A atribución xa existe ou hai un conflito.')
    return render(request,'management/attribution_edit.html',{'form':form,'specialty':spec,'object':record})


@staff_member_required
@never_cache
@require_http_methods(['GET'])
def quality(request):
    require(request,'view_center','view_annualeducationoffer','view_annualfpprogram','view_teachingattribution','view_directorysync')
    year=selected_year(request)
    base=Center.objects.filter(active=True).select_related('municipality__province','center_type')
    annual=AnnualEducationOffer.objects.filter(center=OuterRef('pk'),year=year)
    mapped=attributions_for(year).filter(module__isnull=False).values('module__program_id')
    unmapped=AnnualFPProgram.objects.filter(offer__center=OuterRef('pk'),offer__year=year).exclude(program_id__in=mapped)
    latest=DirectorySync.objects.filter(plan__scope='teaching').first()
    missing={x['code'] for x in latest.plan.get('missing',[])} if latest else set()
    excluded={x['code'] for x in latest.plan.get('excluded',[]) if x.get('existing')} if latest else set()
    from .api import public_centers
    checks={
        'not_public':('Activos sen ámbito público confirmado',base.exclude(pk__in=public_centers().values('pk'))),
        'location':('Sen coordenadas',base.filter(location__isnull=True)),
        'contact':('Contacto incompleto (teléfono ou correo)',base.filter(Q(phone='')|Q(email=''))),
        'unverified':('Sen data de comprobación',base.filter(verified_at__isnull=True)),
        'missing_offer':('Sen oferta no curso',base.filter(~Exists(annual)) if year else base.none()),
        'partial_offer':('Oferta parcial',base.filter(Exists(annual.filter(status='partial'))) if year else base.none()),
        'missing_staffing':('Sen catálogo de postos documentado',base.filter(~Exists(StaffingCatalog.objects.filter(center=OuterRef('pk'),year=year))) if year else base.none()),
        'unmapped_authorizations':('Con autorizacións sen atribución documentada',base.filter(Exists(AnnualEducationAuthorization.objects.filter(center=OuterRef('pk'),year=year).exclude(Q(option_id__in=attributions_for(year).filter(option__isnull=False).values('option_id'))|Q(option__level_id__in=attributions_for(year).filter(level__isnull=False).values('level_id'))))) if year else base.none()),
        'fp_unmapped':('Con algún ciclo sen atribucións rexistradas',base.filter(Exists(unmapped)) if year else base.none()),
        'directory_missing':('Ausentes na última comparación do directorio',base.filter(code__in=missing)),
        'directory_excluded':('Existentes excluídos na última comparación',base.filter(code__in=excluded)),
    }
    key=request.GET.get('check','location');key=key if key in checks else 'location'
    metrics=[{'key':k,'label':label,'count':qs.count()} for k,(label,qs) in checks.items()]
    page=Paginator(checks[key][1].order_by('name','code'),50).get_page(request.GET.get('page'))
    return render(request,'management/quality.html',{'year':year,'years':AcademicYear.objects.all(),'metrics':metrics,'check':key,'label':checks[key][0],'page':page,'latest':latest})
