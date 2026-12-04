"""People, groups and the backstage's own tables in the Django admin.

Roles, memberships and the audit log are managed in the backstage itself, where every change goes
through the rank guard and writes an audit entry. Editing them here would bypass both, so the admin
only shows them (a superuser can still read everything when the console is unavailable). TOTP
devices and recovery codes are never shown anywhere, not even read-only.

Django's own `User` and `Group` are re-registered with an admin that knows about the backstage:
each person's role and whether their second factor is on, as columns and as filters, with the
membership inline (read-only). The admin's own history (`LogEntry`) is listed too, read-only, so
what changed through the admin is as easy to read as the backstage's audit log.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from django.contrib import admin, messages
from django.contrib.admin.models import ADDITION, CHANGE, DELETION, LogEntry
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import GroupAdmin as DjangoGroupAdmin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.contrib.auth.models import Group
from django.db.models import Count, Exists, OuterRef, QuerySet
from django.http import HttpRequest
from django.urls import NoReverseMatch, reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join

from apps.core.admin import BaseAdmin, ReadOnlyAdmin, confirm_action, period_filter, request_memo

from . import permissions as perms
from .audit import ACTIONS
from .models import AuditLog, Membership, Role, TotpDevice

User = get_user_model()


# ---- filters ----------------------------------------------------------------------------------


class TwoFactorFilter(admin.SimpleListFilter):
    title = "second factor"
    parameter_name = "2fa"

    def lookups(self, request, model_admin):
        return (("on", "On"), ("off", "Not set up"))

    def queryset(self, request, queryset):
        # The column is annotated by each admin's `get_queryset` (`has_2fa`).
        if self.value() == "on":
            return queryset.filter(has_2fa=True)
        if self.value() == "off":
            return queryset.filter(has_2fa=False)
        return queryset


class BackstageRoleFilter(admin.SimpleListFilter):
    title = "backstage role"
    parameter_name = "role"

    def lookups(self, request, model_admin):
        roles = request_memo(request, "roles", lambda: list(Role.objects.values_list("slug", "name")))
        return [("owner", "Owner (superuser)"), ("none", "No access"), *roles]

    def queryset(self, request, queryset):
        match self.value():
            case None:
                return queryset
            case "owner":
                return queryset.filter(is_superuser=True)
            case "none":
                return queryset.filter(is_superuser=False, backstage_membership__isnull=True)
            case slug:
                return queryset.filter(backstage_membership__role__slug=slug)


class GroupFilter(admin.SimpleListFilter):
    """Django groups that have members, like `RelatedOnlyFieldListFilter`, read once per request."""

    title = "group"
    parameter_name = "group"

    def lookups(self, request, model_admin):
        return request_memo(
            request,
            "groups",
            lambda: list(
                Group.objects.filter(user__isnull=False).distinct().order_by("name").values_list("pk", "name")
            ),
        )

    def queryset(self, request, queryset):
        value = self.value()
        if value and value.isdigit():
            return queryset.filter(groups__pk=int(value))
        return queryset


class LastLoginFilter(admin.SimpleListFilter):
    title = "last sign-in"
    parameter_name = "seen"

    def lookups(self, request, model_admin):
        return (("30", "In the last 30 days"), ("stale", "More than 90 days ago"), ("never", "Never"))

    def queryset(self, request, queryset):
        now = timezone.now()
        match self.value():
            case "30":
                return queryset.filter(last_login__gte=now - timedelta(days=30))
            case "stale":
                return queryset.filter(last_login__lt=now - timedelta(days=90))
            case "never":
                return queryset.filter(last_login__isnull=True)
        return queryset


class HasMembersFilter(admin.SimpleListFilter):
    title = "in use"
    parameter_name = "used"

    def lookups(self, request, model_admin):
        return (("yes", "Held by someone"), ("no", "Nobody holds it"))

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.filter(member_count__gt=0)
        if self.value() == "no":
            return queryset.filter(member_count=0)
        return queryset


class AuditAreaFilter(admin.SimpleListFilter):
    """The audit vocabulary grouped by its first word: auth, project, media, member…"""

    title = "area"
    parameter_name = "area"

    def lookups(self, request, model_admin):
        areas = sorted({action.split(".")[0] for action in ACTIONS})
        return [(area, area.capitalize()) for area in areas]

    def queryset(self, request, queryset):
        if self.value():
            return queryset.filter(action__startswith=f"{self.value()}.")
        return queryset


def has_2fa() -> Exists:
    return Exists(TotpDevice.objects.filter(user=OuterRef("pk")))


# ---- users and groups -------------------------------------------------------------------------


class MembershipInline(admin.StackedInline):
    """The person's backstage access, read-only: it changes in the backstage, under the rank guard."""

    model = Membership
    fk_name = "user"
    can_delete = False
    extra = 0
    max_num = 1
    fields = ("role", "is_active", "must_change_password", "grants", "notes", "invited_by", "created_at")
    readonly_fields = fields
    verbose_name = "backstage access"
    verbose_name_plural = "backstage access"

    def get_queryset(self, request: HttpRequest) -> QuerySet[Membership]:
        return super().get_queryset(request).select_related("role", "invited_by")

    def has_add_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    @admin.display(description="adjustments")
    def grants(self, obj: Membership) -> str:
        extra = ", ".join(obj.extra_permissions or []) or "—"
        revoked = ", ".join(obj.revoked_permissions or []) or "—"
        return f"extra: {extra} · revoked: {revoked}"


