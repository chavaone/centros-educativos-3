from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from .models import AcademicYear, Center, CenterChange, DirectorySync, Feature, FPFamily, FPProgram, EducationOption
from .management_forms import CenterForm, FeatureForm, FilterForm, LocationForm, FeatureDefinitionForm
from .education import AnnualEducationForm, FPFamilyForm, FPProgramForm, EducationOptionForm
from .sync import apply, download_rows, prepare, summarize, allowed_selection, review_rows, SYNC_SCOPE


def require(request, *permissions):
    if not request.user.has_perms(['directory.' + p for p in permissions]):
        raise PermissionDenied


def revision(center):
    return str(CenterChange.objects.filter(center_code=center.code).values_list('pk', flat=True).first() or 0)

@staff_member_required
@never_cache
@require_http_methods(['GET'])
def centers(request):
    require(request, 'view_center')
    form = FilterForm(request.GET, allow_education=request.user.has_perms(['directory.view_annualeducationoffer', 'directory.view_annualfpprogram', 'directory.view_annualfpfamily', 'directory.view_fpfamily']), allow_teaching=request.user.has_perms(['directory.view_teachingbody','directory.view_teachingspecialty','directory.view_teachingattribution']))
    queryset = form.apply(Center.objects.select_related('municipality__province', 'center_type', 'ownership').order_by('name', 'code'))
    page = Paginator(queryset, 50).get_page(request.GET.get('page'))
    query = request.GET.copy()
    query.pop('page', None)
    return render(request, 'management/centers.html', {'form': form, 'page': page, 'query': query.urlencode()})

@staff_member_required
@never_cache
@require_http_methods(['GET', 'POST'])
def create_center(request):
    require(request, 'add_center')
    form = CenterForm(request.POST if request.method == 'POST' else None, initial={'active': False})
    if request.method == 'POST' and form.is_valid():
        try:
            with transaction.atomic():
                center = form.save()
            messages.success(request, 'Centro creado.')
            return redirect('management:center', code=center.code)
        except IntegrityError:
            form.add_error('code', 'O código xa existe.')
    return render(request, 'management/editor.html', {'form': form, 'tab': 'general', 'creating': True, 'editable': True})

@staff_member_required
@never_cache
@require_http_methods(['GET', 'POST'])
def center(request, code):
    require(request, 'view_center')
    tab = request.GET.get('tab', 'general')
    if tab not in ('general', 'location', 'education', 'features', 'staffing', 'history'):
        tab = 'general'
    with transaction.atomic():
        queryset = Center.objects.all()
        if request.method == 'POST':
            queryset = queryset.select_for_update()
        c = get_object_or_404(queryset, code=code)
        year = AcademicYear.objects.filter(start_year=request.GET.get('year')).first() if (request.GET.get('year') or '').isdigit() and len(request.GET.get('year')) == 4 else AcademicYear.objects.filter(is_current=True).first()
        data = request.POST if request.method == 'POST' else None
        perms = ['change_center']
        if tab == 'general':
            form = CenterForm(data, instance=c)
        elif tab == 'location':
            form = LocationForm(data, instance=c)
        elif tab == 'education':
            require(request, 'view_centereducation')
            require(request, 'view_annualeducationoffer', 'view_annualeducationlevel', 'view_annualeducationoption',
                    'view_annualfpprogram', 'view_annualfpfamily', 'view_fpfamily', 'view_fpprogram', 'view_educationoption')
            perms += [f'{action}_{model}' for model in ('annualeducationoffer', 'annualeducationlevel', 'annualeducationoption', 'annualfpprogram', 'annualfpfamily') for action in ('add', 'change', 'delete')]
            form = AnnualEducationForm(data, center=c, year=year)
        elif tab == 'staffing':
            require(request, 'view_staffingcatalog', 'view_staffingposition')
            if request.method == 'POST': raise PermissionDenied
            form = None
        elif tab == 'features':
            require(request, 'view_centerfeature')
            perms += ['add_centerfeature', 'change_centerfeature', 'delete_centerfeature']
            form = FeatureForm(data, center=c, year=year)
        else:
            if request.method == 'POST':
                raise PermissionDenied
            require(request, 'view_centerchange')
            form = None
        editable = form is not None and (tab != 'education' or year is not None) and request.user.has_perms(['directory.' + p for p in perms])
        rev = revision(c)
        if request.method == 'POST':
            if not editable:
                raise PermissionDenied
            if request.POST.get('revision') != rev:
                form.add_error(None, 'O centro foi modificado noutro proceso. Recargue a ficha antes de gardar.')
                editable = False  # no accidental retry with fresh revision and stale data
            elif form.is_valid():
                try:
                    with transaction.atomic():
                        form.save()
                    messages.success(request, 'Cambios gardados.')
                    url = reverse('management:center', args=[code]) + '?tab=' + tab
                    if year:
                        url += '&year=' + str(year.start_year)
                    return redirect(url)
                except (IntegrityError, ValidationError) as exc:
                    form.add_error(None, 'Non foi posible gardar: ' + str(exc) if isinstance(exc, ValidationError) else 'Non foi posible gardar por un conflito de datos.')
        context = dict(center=c, tab=tab, form=form, editable=editable, revision=rev, year=year, years=AcademicYear.objects.all())
        if tab == 'history':
            context['history'] = Paginator(CenterChange.objects.filter(center_code=code), 30).get_page(request.GET.get('page'))
        if tab == 'staffing':
            context['staffing'] = c.staffing_catalogs.filter(year=year).select_related('source').prefetch_related('positions__specialty').first()
        if tab == 'education':
            if request.user.has_perm('directory.view_annualeducationauthorization'):
                context['authorizations'] = c.education_authorizations.filter(year=year).select_related('option','source')
            context['education'] = c.education.select_related('level')
            context['legacy_level_ids'] = list(c.education.values_list('level_id', flat=True))
        return render(request, 'management/editor.html', context)

