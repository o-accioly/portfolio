"""Signing in to the backstage: password, then the second factor, then the console.

The console has its own sign-in, apart from the Django admin's:

1. `LoginView` checks the password under throttling (`security.py`). A good password from someone
   with access only marks the session as *pending* (with a fresh session key); nobody is signed in
   yet. Wrong password, unknown user, no access, honeypot or lockout all get the same message.
2. `VerifyView` asks for the authenticator code (or a recovery code). `EnrolView` sets the
   authenticator up first when the person has none. Only then `login()` runs (rotating the session
   key again) and the session is marked as verified for that user.
3. Someone already signed in through the admin still passes step 2 before the console opens.
"""

from __future__ import annotations

import time
from contextlib import suppress
from typing import Any

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login, logout, update_session_auth_hash
from django.contrib.auth.hashers import check_password
from django.db import transaction
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseBase, HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse, reverse_lazy
from django.views.generic import FormView, TemplateView, View

from apps.core.http import client_ip

from .. import keys, security
from ..access import access_for
from ..audit import hash_ip, record_audit
from ..forms import CodeForm, LoginForm, PasswordForm, RecoveryForm
from ..mixins import LAST_SEEN_KEY, VERIFIED_KEY, BackstageView, ConsoleView, safe_next
from ..models import TotpDevice

PENDING_KEY = "backstage:pending"
ENROL_KEY = "backstage:enrol"
RECOVERY_SHOW_KEY = "backstage:recovery-show"
PENDING_SECONDS = 5 * 60
GENERIC_ERROR = "Wrong username or password, or access locked for a few minutes. Check and try again."
UNAVAILABLE = "Access could not be checked right now. Try again in a moment."
# A valid scrypt hash of a random value: checked when the password is not, so every answer costs the same.
_DUMMY_HASH = None


def _dummy_check(password: str) -> None:
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        from django.contrib.auth.hashers import make_password

        _DUMMY_HASH = make_password(None)
    check_password(password, _DUMMY_HASH)


def _home() -> str:
    return reverse("backstage:dashboard")


def _who(request: HttpRequest):
    """The person in the middle of signing in: the pending one, or someone signed in elsewhere."""
    pending = request.session.get(PENDING_KEY)
    if isinstance(pending, dict) and time.time() - pending.get("at", 0) < PENDING_SECONDS:
        user = get_user_model().objects.filter(pk=int(pending.get("user") or 0), is_active=True).first()
        if user is not None and access_for(user) is not None:
            return user, pending
    request.session.pop(PENDING_KEY, None)
    if request.user.is_authenticated and access_for(request.user) is not None:
        return request.user, None
    return None, None


def _finish(request: HttpRequest, user, pending: dict | None, action: str = "auth.login") -> HttpResponse:
    """Sign `user` in (or confirm the session they already have) and open the console."""
    target = (pending or {}).get("next") or safe_next(request, request.GET.get("next"), _home())
    with transaction.atomic():
        if pending is not None:
            request.session.pop(PENDING_KEY, None)
            login(request, user, backend=pending.get("backend"))  # rotates the session key
        else:
            request.session.cycle_key()
        request.session[VERIFIED_KEY] = user.pk
        request.session[LAST_SEEN_KEY] = int(time.time())
        record_audit(request, action, user, actor=user, target_repr=user.get_username())
    return HttpResponseRedirect(target)


def _give_up(request: HttpRequest) -> HttpResponse:
    """Too many wrong codes: drop the half-signed-in state (or the session) and start over."""
    request.session.pop(PENDING_KEY, None)
    if request.user.is_authenticated:
        logout(request)
    messages.error(request, "Too many wrong codes. Wait a few minutes and sign in again.")
    return HttpResponseRedirect(reverse("backstage:login"))


