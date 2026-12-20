from django.db import migrations, models
import django.db.models.deletion
import django.core.validators


class Migration(migrations.Migration):
    dependencies = [('directory','0011_education_sync_job')]
    operations = [
        migrations.AddField(model_name='educationoption', name='kind', field=models.CharField(blank=True,max_length=24,verbose_name='tipo de opción')),
        migrations.AddField(model_name='educationoption', name='stage', field=models.CharField(blank=True,max_length=24,verbose_name='grao ou ciclo')),
        migrations.CreateModel(name='AnnualEducationAuthorization',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('official_label',models.CharField(max_length=200)),
            ('plan',models.CharField(blank=True,max_length=100)),
            ('updated_at',models.DateTimeField(auto_now=True)),
            ('center',models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name='education_authorizations',to='directory.center')),
            ('year',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='directory.academicyear')),
            ('option',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='directory.educationoption')),
            ('source',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='directory.datasource')),
        ],options={'ordering':['option__level__code','option__name'],'verbose_name':'ensinanza autorizada','verbose_name_plural':'ensinanzas autorizadas','constraints':[models.UniqueConstraint(fields=('center','year','option'),name='authorization_center_year_option_unique')]}),
        migrations.CreateModel(name='StaffingCatalog',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('complete',models.BooleanField(default=False)),
            ('updated_at',models.DateTimeField(auto_now=True)),
            ('center',models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name='staffing_catalogs',to='directory.center')),
            ('year',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='directory.academicyear')),
            ('source',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='directory.datasource')),
        ],options={'verbose_name':'catálogo de postos docentes','verbose_name_plural':'catálogos de postos docentes','constraints':[models.UniqueConstraint(fields=('center','year'),name='staffing_center_year_unique')]}),
        migrations.CreateModel(name='StaffingPosition',fields=[
            ('id',models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name='ID')),
            ('category_code',models.CharField(max_length=40)),
            ('category_name',models.CharField(max_length=200)),
            ('count',models.PositiveIntegerField(validators=[django.core.validators.MaxValueValidator(10000)])),
            ('catalog',models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name='positions',to='directory.staffingcatalog')),
            ('specialty',models.ForeignKey(blank=True,null=True,on_delete=django.db.models.deletion.PROTECT,to='directory.teachingspecialty')),
        ],options={'ordering':['category_code'],'verbose_name':'posto docente catalogado','verbose_name_plural':'postos docentes catalogados','constraints':[models.UniqueConstraint(fields=('catalog','category_code'),name='staffing_position_category_unique')]}),
    ]
