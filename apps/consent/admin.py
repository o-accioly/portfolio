"""Consent records in the admin: proof to read, never to edit.

No add, change or delete: the rows are evidence. The list needs one query per page (no relations)
and skips the full count, so it stays fast as the table grows.
"""

from __future__ import annotations

from django.contrib import admin

from apps.core.admin import ReadOnlyAdmin

from .models import ConsentRecord


@admin.register(ConsentRecord)
class ConsentRecordAdmin(ReadOnlyAdmin):
    list_display = ("created_at", "action", "analytics_label", "policy_version", "anon_code", "ip_hash_short")
    list_filter = ("action", "policy_version", "created_at")
    date_hierarchy = "created_at"
    search_fields = ("^anon_id",)
    search_help_text = "Search by the start of the anonymous code."
    show_full_result_count = False
    list_per_page = 100
    fields = ("created_at", "action", "categories", "policy_version", "anon_id", "ip_hash", "user_agent")
    readonly_fields = fields

    @admin.display(description="analytics", boolean=True)
    def analytics_label(self, obj: ConsentRecord) -> bool:
        return obj.analytics

    @admin.display(description="code", ordering="anon_id")
    def anon_code(self, obj: ConsentRecord) -> str:
        return obj.anon_id[:8]

    @admin.display(description="IP hash")
    def ip_hash_short(self, obj: ConsentRecord) -> str:
        return f"{obj.ip_hash[:12]}…" if obj.ip_hash else "—"