admin.site.unregister(User)
admin.site.unregister(Group)


@admin.register(User)
class UserAdmin(BaseAdmin, DjangoUserAdmin):
    list_display = (
        "username",
        "full_name",
        "email",
        "backstage_role",
        "two_factor",
        "is_active",
        "is_staff",
        "last_login",
    )
    list_display_links = ("username", "full_name")
    list_filter = (
        "is_active",
        "is_staff",
        "is_superuser",
        BackstageRoleFilter,
        TwoFactorFilter,
        LastLoginFilter,
        GroupFilter,
    )
    list_select_related = ("backstage_membership__role",)
    search_fields = ("username", "first_name", "last_name", "email")
    search_help_text = "Search by username, name or email."
    date_hierarchy = "date_joined"
    ordering = ("username",)
    readonly_fields = ("last_login", "date_joined", "backstage_summary")
    inlines = (MembershipInline,)
    actions = ("deactivate", "activate")
    fieldsets = (
        (None, {"fields": ("username", "password")}),
        ("Person", {"fields": ("first_name", "last_name", "email")}),
        ("Backstage", {"fields": ("backstage_summary",)}),
        (
            "Django admin permissions",
            {
                "fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions"),
                "classes": ("collapse",),
            },
        ),
        ("Record", {"fields": ("last_login", "date_joined"), "classes": ("collapse",)}),
    )

    def get_queryset(self, request: HttpRequest) -> QuerySet:
        return super().get_queryset(request).annotate(has_2fa=has_2fa())

    @admin.display(description="name", ordering="first_name")
    def full_name(self, obj) -> str:
        return obj.get_full_name() or "—"

    @admin.display(description="backstage", ordering="backstage_membership__role__rank")
    def backstage_role(self, obj) -> str:
        if obj.is_superuser:
            return "Owner (superuser)"
        membership = getattr(obj, "backstage_membership", None)
        if membership is None:
            return "—"
        return membership.role.name if membership.is_active else f"{membership.role.name} (deactivated)"

    @admin.display(description="2FA", boolean=True, ordering="has_2fa")
    def two_factor(self, obj) -> bool:
        return bool(getattr(obj, "has_2fa", False))

    @admin.display(description="access in the backstage")
    def backstage_summary(self, obj) -> str:
        if obj.pk is None:
            return "Give access in the backstage (Team · Add a person), with a role and the rank guard."
        if obj.is_superuser:
            return "Owner: every permission of the catalog. Changes only from the server's terminal."
        membership = Membership.objects.select_related("role").filter(user=obj).first()
        if membership is None:
            return "No access. The backstage answers 404 to this person."
        codes = sorted(membership.effective_permissions())
        return format_html(
            "{} · rank {} · {} permission(s): {}",
            membership.role.name,
            membership.role.rank,
            len(codes),
            ", ".join(codes) or "none",
        )

    # ---- actions --------------------------------------------------------------------------

    @admin.action(description="Deactivate the selected people", permissions=["change"])
    def deactivate(self, request: HttpRequest, queryset: QuerySet):
        # Never yourself, never a superuser from here: that is a terminal job.
        targets = queryset.filter(is_active=True, is_superuser=False).exclude(pk=request.user.pk)
        page = confirm_action(
            self,
            request,
            targets,
            title="Deactivate people",
            consequences=[
                "They can no longer sign in, here or in the backstage; their sessions end at the next request.",
                "Nothing they did is deleted: the audit log keeps their name.",
                "You and the superusers are left out of the selection.",
            ],
            confirm_label="Deactivate",
        )
        if page is not None:
            return page
        changed = list(targets)
        targets.update(is_active=False)
        self.log_bulk_change(request, changed, "Deactivated from the list.")
        self.message_user(request, f"{len(changed)} person(s) deactivated.", messages.WARNING)
        return None

    @admin.action(description="Reactivate the selected people", permissions=["change"])
    def activate(self, request: HttpRequest, queryset: QuerySet) -> None:
        targets = list(queryset.filter(is_active=False))
        queryset.filter(pk__in=[user.pk for user in targets]).update(is_active=True)
        self.log_bulk_change(request, targets, "Reactivated from the list.")
        self.message_user(request, f"{len(targets)} person(s) reactivated.", messages.SUCCESS)


