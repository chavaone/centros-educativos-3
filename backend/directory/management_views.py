from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from .models import AcademicYear, Center, CenterChange, DirectorySync
from .management_forms import CenterForm, EducationForm, FeatureForm, FilterForm, LocationForm
from .sync import apply, download_rows, prepare, summarize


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
    form = FilterForm(request.GET)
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
    if tab not in ('general', 'location', 'education', 'features', 'history'):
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
            perms += ['add_centereducation', 'change_centereducation', 'delete_centereducation']
            form = EducationForm(data, center=c)
        elif tab == 'features':
            require(request, 'view_centerfeature')
            perms += ['add_centerfeature', 'change_centerfeature', 'delete_centerfeature']
            form = FeatureForm(data, center=c, year=year)
        else:
            if request.method == 'POST':
                raise PermissionDenied
            require(request, 'view_centerchange')
            form = None
        editable = form is not None and request.user.has_perms(['directory.' + p for p in perms])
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
        if tab == 'education':
            context['education'] = c.education.select_related('level')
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
    if request.method == 'POST':
        require(request, 'change_directorysync', 'change_center', 'add_center', 'add_municipality', 'add_province', 'add_centertype', 'add_ownership', 'add_datasource')
        try:
            apply(batch.pk, request.user.get_username())
            messages.success(request, 'Cambios aplicados. Os centros novos quedaron inactivos para a súa revisión.')
            return redirect('management:sync_detail', pk=pk)
        except (ValueError, ValidationError, IntegrityError) as exc:
            messages.error(request, 'Non se aplicaron cambios: ' + (str(exc) if not isinstance(exc, IntegrityError) else 'Conflito de datos.'))
    return render(request, 'management/sync_detail.html', {'batch': batch, 'summary': summarize(batch.plan)})
