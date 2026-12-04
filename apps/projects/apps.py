from django.apps import AppConfig


class ProjectsConfig(AppConfig):
    name = "apps.projects"
    label = "projects"
    verbose_name = "Projects"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self) -> None:
        from apps.core.cache import invalidate_on_change

        from . import signals
        from .models import Project

        invalidate_on_change(*self.get_models(), m2m=(Project.skills.through,))
        signals.connect()
