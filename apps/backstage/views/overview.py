"""The overview (dashboard) and the audit log."""

from __future__ import annotations

from typing import Any

from django.contrib.auth import get_user_model
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views.generic import TemplateView

from apps.consent.models import ConsentRecord
from apps.legal.models import LegalDocument
from apps.projects.models import Project, ScreenAsset

from ..audit import ACTIONS
from ..listing import BackstageListView, Filter
from ..mixins import BackstageView, Gated
from ..models import AuditLog, Membership
from ..palette import shortcuts_for
from ..templatetags.backstage import bytesize
from .public import daily_series, period_trend, since


class DashboardView(BackstageView, TemplateView):
    """Open to every member: each block shows only when the member may see what it summarises.

    Diapasão's home order, kept on purpose: numbers with their context, quick actions, what needs
    attention (only when something does), work lists, then the chart. People open the console to
    act, not to admire it.
    """

    template_name = "backstage/dashboard.html"
    title = "Overview"
    nav_key = "dashboard"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        can = self.access.can
        stats: list[dict[str, Any]] = []
        attention: list[dict[str, str]] = []
        if can("projects.view"):
            projects = Project.objects.aggregate(
                total=Count("pk"),
                published=Count("pk", filter=Q(is_published=True)),
                untranslated=Count(
                    "pk",
                    filter=Q(tagline_pt_br__in=["", None])
                    | Q(tagline_es__in=["", None])
                    | Q(problem_pt_br__in=["", None])
                    | Q(problem_es__in=["", None]),
                ),
            )
            # `exclude()` across the relation is a subquery: a project with any monitor screen is out.
            blind = Project.objects.filter(is_published=True).exclude(screens__section="monitor").count()
            offline = projects["total"] - projects["published"]
            stats.append(
                {
                    "label": "Live projects",
                    "value": projects["published"],
                    "scope": f"of {projects['total']}",
                    "hint": f"{offline} offline" if offline else "all of them live",
                    "icon": "sliders",
                    "url": reverse("backstage:projects") + "?published=1",
                }
            )
            if projects["untranslated"]:
                attention.append(
                    {
                        "text": f"{projects['untranslated']} project(s) fall back to English in Portuguese or Spanish.",
                        "url": reverse("backstage:projects"),
                        "action": "Review the texts",
                    }
                )
            if blind:
                attention.append(
                    {
                        "text": f"{blind} live project(s) have no page on the monitor.",
                        "url": reverse("backstage:media") if can("media.view") else reverse("backstage:projects"),
                        "action": "Add screens" if can("media.view") else "See the projects",
                    }
                )
        if can("media.view"):
            totals = ScreenAsset.objects.aggregate(n=Count("pk"), weight=Sum("bytes"))
            context["recent_uploads"] = ScreenAsset.objects.select_related("screen__project").order_by(
                "-created_at", "-pk"
            )[:5]
            stats.append(
                {
                    "label": "Uploaded files",
                    "value": totals["n"] or 0,
                    "scope": "screens and videos",
                    "hint": f"{bytesize(totals['weight'] or 0)} on disk",
                    "icon": "image",
                    "url": reverse("backstage:media"),
                }
            )
        if can("analytics.view"):
            series = daily_series(14)
            this_week, last_week = series[7:], series[:7]
            total = sum(item["views"] for item in this_week)
            previous = sum(item["views"] for item in last_week)
            context["week"] = {"series": daily_series(7), "total": total}
            stats.append(
                {
                    "label": "Views · 7 days",
                    "value": total,
                    "scope": "people only",
                    "hint": period_trend(total, previous, 7),
                    "icon": "chart",
                    "url": reverse("backstage:analytics") + "?days=7",
                }
            )
        if can("consent.view"):
            month = ConsentRecord.objects.filter(created_at__gte=since(30)).aggregate(
                n=Count("pk"), accepted=Count("pk", filter=Q(categories__analytics=True))
            )
            share = (
                f"{round(month['accepted'] / month['n'] * 100)}% accept analytics" if month["n"] else "no choices yet"
            )
            stats.append(
                {
                    "label": "Consent choices · 30 days",
                    "value": month["n"],
                    "scope": "anonymous",
                    "hint": share,
                    "icon": "check",
                    "url": reverse("backstage:consent") + "?period=30",
                }
            )
        if can("legal.view"):
            drafts = LegalDocument.objects.filter(is_published=False).count()
            if drafts:
                attention.append(
                    {
                        "text": f"{drafts} legal document(s) are not published: the site links to a missing page.",
                        "url": reverse("backstage:legal"),
                        "action": "Publish",
                    }
                )
        if can("team.view"):
            members = Membership.objects.active().aggregate(
                n=Count("pk"), without_2fa=Count("pk", filter=Q(user__backstage_totp__isnull=True))
            )
            stats.append(
                {
                    "label": "People with access",
                    "value": members["n"],
                    "scope": "plus the owners",
                    "hint": f"{members['without_2fa']} without 2FA" if members["without_2fa"] else "all with 2FA",
                    "icon": "users",
                    "url": reverse("backstage:team"),
                }
            )
            if members["without_2fa"]:
                attention.append(
                    {
                        "text": f"{members['without_2fa']} member(s) have not set up the second factor yet.",
                        "url": reverse("backstage:team") + "?active=1",
                        "action": "See the team",
                    }
                )
        if can("audit.view"):
            context["recent"] = AuditLog.objects.order_by("-created_at", "-pk")[:8]
            context["action_labels"] = ACTIONS
        context.update(stats=stats, attention=attention, shortcuts=shortcuts_for(self.access, limit=6))
        return context


def _actor_choices() -> list[tuple[str, str]]:
    User = get_user_model()
    ids = AuditLog.objects.exclude(actor=None).values_list("actor_id", flat=True).distinct()[:200]
    return [(str(pk), name) for pk, name in User.objects.filter(pk__in=list(ids)).values_list("pk", "username")]


class AuditListView(BackstageListView):
    module = "audit"
    template_name = "backstage/audit/list.html"
    partial_template_name = "backstage/audit/_results.html"
    title = "Audit log"
    nav_key = "audit"
    caption = "Everything done in the backstage, newest first"
    paginate_by = 50
    search_fields = ("target_repr", "actor_label", "request_id")
    search_label = "Search by target, person or request"
    filters = (
        Filter(
            param="person",
            label="Person",
            choices=_actor_choices,
            apply=lambda qs, value: qs.filter(actor_id=int(value)),
        ),
        Filter(
            param="action",
            label="Action",
            choices=lambda: sorted(ACTIONS.items(), key=lambda item: item[1]),
            apply=lambda qs, value: qs.filter(action=value),
        ),
        Filter(
            param="period",
            label="Period",
            choices=lambda: [("1", "Today"), ("7", "7 days"), ("30", "30 days"), ("90", "90 days")],
            apply=lambda qs, value: qs.filter(created_at__gte=since(int(value))),
        ),
    )
    sorts = {"when": ("When", "created_at")}
    default_sort = "-when"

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
