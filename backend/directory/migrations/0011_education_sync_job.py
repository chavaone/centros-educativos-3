from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('directory', '0010_protect_annual_offer')]

    operations = [
        migrations.CreateModel(
            name='EducationSyncJob',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_by', models.CharField(max_length=150)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('started_at', models.DateTimeField(blank=True, null=True)),
                ('finished_at', models.DateTimeField(blank=True, null=True)),
                ('status', models.CharField(choices=[('queued', 'En cola'), ('running', 'En execución'), ('done', 'Rematada'), ('failed', 'Con erros')], db_index=True, default='queued', max_length=10)),
                ('mode', models.CharField(max_length=10)),
                ('targets', models.JSONField(blank=True, default=list)),
                ('completed', models.PositiveIntegerField(default=0)),
                ('total', models.PositiveIntegerField(default=0)),
                ('error', models.TextField(blank=True)),
                ('batch', models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to='directory.educationsync')),
                ('year', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='directory.academicyear')),
            ],
            options={'ordering': ['-created_at', '-pk']},
        ),
    ]
