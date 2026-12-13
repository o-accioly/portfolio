"""URL configuration.

Pages live under a language prefix (`/pt-br/`, `/en/`, `/es/`); a request for `/` is redirected by
`LocaleMiddleware` to the language the browser asks for. Machine files, the admin, the APIs and the
PWA files stay at the root, in one language.
"""

from django.conf import settings
from django.conf.urls.i18n import i18n_patterns
from django.contrib import admin
from django.contrib.sitemaps.views import sitemap
from django.urls import include, path, re_path

from apps.core import views as core_views
from apps.home import views
from apps.home.github_calendar import calendar_image
from apps.site.sitemaps import PortfolioSitemap

urlpatterns = [
    path("github/contributions.svg", calendar_image, name="github-calendar"),
    path("health/", core_views.health, name="health"),
    path("sitemap.xml", sitemap, {"sitemaps": {"pages": PortfolioSitemap}}, name="sitemap"),
    path("robots.txt", views.robots, name="robots"),
    path("llms.txt", views.llms_txt, name="llms"),
    path("llms-full.txt", views.llms_full_txt, name="llms-full"),
    path(settings.ADMIN_URL, admin.site.urls),
    re_path(r"^admin/(?P<path>.*)$", core_views.admin_honeypot),
    path("", include("apps.pwa.urls")),
    path("api/consent/", include("apps.consent.urls")),
    path("api/analytics/", include("apps.analytics.urls")),
    path("", include("apps.presence.urls")),
    # The staff console: its own sign-in, roles and audit trail, in pt-BR, never cached or indexed.
    path("backstage/", include("apps.backstage.urls")),
]

if settings.DEBUG:
    from django.conf.urls.static import static

    # Share-card sources for scripts/og_images.py; never served in production.
    from apps.site import og

    urlpatterns += [path("og/<str:key>/", og.card, name="og-card")]
    # Uploaded screens; in production the `media` service (nginx) serves them.
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

urlpatterns += i18n_patterns(
    path("", include("apps.legal.urls")),
    path("", include("apps.projects.urls")),
    path("", include("apps.home.urls")),
    prefix_default_language=True,
)

handler404 = "apps.home.views.not_found"
