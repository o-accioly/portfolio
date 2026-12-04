"""Settings shared by every environment.

Twelve-factor: every value that changes between machines comes from the environment (see
`.env.example`), read with django-environ. Security switches default to the safe value here and
are tightened further in `production.py`; `development.py` and `testing.py` only relax them.
"""

from __future__ import annotations

from pathlib import Path

import environ
from django.utils.csp import CSP

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
environ.Env.read_env(BASE_DIR / ".env", overwrite=False)

# --- Core ------------------------------------------------------------------------------

DEBUG = env.bool("DJANGO_DEBUG", default=False)
SECRET_KEY = env.str("DJANGO_SECRET_KEY", default="")
# Old keys still accepted for sessions and signatures while a new SECRET_KEY rolls out.
SECRET_KEY_FALLBACKS = env.list("DJANGO_SECRET_KEY_FALLBACKS", default=[])
# Keys that encrypt the backstage TOTP secrets: first = current, the rest only decrypt (rotation).
# Separate from SECRET_KEY, so rotating one never resets the other (see README, "Backstage").
BACKSTAGE_TOTP_KEYS = env.list("BACKSTAGE_TOTP_KEYS", default=[])
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1", "[::1]"])
CSRF_TRUSTED_ORIGINS = env.list("DJANGO_CSRF_TRUSTED_ORIGINS", default=[])

# Public origin, used for canonical, hreflang and sitemap URLs.
SITE_URL = env.str("SITE_URL", default="http://localhost:8000").rstrip("/")
# Optional public e-mail shown in the contact section and in the privacy policy.
CONTACT_EMAIL = env.str("CONTACT_EMAIL", default="")
# Search-console ownership tags (`<meta name=... content=...>`), only the ones that are set.
SEARCH_VERIFICATION = {
    name: value
    for name, value in {
        "google-site-verification": env.str("GOOGLE_SITE_VERIFICATION", default=""),
        "msvalidate.01": env.str("BING_SITE_VERIFICATION", default=""),
    }.items()
    if value
}
# Optional link to this site's public repository, shown in the footer.
REPO_URL = env.str("REPO_URL", default="")
# The admin never lives at the guessable /admin/ (that path is a honeypot that always 404s).
ADMIN_URL = env.str("DJANGO_ADMIN_URL", default="painel/").strip("/") + "/"

INSTALLED_APPS = [
    # modeltranslation patches the admin, so it loads before it; jazzmin replaces its templates.
    "modeltranslation",
    "jazzmin",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.sitemaps",
    "channels",
    "django_tailwind_cli",
    "apps.core",
    "apps.skills",
    "apps.profile",
    "apps.projects",
    "apps.site",
    "apps.home",
    "apps.legal",
    "apps.consent",
    "apps.analytics",
    "apps.presence",
    "apps.pwa",
    "apps.backstage",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "apps.core.middleware.AdminContentSecurityPolicyMiddleware",
    "django_permissions_policy.PermissionsPolicyMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.middleware.gzip.GZipMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    # LocaleMiddleware that leaves the console's 404s alone (see apps/backstage/middleware.py).
    "apps.backstage.middleware.ConsoleAwareLocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.analytics.middleware.PageViewMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        # Templates live at the project root, one folder per app, apart from the Python code.
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.template.context_processors.i18n",
                "django.template.context_processors.csp",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.site.context_processors.site",
                "apps.consent.context_processors.consent",
            ],
        },
    },
]

# --- Database --------------------------------------------------------------------------
# Postgres with psycopg 3 and Django's native connection pool (so CONN_MAX_AGE stays 0: the
# pool owns the connections). Pages are served from cache, so requests are not wrapped in a
# transaction: a cached page never borrows a connection. Writes open `transaction.atomic()`.