class LoginView(ConsoleView, FormView):
    template_name = "backstage/auth/login.html"
    form_class = LoginForm

    def get(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        verified = request.user.is_authenticated and request.session.get(VERIFIED_KEY) == request.user.pk
        if verified and access_for(request.user) is not None:
            return HttpResponseRedirect(safe_next(request, request.GET.get("next"), _home()))
        return super().get(request, *args, **kwargs)

    def form_invalid(self, form: LoginForm) -> HttpResponse:
        return self.render_to_response(self.get_context_data(form=form, error=GENERIC_ERROR))

    def form_valid(self, form: LoginForm) -> HttpResponse:
        request = self.request
        username = form.cleaned_data["username"]
        password = form.cleaned_data["password"]
        ip_hash = hash_ip(client_ip(request))
        try:
            if form.cleaned_data["website"] or security.login_locked(username, ip_hash):
                _dummy_check(password)
                return self._fail(form, username, ip_hash)
        except security.ThrottleUnavailable:
            return self.render_to_response(self.get_context_data(form=form, error=UNAVAILABLE), status=503)

        user = authenticate(request, username=username, password=password)
        if user is None or access_for(user) is None:
            return self._fail(form, username, ip_hash)

        security.login_succeeded(username, ip_hash)
        request.session.cycle_key()
        pending = {
            "user": user.pk,
            "at": int(time.time()),
            "backend": user.backend,
            "next": safe_next(request, request.POST.get("next") or request.GET.get("next"), _home()),
        }
        has_device = TotpDevice.objects.filter(user=user).exists()
        if not settings.BACKSTAGE_REQUIRE_2FA and not has_device:
            return _finish(request, user, pending)
        request.session[PENDING_KEY] = pending
        return HttpResponseRedirect(reverse("backstage:verify" if has_device else "backstage:enrol"))

    def _fail(self, form: LoginForm, username: str, ip_hash: str) -> HttpResponse:
        try:
            locked_now = security.login_failed(username, ip_hash)
        except security.ThrottleUnavailable:
            return self.render_to_response(self.get_context_data(form=form, error=UNAVAILABLE), status=503)
        if locked_now:
            # Once per lockout: which account was tried stays out (it may be a typo of a password).
            record_audit(self.request, "auth.locked", actor=None, target_repr="")
        fresh = LoginForm(initial={"username": username})
        return self.render_to_response(self.get_context_data(form=fresh, error=GENERIC_ERROR))

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["next"] = safe_next(self.request, self.request.GET.get("next"), "")
        return context


class VerifyView(ConsoleView, TemplateView):
    template_name = "backstage/auth/verify.html"

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponseBase:
        self.person, self.pending = _who(request)
        return super().dispatch(request, *args, **kwargs)

    def gate(self, request: HttpRequest) -> HttpResponse | None:
        if self.person is None:
            if request.user.is_authenticated:
                raise Http404
            return HttpResponseRedirect(reverse("backstage:login"))
        if not TotpDevice.objects.filter(user=self.person).exists():
            if not settings.BACKSTAGE_REQUIRE_2FA:
                return _finish(request, self.person, self.pending)
            return HttpResponseRedirect(reverse("backstage:enrol"))
        return None

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context.setdefault("form", CodeForm())
        context.setdefault("recovery_form", RecoveryForm())
        context["username"] = self.person.get_username()
        return context

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        user = self.person
        try:
            if security.code_attempts(user.pk) >= security.CODE_ATTEMPTS:
                return _give_up(request)
        except security.ThrottleUnavailable:
            return render(request, self.template_name, {"error": UNAVAILABLE, **self.get_context_data()}, status=503)

        if "recovery" in request.POST:
            form = RecoveryForm(request.POST)
            if form.is_valid() and security.use_recovery_code(user, form.cleaned_data["recovery"]):
                messages.warning(
                    request, "You used a recovery code. Generate new ones in My account if only a few are left."
                )
                return _finish(request, user, self.pending, action="auth.recovery_used")
            return self._wrong(request, user, recovery_form=form)

        code_form = CodeForm(request.POST)
        device = TotpDevice.objects.get(user=user)
        if code_form.is_valid() and security.verify_device(device, code_form.cleaned_data["code"]):
            return _finish(request, user, self.pending)
        return self._wrong(request, user, form=code_form)

    def _wrong(self, request: HttpRequest, user, **forms: Any) -> HttpResponse:
        try:
            attempts = security.code_attempt(user.pk)
        except security.ThrottleUnavailable:
            attempts = security.CODE_ATTEMPTS
        with transaction.atomic():
            record_audit(request, "auth.2fa_failed", user, actor=user, target_repr=user.get_username())
        if attempts >= security.CODE_ATTEMPTS:
            return _give_up(request)
        context = self.get_context_data(**forms)
        context["error"] = "Wrong or already used code. Check the clock on your device and try again."
        return self.render_to_response(context)


class EnrolView(ConsoleView, TemplateView):
    template_name = "backstage/auth/enrol.html"

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponseBase:
        self.person, self.pending = _who(request)
        return super().dispatch(request, *args, **kwargs)

    def gate(self, request: HttpRequest) -> HttpResponse | None:
        if self.person is None:
            if request.user.is_authenticated:
                raise Http404
            return HttpResponseRedirect(reverse("backstage:login"))
        if TotpDevice.objects.filter(user=self.person).exists():
            return HttpResponseRedirect(reverse("backstage:verify"))
        return None

    def _secret(self) -> bytes:
        """The secret being set up, kept sealed in the session until the first good code."""
        stored = self.request.session.get(ENROL_KEY)
        if isinstance(stored, dict) and stored.get("user") == self.person.pk and isinstance(stored.get("box"), str):
            with suppress(keys.KeyUnavailable):
                return security.open_box(self.person.pk, stored["box"])[0]
        secret = security.new_secret()
        self.request.session[ENROL_KEY] = {"user": self.person.pk, "box": security.seal(self.person.pk, secret)}
        return secret

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        secret = self._secret()
        uri = security.provisioning_uri(secret, self.person.get_username())
        context.update(
            qr=security.qr_svg(uri),
            secret=security.grouped(security.secret_b32(secret)),
            username=self.person.get_username(),
        )
        context.setdefault("form", CodeForm())
        return context

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        user = self.person
        secret = self._secret()
        form = CodeForm(request.POST)
        try:
            if security.code_attempts(user.pk) >= security.CODE_ATTEMPTS:
                return _give_up(request)
        except security.ThrottleUnavailable:
            return render(request, self.template_name, {"error": UNAVAILABLE, **self.get_context_data()}, status=503)
        step = security.matching_step(secret, form.cleaned_data["code"]) if form.is_valid() else None
        if step is None:
            with suppress(security.ThrottleUnavailable):
                security.code_attempt(user.pk)
            context = self.get_context_data(form=form)
            context["error"] = "Wrong code. Check that the app read the QR code and that your device's clock is right."
            return self.render_to_response(context)
        with transaction.atomic():
            security.create_device(user, secret, last_step=step)
            codes = security.new_recovery_codes(user)
            record_audit(request, "auth.2fa_enabled", user, actor=user, target_repr=user.get_username())
        request.session.pop(ENROL_KEY, None)
        response = _finish(request, user, self.pending)
        # After login() so the codes survive the session key rotation; shown once, then dropped.
        request.session[RECOVERY_SHOW_KEY] = {"user": user.pk, "codes": codes, "next": response["Location"]}
        return HttpResponseRedirect(reverse("backstage:recovery"))


class LogoutView(ConsoleView, View):
    http_method_names = ["post"]

    def post(self, request: HttpRequest) -> HttpResponse:
        if request.user.is_authenticated:
            with transaction.atomic():
                record_audit(request, "auth.logout", request.user, target_repr=request.user.get_username())
        logout(request)
        return HttpResponseRedirect(reverse("backstage:login"))


class RecoveryCodesView(BackstageView, TemplateView):
    """The recovery codes, shown once right after they are generated."""

    template_name = "backstage/auth/recovery.html"
    title = "Recovery codes"
    allow_pending_password = True

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        shown = self.request.session.pop(RECOVERY_SHOW_KEY, None)
        if isinstance(shown, dict) and shown.get("user") == self.request.user.pk:
            context["codes"] = shown.get("codes") or []
            context["next"] = safe_next(self.request, shown.get("next"), _home())
        else:
            context["codes"] = []
            context["next"] = _home()
        context["left"] = security.recovery_left(self.request.user)
        return context


class AccountView(BackstageView, FormView):
    """The member's own account: password, second factor and recovery codes."""

    template_name = "backstage/auth/account.html"
    title = "My account"
    nav_key = "account"
    form_class = CodeForm
    success_url = reverse_lazy("backstage:recovery")

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        user = self.access.user
        context.update(device=TotpDevice.objects.filter(user=user).first(), left=security.recovery_left(user))
        return context

    def form_valid(self, form: CodeForm) -> HttpResponse:
        """New recovery codes, after a fresh authenticator code."""
        user = self.access.user
        device = TotpDevice.objects.filter(user=user).first()
        if device is None or not security.verify_device(device, form.cleaned_data["code"]):
            form.add_error("code", "Wrong or already used code.")
            return self.form_invalid(form)
        with transaction.atomic():
            codes = security.new_recovery_codes(user)
            record_audit(self.request, "auth.recovery_renewed", user)
        self.request.session[RECOVERY_SHOW_KEY] = {
            "user": user.pk,
            "codes": codes,
            "next": reverse("backstage:account"),
        }
        return super().form_valid(form)


class PasswordView(BackstageView, FormView):
    template_name = "backstage/auth/password.html"
    title = "Change password"
    nav_key = "account"
    allow_pending_password = True
    form_class = PasswordForm

    def get_form_kwargs(self) -> dict[str, Any]:
        return {**super().get_form_kwargs(), "user": self.request.user}

    def form_valid(self, form: PasswordForm) -> HttpResponse:
        user = self.access.user
        with transaction.atomic():
            user.set_password(form.cleaned_data["new1"])
            user.save(update_fields=["password"])
            membership = self.access.membership
            if membership is not None and membership.must_change_password:
                membership.must_change_password = False
                membership.save(update_fields=["must_change_password", "updated_at"])
            record_audit(self.request, "auth.password_changed", user, changes={"password": ["", ""]})
        update_session_auth_hash(self.request, user)
        messages.success(self.request, "Password changed.")
        return HttpResponseRedirect(_home())
