"""The visitor's consent state for every public template (banner, footer link, cookie page)."""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.http import HttpRequest
from django.utils.translation import get_language

from apps.home.content import get_content

from . import state


def consent(request: HttpRequest) -> dict[str, Any]:
    match = getattr(request, "resolver_match", None)
    if match and match.app_name in {"admin", "backstage"}:
        return {}
    choice = state.current(request)
    copy = get_content(get_language())["consent"]
    return {
        "consent": {
            "choice": choice,
            "needs_choice": choice is None,
            "analytics": bool(choice and choice.analytics),
            "code": choice.anon_id[:8] if choice else "",
            "made_at": choice.made_at if choice else None,
            "version": settings.CONSENT_POLICY_VERSION,
            "analytics_text": copy["analytics"]["text"].format(days=settings.ANALYTICS_RETENTION_DAYS),
        }
    }
