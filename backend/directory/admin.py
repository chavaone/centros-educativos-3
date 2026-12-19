import json, re
from django import forms
from django.contrib import admin, messages
from django.contrib.admin.models import LogEntry, CHANGE
from django.contrib.contenttypes.models import ContentType
from django.contrib.gis.admin import GISModelAdmin
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.shortcuts import redirect
from .models import *

class EducationInline(admin.TabularInline):
    model=CenterEducation
    extra=0
    autocomplete_fields=['level']
class FeatureInline(admin.TabularInline):
    model=CenterFeature
    extra=0
    autocomplete_fields=['feature','year','source']
class BulkFeatureForm(forms.Form):
    codes=forms.CharField(label='Códigos de centros',widget=forms.Textarea(attrs={'rows':8}),help_text='Separados por espazos, comas, punto e coma ou saltos de liña.')
    feature=forms.ModelChoiceField(label='Característica',queryset=Feature.objects.all())
    year=forms.ModelChoiceField(label='Curso',queryset=AcademicYear.objects.all(),required=False)
    value=forms.CharField(label='Valor JSON',required=False,help_text='true, false, 12, "texto". Deixe baleiro para eliminar o valor (descoñecido).')
    source=forms.ModelChoiceField(label='Fonte',queryset=DataSource.objects.all(),required=False)
    def clean(self):
        data=super().clean()
        if self.errors: return data
        codes=list(dict.fromkeys(re.split(r'[\s,;]+',data['codes'].strip())))
        if any(not re.fullmatch(r'\d{8}',c) for c in codes): raise forms.ValidationError('Hai códigos con formato incorrecto.')
        centers=list(Center.objects.filter(code__in=codes))
        missing=set(codes)-{c.code for c in centers}
        if missing: raise forms.ValidationError('Códigos non atopados: '+', '.join(sorted(missing)))
        f=data['feature']
        if f.per_year != bool(data['year']): raise forms.ValidationError('O curso debe corresponder á temporalidade da característica.')
        raw=data['value'].strip()
        if raw:
            try: value=json.loads(raw); f.validate_value(value)
            except (ValueError,ValidationError) as e: raise forms.ValidationError(f'Valor non válido: {e}')
        else: value=None
        data.update(centers=centers,parsed_value=value)
        return data

@admin.register(Center)
class CenterAdmin(GISModelAdmin):
    list_display=['code','name','municipality','center_type','active','verified_at']
    search_fields=['code','name','municipality__name']
    list_filter=['active','municipality__province','center_type','ownership']
    autocomplete_fields=['municipality','center_type','ownership','source']
    readonly_fields=['updated_at']
    inlines=[EducationInline,FeatureInline]
    change_list_template='admin/directory/center/change_list.html'
    gis_widget_kwargs={'attrs': {'default_lat':42.8,'default_lon':-7.9,'default_zoom':7}}
    def get_urls(self):
        return [path('bulk-feature/',self.admin_site.admin_view(self.bulk_feature),name='directory_center_bulk_feature')]+super().get_urls()
    def bulk_feature(self,request):
        if not all(request.user.has_perm('directory.'+p) for p in ['change_center','add_centerfeature','change_centerfeature','delete_centerfeature']): raise PermissionDenied
        form=BulkFeatureForm(request.POST or None)
        preview=None
        if request.method=='POST' and form.is_valid():
            d=form.cleaned_data
            preview={'count':len(d['centers']),'feature':d['feature'],'value':d['parsed_value'],'year':d['year']}
            if 'apply' in request.POST:
                with transaction.atomic():
                    for c in d['centers']:
                        lookup={'center':c,'feature':d['feature'],'year':d['year']}
                        if d['parsed_value'] is None: CenterFeature.objects.filter(**lookup).delete()
                        else: CenterFeature.objects.update_or_create(**lookup,defaults={'value':d['parsed_value'],'source':d['source']})
                        self.log_change(request,c,f"Característica {d['feature'].code}: {d['parsed_value']!r} ({d['year'] or 'permanente'})")
                self.message_user(request,f"{preview['count']} centros procesados.",messages.SUCCESS)
                return redirect(reverse('admin:directory_center_changelist'))
        return TemplateResponse(request,'admin/directory/center/bulk_feature.html',{**self.admin_site.each_context(request),'title':'Asignación masiva de características','form':form,'preview':preview,'opts':self.model._meta})

class NamedAdmin(admin.ModelAdmin):
    search_fields=['code','name']
    list_display=['code','name']
for model in [Province,CenterType,Ownership,EducationLevel]: admin.site.register(model,NamedAdmin)
@admin.register(Municipality)
class MunicipalityAdmin(NamedAdmin):
    list_display=['name','code','province']
    list_filter=['province']
    autocomplete_fields=['province']