@staff_member_required
@never_cache
@require_http_methods(['GET', 'POST'])
def sync_home(request):
    require(request, 'view_directorysync', 'view_center')
    if request.method == 'POST':
        require(request, 'add_directorysync')
        try:
            rows = download_rows()
            batch = prepare(rows, request.user.get_username())
            return redirect('management:sync_detail', pk=batch.pk)
        except (OSError, ValueError, ValidationError) as exc:
            messages.error(request, f'Non se puido preparar o directorio: {exc}')
    return render(request, 'management/sync.html', {'batches': DirectorySync.objects.defer('rows', 'plan')[:30]})

@staff_member_required
@never_cache
@require_http_methods(['GET', 'POST'])
def sync_detail(request, pk):
    require(request, 'view_directorysync', 'view_center')
    batch = get_object_or_404(DirectorySync, pk=pk)
    apply_permissions = ['change_directorysync', 'change_center', 'add_center', 'add_municipality', 'add_province', 'add_centertype', 'add_ownership', 'add_datasource']
    current_scope = batch.plan.get('scope') == SYNC_SCOPE
    can_apply = current_scope and not batch.applied_at and request.user.has_perms(['directory.' + p for p in apply_permissions])
    selection = batch.applied_selection or {'new': [], 'modified': []}
    if batch.applied_at and batch.applied_selection is None:
        selection = allowed_selection(batch.plan)  # legacy batch applied all changes
    if request.method == 'POST':
        require(request, *apply_permissions)
        selection = {'new': request.POST.getlist('new'), 'modified': request.POST.getlist('modified')}
        try:
            applied_batch = apply(batch.pk, request.user.get_username(), selection)
            applied = applied_batch.applied_selection
            messages.success(request, f'Aplicáronse {len(applied["modified"])} cambios de campo e {len(applied["new"])} altas inactivas. Os cambios non seleccionados non se aplicaron.')
            return redirect('management:sync_detail', pk=pk)
        except (ValueError, ValidationError, IntegrityError) as exc:
            messages.error(request, 'Non se aplicaron cambios: ' + (str(exc) if not isinstance(exc, IntegrityError) else 'Conflito de datos.'))
            if batch.applied_at:
                selection = batch.applied_selection or allowed_selection(batch.plan)
    new_rows, modified_rows = review_rows(batch.plan, selection)
    return render(request, 'management/sync_detail.html', {'batch': batch, 'summary': summarize(batch.plan), 'new_rows': new_rows, 'modified_rows': modified_rows, 'can_apply': can_apply, 'current_scope': current_scope})


