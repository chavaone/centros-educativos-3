from django.contrib.gis.db import models
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator, MinValueValidator, MaxValueValidator
from django.db.models import Q
from django.utils import timezone
import math
import hashlib
from django.utils.text import slugify

CODE = RegexValidator(r'^\d{8}$', 'O código debe conter oito díxitos.')
class NamedCode(models.Model):
    code = models.CharField('código', max_length=40, unique=True)
    name = models.CharField('nome', max_length=200)
    class Meta:
        abstract = True
        ordering = ['name']
    def __str__(self): return self.name

class Province(NamedCode):
    class Meta(NamedCode.Meta):
        verbose_name = 'provincia'
        verbose_name_plural = 'provincias'

class Municipality(models.Model):
    province = models.ForeignKey(Province, on_delete=models.PROTECT, related_name='municipalities', verbose_name='provincia')
    code = models.CharField('código INE', max_length=5, blank=True, null=True, unique=True, validators=[RegexValidator(r'^\d{5}$')])
    name = models.CharField('nome', max_length=150)
    class Meta:
        ordering = ['name']
        verbose_name = 'concello'
        verbose_name_plural = 'concellos'
        constraints = [models.UniqueConstraint(fields=['province','name'], name='municipality_province_name_unique')]
    def __str__(self): return f'{self.name} ({self.province})'

class CenterType(NamedCode):
    class Meta(NamedCode.Meta):
        verbose_name = 'tipo de centro'
        verbose_name_plural = 'tipos de centro'

class Ownership(NamedCode):
    class Meta(NamedCode.Meta):
        verbose_name = 'titularidade'
        verbose_name_plural = 'titularidades'

class EducationLevel(NamedCode):
    name_es = models.CharField('nome en castelán', max_length=200, blank=True)
    class Meta(NamedCode.Meta):
        verbose_name = 'ensinanza'
        verbose_name_plural = 'ensinanzas'

class DataSource(models.Model):
    name = models.CharField('nome', max_length=200, unique=True)
    url = models.URLField('ligazón', blank=True, max_length=500)
    notes = models.TextField('notas internas', blank=True)
    def __str__(self): return self.name
    class Meta:
        verbose_name = 'fonte'
        verbose_name_plural = 'fontes'

class AcademicYear(models.Model):
    start_year = models.PositiveSmallIntegerField('ano de inicio', unique=True, validators=[MinValueValidator(1900),MaxValueValidator(2200)])
    is_current = models.BooleanField('curso actual', default=False)
    class Meta:
        ordering = ['-start_year']
        constraints = [models.UniqueConstraint(fields=['is_current'],condition=Q(is_current=True),name='one_current_academic_year')]
        verbose_name = 'curso académico'
        verbose_name_plural = 'cursos académicos'
    @property
    def label(self): return f'{self.start_year}/{self.start_year+1}'
    def __str__(self): return self.label

class Center(models.Model):
    code = models.CharField('código oficial', max_length=8, unique=True, validators=[CODE])
    name = models.CharField('nome', max_length=250)
    short_name = models.CharField('nome abreviado', max_length=150, blank=True)
    center_type = models.ForeignKey(CenterType,on_delete=models.PROTECT, null=True, blank=True, verbose_name='tipo de centro')
    ownership = models.ForeignKey(Ownership,on_delete=models.PROTECT,null=True,blank=True,verbose_name='titularidade')
    municipality = models.ForeignKey(Municipality,on_delete=models.PROTECT,related_name='centers',verbose_name='concello')
    locality = models.CharField('localidade',max_length=150,blank=True)
    address = models.CharField('enderezo',max_length=300,blank=True)
    postal_code = models.CharField('código postal',max_length=5,blank=True,validators=[RegexValidator(r'^\d{5}$')])
    phone = models.CharField('teléfono',max_length=80,blank=True)
    email = models.EmailField('correo electrónico',blank=True)
    website = models.URLField('web',max_length=500,blank=True)
    location = models.PointField('localización',srid=4326,geography=True,null=True,blank=True)
    active = models.BooleanField('activo',default=True)
    public_notes = models.TextField('observacións públicas',blank=True)
    private_notes = models.TextField('observacións internas',blank=True)
    source = models.ForeignKey(DataSource,on_delete=models.SET_NULL,null=True,blank=True,verbose_name='fonte')
    verified_at = models.DateTimeField('última comprobación',null=True,blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    locked_fields = models.JSONField('campos protexidos', default=list, blank=True)
    legacy_data = models.JSONField(default=dict,blank=True,editable=False)
    class Meta:
        ordering = ['name','code']
        verbose_name = 'centro educativo'
        verbose_name_plural = 'centros educativos'
    def __str__(self): return f'{self.code} — {self.name}'
    def clean(self):
        super().clean()
        allowed = {'name', 'municipality', 'center_type', 'ownership', 'locality', 'address', 'postal_code', 'phone', 'email', 'website', 'location'}
        if not isinstance(self.locked_fields, list) or any(not isinstance(f, str) or f not in allowed for f in self.locked_fields) or len(set(self.locked_fields)) != len(self.locked_fields):
            raise ValidationError({'locked_fields': 'Lista de campos protexidos non válida.'})
        if self.location and (not math.isfinite(self.location.x) or not math.isfinite(self.location.y) or not -180 <= self.location.x <= 180 or not -90 <= self.location.y <= 90):
            raise ValidationError({'location':'Coordenadas non válidas.'})

class CenterEducation(models.Model):
    center = models.ForeignKey(Center,on_delete=models.CASCADE,related_name='education')
    level = models.ForeignKey(EducationLevel,on_delete=models.PROTECT,verbose_name='ensinanza')
    details = models.JSONField('detalles (JSON)',default=dict,blank=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['center','level'],name='center_education_unique')]
        verbose_name = 'oferta educativa'
        verbose_name_plural = 'oferta educativa'
    def __str__(self): return f'{self.center.code} — {self.level}'