@admin.register(DataSource)
class DataSourceAdmin(admin.ModelAdmin):
    search_fields=['name']
    list_display=['name','url']
@admin.register(AcademicYear)
class AcademicYearAdmin(admin.ModelAdmin):
    search_fields=['=start_year']
    list_display=['start_year','is_current']
@admin.register(Feature)
class FeatureAdmin(admin.ModelAdmin):
    search_fields=['code','name']
    list_display=['code','name','kind','per_year','public','filterable']
    list_filter=['kind','per_year','public']
@admin.register(CenterFeature)
class CenterFeatureAdmin(admin.ModelAdmin):
    list_display=['center','feature','year','value','source','updated_at']
    list_filter=['feature','year']
    search_fields=['center__code','center__name','feature__name']
    autocomplete_fields=['center','feature','year','source']
@admin.register(ImportRun)
class ImportRunAdmin(admin.ModelAdmin):
    list_display=['created_at','kind','filename','source']
    readonly_fields=[f.name for f in ImportRun._meta.fields]
    def has_add_permission(self,request): return False
    def has_change_permission(self,request,obj=None): return False
    def has_delete_permission(self,request,obj=None): return False
admin.site.site_header='Centros educativos de Galicia'
admin.site.site_title='Centros Galicia'

@admin.register(CenterChange)
class CenterChangeAdmin(admin.ModelAdmin):
    list_display = ['center_code', 'created_at', 'actor', 'entity', 'operation']
    search_fields = ['center_code', 'actor']
    readonly_fields = [f.name for f in CenterChange._meta.fields]
    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False


@admin.register(FPFamily)
class FPFamilyAdmin(NamedAdmin):
    def get_readonly_fields(self, request, obj=None):
        return ['code'] if obj else []


@admin.register(FPProgram)
class FPProgramAdmin(NamedAdmin):
    list_display = ['code', 'name', 'family', 'grade']
    list_filter = ['family', 'grade']
    autocomplete_fields = ['family']
    def get_readonly_fields(self, request, obj=None):
        return ['code', 'family', 'grade'] if obj else []


@admin.register(EducationOption)
class EducationOptionAdmin(NamedAdmin):
    list_display = ['code', 'name', 'level']
    list_filter = ['level']
    def get_readonly_fields(self, request, obj=None):
        return ['code', 'level'] if obj else []


@admin.register(AnnualEducationOffer)
class AnnualEducationOfferAdmin(admin.ModelAdmin):
    list_display = ['center', 'year', 'status', 'source', 'updated_at']
    list_filter = ['year', 'status']
    search_fields = ['center__code', 'center__name']
    readonly_fields = [f.name for f in AnnualEducationOffer._meta.fields]
    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False


from .models import TeachingBody, TeachingSpecialty, FPModule, TeachingAttribution, EducationSync
admin.site.register(TeachingBody, NamedAdmin)

@admin.register(TeachingSpecialty)
class TeachingSpecialtyAdmin(NamedAdmin):
    list_display = ['code','name','body','source']
    list_filter = ['body']
    autocomplete_fields = ['body','source']
    def get_readonly_fields(self,request,obj=None): return ['code','body'] if obj else []

@admin.register(FPModule)
class FPModuleAdmin(admin.ModelAdmin):
    list_display = ['code','name','program']
    search_fields = ['code','name','program__code','program__name']
    autocomplete_fields = ['program']
    def get_readonly_fields(self,request,obj=None): return ['code','program'] if obj else []

@admin.register(TeachingAttribution)
class TeachingAttributionAdmin(admin.ModelAdmin):
    list_display = ['specialty','level','option','module','first_year','last_year','source']
    list_filter = ['first_year','last_year','specialty__body']
    search_fields = ['specialty__code','specialty__name','module__code','module__name','subject']
    autocomplete_fields = ['specialty','level','option','module','source']

@admin.register(EducationSync)
class EducationSyncAdmin(admin.ModelAdmin):
    list_display = ['year','created_at','created_by','applied_at','applied_by']
    readonly_fields = [f.name for f in EducationSync._meta.fields]
    def has_add_permission(self,request): return False
    def has_change_permission(self,request,obj=None): return False
    def has_delete_permission(self,request,obj=None): return False

from .models import FeatureGroup, AnnualFPVariant
@admin.register(FeatureGroup)
class FeatureGroupAdmin(NamedAdmin):
    list_display=['code','name','order']
    def get_readonly_fields(self,request,obj=None): return ['code','name'] if obj else []

@admin.register(AnnualFPVariant)
class AnnualFPVariantAdmin(admin.ModelAdmin):
    list_display=['program','modality','dual','shift','source']
    search_fields=['program__offer__center__code','program__program__code','program__program__name']
    list_filter=['modality','dual','shift']