@staff_member_required
@never_cache
@require_http_methods(['GET'])
def features(request):
    require(request, 'view_feature')
    query = request.GET.get('q', '').strip()[:200]
    queryset = Feature.objects.annotate(value_count=Count('values'))
    if query:
        queryset = queryset.filter(Q(code__icontains=query) | Q(name__icontains=query) | Q(group__icontains=query))
    return render(request, 'management/features.html', {'features': queryset, 'query': query})

@staff_member_required
@never_cache
@require_http_methods(['GET', 'POST'])
def feature_edit(request, pk=None):
    require(request, 'view_feature')
    permission = 'change_feature' if pk is not None else 'add_feature'
    editable = request.user.has_perm('directory.' + permission)
    if pk is None or request.method == 'POST':
        require(request, permission)
    with transaction.atomic():
        queryset = Feature.objects.select_for_update() if request.method == 'POST' else Feature.objects.all()
        feature = get_object_or_404(queryset, pk=pk) if pk is not None else Feature()
        form = FeatureDefinitionForm(request.POST if request.method == 'POST' else None, instance=feature)
        if request.method == 'POST' and form.is_valid():
            try:
                with transaction.atomic():
                    form.save()
                messages.success(request, 'Característica gardada.')
                return redirect('management:features')
            except IntegrityError:
                form.add_error(None, 'Non foi posible gardar. Comprobe que o identificador é único.')
        return render(request, 'management/feature_edit.html', {'form': form, 'feature': feature, 'editable': editable, 'value_count': feature.values.count() if feature.pk else 0})

@staff_member_required
@never_cache
@require_http_methods(['GET', 'POST'])
def feature_delete(request, pk):
    require(request, 'view_feature', 'delete_feature')
    feature = get_object_or_404(Feature, pk=pk)
    if request.method == 'POST':
        try:
            with transaction.atomic():
                feature.delete()
            messages.success(request, 'Característica eliminada.')
            return redirect('management:features')
        except ProtectedError:
            messages.error(request, 'Non se pode eliminar unha característica con valores asociados.')
            return redirect('management:feature_edit', pk=pk)
    return render(request, 'management/feature_delete.html', {'feature': feature, 'value_count': feature.values.count()})


@staff_member_required
@never_cache
@require_http_methods(['GET'])
def education_catalog(request):
    require(request, 'view_fpfamily', 'view_fpprogram', 'view_educationoption')
    q = request.GET.get('q', '').strip()[:200]
    family = request.GET.get('family', '')
    grade = request.GET.get('grade', '')
    programs = FPProgram.objects.select_related('family').order_by('family__name', 'name', 'code')
    if q:
        programs = programs.filter(Q(code__icontains=q) | Q(name__icontains=q))
    if family:
        programs = programs.filter(family__code=family)
    if grade:
        programs = programs.filter(grade=grade)
    page = Paginator(programs, 50).get_page(request.GET.get('page'))
    query = request.GET.copy(); query.pop('page', None)
    return render(request, 'management/education_catalog.html', {
        'families': FPFamily.objects.annotate(program_count=Count('programs')),
        'options': EducationOption.objects.select_related('level').order_by('level__name','name'),
        'page': page, 'query': query.urlencode(), 'q': q, 'family': family, 'grade': grade, 'grades': FPProgram.Grade.choices,
    })


@staff_member_required
@never_cache
@require_http_methods(['GET', 'POST'])
def education_catalog_edit(request, kind, pk=None):
    configs = {'familia': (FPFamily, FPFamilyForm, 'familia profesional'),
               'ciclo': (FPProgram, FPProgramForm, 'ensinanza de FP'),
               'opcion': (EducationOption, EducationOptionForm, 'opción de ensinanza')}
    if kind not in configs:
        from django.http import Http404
        raise Http404
    model, form_class, label = configs[kind]
    name = model._meta.model_name
    require(request, f'view_{name}', f'{"change" if pk else "add"}_{name}')
    obj = get_object_or_404(model, pk=pk) if pk else None
    form = form_class(request.POST if request.method == 'POST' else None, instance=obj)
    if request.method == 'POST' and form.is_valid():
        try:
            with transaction.atomic():
                form.save()
            messages.success(request, 'Catálogo actualizado.')
            return redirect('management:education_catalog')
        except IntegrityError:
            form.add_error(None, 'O código xa existe ou hai un conflito de datos.')
    return render(request, 'management/education_catalog_edit.html', {'form': form, 'object': obj, 'label': label})