class FeatureGroup(NamedCode):
    name_es = models.CharField(max_length=150, blank=True)
    order = models.PositiveIntegerField(default=100)
    class Meta(NamedCode.Meta):
        ordering = ['order','name','code']
        verbose_name = 'categoría de características'
        verbose_name_plural = 'categorías de características'


def category_for(label, using='default'):
    label = label.strip() or 'Outras'
    groups = FeatureGroup.objects.using(using)
    found = groups.filter(name=label).order_by('code').first()
    if found:
        return found
    base = slugify(label)[:30] or 'outras'
    code = base
    if groups.filter(code=code).exists():
        code = base + '-' + hashlib.sha256(label.encode()).hexdigest()[:8]
    obj, _ = groups.get_or_create(code=code, defaults={'name':label})
    return obj


class Feature(models.Model):
    class Kind(models.TextChoices):
        BOOLEAN='boolean','Si / Non'
        TEXT='text','Texto'
        NUMBER='number','Número'
        CHOICE='choice','Selección'
    code = models.SlugField('identificador',max_length=60,unique=True)
    name = models.CharField('nome',max_length=150)
    name_es = models.CharField('nome en castelán',max_length=150,blank=True)
    description = models.TextField('descrición',blank=True)
    group = models.CharField('grupo',max_length=100,blank=True)
    category = models.ForeignKey(FeatureGroup,on_delete=models.PROTECT,null=True,blank=True,related_name='features',editable=False)
    kind = models.CharField('tipo de valor',max_length=10,choices=Kind.choices,default=Kind.BOOLEAN)
    choices = models.JSONField('opcións (lista JSON de textos)',default=list,blank=True)
    per_year = models.BooleanField('por curso académico',default=True)
    public = models.BooleanField('pública',default=True)
    filterable = models.BooleanField('dispoñible como filtro',default=True)
    show_on_card = models.BooleanField('visible na ficha',default=True)
    order = models.PositiveIntegerField('orde',default=100)
    class Meta:
        ordering = ['order','name','code']
        verbose_name = 'característica'
        verbose_name_plural = 'características'
    def __str__(self): return self.name
    def clean(self):
        super().clean()
        if self.kind == self.Kind.CHOICE:
            if not isinstance(self.choices,list) or not self.choices or any(not isinstance(x,str) or not x.strip() for x in self.choices) or len(set(self.choices)) != len(self.choices):
                raise ValidationError({'choices':'Indique unha lista de opcións de texto, sen duplicados.'})
        elif self.choices != []:
            raise ValidationError({'choices':'Só se admiten opcións para o tipo selección.'})
        if self.pk and self.values.exists():
            old = Feature.objects.get(pk=self.pk)
            if (old.kind,old.per_year,old.code) != (self.kind,self.per_year,self.code):
                raise ValidationError('Non se pode cambiar o tipo, código ou temporalidade dunha característica con valores.')
            if self.kind == self.Kind.CHOICE and any(x not in self.choices for x in self.values.values_list('value',flat=True)):
                raise ValidationError({'choices':'Non elimine opcións xa utilizadas.'})
    def save(self,*args,**kwargs):
        # The existing editable group label remains compatible; retain a stable
        # category code unless the editor actually moves the feature.
        if not self.category_id or self.group.strip() != self.category.name:
            self.category = category_for(self.group, kwargs.get('using') or self._state.db or 'default')
            if kwargs.get('update_fields') is not None:
                kwargs['update_fields'] = set(kwargs['update_fields']) | {'category'}
        return super().save(*args,**kwargs)
    def validate_value(self,value):
        valid = {self.Kind.BOOLEAN: lambda: type(value) is bool, self.Kind.TEXT: lambda: isinstance(value,str), self.Kind.NUMBER: lambda: type(value) in (int,float) and math.isfinite(value), self.Kind.CHOICE: lambda: isinstance(value,str) and value in self.choices}
        if not valid[self.kind](): raise ValidationError('Valor incompatible co tipo de característica.')

