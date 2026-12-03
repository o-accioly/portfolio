"""Projects: the list (search, filters, sort, bulk publish), the editor and the delete confirmation."""

from __future__ import annotations

from typing import Any

from django.contrib import messages
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.translation import override
from django.views.generic import CreateView, TemplateView, UpdateView

from apps.projects.models import Project
from apps.skills.models import SkillGroup

from ..audit import record_audit
from ..editing import AuditedFormMixin
from ..forms import BulkPublishForm, FactFormSet, HighlightFormSet, LayerFormSet, ProjectCreateForm, ProjectForm
from ..listing import BackstageListView, Filter, boolean_filter
from ..mixins import Gated


def _group_choices() -> list[tuple[str, str]]:
    return [(group.key, group.name_pt_br) for group in SkillGroup.objects.order_by("position")]


class ProjectListView(BackstageListView):
    module = "projects"
    action_permissions = {"publish": "projects.publish", "unpublish": "projects.publish"}
    template_name = "backstage/projects/list.html"
    partial_template_name = "backstage/projects/_results.html"
    title = "Projetos"
    nav_key = "projects"
    caption = "Projetos do portfólio"
    search_fields = ("name", "slug", "code", "kind_pt_br", "tagline_pt_br")
    search_label = "Buscar por nome, código ou frase"
    filters = (
        boolean_filter("publicado", "No ar", "is_published", yes="No ar", no="Fora do ar"),
        boolean_filter("demo", "Telas", "demo_screens", yes="Demonstração", no="Produto no ar"),
        Filter(
            param="barramento",
            label="Barramento",
            choices=_group_choices,
            apply=lambda qs, value: qs.filter(skills__group__key=value).distinct(),
        ),
    )
    sorts = {
        "posicao": ("Posição", "position"),
        "nome": ("Nome", "name"),
        "desde": ("Desde", "since"),
        "atualizado": ("Atualizado", "updated_at"),
    }
    default_sort = "posicao"

    def base_queryset(self):
        return Project.objects.annotate(
            skill_count=Count("skills", distinct=True),
            screen_count=Count("screens", filter=Q(screens__section="monitor"), distinct=True),
            asset_count=Count("screens__assets", distinct=True),
        )

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["can_publish"] = self.can("projects.publish")
        context["can_add"] = self.can("projects.add")
        context["can_media"] = self.can("media.view")
        return context

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        """Bulk publish / unpublish: one audit entry per project changed."""
        form = BulkPublishForm(request.POST)
        back = reverse("backstage:projects") + (f"?{request.GET.urlencode()}" if request.GET else "")
        if not form.is_valid():
            messages.error(request, "Escolha ao menos um projeto e uma ação.")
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
        verb = "no ar" if publish else "fora do ar"
        if changed:
            messages.success(request, f"{changed} projeto(s) agora {verb}.")
        else:
            messages.info(request, f"Os projetos escolhidos já estavam {verb}.")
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

    def get_crumbs(self) -> list[tuple[str, str]]:
        return [("Projetos", reverse("backstage:projects"))]


class ProjectCreateView(_ProjectFormView, CreateView):
    read_action = "add"
    write_action = "add"
    form_class = ProjectCreateForm
    title = "Novo projeto"
    audit_create_action = "project.add"
    audit_action = "project.add"
    success_message = "Projeto criado fora do ar. Publique quando estiver pronto."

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
        with override("pt-br"):
            public = reverse("projects:detail", args=[self.object.slug])
        context.update(
            public_url=public,
            can_publish=self.can("projects.publish"),
            can_delete=self.can("projects.delete"),
            can_media=self.can("media.view"),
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
        messages.success(request, "Projeto no ar." if publish else "Projeto fora do ar.")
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
        return f"Apagar {self.object.name}?"

    def get(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        self.object = self.get_object()
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context.update(
            object=self.object,
            consequences=[
                "O projeto sai do site e da lista na mesma hora.",
                f"Destaques, ficha, camadas e {self.object.screen_total} tela(s) são apagados junto.",
                "Arquivos enviados pelo backstage são removidos do disco. Os prints estáticos ficam.",
            ],
            cancel_url=reverse("backstage:project", args=[self.object.pk]),
            confirm_word=self.object.slug,
        )
        return context

    def get_crumbs(self) -> list[tuple[str, str]]:
        return [("Projetos", reverse("backstage:projects"))]

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        self.object = self.get_object()
        if request.POST.get("confirm", "").strip() != self.object.slug:
            messages.error(request, "Digite o slug do projeto para confirmar.")
            return HttpResponseRedirect(reverse("backstage:project_delete", args=[self.object.pk]))
        with transaction.atomic():
            record_audit(request, "project.delete", self.object, changes={"slug": [self.object.slug, None]})
            self.object.delete()
        messages.success(request, "Projeto apagado.")
        return HttpResponseRedirect(reverse("backstage:projects"))
