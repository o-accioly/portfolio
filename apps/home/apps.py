from django.apps import AppConfig


class HomeConfig(AppConfig):
    """The public pages: home, the author, the stack, the 404 and the machine-readable files."""

    name = "apps.home"
    label = "home"
    verbose_name = "Pages"
    default_auto_field = "django.db.models.BigAutoField"
