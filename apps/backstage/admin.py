"""The backstage's tables in the Django admin: read-only, on purpose.

Roles, memberships and the audit log are managed in the backstage itself, where every change goes
through the rank guard and writes an audit entry. Editing them here would bypass both, so the admin
only shows them (a superuser can still read everything when the console is unavailable).
TOTP devices and recovery codes are never shown anywhere.
"""

from __future__ import annotations

from django.contrib import admin
from django.db.models import Count, QuerySet
from django.http import HttpRequest

from apps.core.admin import ReadOnlyAdmin

from .models import AuditLog, Membership, Role


@admin.register(Role)
class RoleAdmin(ReadOnlyAdmin):
    list_display = ("name", "slug", "rank", "is_system", "permission_total", "member_total")
    list_filter = ("is_system",)
    search_fields = ("name", "slug")
    ordering = ("-rank", "name")

    def get_queryset(self, request: HttpRequest) -> QuerySet[Role]:
        return super().get_queryset(request).annotate(member_count=Count("memberships"))

    @admin.display(description="permissões")
    def permission_total(self, obj: Role) -> int:
        return len(obj.permissions or [])

    @admin.display(description="pessoas", ordering="member_count")
    def member_total(self, obj: Role) -> int:
        return obj.member_count  # type: ignore[attr-defined]


@admin.register(Membership)
class MembershipAdmin(ReadOnlyAdmin):
    list_display = ("user", "role", "is_active", "must_change_password", "created_at")
    list_filter = ("role", "is_active")
    list_select_related = ("user", "role")
    search_fields = ("user__username", "user__email")
    exclude = ("extra_permissions", "revoked_permissions")


@admin.register(AuditLog)
class AuditLogAdmin(ReadOnlyAdmin):
    list_display = ("created_at", "actor_label", "action", "target_type", "target_repr")
    list_filter = ("action", "target_type")
    date_hierarchy = "created_at"
    search_fields = ("actor_label", "target_repr", "^request_id")
    search_help_text = "Busca por quem, pelo alvo ou pelo início do id da requisição."
    show_full_result_count = False
    list_per_page = 50
