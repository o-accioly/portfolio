"""Production behind Traefik (Dokploy): HTTPS only, secure cookies, HSTS and no defaults for secrets."""

from urllib.parse import urlparse

from django.utils.csp import CSP

from .base import *
from .base import SECURE_CSP, SITE_URL, env

DEBUG = False
SECRET_KEY = env.str("DJANGO_SECRET_KEY")
BACKSTAGE_TOTP_KEYS = env.list("BACKSTAGE_TOTP_KEYS")
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS")
CSRF_TRUSTED_ORIGINS = env.list("DJANGO_CSRF_TRUSTED_ORIGINS")

SECURE_SSL_REDIRECT = env.bool("DJANGO_SECURE_SSL_REDIRECT", default=True)
# The container health check calls these over plain HTTP from inside the network.
SECURE_REDIRECT_EXEMPT = [r"^health/$"]
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
LANGUAGE_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = env.int("DJANGO_HSTS_SECONDS", default=31536000)
# The site lives on the company's root domain, next to other services on subdomains: forcing HTTPS
# on every subdomain for a year is a separate decision, off unless asked for.
SECURE_HSTS_INCLUDE_SUBDOMAINS = env.bool("DJANGO_HSTS_INCLUDE_SUBDOMAINS", default=False)
SECURE_HSTS_PRELOAD = env.bool("DJANGO_HSTS_PRELOAD", default=False)
# Both are deliberate (see above) and turned on through the environment when decided; silenced so
# `check --deploy --fail-level WARNING` in CI stays a real gate for everything else.
SILENCED_SYSTEM_CHECKS = [
    *([] if SECURE_HSTS_INCLUDE_SUBDOMAINS else ["security.W005"]),
    *([] if SECURE_HSTS_PRELOAD else ["security.W021"]),
]

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "json": {"format": '{"time":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","message":"%(message)s"}'}
    },
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "json"}},
    "root": {"handlers": ["console"], "level": env.str("DJANGO_LOG_LEVEL", default="INFO")},
    "loggers": {"django.request": {"level": "ERROR"}, "django.security.DisallowedHost": {"level": "CRITICAL"}},
}

# Older Safari (< 15.4) does not count wss: as 'self' in connect-src: name the site's own socket origin.
SECURE_CSP = {**SECURE_CSP, "connect-src": [CSP.SELF, f"wss://{urlparse(SITE_URL).netloc}"]}
