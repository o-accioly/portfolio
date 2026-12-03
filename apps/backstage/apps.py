from django.apps import AppConfig


class BackstageConfig(AppConfig):
    name = "apps.backstage"
    label = "backstage"
    verbose_name = "Backstage"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self) -> None:
        from . import checks  # noqa: F401  (registers the system checks)
