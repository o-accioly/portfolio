"""Fixture for .semgrep/open-redirect.yml: `semgrep --test .semgrep/` checks every annotation.

Not imported by the project; each function is one case a reviewer cares about.
"""

from django.http import HttpResponseRedirect
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme


def raw_next(request):
    target = request.GET.get("next", "/")
    # ruleid: portfolio-open-redirect
    return redirect(target)


def startswith_is_not_a_guard(request):
    target = request.POST.get("next", "/")
    if target.startswith("/"):
        # ruleid: portfolio-open-redirect
        return HttpResponseRedirect(target)
    return redirect("/")


def referer(request):
    # ruleid: portfolio-open-redirect
    return redirect(request.headers.get("Referer", "/"))


def guarded(request):
    target = request.GET.get("next", "/")
    if url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        # ok: portfolio-open-redirect
        return redirect(target)
    return redirect("/")


def early_exit(request):
    target = request.GET.get("next", "/")
    if not url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}):
        return redirect("/")
    # ok: portfolio-open-redirect
    return redirect(target)


def own_path(request):
    # ok: portfolio-open-redirect
    return redirect(reverse("home") + "?saved=1")
