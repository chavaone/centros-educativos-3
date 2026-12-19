from django import forms
from django.contrib.gis import forms as gis_forms
from django.contrib.gis.geos import Point
from django.core.exceptions import ValidationError
from django.db.models import Q, Exists, OuterRef
from django.utils import timezone
from .models import (Center, Province, Municipality, CenterType, Ownership, EducationLevel, Feature, CenterFeature,
                     AcademicYear, FPFamily, AnnualEducationOffer, AnnualFPProgram, AnnualFPFamily, TeachingBody, TeachingSpecialty)

from .teaching import match_centers

LOCK_FIELDS = [('name', 'Nome oficial'), ('municipality', 'Concello'), ('center_type', 'Tipo de centro'), ('locality', 'Localidade'), ('address', 'Enderezo'), ('postal_code', 'Código postal'), ('phone', 'Teléfono'), ('email', 'Correo electrónico'), ('website', 'Web'), ('location', 'Localización')]

class FilterForm(forms.Form):
    q = forms.CharField(label='Buscar', required=False, max_length=200, widget=forms.TextInput(attrs={'placeholder': 'Nome, código ou concello'}))
    province = forms.ModelChoiceField(label='Provincia', queryset=Province.objects.all(), required=False, empty_label='Todas')
    municipality = forms.ModelChoiceField(label='Concello', queryset=Municipality.objects.all(), required=False, empty_label='Todos')
    center_type = forms.ModelChoiceField(label='Tipo', queryset=CenterType.objects.all(), required=False, empty_label='Todos')
    active = forms.ChoiceField(label='Estado', choices=[('', 'Todos'), ('yes', 'Activos'), ('no', 'Inactivos')], required=False)
    year = forms.ModelChoiceField(label='Curso da oferta', queryset=AcademicYear.objects.all(), required=False, empty_label='Curso actual')
    fp_family = forms.ModelChoiceField(label='Familia de FP', queryset=FPFamily.objects.all(), required=False, empty_label='Todas')
    offer_status = forms.ChoiceField(label='Oferta anual', required=False, choices=[('', 'Todas'), ('missing', 'Sen rexistrar'), *AnnualEducationOffer.Status.choices])
    body = forms.ModelChoiceField(label="Corpo docente",queryset=TeachingBody.objects.order_by("code"),required=False,empty_label="Todos")
    specialty = forms.ModelChoiceField(label="Especialidade potencial",queryset=TeachingSpecialty.objects.order_by("code"),required=False,empty_label="Todas")
    def __init__(self, *args, allow_education=False, allow_teaching=False, **kwargs):
        super().__init__(*args, **kwargs)
        if not allow_education:
            for field in ('year', 'fp_family', 'offer_status'):
                self.fields.pop(field)
        if not allow_education or not allow_teaching:
            self.fields.pop('body');self.fields.pop('specialty')
    def apply(self, queryset):
        if not self.is_valid():
            return queryset.none()
        d = self.cleaned_data
        if d['q']:
            queryset = queryset.filter(Q(code__icontains=d['q']) | Q(name__icontains=d['q']) | Q(municipality__name__icontains=d['q']) | Q(short_name__icontains=d['q']))
        if d['province']:
            queryset = queryset.filter(municipality__province=d['province'])
        for field in ('municipality', 'center_type'):
            if d[field]:
                queryset = queryset.filter(**{field: d[field]})
        if d['active']:
            queryset = queryset.filter(active=d['active'] == 'yes')
        if d.get('fp_family') or d.get('offer_status'):
            year = d.get('year') or AcademicYear.objects.filter(is_current=True).first()
            if not year:
                return queryset.none()
            offers = AnnualEducationOffer.objects.filter(center=OuterRef('pk'), year=year)
            if d.get('offer_status') == 'missing':
                queryset = queryset.filter(~Exists(offers))
            elif d.get('offer_status'):
                queryset = queryset.filter(Exists(offers.filter(status=d['offer_status'])))
            if d.get('fp_family'):
                family = d['fp_family']
                queryset = queryset.filter(Q(Exists(AnnualFPProgram.objects.filter(offer__center=OuterRef('pk'), offer__year=year, program__family=family))) |
                                           Q(Exists(AnnualFPFamily.objects.filter(offer__center=OuterRef('pk'), offer__year=year, family=family))))
        if d.get('body') or d.get('specialty'):
            year=d.get('year') or AcademicYear.objects.filter(is_current=True).first()
            queryset=match_centers(queryset,year,d['specialty'].code if d.get('specialty') else None,d['body'].code if d.get('body') else None,family=d['fp_family'].code if d.get('fp_family') else None)
        return queryset

class CenterForm(forms.ModelForm):
    mark_verified = forms.BooleanField(label='Marcar os datos como comprobados agora', required=False)
    locked_fields = forms.MultipleChoiceField(label='Campos protexidos fronte á Xunta', required=False, choices=LOCK_FIELDS, widget=forms.CheckboxSelectMultiple)
    class Meta:
        model = Center
        fields = ['code', 'name', 'short_name', 'center_type', 'municipality', 'locality', 'address', 'postal_code', 'phone', 'email', 'website', 'active', 'public_notes', 'private_notes', 'source', 'mark_verified', 'locked_fields']
        widgets = {'public_notes': forms.Textarea(attrs={'rows': 3}), 'private_notes': forms.Textarea(attrs={'rows': 3})}
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.ownership_protected = 'ownership' in self.instance.locked_fields
        self.initial['locked_fields'] = [f for f in self.instance.locked_fields if f != 'ownership']
        if self.instance.pk:
            self.fields['code'].disabled = True
    def save(self, commit=True):
        instance = super().save(commit=False)
        if self.ownership_protected:
            instance.locked_fields = sorted(set(instance.locked_fields) | {'ownership'})
        if not instance.pk:
            instance.ownership, _ = Ownership.objects.get_or_create(code='public', defaults={'name': 'Público'})
        if self.cleaned_data['mark_verified']:
            instance.verified_at = timezone.now()
        if commit:
            instance.save()
        return instance

