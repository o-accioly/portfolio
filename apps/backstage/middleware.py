"""`LocaleMiddleware`, minus one redirect for the console.

On a 404, Django's `LocaleMiddleware` redirects `/x/` to `/<language>/x/` when that path would
match an i18n pattern. The public site has a `<slug>/` page, so a 404 under `/backstage/` (no
access, unknown object) turned into a redirect to `/en/backstage/...`: a different answer for a
console that must look like it is not there. Console paths keep their plain 404.
"""

from __future__ import annotations

from django.http import HttpRequest, HttpResponseBase
from django.middleware.locale import LocaleMiddleware
from django.urls import reverse


class ConsoleAwareLocaleMiddleware(LocaleMiddleware):
    def process_response(self, request: HttpRequest, response: HttpResponseBase) -> HttpResponseBase:
        if response.status_code == 404 and request.path_info.startswith(reverse("backstage:dashboard")):
            return response
        return super().process_response(request, response)
