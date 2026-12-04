"""The gate every backstage view goes through, in this order (deny by default):

1. `ConsoleView`        — every response: `never_cache`, `Cache-Control: private, no-store`,
                          `X-Robots-Tag: noindex`; the auth screens use only this layer.
2. `BackstageView`      — anonymous → 302 to the console's own login (with a safe `next`);
                          signed in without access → 404 (the console does not reveal itself);
                          idle past `BACKSTAGE_IDLE_SECONDS` → signed out; second factor not
                          confirmed in this session → 2FA step; temporary password → change it first.
3. `Gated`              — `module` + `read_action` for safe methods; a POST needs
                          `write_action`, or `action_permissions[POST["action"]]` when one view
                          serves several actions. An unknown action or a view that declares nothing
                          is refused. Refusal: 403, or a 403 with an `HX-Trigger` toast for a
                          partial (script) request.

The route ratchet test walks the `backstage:` URLs and fails on a view that skips a layer.
"""

from __future__ import annotations

import json
import time
from typing import TYPE_CHECKING, Any
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseBase, HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse
from django.utils import translation
from django.utils.cache import add_never_cache_headers
from django.utils.decorators import method_decorator
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache

from . import navigation, palette
from .access import Access, access_for

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
LAST_SEEN_KEY = "backstage:last_seen"
VERIFIED_KEY = "backstage:verified"
TOUCH_EVERY_SECONDS = 60
DENIED = "You do not have permission for this action."


def is_partial(request: HttpRequest) -> bool:
    """A request made by the console's script to swap part of the page (or by HTMX)."""
    return request.headers.get("HX-Request") == "true"


def safe_next(request: HttpRequest, value: str | None, default: str) -> str:
    """`value` when it points back into this site (no scheme or other host), else `default`."""
    if value and url_has_allowed_host_and_scheme(
        value, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return value
    return default


def login_redirect(request: HttpRequest) -> HttpResponseRedirect:
    return HttpResponseRedirect(f"{reverse('backstage:login')}?{urlencode({'next': request.get_full_path()})}")


def toast_header(message: str, level: str = "error") -> str:
    return json.dumps({"toast": {"level": level, "message": message}})


def shell_context(access: Access, nav_key: str) -> dict[str, Any]:
    """What the console's frame needs on every page: menu, permissions for templates, palette."""
    return {
        "access": access,
        "perms_backstage": access.perms,
        "nav": navigation.sidebar(access, nav_key),
        "palette": palette.groups(access),
    }


if TYPE_CHECKING:
    from django.views import View as _View
else:
    _View = object  # a mixin: the generic view it is combined with supplies `dispatch`


@method_decorator(never_cache, name="dispatch")
class ConsoleView(_View):
    """Headers for every console response, signed in or not, and the hook for the gates below."""

    def gate(self, request: HttpRequest) -> HttpResponse | None:
        """A response that stops the request here, or None to let the view run."""
        return None

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponseBase:
        # The console speaks English (the project's source language) whatever the browser asks
        # for; rendering happens inside, so dates, numbers and the translated fields follow it too.
        with translation.override("en"):
            response = self.gate(request) or super().dispatch(request, *args, **kwargs)
            if hasattr(response, "render") and not getattr(response, "is_rendered", True):
                response.render()
        add_never_cache_headers(response)
        response["Cache-Control"] = "private, no-store, no-cache, must-revalidate, max-age=0"
        response["X-Robots-Tag"] = "noindex, nofollow"
        response["Referrer-Policy"] = "same-origin"
        return response


class BackstageView(ConsoleView):
    """Signed in, with access, awake, with the second factor, and with a password of their own."""

    #: The password change screen must open while a temporary password is still in use.
    allow_pending_password = False
    title = ""
    nav_key = ""

    access: Access

    def gate(self, request: HttpRequest) -> HttpResponse | None:
        if not request.user.is_authenticated:
            return login_redirect(request)
        access = access_for(request.user)
        if access is None:
            raise Http404
        if self._idle(request):
            logout(request)
            messages.info(request, "Your session ended after a period of inactivity. Sign in again to continue.")
            return login_redirect(request)
        if settings.BACKSTAGE_REQUIRE_2FA and request.session.get(VERIFIED_KEY) != request.user.pk:
            return HttpResponseRedirect(f"{reverse('backstage:verify')}?{urlencode({'next': request.get_full_path()})}")
        membership = access.membership
        if membership is not None and membership.must_change_password and not self.allow_pending_password:
            return HttpResponseRedirect(reverse("backstage:password"))
        self.access = access
        request.backstage = access  # type: ignore[attr-defined]  # per-request attribute, read by the templates
        return None

    @staticmethod
    def _idle(request: HttpRequest) -> bool:
        limit = int(settings.BACKSTAGE_IDLE_SECONDS or 0)
        if limit <= 0:
            return False
        now = int(time.time())
        last = request.session.get(LAST_SEEN_KEY)
        if isinstance(last, int) and now - last > limit:
            return True
        if not isinstance(last, int) or now - last >= TOUCH_EVERY_SECONDS:
            request.session[LAST_SEEN_KEY] = now
        return False

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)  # type: ignore[misc]  # from the generic view mixed in
        context.update(shell_context(self.access, self.nav_key))
        context.update(page_title=self.get_title(), crumbs=self.get_crumbs())
        return context

    def get_title(self) -> str:
        return self.title

    def get_crumbs(self) -> list[tuple[str, str]]:
        """`[(label, url)]` above the title; the page itself is the title, not a crumb.

        By default the navigation entry the page belongs to (`nav_key`), unless the page *is* that
        entry: a project's editor gets "Projects", the projects list gets nothing.
        """
        item = navigation.entry(self.nav_key)
        match = getattr(self.request, "resolver_match", None)
        if item is None or (match is not None and match.view_name == item["route"]):
            return []
        return [(item["label"], reverse(item["route"]))]

    def can(self, codename: str) -> bool:
        return self.access.can(codename)


class Gated(BackstageView):
    """The base of every backstage screen: `class X(Gated, TemplateView)` with `module` declared."""

    module: str = ""
    read_action: str = "view"
    #: Action a POST needs (a single-purpose form).
    write_action: str | None = None
    #: `POST["action"]` → full codename, for views that serve several writes.
    action_permissions: dict[str, str] = {}

    def required_permission(self, request: HttpRequest) -> str | None:
        if not self.module:
            return None
        if request.method in SAFE_METHODS:
            return f"{self.module}.{self.read_action}"
        if self.action_permissions:
            return self.action_permissions.get((request.POST.get("action") or "").strip())
        if self.write_action:
            return f"{self.module}.{self.write_action}"
        return None

    def gate(self, request: HttpRequest) -> HttpResponse | None:
        stop = super().gate(request)
        if stop is not None:
            return stop
        codename = self.required_permission(request)
        if codename is None or not self.access.can(codename):
            return self.deny(request)
        return None

    def deny(self, request: HttpRequest) -> HttpResponse:
        if is_partial(request):
            response = HttpResponse(DENIED, status=403, content_type="text/plain; charset=utf-8")
            response["HX-Trigger"] = toast_header(DENIED)
            return response
        context = {**shell_context(self.access, self.nav_key), "page_title": "No permission"}
        return render(request, "backstage/denied.html", context, status=403)