class CenterFeature(models.Model):
    center = models.ForeignKey(Center,on_delete=models.CASCADE,related_name='features')
    feature = models.ForeignKey(Feature,on_delete=models.PROTECT,related_name='values',verbose_name='característica')
    year = models.ForeignKey(AcademicYear,on_delete=models.PROTECT,null=True,blank=True,verbose_name='curso')
    value = models.JSONField('valor')
    source = models.ForeignKey(DataSource,on_delete=models.SET_NULL,null=True,blank=True,verbose_name='fonte')
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['center','feature','year'],nulls_distinct=False,name='center_feature_year_unique')]
        verbose_name = 'valor de característica'
        verbose_name_plural = 'valores de características'
    def __str__(self): return f'{self.center.code} — {self.feature}'
    def clean(self):
        super().clean()
        if self.feature_id:
            if self.feature.per_year != bool(self.year_id): raise ValidationError({'year':'Indique un curso só para características temporais.'})
            try: self.feature.validate_value(self.value)
            except ValidationError as e: raise ValidationError({'value':e.messages})
    def save(self,*args,**kwargs):
        self.full_clean()
        return super().save(*args,**kwargs)

class ImportRun(models.Model):
    created_at = models.DateTimeField(default=timezone.now)
    source = models.ForeignKey(DataSource,on_delete=models.SET_NULL,null=True,blank=True)
    kind = models.CharField(max_length=40)
    filename = models.CharField(max_length=250,blank=True)
    checksum = models.CharField(max_length=64,blank=True)
    summary = models.JSONField(default=dict)
    class Meta:
        ordering = ['-created_at']
        verbose_name = 'importación'
        verbose_name_plural = 'importacións'
    def __str__(self): return f'{self.kind} — {self.created_at:%Y-%m-%d %H:%M}'

