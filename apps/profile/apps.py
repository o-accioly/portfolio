from django.apps import AppConfig


class ProfileConfig(AppConfig):
    name = "apps.profile"
    label = "profile"
    verbose_name = "Autor e trajetória"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self) -> None:
        from apps.core.cache import invalidate_on_change

        invalidate_on_change(*self.get_models())
