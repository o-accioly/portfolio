from django.apps import AppConfig


class HomeConfig(AppConfig):
    """The public pages: home, the author, the stack, plus SEO, sitemap and the page copy."""

    name = "apps.home"
    label = "home"
    verbose_name = "Páginas"
    default_auto_field = "django.db.models.BigAutoField"
