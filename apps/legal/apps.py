from django.apps import AppConfig


class LegalConfig(AppConfig):
    name = "apps.legal"
    label = "legal"
    verbose_name = "Legal documents"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self) -> None:
        from apps.core.cache import invalidate_on_change

        invalidate_on_change(*self.get_models())
