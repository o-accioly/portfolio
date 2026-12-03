"""Projects: the list (search, filters, sort, bulk publish), the editor, the delete confirmation and the
old addresses that redirect to them."""

from __future__ import annotations

from typing import Any

from django.contrib import messages
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.translation import override
from django.views.generic import CreateView, TemplateView, UpdateView

from apps.projects.models import Project, SlugRedirect
from apps.skills.models import SkillGroup

from ..audit import record_audit
from ..editing import AuditedFormMixin
from ..forms import (
    BulkPublishForm,
    FactFormSet,
    HighlightFormSet,
    LayerFormSet,
    ProjectCreateForm,
    ProjectForm,
    RedirectDeleteForm,
)
from ..listing import BackstageListView, Filter, boolean_filter
from ..mixins import Gated, safe_next


def _group_choices() -> list[tuple[str, str]]:
    return [(group.key, group.name) for group in SkillGroup.objects.order_by("position")]


class ProjectListView(BackstageListView):
    module = "projects"
    action_permissions = {"publish": "projects.publish", "unpublish": "projects.publish"}
    template_name = "backstage/projects/list.html"
    partial_template_name = "backstage/projects/_results.html"
    title = "Projects"
    nav_key = "projects"
    caption = "Portfolio projects"
    search_fields = ("name", "slug", "code", "kind_en", "tagline_en")
    search_label = "Search by name, code or tagline"
    filters = (
        boolean_filter("published", "Live", "is_published", yes="Live", no="Offline"),
        boolean_filter("demo", "Screens", "demo_screens", yes="Demo", no="Live product"),
        Filter(
            param="bus",
            label="Bus",
            choices=_group_choices,
            apply=lambda qs, value: qs.filter(skills__group__key=value).distinct(),
        ),
    )
    sorts = {
        "position": ("Position", "position"),
        "name": ("Name", "name"),
        "since": ("Since", "since"),
        "updated": ("Updated", "updated_at"),
    }
    default_sort = "position"

    def base_queryset(self):
        return Project.objects.annotate(
            skill_count=Count("skills", distinct=True),
            screen_count=Count("screens", filter=Q(screens__section="monitor"), distinct=True),
            asset_count=Count("screens__assets", distinct=True),
        )

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        """Bulk publish / unpublish: one audit entry per project changed."""
        form = BulkPublishForm(request.POST)
        back = reverse("backstage:projects") + (f"?{request.GET.urlencode()}" if request.GET else "")
        if not form.is_valid():
            messages.error(request, "Choose at least one project and an action.")
            return HttpResponseRedirect(back)
        publish = form.cleaned_data["action"] == "publish"
        changed = 0
        with transaction.atomic():
            for project in Project.objects.select_for_update().filter(pk__in=[p.pk for p in form.cleaned_data["ids"]]):
                if project.is_published == publish:
                    continue
                project.is_published = publish
                project.save(update_fields=["is_published", "updated_at"])
                record_audit(
                    request,
                    "project.publish" if publish else "project.unpublish",
                    project,
                    changes={"is_published": [not publish, publish]},
                )
                changed += 1
        state = "live" if publish else "offline"
        if changed:
            messages.success(request, f"{changed} project(s) now {state}.")
        else:
            messages.info(request, f"The chosen projects were already {state}.")
        return HttpResponseRedirect(back)


class _ProjectFormView(AuditedFormMixin, Gated):
    module = "projects"
    model = Project
    nav_key = "projects"
    template_name = "backstage/projects/form.html"

    def get_formsets(self) -> dict[str, Any]:
        data = self.request.POST if self.request.method == "POST" else None
        instance = self.object if getattr(self, "object", None) is not None else Project()
        return {
            "highlights": HighlightFormSet(data, instance=instance, prefix="highlights"),
            "facts": FactFormSet(data, instance=instance, prefix="facts"),
            "layers": LayerFormSet(data, instance=instance, prefix="layers"),
        }

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        kwargs.setdefault("formsets", self.get_formsets())
        context = super().get_context_data(**kwargs)
        context["can_edit"] = self.can(f"projects.{self.write_action}")
        return context

    def get_success_url(self) -> str:
        return reverse("backstage:project", args=[self.object.pk])


class ProjectCreateView(_ProjectFormView, CreateView):
    read_action = "add"
    write_action = "add"
    form_class = ProjectCreateForm
    title = "New project"
    audit_create_action = "project.add"
    audit_action = "project.add"
    success_message = "Project created offline. Take it live when it is ready."

    def before_save(self, form) -> None:
        form.instance.is_published = False


class ProjectEditView(_ProjectFormView, UpdateView):
    write_action = "edit"
    form_class = ProjectForm
    audit_action = "project.edit"

    def get_title(self) -> str:
        return self.object.name

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        with override("en"):
            public = reverse("projects:detail", args=[self.object.slug])
        context.update(
            public_url=public,
            redirects=list(self.object.slug_redirects.order_by("old_slug")),
        )
        return context


