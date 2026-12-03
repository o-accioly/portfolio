"""Team and roles, under the rank guard (`access.py`).

- The list shows everyone (`team.view`); the edit pages only open for members the viewer may manage
  (strictly lower rank, never themselves, never a superuser): anyone else is a 404 there.
- Adding someone creates the user with a strong temporary password shown once; they must change it
  and set up the second factor on their first sign-in.
- Role pages show any role read-only; writes need `team.manage` and a role strictly below the
  viewer's rank (system roles are fixed).
"""

from __future__ import annotations

import secrets
import string
from typing import Any

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, ProtectedError
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views.generic import FormView, TemplateView

from .. import permissions as perms
from ..access import assignable_roles, can_edit_role, editable_roles, manageable_members
from ..audit import record_audit
from ..forms import MemberCreateForm, MemberForm, RoleForm
from ..listing import BackstageListView, Filter, boolean_filter
from ..mixins import Gated
from ..models import Membership, Role, TotpDevice

User = get_user_model()
# The session key that carries the temporary password to the next page (a name, not a secret).
TEMP_PASSWORD_KEY = "backstage:temp-password"  # noqa: S105  # nosec B105


def temporary_password() -> str:
    """20 characters from an unambiguous alphabet: about 110 bits, shown once."""
    alphabet = [ch for ch in string.ascii_letters + string.digits if ch not in "IOlo01"]
    raw = "".join(secrets.choice(alphabet) for _ in range(20))
    return "-".join(raw[i : i + 5] for i in range(0, 20, 5))


class TeamView(BackstageListView):
    module = "team"
    template_name = "backstage/team/list.html"
    partial_template_name = "backstage/team/_results.html"
    title = "Equipe"
    nav_key = "team"
    caption = "Pessoas com acesso ao backstage"
    search_fields = ("user__username", "user__first_name", "user__email")
    search_label = "Buscar por usuário, nome ou e-mail"
    filters = (
        boolean_filter("ativo", "Acesso", "is_active", yes="Ativo", no="Desativado"),
        Filter(
            param="papel",
            label="Papel",
            choices=lambda: list(Role.objects.values_list("slug", "name")),
            apply=lambda qs, value: qs.filter(role__slug=value),
        ),
    )
    sorts = {
        "usuario": ("Usuário", "user__username"),
        "papel": ("Papel", "-role__rank"),
        "desde": ("Desde", "created_at"),
    }
    default_sort = "papel"

    def base_queryset(self):
        return Membership.objects.select_related("role", "user")

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        manageable = set(manageable_members(self.access).values_list("pk", flat=True))
        with_2fa = set(TotpDevice.objects.values_list("user_id", flat=True))
        context.update(
            manageable=manageable,
            with_2fa=with_2fa,
            can_manage=self.can("team.manage"),
            owners=User.objects.filter(is_superuser=True, is_active=True).order_by("username"),
        )
        return context


class MemberCreateView(Gated, FormView):
    module = "team"
    read_action = "manage"
    write_action = "manage"
    template_name = "backstage/team/create.html"
    form_class = MemberCreateForm
    title = "Adicionar pessoa"
    nav_key = "team"

    def get_crumbs(self) -> list[tuple[str, str]]:
        return [("Equipe", reverse("backstage:team"))]

    def get_form_kwargs(self) -> dict[str, Any]:
        return {**super().get_form_kwargs(), "roles": assignable_roles(self.access)}

    def form_valid(self, form: MemberCreateForm) -> HttpResponse:
        password = temporary_password()
        data = form.cleaned_data
        with transaction.atomic():
            user = User.objects.create_user(
                username=data["username"], email=data["email"], password=password, first_name=data["first_name"]
            )
            membership = Membership.objects.create(
                user=user,
                role=data["role"],
                must_change_password=True,
                notes=data["notes"],
                invited_by=self.request.user,
            )
            record_audit(
                self.request,
                "member.add",
                membership,
                changes={"username": [None, user.username], "role": [None, data["role"].name], "password": ["", ""]},
            )
        # Shown once, on the next page, then gone from the session.
        self.request.session[TEMP_PASSWORD_KEY] = {"member": membership.pk, "password": password}
        return HttpResponseRedirect(reverse("backstage:member", args=[membership.pk]))