@admin.register(Group)
class GroupAdmin(BaseAdmin, DjangoGroupAdmin):
    """Django admin groups (the backstage has its own roles: see "Roles")."""

    list_display = ("name", "permission_total", "member_total")
    search_fields = ("name",)
    search_help_text = "Search by name."
    ordering = ("name",)

    def get_queryset(self, request: HttpRequest) -> QuerySet[Group]:
        return (
            super()
            .get_queryset(request)
            .annotate(permission_count=Count("permissions", distinct=True), member_count=Count("user", distinct=True))
        )

    @admin.display(description="permissions", ordering="permission_count")
    def permission_total(self, obj: Group) -> int:
        return obj.permission_count  # type: ignore[attr-defined]  # annotated by get_queryset

    @admin.display(description="people", ordering="member_count")
    def member_total(self, obj: Group) -> int:
        return obj.member_count  # type: ignore[attr-defined]  # annotated by get_queryset


# ---- the backstage's own tables (read-only) ----------------------------------------------------


@admin.register(Role)
class RoleAdmin(ReadOnlyAdmin):
    list_display = ("name", "slug", "rank", "is_system", "permission_total", "member_total")
    list_filter = ("is_system", HasMembersFilter)
    search_fields = ("name", "slug", "description")
    search_help_text = "Search by name, slug or description."
    ordering = ("-rank", "name")
    fields = ("name", "slug", "rank", "is_system", "description", "grants", "created_at", "updated_at")
    readonly_fields = fields

    def get_queryset(self, request: HttpRequest) -> QuerySet[Role]:
        return super().get_queryset(request).annotate(member_count=Count("memberships"))

    @admin.display(description="permissions")
    def permission_total(self, obj: Role) -> str:
        return f"{len(obj.permissions or [])} of {len(perms.CATALOG)}"

    @admin.display(description="people", ordering="member_count")
    def member_total(self, obj: Role) -> int:
        return obj.member_count  # type: ignore[attr-defined]  # annotated by get_queryset

    @admin.display(description="permissions, by module")
    def grants(self, obj: Role) -> str:
        granted = set(obj.permissions or [])
        rows = [
            (spec["label"], ", ".join(a for a in spec["actions"] if f"{key}.{a}" in granted) or "—")
            for key, spec in perms.MODULES.items()
        ]
        return format_html("<ul class='mb-0'>{}</ul>", format_html_join("", "<li>{}: {}</li>", rows))