DATABASES = {
    "default": {
        **env.db("DATABASE_URL", default="postgres://portfolio:portfolio@127.0.0.1:5442/portfolio"),
        "ATOMIC_REQUESTS": False,
        "CONN_MAX_AGE": 0,
        "OPTIONS": {
            "pool": {
                "min_size": env.int("DB_POOL_MIN", default=1),
                "max_size": env.int("DB_POOL_MAX", default=8),
                "timeout": 10,
            },
        },
    }
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Cache, sessions and channels (Redis) -----------------------------------------------
# One Redis, one logical database per concern, so flushing the page cache never drops a
# session or a live cursor.

REDIS_URL = env.str("REDIS_URL", default="redis://127.0.0.1:6382").rstrip("/")

CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": f"{REDIS_URL}/1",
        "KEY_PREFIX": "site",
        "TIMEOUT": 60 * 60,
        "OPTIONS": {
            "CLIENT_CLASS": "django_redis.client.DefaultClient",
            # Pages and fragments are big strings: compress them in Redis.
            "COMPRESSOR": "django_redis.compressors.zlib.ZlibCompressor",
            # A cache outage degrades to a slower page, never to an error page.
            "IGNORE_EXCEPTIONS": True,
        },
    },
    "sessions": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": f"{REDIS_URL}/2",
        "KEY_PREFIX": "portfolio-session",
        "OPTIONS": {"CLIENT_CLASS": "django_redis.client.DefaultClient"},
    },
    # Login throttling of the backstage. Unlike the page cache it does NOT ignore errors: with Redis
    # down the login answers "unavailable" instead of letting unlimited guesses through.
    "security": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": f"{REDIS_URL}/4",
        "KEY_PREFIX": "portfolio-security",
        "OPTIONS": {"CLIENT_CLASS": "django_redis.client.DefaultClient"},
    },
}
DJANGO_REDIS_LOG_IGNORED_EXCEPTIONS = True

# Only the admin logs in: cached_db keeps the session in Redis and survives a Redis restart.
SESSION_ENGINE = "django.contrib.sessions.backends.cached_db"
SESSION_CACHE_ALIAS = "sessions"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 60 * 60 * 8

# channels-redis waits for messages with a blocking BRPOP of 5 s, and redis-py 8 gives every socket a
# 5 s read timeout by default: left alone, each idle WebSocket died after 5 s without its cleanup, and
# every reconnect counted one more person on the page. The read timeout must outlast the BRPOP.
CHANNEL_LAYER_SOCKET_TIMEOUT = 15
CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {
            "hosts": [{"address": f"{REDIS_URL}/3", "socket_timeout": CHANNEL_LAYER_SOCKET_TIMEOUT}],
            "capacity": 500,
            "expiry": 10,
        },
    }
}

# --- Auth ------------------------------------------------------------------------------

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.ScryptPasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]

# --- Languages -------------------------------------------------------------------------
# English is the source and default language; copy is translated to Portuguese and Spanish.
# `LocaleMiddleware`
# picks the language from the URL prefix, then from the browser's Accept-Language header;
# a browser that asks for none of the three gets English.

LANGUAGE_CODE = "en"
LANGUAGES = [
    ("en", "English"),
    ("pt-br", "Português"),
    ("es", "Español"),
]
USE_I18N = True
USE_TZ = True
TIME_ZONE = "America/Sao_Paulo"

# Translated model fields (`title_en`, `title_pt_br`, `title_es`). English is the source and the
# fallback, so a field left blank in one language never renders empty.
MODELTRANSLATION_DEFAULT_LANGUAGE = "en"
MODELTRANSLATION_FALLBACK_LANGUAGES = {"default": ("en", "pt-br")}

# --- Static files ----------------------------------------------------------------------
# WhiteNoise serves hashed files with a year of cache and precompressed .br/.gz copies.

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
WHITENOISE_MAX_AGE = 60 * 60 * 24 * 365

# --- Uploaded media -----------------------------------------------------------------------
# Screens uploaded in the backstage. Written only by `apps.projects.uploads` (re-encoded or
# magic-byte-checked, random names). In production the `media` service (nginx) serves this folder
# read-only from a shared volume at /media/; Django never serves it outside DEBUG.
MEDIA_ROOT = Path(env.str("MEDIA_ROOT", default="") or BASE_DIR / "media")
MEDIA_URL = "/media/"
FILE_UPLOAD_PERMISSIONS = 0o644
FILE_UPLOAD_DIRECTORY_PERMISSIONS = 0o755
# Videos may reach 25 MB (see apps.projects.uploads); nothing else in a request is that large.
DATA_UPLOAD_MAX_MEMORY_SIZE = 2_621_440
DATA_UPLOAD_MAX_NUMBER_FIELDS = 2000
# Recordings are already compressed; compressing them again only costs build time.
WHITENOISE_SKIP_COMPRESS_EXTENSIONS = ["jpg", "jpeg", "png", "gif", "webp", "avif", "woff2", "mp4", "webm", "zip"]

