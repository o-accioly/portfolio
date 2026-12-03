from django.apps import AppConfig


class PresenceConfig(AppConfig):
    name = "apps.presence"
    label = "presence"
    verbose_name = "Live presence"
    default_auto_field = "django.db.models.BigAutoField"
