from django.apps import AppConfig


class PresenceConfig(AppConfig):
    name = "apps.presence"
    label = "presence"
    verbose_name = "Presença ao vivo"
    default_auto_field = "django.db.models.BigAutoField"