class MemberEditView(Gated, FormView):
    module = "team"
    read_action = "manage"
    write_action = "manage"
    template_name = "backstage/team/edit.html"
    form_class = MemberForm
    nav_key = "team"

    def get_membership(self) -> Membership:
        # Out of the viewer's reach (higher or equal rank, themselves, a superuser): 404, not 403.
        return get_object_or_404(manageable_members(self.access), pk=self.kwargs["pk"])

    def get_title(self) -> str:
        return self.membership.user.get_username()

    def get_crumbs(self) -> list[tuple[str, str]]:
        return [("Equipe", reverse("backstage:team"))]

    def get_form_kwargs(self) -> dict[str, Any]:
        self.membership = self.get_membership()
        kwargs = {
            **super().get_form_kwargs(),
            "actor": self.access,
            "roles": assignable_roles(self.access),
            "current_extra": self.membership.extra_permissions,
        }
        kwargs.setdefault(
            "initial",
            {
                "role": self.membership.role,
                "is_active": self.membership.is_active,
                "extra_permissions": self.membership.extra_permissions,
                "revoked_permissions": self.membership.revoked_permissions,
                "notes": self.membership.notes,
            },
        )
        return kwargs

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        shown = self.request.session.pop(TEMP_PASSWORD_KEY, None)
        temp = shown.get("password") if isinstance(shown, dict) and shown.get("member") == self.membership.pk else ""
        context.update(
            member=self.membership,
            temporary_password=temp,
            has_2fa=TotpDevice.objects.filter(user=self.membership.user).exists(),
            effective=sorted(self.membership.effective_permissions()),
            action_labels=list(perms.ACTION_LABELS.values()),
            extra_matrix=self._matrix(context["form"], "extra_permissions", grant=True),
            revoked_matrix=self._matrix(context["form"], "revoked_permissions", grant=False),
        )
        return context

    def _matrix(self, form, field: str, *, grant: bool) -> list[dict[str, Any]]:
        """The catalog as checkboxes; a grant is locked when the viewer does not hold it."""
        chosen = set(form[field].value() or [])
        rows = []
        for row in perms.matrix():
            cells = [
                None
                if cell is None
                else {
                    **cell,
                    "checked": cell["code"] in chosen,
                    "locked": grant and cell["code"] not in self.access.permissions,
                }
                for cell in row["cells"]
            ]
            rows.append({**row, "cells": cells})
        return rows

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        if request.POST.get("action") == "reset_2fa":
            return self.reset_2fa(request)
        return super().post(request, *args, **kwargs)

    def reset_2fa(self, request: HttpRequest) -> HttpResponse:
        membership = self.get_membership()
        with transaction.atomic():
            removed, _ = TotpDevice.objects.filter(user=membership.user).delete()
            if removed:
                membership.user.backstage_recovery_codes.all().delete()
                record_audit(request, "member.reset_2fa", membership, changes={"totp": ["", ""]})
        messages.success(
            request,
            "A pessoa vai configurar o autenticador de novo no próximo acesso."
            if removed
            else "Não havia autenticador configurado.",
        )
        return HttpResponseRedirect(reverse("backstage:member", args=[membership.pk]))

    def form_valid(self, form: MemberForm) -> HttpResponse:
        membership = self.membership
        data = form.cleaned_data
        before = {
            "role": membership.role.name,
            "is_active": membership.is_active,
            "extra_permissions": list(membership.extra_permissions),
            "revoked_permissions": list(membership.revoked_permissions),
            "notes": membership.notes,
        }
        after = {
            "role": data["role"].name,
            "is_active": data["is_active"],
            "extra_permissions": data["extra_permissions"],
            "revoked_permissions": data["revoked_permissions"],
            "notes": data["notes"],
        }
        changes = {k: [before[k], after[k]] for k in before if before[k] != after[k]}
        if not changes:
            messages.info(self.request, "Nada mudou.")
            return HttpResponseRedirect(reverse("backstage:member", args=[membership.pk]))
        with transaction.atomic():
            locked = Membership.objects.select_for_update().get(pk=membership.pk)
            locked.role = data["role"]
            locked.is_active = data["is_active"]
            locked.extra_permissions = data["extra_permissions"]
            locked.revoked_permissions = data["revoked_permissions"]
            locked.notes = data["notes"]
            locked.full_clean()
            locked.save()
            action = "member.deactivate" if before["is_active"] and not data["is_active"] else "member.edit"
            record_audit(self.request, action, locked, changes=changes)
        messages.success(self.request, "Acesso atualizado.")
        return HttpResponseRedirect(reverse("backstage:member", args=[membership.pk]))


