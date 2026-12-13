from django.db import migrations, models
from django.contrib.gis.db import models as gis_models
from django.core.validators import RegexValidator, MinValueValidator, MaxValueValidator
from django.db.models import Q
from django.utils import timezone

class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = [
        migrations.CreateModel(name='Province', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('code', models.CharField('código', max_length=40, unique=True)),
            ('name', models.CharField('nome', max_length=200)),
        ], options={'ordering': ['name'], 'verbose_name': 'provincia', 'verbose_name_plural': 'provincias'}),
        migrations.CreateModel(name='Municipality', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('province', models.ForeignKey('directory.province', on_delete=models.PROTECT, related_name='municipalities', verbose_name='provincia')),
            ('code', models.CharField('código INE', max_length=5, blank=True, null=True, unique=True, validators=[RegexValidator('^\\d{5}$')])),
            ('name', models.CharField('nome', max_length=150)),
        ], options={'ordering': ['name'], 'verbose_name': 'concello', 'verbose_name_plural': 'concellos', 'constraints': [models.UniqueConstraint(fields=['province', 'name'], name='municipality_province_name_unique')]}),
        migrations.CreateModel(name='CenterType', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('code', models.CharField('código', max_length=40, unique=True)),
            ('name', models.CharField('nome', max_length=200)),
        ], options={'ordering': ['name'], 'verbose_name': 'tipo de centro', 'verbose_name_plural': 'tipos de centro'}),
        migrations.CreateModel(name='Ownership', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('code', models.CharField('código', max_length=40, unique=True)),
            ('name', models.CharField('nome', max_length=200)),
        ], options={'ordering': ['name'], 'verbose_name': 'titularidade', 'verbose_name_plural': 'titularidades'}),
        migrations.CreateModel(name='EducationLevel', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('code', models.CharField('código', max_length=40, unique=True)),
            ('name', models.CharField('nome', max_length=200)),
            ('name_es', models.CharField('nome en castelán', max_length=200, blank=True)),
        ], options={'ordering': ['name'], 'verbose_name': 'ensinanza', 'verbose_name_plural': 'ensinanzas'}),
        migrations.CreateModel(name='DataSource', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('name', models.CharField('nome', max_length=200, unique=True)),
            ('url', models.URLField('ligazón', blank=True, max_length=500)),
            ('notes', models.TextField('notas internas', blank=True)),
        ], options={'verbose_name': 'fonte', 'verbose_name_plural': 'fontes'}),
        migrations.CreateModel(name='AcademicYear', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('start_year', models.PositiveSmallIntegerField('ano de inicio', unique=True, validators=[MinValueValidator(1900), MaxValueValidator(2200)])),
            ('is_current', models.BooleanField('curso actual', default=False)),
        ], options={'ordering': ['-start_year'], 'constraints': [models.UniqueConstraint(fields=['is_current'], condition=Q(is_current=True), name='one_current_academic_year')], 'verbose_name': 'curso académico', 'verbose_name_plural': 'cursos académicos'}),
        migrations.CreateModel(name='Center', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('code', models.CharField('código oficial', max_length=8, unique=True, validators=[RegexValidator('^\\d{8}$', 'O código debe conter oito díxitos.')])),
            ('name', models.CharField('nome', max_length=250)),
            ('short_name', models.CharField('nome abreviado', max_length=150, blank=True)),
            ('center_type', models.ForeignKey('directory.centertype', on_delete=models.PROTECT, null=True, blank=True, verbose_name='tipo de centro')),
            ('ownership', models.ForeignKey('directory.ownership', on_delete=models.PROTECT, null=True, blank=True, verbose_name='titularidade')),
            ('municipality', models.ForeignKey('directory.municipality', on_delete=models.PROTECT, related_name='centers', verbose_name='concello')),
            ('locality', models.CharField('localidade', max_length=150, blank=True)),
            ('address', models.CharField('enderezo', max_length=300, blank=True)),
            ('postal_code', models.CharField('código postal', max_length=5, blank=True, validators=[RegexValidator('^\\d{5}$')])),
            ('phone', models.CharField('teléfono', max_length=80, blank=True)),
            ('email', models.EmailField('correo electrónico', blank=True)),
            ('website', models.URLField('web', max_length=500, blank=True)),
            ('location', gis_models.PointField('localización', srid=4326, geography=True, null=True, blank=True)),
            ('active', models.BooleanField('activo', default=True)),
            ('public_notes', models.TextField('observacións públicas', blank=True)),
            ('private_notes', models.TextField('observacións internas', blank=True)),
            ('source', models.ForeignKey('directory.datasource', on_delete=models.SET_NULL, null=True, blank=True, verbose_name='fonte')),
            ('verified_at', models.DateTimeField('última comprobación', null=True, blank=True)),
            ('updated_at', models.DateTimeField(auto_now=True)),
            ('legacy_data', models.JSONField(default=dict, blank=True, editable=False)),
        ], options={'ordering': ['name', 'code'], 'verbose_name': 'centro educativo', 'verbose_name_plural': 'centros educativos'}),
        migrations.CreateModel(name='CenterEducation', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('center', models.ForeignKey('directory.center', on_delete=models.CASCADE, related_name='education')),
            ('level', models.ForeignKey('directory.educationlevel', on_delete=models.PROTECT, verbose_name='ensinanza')),
            ('details', models.JSONField('detalles (JSON)', default=dict, blank=True)),
        ], options={'constraints': [models.UniqueConstraint(fields=['center', 'level'], name='center_education_unique')], 'verbose_name': 'oferta educativa', 'verbose_name_plural': 'oferta educativa'}),
        migrations.CreateModel(name='Feature', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('code', models.SlugField('identificador', max_length=60, unique=True)),
            ('name', models.CharField('nome', max_length=150)),
            ('name_es', models.CharField('nome en castelán', max_length=150, blank=True)),
            ('description', models.TextField('descrición', blank=True)),
            ('group', models.CharField('grupo', max_length=100, blank=True)),
            ('kind', models.CharField('tipo de valor', max_length=10, choices=[('boolean', 'Si / Non'), ('text', 'Texto'), ('number', 'Número'), ('choice', 'Selección')], default='boolean')),
            ('choices', models.JSONField('opcións (lista JSON de textos)', default=list, blank=True)),
            ('per_year', models.BooleanField('por curso académico', default=True)),
            ('public', models.BooleanField('pública', default=True)),
            ('filterable', models.BooleanField('dispoñible como filtro', default=True)),
            ('show_on_card', models.BooleanField('visible na ficha', default=True)),
            ('order', models.PositiveIntegerField('orde', default=100)),
        ], options={'ordering': ['order', 'name', 'code'], 'verbose_name': 'característica', 'verbose_name_plural': 'características'}),
        migrations.CreateModel(name='CenterFeature', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('center', models.ForeignKey('directory.center', on_delete=models.CASCADE, related_name='features')),
            ('feature', models.ForeignKey('directory.feature', on_delete=models.PROTECT, related_name='values', verbose_name='característica')),
            ('year', models.ForeignKey('directory.academicyear', on_delete=models.PROTECT, null=True, blank=True, verbose_name='curso')),
            ('value', models.JSONField('valor')),
            ('source', models.ForeignKey('directory.datasource', on_delete=models.SET_NULL, null=True, blank=True, verbose_name='fonte')),
            ('updated_at', models.DateTimeField(auto_now=True)),
        ], options={'constraints': [models.UniqueConstraint(fields=['center', 'feature', 'year'], nulls_distinct=False, name='center_feature_year_unique')], 'verbose_name': 'valor de característica', 'verbose_name_plural': 'valores de características'}),
        migrations.CreateModel(name='ImportRun', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('created_at', models.DateTimeField(default=timezone.now)),
            ('source', models.ForeignKey('directory.datasource', on_delete=models.SET_NULL, null=True, blank=True)),
            ('kind', models.CharField(max_length=40)),
            ('filename', models.CharField(max_length=250, blank=True)),
            ('checksum', models.CharField(max_length=64, blank=True)),
            ('summary', models.JSONField(default=dict)),
        ], options={'ordering': ['-created_at'], 'verbose_name': 'importación', 'verbose_name_plural': 'importacións'}),
    ]
