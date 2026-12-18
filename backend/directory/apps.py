from django.apps import AppConfig
class DirectoryConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'directory'
    verbose_name = 'Directorio educativo'

    def ready(self):
        from . import audit  # noqa: F401