class CenterChange(models.Model):
    center_code = models.CharField(max_length=8, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    actor = models.CharField(max_length=150)
    entity = models.CharField(max_length=40)
    operation = models.CharField(max_length=10)
    changes = models.JSONField(default=dict)
    class Meta:
        ordering = ['-created_at', '-pk']
        verbose_name = 'cambio de centro'
        verbose_name_plural = 'historial de centros'

class DirectorySync(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.CharField(max_length=150)
    applied_at = models.DateTimeField(null=True, blank=True)
    applied_by = models.CharField(max_length=150, blank=True)
    applied_selection = models.JSONField(null=True, blank=True, default=None)
    checksum = models.CharField(max_length=64)
    rows = models.JSONField(default=list)
    plan = models.JSONField(default=dict)
    class Meta:
        ordering = ['-created_at', '-pk']
        verbose_name = 'sincronización do directorio'
        verbose_name_plural = 'sincronizacións do directorio'


class EducationOption(NamedCode):
    """Catalogued modality, language, instrument or other detail of a level."""
    level = models.ForeignKey(EducationLevel, on_delete=models.PROTECT, related_name='options', verbose_name='ensinanza')
    kind = models.CharField('tipo de opción', max_length=24, blank=True)
    stage = models.CharField('grao ou ciclo', max_length=24, blank=True)
    class Meta(NamedCode.Meta):
        verbose_name = 'opción de ensinanza'
        verbose_name_plural = 'opcións de ensinanza'


class FPFamily(NamedCode):
    class Meta(NamedCode.Meta):
        verbose_name = 'familia profesional'
        verbose_name_plural = 'familias profesionais'


class FPProgram(NamedCode):
    class Grade(models.TextChoices):
        BASIC = 'basic', 'Grao básico'
        MEDIUM = 'medium', 'Grao medio'
        HIGHER = 'higher', 'Grao superior'
        SPECIAL_MEDIUM = 'special_medium', 'Especialización de grao medio'
        SPECIAL_HIGHER = 'special_higher', 'Especialización de grao superior'
        TRAINING_BASIC = 'training_basic', 'Programa formativo básico'
    family = models.ForeignKey(FPFamily, on_delete=models.PROTECT, related_name='programs', verbose_name='familia profesional')
    grade = models.CharField('grao', max_length=20, choices=Grade.choices)
    class Meta(NamedCode.Meta):
        verbose_name = 'ensinanza de FP'
        verbose_name_plural = 'ensinanzas de FP'


class AnnualEducationOffer(models.Model):
    class Status(models.TextChoices):
        PARTIAL = 'partial', 'Parcial / en revisión'
        COMPLETE = 'complete', 'Oferta completa rexistrada'
    center = models.ForeignKey(Center, on_delete=models.CASCADE, related_name='annual_offers', verbose_name='centro')
    year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT, related_name='education_offers', verbose_name='curso académico')
    status = models.CharField('estado', max_length=10, choices=Status.choices, default=Status.PARTIAL)
    sync_locked = models.BooleanField('protexer oferta de sincronizacións',default=False)
    source = models.ForeignKey(DataSource, on_delete=models.SET_NULL, null=True, blank=True, verbose_name='fonte')
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        verbose_name = 'oferta educativa anual'
        verbose_name_plural = 'ofertas educativas anuais'
        constraints = [models.UniqueConstraint(fields=['center', 'year'], name='annual_offer_center_year_unique')]
    def __str__(self): return f'{self.center.code} — {self.year}'


class AnnualEducationLevel(models.Model):
    source = models.ForeignKey(DataSource, on_delete=models.SET_NULL, null=True, blank=True, verbose_name='fonte da ensinanza')
    offer = models.ForeignKey(AnnualEducationOffer, on_delete=models.CASCADE, related_name='levels')
    level = models.ForeignKey(EducationLevel, on_delete=models.PROTECT)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['offer', 'level'], name='annual_education_level_unique')]
        verbose_name = 'ensinanza anual'
        verbose_name_plural = 'ensinanzas anuais'


class AnnualEducationOption(models.Model):
    source = models.ForeignKey(DataSource, on_delete=models.SET_NULL, null=True, blank=True, verbose_name='fonte da ensinanza')
    offer = models.ForeignKey(AnnualEducationOffer, on_delete=models.CASCADE, related_name='options')
    option = models.ForeignKey(EducationOption, on_delete=models.PROTECT)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['offer', 'option'], name='annual_education_option_unique')]
        verbose_name = 'opción anual de ensinanza'
        verbose_name_plural = 'opcións anuais de ensinanza'
    def clean(self):
        if self.offer_id and self.option_id and not self.offer.levels.filter(level=self.option.level).exists():
            raise ValidationError('A opción require que a ensinanza correspondente estea seleccionada.')
    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class AnnualFPProgram(models.Model):
    source = models.ForeignKey(DataSource, on_delete=models.SET_NULL, null=True, blank=True, verbose_name='fonte da ensinanza')
    offer = models.ForeignKey(AnnualEducationOffer, on_delete=models.CASCADE, related_name='fp_programs')
    program = models.ForeignKey(FPProgram, on_delete=models.PROTECT)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['offer', 'program'], name='annual_fp_program_unique')]
        verbose_name = 'ensinanza de FP ofertada'
        verbose_name_plural = 'ensinanzas de FP ofertadas'


class AnnualFPVariant(models.Model):
    """Documented delivery variant of a specific program at a center and year."""
    program = models.ForeignKey(AnnualFPProgram,on_delete=models.CASCADE,related_name='variants')
    modality = models.CharField(max_length=12,choices=[('onsite','Presencial'),('blended','Semipresencial'),('distance','A distancia')],null=True,blank=True)
    dual = models.CharField(max_length=12,choices=[('general','Xeral'),('intensive','Intensiva')],null=True,blank=True)
    shift = models.CharField(max_length=12,choices=[('morning','Mañá'),('afternoon','Tarde'),('evening','Nocturna'),('mixed','Mixta')],null=True,blank=True)
    source = models.ForeignKey(DataSource,on_delete=models.SET_NULL,null=True,blank=True)
    class Meta:
        ordering = ['modality','dual','shift','pk']
        constraints = [
            models.UniqueConstraint(fields=['program','modality','dual','shift'],nulls_distinct=False,name='annual_fp_variant_unique'),
            models.CheckConstraint(condition=Q(modality__isnull=False)|Q(dual__isnull=False)|Q(shift__isnull=False),name='annual_fp_variant_known'),
        ]
        verbose_name = 'variante da oferta de FP'
        verbose_name_plural = 'variantes da oferta de FP'


