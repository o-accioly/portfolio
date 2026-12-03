from django.apps import AppConfig


class SkillsConfig(AppConfig):
    name = "apps.skills"
    label = "skills"
    verbose_name = "Technologies"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self) -> None:
        from apps.core.cache import invalidate_on_change

        invalidate_on_change(*self.get_models())
