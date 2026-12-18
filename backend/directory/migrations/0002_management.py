from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [('directory', '0001_initial')]
    operations = [
        migrations.AddField(model_name='center', name='locked_fields', field=models.JSONField('campos protexidos', default=list, blank=True)),
        migrations.CreateModel(name='CenterChange', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('center_code', models.CharField(db_index=True, max_length=8)),
            ('created_at', models.DateTimeField(auto_now_add=True)),
            ('actor', models.CharField(max_length=150)),
            ('entity', models.CharField(max_length=40)),
            ('operation', models.CharField(max_length=10)),
            ('changes', models.JSONField(default=dict)),
        ], options={'ordering': ['-created_at', '-pk'], 'verbose_name': 'cambio de centro', 'verbose_name_plural': 'historial de centros'}),
        migrations.CreateModel(name='DirectorySync', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('created_at', models.DateTimeField(auto_now_add=True)),
            ('created_by', models.CharField(max_length=150)),
            ('applied_at', models.DateTimeField(blank=True, null=True)),
            ('applied_by', models.CharField(blank=True, max_length=150)),
            ('checksum', models.CharField(max_length=64)),
            ('rows', models.JSONField(default=list)),
            ('plan', models.JSONField(default=dict)),
        ], options={'ordering': ['-created_at', '-pk'], 'verbose_name': 'sincronización do directorio', 'verbose_name_plural': 'sincronizacións do directorio'}),
    ]