class ProjectPublishView(Gated, TemplateView):
    """Publish or unpublish one project (a POST from its editor)."""

    module = "projects"
    read_action = "publish"
    write_action = "publish"
    http_method_names = ["post"]

    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        publish = request.POST.get("state") == "on"
        with transaction.atomic():
            project = get_object_or_404(Project.objects.select_for_update(), pk=pk)
            if project.is_published != publish:
                project.is_published = publish
                project.save(update_fields=["is_published", "updated_at"])
                record_audit(
                    request,
                    "project.publish" if publish else "project.unpublish",
                    project,
                    changes={"is_published": [not publish, publish]},
                )
        messages.success(request, "Project live." if publish else "Project offline.")
        return HttpResponseRedirect(reverse("backstage:project", args=[pk]))


class ProjectDeleteView(Gated, TemplateView):
    """Confirmation page, then the delete (with its screens, files and rows)."""

    module = "projects"
    read_action = "delete"
    write_action = "delete"
    template_name = "backstage/confirm_delete.html"
    nav_key = "projects"

    def get_object(self) -> Project:
        return get_object_or_404(
            Project.objects.annotate(screen_total=Count("screens", distinct=True)), pk=self.kwargs["pk"]
        )

    def get_title(self) -> str:
        return f"Delete {self.object.name}?"

    def get(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        self.object = self.get_object()
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context.update(
            object=self.object,
            consequences=[
                "The project leaves the site and the list at once.",
                f"Highlights, facts, layers and {self.object.screen_total} screen(s) are deleted with it.",
                "Files uploaded through the backstage are removed from disk. Static captures stay.",
            ],
            cancel_url=reverse("backstage:project", args=[self.object.pk]),
            confirm_word=self.object.slug,
        )
        return context

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        self.object = self.get_object()
        if request.POST.get("confirm", "").strip() != self.object.slug:
            messages.error(request, "Type the project's slug to confirm.")
            return HttpResponseRedirect(reverse("backstage:project_delete", args=[self.object.pk]))
        with transaction.atomic():
            record_audit(request, "project.delete", self.object, changes={"slug": [self.object.slug, None]})
            self.object.delete()
        messages.success(request, "Project deleted.")
        return HttpResponseRedirect(reverse("backstage:projects"))


def _project_choices() -> list[tuple[str, str]]:
    return [
        (str(pk), name)
        for pk, name in Project.objects.filter(slug_redirects__isnull=False)
        .distinct()
        .order_by("position")
        .values_list("pk", "name")
    ]


class RedirectListView(BackstageListView):
    """Old project addresses still answering with a 301. Reading needs `projects.view`; removing one
    breaks every link that still points at it, so it needs the destructive `projects.delete`."""

    module = "projects"
    action_permissions = {"delete": "projects.delete"}
    template_name = "backstage/redirects/list.html"
    partial_template_name = "backstage/redirects/_results.html"
    title = "Old addresses"
    nav_key = "redirects"
    caption = "Old project addresses and where they lead"
    search_fields = ("old_slug", "project__slug", "project__name")
    search_label = "Search by old or current address"
    filters = (
        Filter(
            param="project",
            label="Project",
            choices=_project_choices,
            apply=lambda qs, value: qs.filter(project_id=int(value)),
        ),
    )
    sorts = {
        "old": ("Old address", "old_slug"),
        "project": ("Project", "project__name"),
        "since": ("Since", "created_at"),
    }
    default_sort = "-since"

    def base_queryset(self):
        return SlugRedirect.objects.select_related("project")

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        """Remove the chosen redirects: one audit entry each, in one transaction."""
        form = RedirectDeleteForm(request.POST)
        back = reverse("backstage:redirects") + (f"?{request.GET.urlencode()}" if request.GET else "")
        if not form.is_valid():
            if request.POST.getlist("ids"):
                raise Http404  # an id that does not exist (or never did): nothing to confirm
            messages.error(request, "Choose at least one address.")
            return HttpResponseRedirect(back)
        removed = []
        with transaction.atomic():
            for item in (
                SlugRedirect.objects.select_for_update()
                .select_related("project")
                .filter(pk__in=[r.pk for r in form.cleaned_data["ids"]])
            ):
                record_audit(
                    request,
                    "redirect.delete",
                    item,
                    changes={"old_slug": [item.old_slug, None], "project": [item.project.slug, None]},
                )
                removed.append(item.old_slug)
                item.delete()
        messages.success(request, f"{len(removed)} old address(es) removed: they now answer 404.")
        return HttpResponseRedirect(safe_back(request, back))


def safe_back(request: HttpRequest, default: str) -> str:
    """The `next` field when it points back into the console, else `default`."""
    target = safe_next(request, request.POST.get("next"), default)
    return target if target.startswith("/backstage/") else default
