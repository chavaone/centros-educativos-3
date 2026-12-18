from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [('directory', '0002_management')]
    operations = [migrations.AddField(model_name='directorysync', name='applied_selection', field=models.JSONField(blank=True, default=None, null=True))]