# ---- roles --------------------------------------------------------------------------------------


class RolesView(Gated, TemplateView):
    module = "team"
    template_name = "backstage/team/roles.html"
    title = "Papéis"
    nav_key = "roles"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        roles = list(Role.objects.annotate(member_total=Count("memberships")).order_by("-rank", "name"))
        modules = [
            {"key": key, "label": spec["label"], "actions": spec["actions"]} for key, spec in perms.MODULES.items()
        ]
        context.update(
            roles=[
                {
                    "role": role,
                    "editable": can_edit_role(self.access, role),
                    "granted": set(role.permissions),
                }
                for role in roles
            ],
            modules=modules,
            action_labels=perms.ACTION_LABELS,
            can_manage=self.can("team.manage"),
        )
        return context


class RoleEditView(Gated, FormView):
    """One role: its matrix of modules × actions. Read-only unless the viewer outranks it."""

    module = "team"
    action_permissions = {"save": "team.manage", "delete": "team.manage"}
    template_name = "backstage/team/role.html"
    form_class = RoleForm
    nav_key = "roles"

    def get_role(self) -> Role | None:
        if "pk" not in self.kwargs:
            return None
        if self.request.method == "POST":
            return get_object_or_404(editable_roles(self.access), pk=self.kwargs["pk"])
        return get_object_or_404(Role, pk=self.kwargs["pk"])

    def get_title(self) -> str:
        return self.role.name if self.role else "Novo papel"

    def get_crumbs(self) -> list[tuple[str, str]]:
        return [("Papéis", reverse("backstage:roles"))]

    def get_form_kwargs(self) -> dict[str, Any]:
        self.role = self.get_role()
        kwargs = {**super().get_form_kwargs(), "actor": self.access}
        if self.role is not None:
            kwargs["instance"] = self.role
            kwargs.setdefault("initial", {"permissions": self.role.permissions})
        return kwargs

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        form = context["form"]
        chosen = set(form["permissions"].value() or [])
        editable = self.role is None or can_edit_role(self.access, self.role)
        rows = []
        for row in perms.matrix():
            cells = []
            for cell in row["cells"]:
                if cell is None:
                    cells.append(None)
                    continue
                cells.append(
                    {
                        **cell,
                        "checked": cell["code"] in chosen,
                        # Only what the viewer holds can be handed out.
                        "locked": not editable or cell["code"] not in self.access.permissions,
                    }
                )
            rows.append({**row, "cells": cells})
        context.update(
            role=self.role,
            editable=editable and self.can("team.manage"),
            matrix=rows,
            action_labels=list(perms.ACTION_LABELS.values()),
            members=self.role.memberships.select_related("user") if self.role else [],
        )
        return context

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        if request.POST.get("action") == "delete":
            return self.delete(request)
        return super().post(request, *args, **kwargs)

    def form_valid(self, form: RoleForm) -> HttpResponse:
        creating = self.role is None
        if not creating and not form.has_changed():
            messages.info(self.request, "Nada mudou.")
            return HttpResponseRedirect(reverse("backstage:role", args=[self.role.pk]))
        fields = ["name", "slug", "description", "rank", "permissions"]
        before = {} if creating else {f: getattr(Role.objects.get(pk=self.role.pk), f) for f in fields}
        with transaction.atomic():
            role = form.save(commit=False)
            role.full_clean()
            role.save()
            after = {f: getattr(role, f) for f in fields}
            changes = {f: [before.get(f), after[f]] for f in fields if before.get(f) != after[f]}
            record_audit(self.request, "role.add" if creating else "role.edit", role, changes=changes)
        messages.success(self.request, "Papel salvo.")
        return HttpResponseRedirect(reverse("backstage:role", args=[role.pk]))

    def delete(self, request: HttpRequest) -> HttpResponse:
        role = self.get_role()
        if role is None:
            raise Http404
        try:
            with transaction.atomic():
                record_audit(request, "role.delete", role, changes={"name": [role.name, None]})
                role.delete()
        except ProtectedError:
            messages.error(request, "Este papel ainda tem pessoas. Mude o papel delas antes de apagar.")
            return HttpResponseRedirect(reverse("backstage:role", args=[role.pk]))
        messages.success(request, "Papel apagado.")
        return HttpResponseRedirect(reverse("backstage:roles"))


class RoleCreateView(RoleEditView):
    read_action = "manage"
    action_permissions = {"save": "team.manage"}
