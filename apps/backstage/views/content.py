"""Technologies, the author's profile and the legal documents."""

from __future__ import annotations

from typing import Any

from django.contrib import messages
from django.db import transaction
from django.db.models import Count
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.translation import override
from django.views.generic import TemplateView, UpdateView

from apps.legal.models import LegalDocument
from apps.profile.models import CareerTrack, Profile
from apps.skills.models import Skill, SkillGroup

from ..audit import diff, record_audit, snapshot
from ..editing import AuditedFormMixin
from ..forms import LegalDocumentForm, LegalPublishForm, LegalSectionFormSet, ProfileForm, SkillForm, SkillGroupForm
from ..mixins import Gated

# ---- skills ---------------------------------------------------------------------------------------


class SkillsView(Gated, TemplateView):
    module = "skills"
    template_name = "backstage/skills/index.html"
    title = "Tecnologias"
    nav_key = "skills"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        groups = (
            SkillGroup.objects.order_by("position")
            .prefetch_related("skills")
            .annotate(project_total=Count("skills__projects", distinct=True))
        )
        usage = dict(Skill.objects.annotate(n=Count("projects")).values_list("pk", "n"))
        context.update(groups=groups, usage=usage, can_edit=self.can("skills.edit"))
        return context


class SkillEditView(AuditedFormMixin, Gated, UpdateView):
    module = "skills"
    write_action = "edit"
    model = Skill
    form_class = SkillForm
    template_name = "backstage/form_page.html"
    nav_key = "skills"
    audit_action = "skill.edit"

    def get_title(self) -> str:
        return self.object.name_pt_br or self.object.name

    def get_crumbs(self) -> list[tuple[str, str]]:
        return [("Tecnologias", reverse("backstage:skills"))]

    def get_success_url(self) -> str:
        return reverse("backstage:skills")

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context.update(can_edit=self.can("skills.edit"), cancel_url=reverse("backstage:skills"))
        return context


class SkillGroupEditView(SkillEditView):
    model = SkillGroup
    form_class = SkillGroupForm
    audit_action = "skillgroup.edit"


# ---- profile ----------------------------------------------------------------------------------


class ProfileView(AuditedFormMixin, Gated, UpdateView):
    module = "profile"
    write_action = "edit"
    form_class = ProfileForm
    template_name = "backstage/profile.html"
    title = "Perfil"
    nav_key = "profile"
    audit_action = "profile.edit"

    def get_object(self, queryset=None) -> Profile:
        # Not `get_solo()`: that creates the row, and a GET never writes. The seed always ships it.
        return get_object_or_404(Profile, pk=Profile.singleton_id)

    def load_object(self):
        return self.get_object()

    def get_success_url(self) -> str:
        return reverse("backstage:profile")

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context.update(
            can_edit=self.can("profile.edit"),
            tracks=CareerTrack.objects.select_related("group").order_by("position"),
        )
        return context


# ---- legal -------------------------------------------------------------------------------------


class LegalListView(Gated, TemplateView):
    module = "legal"
    template_name = "backstage/legal/index.html"
    title = "Documentos legais"
    nav_key = "legal"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["documents"] = LegalDocument.objects.annotate(section_total=Count("sections")).order_by("kind")
        return context


class LegalEditView(AuditedFormMixin, Gated, UpdateView):
    """Text of a legal document (`legal.edit`) and its publication (`legal.publish`), on one page."""

    module = "legal"
    model = LegalDocument
    form_class = LegalDocumentForm
    template_name = "backstage/legal/form.html"
    nav_key = "legal"
    audit_action = "legal.edit"
    action_permissions = {"save": "legal.edit", "publish": "legal.publish"}

    def get_title(self) -> str:
        return self.object.get_kind_display()

    def get_crumbs(self) -> list[tuple[str, str]]:
        return [("Documentos legais", reverse("backstage:legal"))]

    def get_success_url(self) -> str:
        return reverse("backstage:legal_document", args=[self.object.pk])

    def get_formsets(self) -> dict[str, Any]:
        data = self.request.POST if self.request.method == "POST" else None
        return {"sections": LegalSectionFormSet(data, instance=self.object, prefix="sections")}

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        kwargs.setdefault("formsets", self.get_formsets())
        context = super().get_context_data(**kwargs)
        with override("pt-br"):
            public = reverse(f"legal:{self.object.kind}")
        context.update(
            can_edit=self.can("legal.edit"),
            can_publish=self.can("legal.publish"),
            publish_form=kwargs.get("publish_form")
            or LegalPublishForm(
                initial={
                    "version": self.object.version,
                    "effective_date": self.object.effective_date,
                    "is_published": self.object.is_published,
                }
            ),
            public_url=public,
        )
        return context

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        if request.POST.get("action") == "publish":
            return self.publish(request)
        return super().post(request, *args, **kwargs)

    def publish(self, request: HttpRequest) -> HttpResponse:
        self.object = get_object_or_404(LegalDocument, pk=self.kwargs["pk"])
        form = LegalPublishForm(request.POST)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(publish_form=form))
        fields = ["version", "effective_date", "is_published"]
        before = snapshot(self.object, fields)
        for name in fields:
            setattr(self.object, name, form.cleaned_data[name])
        changes = diff(before, snapshot(self.object, fields))
        if not changes:
            messages.info(request, "Nada mudou.")
            return HttpResponseRedirect(self.get_success_url())
        with transaction.atomic():
            self.object.save(update_fields=[*fields, "updated_at"])
            record_audit(request, "legal.publish", self.object, changes=changes)
        messages.success(request, "Versão publicada.")
        return HttpResponseRedirect(self.get_success_url())