@admin.register(Membership)
class MembershipAdmin(ReadOnlyAdmin):
    list_display = ("user", "role", "rank", "is_active", "two_factor", "must_change_password", "created_at")
    list_filter = ("role", "is_active", TwoFactorFilter, "must_change_password")
    list_select_related = ("user", "role")
    search_fields = ("user__username", "user__email", "notes")
    search_help_text = "Search by username, email or notes."
    date_hierarchy = "created_at"
    ordering = ("-role__rank", "user__username")
    fields = ("user", "role", "is_active", "must_change_password", "effective", "notes", "invited_by", "created_at")
    readonly_fields = fields

    def get_queryset(self, request: HttpRequest) -> QuerySet[Membership]:
        devices = TotpDevice.objects.filter(user=OuterRef("user"))
        return super().get_queryset(request).annotate(has_2fa=Exists(devices))

    @admin.display(description="rank", ordering="role__rank")
    def rank(self, obj: Membership) -> int:
        return obj.role.rank

    @admin.display(description="2FA", boolean=True, ordering="has_2fa")
    def two_factor(self, obj: Membership) -> bool:
        return bool(getattr(obj, "has_2fa", False))

    @admin.display(description="permissions today")
    def effective(self, obj: Membership) -> str:
        return ", ".join(sorted(obj.effective_permissions())) or "none"


@admin.register(AuditLog)
class AuditLogAdmin(ReadOnlyAdmin):
    list_display = ("created_at", "actor_label", "action_label", "target_type", "target_repr", "field_total")
    list_filter = (
        AuditAreaFilter,
        "action",
        period_filter("created_at"),
        ("actor", admin.RelatedOnlyFieldListFilter),
        "target_type",
    )
    list_select_related = ("actor",)
    date_hierarchy = "created_at"
    search_fields = ("actor_label", "target_repr", "^request_id", "=target_id")
    search_help_text = "Search by who, by target, by the start of the request id or by the exact target id."
    show_full_result_count = False
    list_per_page = 50
    fields = (
        "created_at",
        "actor",
        "actor_label",
        "action",
        "target_type",
        "target_id",
        "target_repr",
        "diff",
        "request_id",
        "ip_hash",
        "user_agent",
    )
    readonly_fields = fields

    @admin.display(description="action", ordering="action")
    def action_label(self, obj: AuditLog) -> str:
        return ACTIONS.get(obj.action, obj.action)

    @admin.display(description="fields")
    def field_total(self, obj: AuditLog) -> int:
        return len(obj.changes or {})

    @admin.display(description="before → after")
    def diff(self, obj: AuditLog) -> str:
        rows = [
            (field, *(pair if isinstance(pair, list) and len(pair) == 2 else (None, pair)))
            for field, pair in (obj.changes or {}).items()
        ]
        if not rows:
            return "—"
        return format_html(
            "<table class='table table-sm mb-0'><thead><tr><th>Field</th><th>Before</th><th>After</th></tr></thead>"
            "<tbody>{}</tbody></table>",
            format_html_join("", "<tr><td>{}</td><td>{}</td><td>{}</td></tr>", rows),
        )


@admin.register(LogEntry)
class LogEntryAdmin(ReadOnlyAdmin):
    """The Django admin's own history: what changed through these screens, by whom."""

    FLAGS = {ADDITION: "Added", CHANGE: "Changed", DELETION: "Deleted"}

    list_display = ("action_time", "user", "flag", "content_type", "object_link", "message")
    list_filter = (
        "action_flag",
        period_filter("action_time"),
        ("user", admin.RelatedOnlyFieldListFilter),
        ("content_type", admin.RelatedOnlyFieldListFilter),
    )
    list_select_related = ("user", "content_type")
    date_hierarchy = "action_time"
    search_fields = ("object_repr", "change_message", "user__username")
    search_help_text = "Search by object, message or username."
    show_full_result_count = False
    list_per_page = 50

    @admin.display(description="action", ordering="action_flag")
    def flag(self, obj: LogEntry) -> str:
        return self.FLAGS.get(obj.action_flag, str(obj.action_flag))

    @admin.display(description="message")
    def message(self, obj: LogEntry) -> str:
        return obj.get_change_message() or "—"

    @admin.display(description="object", ordering="object_repr")
    def object_link(self, obj: LogEntry) -> str:
        kind = obj.content_type
        if obj.action_flag == DELETION or kind is None:
            return obj.object_repr
        try:
            url = reverse(f"admin:{kind.app_label}_{kind.model}_change", args=[obj.object_id])
        except NoReverseMatch:
            return obj.object_repr
        return format_html('<a href="{}">{}</a>', url, obj.object_repr)
