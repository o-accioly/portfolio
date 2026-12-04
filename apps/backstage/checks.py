"""System checks of the backstage: the TOTP key ring must be sound before the site starts.

The container runs `manage.py check --deploy` before the server, so an error here stops a
production start instead of letting the console fail at the first sign-in. Messages never quote a
key.
"""

from __future__ import annotations

from django.conf import settings
from django.core.checks import Error, Tags, register

from config.dev_keys import DEV_TOTP_KEY

from . import keys


@register(Tags.security)
def check_totp_keys(app_configs=None, **kwargs) -> list[Error]:
    raw = getattr(settings, "BACKSTAGE_TOTP_KEYS", None)
    if isinstance(raw, str):
        raw = raw.split(",")
    values = [str(key) for key in raw or ()]
    forbidden = [settings.SECRET_KEY, *getattr(settings, "SECRET_KEY_FALLBACKS", [])]
    hint = "Generate each key with Python's secrets.token_urlsafe(32)."
    return [
        Error(problem, hint=hint, id="backstage.E001") for problem in keys.key_problems(values, forbidden=forbidden)
    ]


@register(Tags.security, deploy=True)
def check_totp_keys_deploy(app_configs=None, **kwargs) -> list[Error]:
    raw = getattr(settings, "BACKSTAGE_TOTP_KEYS", None)
    if isinstance(raw, str):
        raw = raw.split(",")
    if any(str(key).strip() == DEV_TOTP_KEY for key in raw or ()):
        return [
            Error(
                "BACKSTAGE_TOTP_KEYS uses the development key.",
                hint="Set BACKSTAGE_TOTP_KEYS in the environment to a key of your own.",
                id="backstage.E002",
            )
        ]
    return []