class LocationForm(forms.ModelForm):
    location = gis_forms.PointField(label='Mapa', srid=4326, required=False, widget=gis_forms.OSMWidget(attrs={'default_lat': 42.8, 'default_lon': -7.9, 'default_zoom': 7, 'map_width': '100%', 'map_height': 430}))
    latitude = forms.FloatField(label='Latitude', required=False, min_value=40, max_value=45, widget=forms.NumberInput(attrs={'step': 'any'}))
    longitude = forms.FloatField(label='Lonxitude', required=False, min_value=-10, max_value=-5, widget=forms.NumberInput(attrs={'step': 'any'}))
    use_coordinates = forms.BooleanField(label='Usar as coordenadas numéricas en vez do mapa', required=False)
    protect = forms.BooleanField(label='Protexer a localización fronte á sincronización da Xunta', required=False, initial=True)
    class Meta:
        model = Center
        fields = ['location']
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.location:
            self.initial.update(latitude=self.instance.location.y, longitude=self.instance.location.x)
        self.initial['protect'] = True
    def clean(self):
        d = super().clean()
        if d.get('use_coordinates'):
            lat, lon = d.get('latitude'), d.get('longitude')
            if lat is None or lon is None:
                raise ValidationError('Indique as dúas coordenadas.')
            d['location'] = Point(lon, lat, srid=4326)
            self.instance.location = d['location']
        point = d.get('location')
        if point and not (40 <= point.y <= 45 and -10 <= point.x <= -5):
            raise ValidationError('A localización está fóra de Galicia e da súa contorna.')
        return d
    def save(self, commit=True):
        instance = super().save(commit=False)
        fields = set(instance.locked_fields)
        if self.cleaned_data['protect']:
            fields.add('location')
        else:
            fields.discard('location')
        instance.locked_fields = sorted(fields)
        if commit:
            instance.save()
        return instance

class FeatureForm(forms.Form):
    def __init__(self, *args, center, year, **kwargs):
        super().__init__(*args, **kwargs)
        self.center = center
        self.year = year
        self.definitions = list(Feature.objects.filter(Q(per_year=False) | Q(per_year=True) if year else Q(per_year=False)))
        values = {v.feature_id: v for v in center.features.filter(Q(year__isnull=True) | Q(year=year) if year else Q(year__isnull=True))}
        self.rows = []
        for feature in self.definitions:
            key = 'f_' + str(feature.pk)
            old = values.get(feature.pk)
            initial = old.value if old is not None else None
            options = dict(label=feature.name, required=False, help_text=feature.description)
            if feature.kind == Feature.Kind.BOOLEAN:
                field = forms.ChoiceField(choices=[('', 'Sen información'), ('yes', 'Si'), ('no', 'Non')], initial='yes' if initial is True else 'no' if initial is False else '', **options)
            elif feature.kind == Feature.Kind.CHOICE:
                field = forms.ChoiceField(choices=[('', 'Sen información')] + [(x, x) for x in feature.choices], initial=initial, **options)
            elif feature.kind == Feature.Kind.NUMBER:
                field = forms.FloatField(initial=initial, **options)
            else:
                field = forms.CharField(initial=initial, max_length=4000, **options)
            self.fields[key] = field
            self.rows.append((feature, self[key]))
    def clean(self):
        data = super().clean()
        for f in self.definitions:
            key = 'f_' + str(f.pk)
            if key not in self.data:
                self.add_error(key, 'Falta este campo no formulario. Recargue a ficha.')
                continue
            if key not in data:
                continue
            value = data[key]
            if f.kind == Feature.Kind.BOOLEAN:
                value = {'yes': True, 'no': False, '': None}[value]
            elif value == '':
                value = None
            if value is not None:
                try:
                    f.validate_value(value)
                except ValidationError as exc:
                    self.add_error(key, exc)
            data[key] = value
        return data
    def save(self):
        for f in self.definitions:
            value = self.cleaned_data['f_' + str(f.pk)]
            lookup = dict(center=self.center, feature=f, year=self.year if f.per_year else None)
            current = CenterFeature.objects.filter(**lookup).first()
            if value is None:
                if current is not None:
                    current.delete()
            elif current is None or current.value != value:
                CenterFeature.objects.update_or_create(**lookup, defaults={'value': value, 'source': None})


class FeatureDefinitionForm(forms.ModelForm):
    choices = forms.CharField(label='Opcións dispoñibles', required=False, widget=forms.Textarea(attrs={'rows': 5}), help_text='Unha opción por liña. Só para o tipo selección.')
    class Meta:
        model = Feature
        fields = ['code', 'name', 'name_es', 'group', 'description', 'kind', 'choices', 'per_year', 'public', 'filterable', 'show_on_card', 'order']
        widgets = {'description': forms.Textarea(attrs={'rows': 3})}
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial['choices'] = '\n'.join(self.instance.choices or [])
    def clean_choices(self):
        return [v.strip() for v in self.cleaned_data['choices'].splitlines() if v.strip()]