class AnnualFPFamily(models.Model):
    """Explicit information at family level only, when specific cycles are unknown."""
    offer = models.ForeignKey(AnnualEducationOffer, on_delete=models.CASCADE, related_name='fp_families_only')
    family = models.ForeignKey(FPFamily, on_delete=models.PROTECT)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['offer', 'family'], name='annual_fp_family_unique')]
        verbose_name = 'familia de FP sen ciclo coñecido'
        verbose_name_plural = 'familias de FP sen ciclo coñecido'


class TeachingBody(NamedCode):
    """Code of the participation body in the official Xunta destination catalogue."""
    class Meta(NamedCode.Meta):
        verbose_name = 'corpo docente'
        verbose_name_plural = 'corpos docentes'


class TeachingSpecialty(NamedCode):
    body = models.ForeignKey(TeachingBody, on_delete=models.PROTECT, related_name='specialties', verbose_name='corpo')
    source = models.ForeignKey(DataSource, on_delete=models.PROTECT, verbose_name='fonte')
    class Meta(NamedCode.Meta):
        verbose_name = 'especialidade docente'
        verbose_name_plural = 'especialidades docentes'
    def clean(self):
        super().clean()
        import re
        if self.body_id and not re.fullmatch(re.escape(self.body.code) + r'[0-9]{3}', self.code):
            raise ValidationError({'code': 'Use o código do corpo seguido de tres díxitos (ex. 590006).'} )
    def __str__(self): return f'{self.code} — {self.name}'


class FPModule(models.Model):
    program = models.ForeignKey(FPProgram, on_delete=models.PROTECT, related_name='modules', verbose_name='ciclo')
    code = models.CharField('código do módulo', max_length=40)
    name = models.CharField('nome', max_length=200)
    class Meta:
        ordering = ['program__code', 'code']
        constraints = [models.UniqueConstraint(fields=['program', 'code'], name='fp_module_program_code_unique')]
        verbose_name = 'módulo profesional'
        verbose_name_plural = 'módulos profesionais'
    def __str__(self): return f'{self.program.code} / {self.code} — {self.name}'


class TeachingAttribution(models.Model):
    """Documented potential teaching relationship, never a staffing record."""
    specialty = models.ForeignKey(TeachingSpecialty, on_delete=models.PROTECT, related_name='attributions', verbose_name='especialidade')
    level = models.ForeignKey(EducationLevel, on_delete=models.PROTECT, null=True, blank=True, verbose_name='etapa')
    option = models.ForeignKey(EducationOption, on_delete=models.PROTECT, null=True, blank=True, verbose_name='opción/idioma')
    module = models.ForeignKey(FPModule, on_delete=models.PROTECT, null=True, blank=True, verbose_name='módulo de FP')
    subject = models.CharField('materia ou ámbito (se procede)', max_length=200, blank=True)
    match_kind = models.CharField(max_length=12,choices=[('ordinary','Ordinaria'),('conditional','Condicionada')],default='ordinary')
    conditions = models.TextField('condicións',blank=True)
    source = models.ForeignKey(DataSource, on_delete=models.PROTECT, verbose_name='fonte normativa')
    first_year = models.PositiveSmallIntegerField('primeiro curso de aplicación', validators=[MinValueValidator(1900), MaxValueValidator(2200)])
    last_year = models.PositiveSmallIntegerField('último curso de aplicación', null=True, blank=True, validators=[MinValueValidator(1900), MaxValueValidator(2200)])
    class Meta:
        ordering = ['specialty__code', 'first_year', 'pk']
        constraints = [
            models.CheckConstraint(condition=(Q(level__isnull=False, option__isnull=True, module__isnull=True)|Q(level__isnull=True, option__isnull=False, module__isnull=True)|Q(level__isnull=True, option__isnull=True, module__isnull=False)), name='teaching_attribution_one_target'),
            models.CheckConstraint(condition=Q(last_year__isnull=True)|Q(last_year__gte=models.F('first_year')), name='teaching_attribution_year_range'),
            models.UniqueConstraint(fields=['specialty','level','option','module','subject','first_year'], nulls_distinct=False, name='teaching_attribution_unique'),
        ]
        verbose_name = 'atribución docente'
        verbose_name_plural = 'atribucións docentes'
    def clean(self):
        super().clean()
        if sum(bool(x) for x in (self.level_id, self.option_id, self.module_id)) != 1:
            raise ValidationError('Seleccione exactamente unha etapa, opción ou módulo.')
        if self.level_id and self.level.code == 'fp':
            raise ValidationError({'level':'Para FP indique un módulo dun ciclo concreto, non toda a etapa.'})
        if self.option_id and self.option.level.code == 'fp':
            raise ValidationError({'option':'Para FP indique un módulo dun ciclo concreto.'})
        if self.match_kind == 'conditional' and not self.conditions.strip():
            raise ValidationError({'conditions':'Explique a condición da atribución.'})
        if self.last_year and self.first_year and self.last_year < self.first_year:
            raise ValidationError({'last_year':'O último curso non pode ser anterior ao primeiro.'})


