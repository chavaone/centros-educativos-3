"""Annual teaching offer. Legacy CenterEducation stays deliberately separate."""
from django import forms
from django.core.exceptions import ValidationError
from django.db import transaction
from .models import (AcademicYear, EducationLevel, EducationOption, FPFamily, FPProgram, DataSource,
                     AnnualEducationOffer, AnnualEducationLevel, AnnualEducationOption,
                     AnnualFPFamily, AnnualFPProgram)

LEVEL_GROUPS = (
    ('Ensino ordinario', ('inf', 'prim', 'eso', 'bac', 'esp')),
    ('Formación profesional', ('fp',)),
    ('Educación de persoas adultas', ('ebi', 'esa', 'baca')),
    ('Réxime especial e ensinanzas artísticas', ('idiomas', 'mus', 'mus-sup', 'danza', 'prof-art-des', 'sup-desenho', 'sup-drama', 'conservacion')),
)


class AnnualEducationForm(forms.Form):
    year_id = forms.IntegerField(widget=forms.HiddenInput)
    status = forms.ChoiceField(label='Estado da oferta', choices=AnnualEducationOffer.Status.choices)
    sync_locked = forms.BooleanField(label='Protexer esta oferta fronte a sincronizacións',required=False)
    source = forms.ModelChoiceField(label='Fonte', queryset=DataSource.objects.all(), required=False, empty_label='Revisión manual / sen fonte rexistrada')
    levels = forms.ModelMultipleChoiceField(label='Ensinanzas', queryset=EducationLevel.objects.all(), required=False, widget=forms.CheckboxSelectMultiple)
    options = forms.ModelMultipleChoiceField(label='Modalidades e especialidades', queryset=EducationOption.objects.select_related('level'), required=False, widget=forms.CheckboxSelectMultiple)
    programs = forms.ModelMultipleChoiceField(label='Ciclos e cursos de FP', queryset=FPProgram.objects.select_related('family'), required=False, widget=forms.CheckboxSelectMultiple)
    families = forms.ModelMultipleChoiceField(label='Familias sen ciclos identificados', queryset=FPFamily.objects.all(), required=False, widget=forms.CheckboxSelectMultiple)

    def __init__(self, *args, center, year, **kwargs):
        self.center, self.year = center, year
        self.offer = AnnualEducationOffer.objects.filter(center=center, year=year).first() if year else None
        super().__init__(*args, **kwargs)
        self.initial.update(year_id=year.pk if year else None, status=AnnualEducationOffer.Status.PARTIAL)
        if self.offer:
            self.initial.update(status=self.offer.status, source=self.offer.source_id, sync_locked=self.offer.sync_locked,
                                levels=list(self.offer.levels.values_list('level_id', flat=True)),
                                options=list(self.offer.options.values_list('option_id', flat=True)),
                                programs=list(self.offer.fp_programs.values_list('program_id', flat=True)),
                                families=list(self.offer.fp_families_only.values_list('family_id', flat=True)))

    def _selected(self, field):
        return {str(v) for v in (self[field].value() or [])}

    def level_groups(self):
        levels = list(self.fields['levels'].queryset)
        selected = self._selected('levels')
        options = self._selected('options')
        grouped_options = {}
        for opt in self.fields['options'].queryset:
            grouped_options.setdefault(opt.level_id, []).append({'item': opt, 'selected': str(opt.pk) in options})
        known = set()
        for name, codes in LEVEL_GROUPS + (('Outras ensinanzas', ()),):
            rows = []
            for level in levels:
                if level.code in codes or (not codes and level.code not in known):
                    rows.append({'item': level, 'selected': str(level.pk) in selected, 'options': grouped_options.get(level.pk, [])})
                    known.add(level.code)
            if rows:
                yield {'name': name, 'rows': rows}

    def fp_groups(self):
        selected, families = self._selected('programs'), self._selected('families')
        programs = {}
        for program in self.fields['programs'].queryset.order_by('family__name', 'grade', 'name', 'code'):
            programs.setdefault(program.family_id, []).append({'item': program, 'selected': str(program.pk) in selected})
        for family in self.fields['families'].queryset:
            rows = programs.get(family.pk, [])
            marked = str(family.pk) in families
            yield {'family': family, 'programs': rows, 'marked': marked, 'open': marked or any(p['selected'] for p in rows)}

    def clean(self):
        data = super().clean()
        if not self.year or data.get('year_id') != self.year.pk:
            raise ValidationError('Seleccione o curso e recargue a oferta antes de gardar.')
        if self.errors:
            return data
        levels = {x.pk: x for x in data['levels']}
        programs = list(data['programs'])
        # Families of known cycles are derived, not stored a second time.
        known_families = {x.family_id for x in programs}
        families = [f for f in data['families'] if f.pk not in known_families]
        if programs or families:
            fp = EducationLevel.objects.get(code='fp')
            levels[fp.pk] = fp
        for option in data['options']:
            if option.level_id not in levels:
                self.add_error('options', f'Seleccione tamén a ensinanza «{option.level.name}» para {option.name}.')
        if data['status'] == AnnualEducationOffer.Status.COMPLETE:
            if families or (any(x.code == 'fp' for x in levels.values()) and not programs):
                self.add_error('status', 'A oferta de FP sen ciclos identificados debe quedar como parcial.')
            options_by_level = {o.level_id for o in data['options']}
            for level in levels.values():
                if level.code in ('bac', 'baca', 'idiomas') and level.pk not in options_by_level:
                    self.add_error('status', f'Indique as opcións de {level.name} ou marque a oferta como parcial.')
        data.update(levels=list(levels.values()), programs=programs, families=families)
        return data

    @transaction.atomic
    def save(self):
        d = self.cleaned_data
        offer, _ = AnnualEducationOffer.objects.get_or_create(center=self.center, year=self.year)
        offer.status = d['status']
        offer.sync_locked = d['sync_locked']
        offer.source = d['source']
        offer.full_clean()
        offer.save()
        # Remove dependent options before their levels; preserve unchanged rows and audit individual changes.
        self._remove(offer.options, 'option', d['options'])
        self._replace(offer.levels, 'level', d['levels'])
        self._replace(offer.options, 'option', d['options'])
        self._replace(offer.fp_programs, 'program', d['programs'])
        self._replace(offer.fp_families_only, 'family', d['families'])
        return offer

    @staticmethod
    def _remove(manager, field, wanted):
        manager.exclude(**{f'{field}_id__in': [obj.pk for obj in wanted]}).delete()

    @classmethod
    def _replace(cls, manager, field, wanted):
        cls._remove(manager, field, wanted)
        for obj in wanted:
            manager.get_or_create(**{field: obj})


class FPFamilyForm(forms.ModelForm):
    class Meta:
        model = FPFamily
        fields = ['code', 'name']
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields['code'].disabled = True
    def clean_code(self):
        return self.cleaned_data['code'].strip().upper()


class FPProgramForm(forms.ModelForm):
    class Meta:
        model = FPProgram
        fields = ['code', 'name', 'family', 'grade']
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            for name in ('code', 'family', 'grade'):
                self.fields[name].disabled = True
    def clean_code(self):
        return self.cleaned_data['code'].strip().upper()


class EducationOptionForm(forms.ModelForm):
    class Meta:
        model = EducationOption
        fields = ['code', 'name', 'level', 'kind', 'stage']
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            for name in ('code', 'level'):
                self.fields[name].disabled = True