# Tailwind v4 through the standalone CLI: no Node in the project.
TAILWIND_CLI_VERSION = "4.3.5"
# Two stylesheets: the public site, and the backstage (the site plus the console's layer).
TAILWIND_CLI_CSS_MAP = [("theme/app.css", "css/app.css"), ("theme/backstage.css", "css/backstage.css")]

# --- Security --------------------------------------------------------------------------

SECURE_PROXY_SSL_HEADER: tuple[str, str] | None = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_SAMESITE = "Lax"
LANGUAGE_COOKIE_SAMESITE = "Lax"

# Content Security Policy, native to Django 6. Scripts need the per-request nonce; inline style
# *attributes* stay allowed because CSS values (`--pan`, widths) are computed on the server.
SECURE_CSP = {
    "default-src": [CSP.SELF],
    "script-src": [CSP.SELF, CSP.NONCE],
    "style-src": [CSP.SELF, CSP.NONCE],
    "style-src-attr": [CSP.UNSAFE_INLINE],
    "img-src": [CSP.SELF, "data:"],
    "media-src": [CSP.SELF],
    "font-src": [CSP.SELF],
    "connect-src": [CSP.SELF],
    "manifest-src": [CSP.SELF],
    "worker-src": [CSP.SELF],
    "frame-ancestors": [CSP.NONE],
    "object-src": [CSP.NONE],
    "base-uri": [CSP.SELF],
    "form-action": [CSP.SELF],
}

# Every powerful browser API is off; the site needs none of them.
PERMISSIONS_POLICY: dict[str, list[str]] = {
    feature: []
    for feature in (
        "accelerometer",
        "autoplay",
        "camera",
        "display-capture",
        "encrypted-media",
        "geolocation",
        "gyroscope",
        "magnetometer",
        "microphone",
        "midi",
        "payment",
        "usb",
        "browsing-topics",
    )
}

# --- Backstage (staff console at /backstage/) ------------------------------------------------
# Every member confirms a TOTP code at sign-in; only the test settings may turn it off, and they don't.
BACKSTAGE_REQUIRE_2FA = env.bool("BACKSTAGE_REQUIRE_2FA", default=True)
# A console session unused for this long is signed out on the next request.
BACKSTAGE_IDLE_SECONDS = env.int("BACKSTAGE_IDLE_SECONDS", default=2 * 60 * 60)
# Failed sign-ins allowed per username and IP in the window before the pair is locked out.
BACKSTAGE_LOGIN_ATTEMPTS = env.int("BACKSTAGE_LOGIN_ATTEMPTS", default=5)
BACKSTAGE_LOCKOUT_SECONDS = env.int("BACKSTAGE_LOCKOUT_SECONDS", default=15 * 60)

# --- Compliance and analytics ------------------------------------------------------------
# Bump the version when the cookie policy changes: everyone is asked again.
CONSENT_POLICY_VERSION = env.str("CONSENT_POLICY_VERSION", default="2026-12-03")
# Ask again after this many days, even without a policy change (LGPD: consent is renewable).
CONSENT_MAX_AGE_DAYS = env.int("CONSENT_MAX_AGE_DAYS", default=180)
# Raw analytics rows older than this are deleted; daily aggregates are kept.
ANALYTICS_RETENTION_DAYS = env.int("ANALYTICS_RETENTION_DAYS", default=395)

# --- Admin (Jazzmin) -----------------------------------------------------------------------

