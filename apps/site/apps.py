from django.apps import AppConfig


class SiteConfig(AppConfig):
    """The public frame every page shares: the interface copy, SEO, the sitemap and the template context.

    It reads the domain apps' selectors; the domain apps read only its copy (`content`) and render
    through its frame (`pages`), never the other way around.
    """

    name = "apps.site"
    label = "site"
    verbose_name = "Public site"