class EducationSync(models.Model):
    year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT, verbose_name='curso académico')
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.CharField(max_length=150)
    applied_at = models.DateTimeField(null=True, blank=True)
    applied_by = models.CharField(max_length=150, blank=True)
    checksum = models.CharField(max_length=64)
    plan = models.JSONField(default=dict)
    applied_selection = models.JSONField(default=list, blank=True)
    class Meta:
        ordering = ['-created_at','-pk']
        verbose_name = 'sincronización de ensinanzas'
        verbose_name_plural = 'sincronizacións de ensinanzas'


class EducationSyncJob(models.Model):
    """Durable download request; its comparison is created only after verification."""
    class Status(models.TextChoices):
        QUEUED = 'queued', 'En cola'
        RUNNING = 'running', 'En execución'
        DONE = 'done', 'Rematada'
        FAILED = 'failed', 'Con erros'

    year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT)
    created_by = models.CharField(max_length=150)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.QUEUED, db_index=True)
    mode = models.CharField(max_length=10)
    targets = models.JSONField(default=list, blank=True)
    completed = models.PositiveIntegerField(default=0)
    total = models.PositiveIntegerField(default=0)
    error = models.TextField(blank=True)
    batch = models.OneToOneField(EducationSync, on_delete=models.PROTECT, null=True, blank=True)

    class Meta:
        ordering = ['-created_at', '-pk']


class AnnualEducationAuthorization(models.Model):
    """Official authorization is evidence of potential, not effective annual offer."""
    center = models.ForeignKey(Center, on_delete=models.CASCADE, related_name='education_authorizations')
    year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT)
    option = models.ForeignKey(EducationOption, on_delete=models.PROTECT)
    source = models.ForeignKey(DataSource, on_delete=models.PROTECT)
    official_label = models.CharField(max_length=200)
    plan = models.CharField(max_length=100, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['option__level__code', 'option__name']
        constraints = [models.UniqueConstraint(fields=['center','year','option'], name='authorization_center_year_option_unique')]
        verbose_name = 'ensinanza autorizada'
        verbose_name_plural = 'ensinanzas autorizadas'


class StaffingCatalog(models.Model):
    """Documented posts, not staff identities, vacancies or actual staffing."""
    center = models.ForeignKey(Center, on_delete=models.CASCADE, related_name='staffing_catalogs')
    year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT)
    source = models.ForeignKey(DataSource, on_delete=models.PROTECT)
    complete = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['center','year'], name='staffing_center_year_unique')]
        verbose_name = 'catálogo de postos docentes'
        verbose_name_plural = 'catálogos de postos docentes'


class StaffingPosition(models.Model):
    catalog = models.ForeignKey(StaffingCatalog, on_delete=models.CASCADE, related_name='positions')
    category_code = models.CharField(max_length=40)
    category_name = models.CharField(max_length=200)
    specialty = models.ForeignKey(TeachingSpecialty, on_delete=models.PROTECT, null=True, blank=True)
    count = models.PositiveIntegerField(validators=[MaxValueValidator(10000)])

    class Meta:
        ordering = ['category_code']
        constraints = [models.UniqueConstraint(fields=['catalog','category_code'], name='staffing_position_category_unique')]
        verbose_name = 'posto docente catalogado'
        verbose_name_plural = 'postos docentes catalogados'