JAZZMIN_SETTINGS = {
    "site_title": "oAccioly Faz",
    "site_header": "Portfolio",
    "site_brand": "oAccioly Faz",
    "site_logo": "brand/mark.svg",
    "login_logo": "brand/mark.svg",
    "site_icon": "brand/favicon.svg",
    "welcome_sign": "Portfolio admin",
    "copyright": "OACCIOLY FAZ LTDA",
    "search_model": ["projects.Project", "skills.Skill"],
    "topmenu_links": [
        {"name": "View site", "url": "/", "new_window": True},
        {"model": "analytics.DailyStat"},
    ],
    "show_sidebar": True,
    "navigation_expanded": True,
    "order_with_respect_to": [
        "projects",
        "projects.Project",
        "projects.ProjectScreen",
        "projects.ScreenAsset",
        "projects.TranscodeJob",
        "projects.SlugRedirect",
        "projects.LayerKind",
        "skills",
        "skills.SkillGroup",
        "skills.Skill",
        "profile",
        "legal",
        "consent",
        "analytics",
        "auth",
        "auth.User",
        "auth.Group",
        "backstage",
        "backstage.Role",
        "backstage.Membership",
        "backstage.AuditLog",
        "admin",
    ],
    "icons": {
        "auth": "fas fa-users-cog",
        "auth.user": "fas fa-user",
        "auth.Group": "fas fa-users",
        "projects.Project": "fas fa-sliders-h",
        "skills.Skill": "fas fa-microchip",
        "skills.SkillGroup": "fas fa-layer-group",
        "projects.LayerKind": "fas fa-server",
        "profile.Profile": "fas fa-id-badge",
        "profile.CareerTrack": "fas fa-road",
        "legal.LegalDocument": "fas fa-file-contract",
        "consent.ConsentRecord": "fas fa-user-check",
        "analytics.PageView": "fas fa-eye",
        "analytics.DailyStat": "fas fa-chart-line",
        "projects": "fas fa-folder-open",
        "projects.ProjectScreen": "fas fa-desktop",
        "projects.ScreenAsset": "fas fa-photo-video",
        "projects.TranscodeJob": "fas fa-film",
        "projects.SlugRedirect": "fas fa-directions",
        "skills": "fas fa-sliders-h",
        "profile": "fas fa-user-tie",
        "legal": "fas fa-balance-scale",
        "consent": "fas fa-cookie-bite",
        "analytics": "fas fa-chart-bar",
        "backstage": "fas fa-user-shield",
        "backstage.Role": "fas fa-key",
        "backstage.Membership": "fas fa-id-card",
        "backstage.AuditLog": "fas fa-clipboard-list",
        "admin": "fas fa-history",
        "admin.LogEntry": "fas fa-history",
    },
    "default_icon_parents": "fas fa-folder",
    "default_icon_children": "fas fa-circle",
    "related_modal_active": True,
    "changeform_format": "horizontal_tabs",
    "changeform_format_overrides": {"auth.user": "collapsible", "auth.group": "vertical_tabs"},
    "language_chooser": False,
    "show_ui_builder": False,
    "custom_css": "admin-extra/admin.css",
}
JAZZMIN_UI_TWEAKS = {
    "theme": "flatly",
    "default_theme_mode": "auto",
    "navbar": "navbar-dark",
    "sidebar": "sidebar-dark-warning",
    "accent": "accent-warning",
    "brand_colour": "navbar-dark",
    "sidebar_nav_flat_style": True,
    "sidebar_nav_child_indent": True,
    "button_classes": {
        "primary": "btn-primary",
        "secondary": "btn-outline-secondary",
        "info": "btn-info",
        "warning": "btn-warning",
        "danger": "btn-danger",
        "success": "btn-success",
    },
}

# --- Logging ---------------------------------------------------------------------------

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": env.str("DJANGO_LOG_LEVEL", default="INFO")},
    "loggers": {
        "django.request": {"level": "ERROR"},
        "django.channels.server": {"level": "WARNING"},
    },
}

# --- Error tracking (optional) ---------------------------------------------------------

SENTRY_DSN = env.str("SENTRY_DSN", default="")
if SENTRY_DSN:  # pragma: no cover - needs a DSN
    import sentry_sdk

    from apps.core.version import APP_VERSION

    sentry_sdk.init(
        dsn=SENTRY_DSN,
        release=f"portfolio@{APP_VERSION}",
        environment=env.str("SENTRY_ENVIRONMENT", default="production"),
        # Sentry 3 sends no personal data by default; request bodies are never attached.
        max_request_body_size="never",
        traces_sample_rate=env.float("SENTRY_TRACES_SAMPLE_RATE", default=0.0),
    )
