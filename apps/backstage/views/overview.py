"""The overview (dashboard) and the audit log."""

from __future__ import annotations

from datetime import datetime, time, timedelta
from typing import Any

from django.contrib.auth import get_user_model
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.views.generic import TemplateView

from apps.projects.models import Project, ScreenAsset

from ..audit import ACTIONS
from ..listing import BackstageListView, Filter
from ..mixins import BackstageView, Gated
from ..models import AuditLog
from .public import daily_series


class DashboardView(BackstageView, TemplateView):
    """Open to every member: each panel shows only when the member may see what it summarises."""

    template_name = "backstage/dashboard.html"
    title = "Visão geral"
    nav_key = "dashboard"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        can = self.access.can
        if can("projects.view"):
            context["projects"] = Project.objects.aggregate(
                total=Count("pk"), published=Count("pk", filter=Q(is_published=True))
            )
        if can("media.view"):
            totals = ScreenAsset.objects.aggregate(n=Count("pk"), weight=Sum("bytes"))
            context["media"] = {
                "count": totals["n"] or 0,
                "bytes": totals["weight"] or 0,
                "recent": ScreenAsset.objects.select_related("screen__project").order_by("-created_at")[:4],
            }
        if can("analytics.view"):
            series = daily_series(7)
            context["week"] = {"series": series, "total": sum(item["views"] for item in series)}
        if can("audit.view"):
            context["recent"] = AuditLog.objects.select_related("actor").order_by("-created_at", "-pk")[:8]
            context["action_labels"] = ACTIONS
        context["quick"] = [
            item
            for item in (
                ("projects.add", "Novo projeto", reverse("backstage:project_add"), "plus"),
                ("media.upload", "Enviar telas", reverse("backstage:media"), "upload"),
                ("legal.edit", "Documentos legais", reverse("backstage:legal"), "scroll"),
                ("team.manage", "Adicionar pessoa", reverse("backstage:member_add"), "users"),
            )
            if can(item[0])
        ]
        return context


def _actor_choices() -> list[tuple[str, str]]:
    User = get_user_model()
    ids = AuditLog.objects.exclude(actor=None).values_list("actor_id", flat=True).distinct()[:200]
    return [(str(pk), name) for pk, name in User.objects.filter(pk__in=list(ids)).values_list("pk", "username")]


def _since(days: int):
    start = timezone.localdate() - timedelta(days=days - 1)
    return timezone.make_aware(datetime.combine(start, time.min))


class AuditListView(BackstageListView):
    module = "audit"
    template_name = "backstage/audit/list.html"
    partial_template_name = "backstage/audit/_results.html"
    title = "Auditoria"
    nav_key = "audit"
    caption = "Tudo o que foi feito no backstage, do mais recente"
    paginate_by = 50
    search_fields = ("target_repr", "actor_label", "request_id")
    search_label = "Buscar por alvo, pessoa ou requisição"
    filters = (
        Filter(
            param="pessoa",
            label="Pessoa",
            choices=_actor_choices,
            apply=lambda qs, value: qs.filter(actor_id=int(value)),
        ),
        Filter(
            param="acao",
            label="Ação",
            choices=lambda: sorted(ACTIONS.items(), key=lambda item: item[1]),
            apply=lambda qs, value: qs.filter(action=value),
        ),
        Filter(
            param="periodo",
            label="Período",
            choices=lambda: [("1", "Hoje"), ("7", "7 dias"), ("30", "30 dias"), ("90", "90 dias")],
            apply=lambda qs, value: qs.filter(created_at__gte=_since(int(value))),
        ),
    )
    sorts = {"quando": ("Quando", "created_at")}
    default_sort = "-quando"

    def base_queryset(self):
        return AuditLog.objects.select_related("actor")

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["action_labels"] = ACTIONS
        return context


class AuditDetailView(Gated, TemplateView):
    module = "audit"
    template_name = "backstage/audit/detail.html"
    nav_key = "audit"

    def get_title(self) -> str:
        return ACTIONS.get(self.entry.action, self.entry.action)

    def get_crumbs(self) -> list[tuple[str, str]]:
        return [("Auditoria", reverse("backstage:audit"))]

    def get(self, request, *args: Any, **kwargs: Any):
        self.entry = get_object_or_404(AuditLog.objects.select_related("actor"), pk=kwargs["pk"])
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        rows = []
        for field, pair in (self.entry.changes or {}).items():
            before, after = [*pair, None, None][:2] if isinstance(pair, list) else (None, pair)
            rows.append({"field": field, "before": before, "after": after})
        context.update(
            entry=self.entry,
            rows=rows,
            same_request=AuditLog.objects.filter(request_id=self.entry.request_id).exclude(pk=self.entry.pk)[:10]
            if self.entry.request_id
            else [],
            action_labels=ACTIONS,
        )
        return context
