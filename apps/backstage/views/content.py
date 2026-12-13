"""Technologies, the author's profile, the career timeline and the legal documents."""

from __future__ import annotations

from datetime import date
from typing import Any

from django.contrib import messages
from django.db import transaction
from django.db.models import Count, Model
from django.forms import ModelForm
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import override
from django.views.generic import CreateView, TemplateView, UpdateView

from apps.legal.models import LegalDocument
from apps.profile.models import CareerTrack, Profile
from apps.skills.models import Skill, SkillGroup

from ..audit import diff, record_audit, snapshot
from ..editing import AuditedFormMixin
from ..forms import (
    CareerTrackForm,
    LegalDocumentForm,
    LegalPublishForm,
    LegalSectionFormSet,
    ProfileForm,
    SkillCreateForm,
    SkillForm,
    SkillGroupForm,
    next_version,
)
from ..mixins import Gated

# ---- skills ---------------------------------------------------------------------------------------


class SkillsView(Gated, TemplateView):
    module = "skills"
    template_name = "backstage/skills/index.html"
    title = "Technologies"
    nav_key = "skills"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        groups = list(
            SkillGroup.objects.order_by("position")
            .prefetch_related("skills")
            .annotate(project_total=Count("skills__projects", distinct=True))
        )
        usage = dict(Skill.objects.annotate(n=Count("projects")).values_list("pk", "n"))
        context.update(
            groups=groups,
            usage=usage,
            skill_total=sum(len(group.skills.all()) for group in groups),
            unused_total=(unused := sum(1 for count in usage.values() if not count)),
            unused_alert=[
                {
                    "text": f"{unused} technolog{'y is' if unused == 1 else 'ies are'} in no project yet "
                    "(the zeros below). Tick them in a project or leave them as skills only.",
                    "url": "",
                    "action": "",
                }
            ]
            if unused
            else [],
        )
        return context


class _SkillFormView(AuditedFormMixin, Gated):
    module = "skills"
    write_action = "edit"
    model: type[Model] = Skill
    template_name = "backstage/form_page.html"
    nav_key = "skills"

    def get_success_url(self) -> str:
        return reverse("backstage:skills")

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context.update(can_edit=self.can(f"skills.{self.write_action}"), cancel_url=reverse("backstage:skills"))
        return context


class SkillEditView(_SkillFormView, UpdateView):
    form_class: type[ModelForm] = SkillForm
    audit_action = "skill.edit"

    def get_title(self) -> str:
        return self.object.name


class SkillGroupEditView(SkillEditView):
    model = SkillGroup
    form_class = SkillGroupForm
    audit_action = "skillgroup.edit"


class SkillCreateView(_SkillFormView, CreateView):
    read_action = "add"
    write_action = "add"
    form_class = SkillCreateForm
    title = "New technology"
    audit_action = "skill.add"
    audit_create_action = "skill.add"
    success_message = "Technology added. You can now select it when editing a project."

    def get_initial(self) -> dict[str, Any]:
        bus = SkillGroup.objects.filter(key=self.request.GET.get("bus", "")).first()
        return {"group": bus.pk} if bus else {}


# ---- profile ----------------------------------------------------------------------------------


class ProfileView(AuditedFormMixin, Gated, UpdateView):
    module = "profile"
    write_action = "edit"
    form_class = ProfileForm
    template_name = "backstage/profile.html"
    title = "Profile"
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
        context.update(can_edit=self.can("profile.edit"), track_total=CareerTrack.objects.count())
        return context


# ---- career -------------------------------------------------------------------------------------


def timeline(tracks: list[CareerTrack], today: date | None = None) -> dict[str, Any]:
    """Each track's lane as `--left` / `--width` percentages, built here as strings: a template would
    localise the float's decimal mark (`12,5%` in pt-BR) and break the style."""
    today = today or timezone.localdate()
    if not tracks:
        return {"rows": [], "years": []}
    first = min(track.start for track in tracks).year
    last = max((track.end or today) for track in tracks).year + 1
    span = (date(last, 1, 1) - date(first, 1, 1)).days or 1
    rows = []
    for track in tracks:
        start = (track.start - date(first, 1, 1)).days / span * 100
        end = ((track.end or today) - date(first, 1, 1)).days / span * 100
        rows.append({"track": track, "left": f"{start:.2f}%", "width": f"{max(end - start, 0.8):.2f}%"})
    years = [
        {"year": year, "left": f"{(date(year, 1, 1) - date(first, 1, 1)).days / span * 100:.2f}%"}
        # About five marks whatever the span, so the labels fit a phone's width too.
        for year in range(first, last + 1, max(1, round((last - first) / 5)))
    ]
    return {"rows": rows, "years": years}


class CareerListView(Gated, TemplateView):
    module = "profile"
    template_name = "backstage/career/list.html"
    title = "Career"
    nav_key = "career"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        tracks = list(CareerTrack.objects.select_related("group").order_by("position", "pk"))
        context.update(
            tracks=tracks,
            timeline=timeline(tracks),
            ongoing=sum(1 for track in tracks if track.end is None),
        )
        return context


class _CareerFormView(AuditedFormMixin, Gated):
    module = "profile"
    model = CareerTrack
    form_class = CareerTrackForm
    template_name = "backstage/career/form.html"
    nav_key = "career"

    def get_queryset(self):
        return CareerTrack.objects.select_related("group")

    def get_success_url(self) -> str:
        return reverse("backstage:career")

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context.update(can_edit=self.can("profile.edit"), cancel_url=reverse("backstage:career"))
        return context


class CareerEditView(_CareerFormView, UpdateView):
    """One track: its text (`profile.edit`) and, in the danger zone, its removal (also `profile.edit`)."""

    action_permissions = {"save": "profile.edit", "delete": "profile.edit"}
    audit_action = "career.edit"

    def get_title(self) -> str:
        return self.object.name

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        if request.POST.get("action") == "delete":
            return self.delete_track(request)
        return super().post(request, *args, **kwargs)

    def delete_track(self, request: HttpRequest) -> HttpResponse:
        track = get_object_or_404(CareerTrack, pk=self.kwargs["pk"])
        with transaction.atomic():
            record_audit(request, "career.delete", track, changes={"key": [track.key, None]})
            track.delete()
        messages.success(request, f"“{track.name}” left the timeline.")
        return HttpResponseRedirect(reverse("backstage:career"))


class CareerCreateView(_CareerFormView, CreateView):
    read_action = "edit"
    action_permissions = {"save": "profile.edit"}
    title = "New career track"
    audit_action = "career.add"
    audit_create_action = "career.add"
    success_message = "Track added to the timeline."

    def get_initial(self) -> dict[str, Any]:
        last = CareerTrack.objects.order_by("-position").values_list("position", flat=True).first()
        return {"position": (last or 0) + 1}


# ---- legal -------------------------------------------------------------------------------------


class LegalListView(Gated, TemplateView):
    module = "legal"
    template_name = "backstage/legal/index.html"
    title = "Legal documents"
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

    def get_success_url(self) -> str:
        return reverse("backstage:legal_document", args=[self.object.pk])

    def get_formsets(self) -> dict[str, Any]:
        data = self.request.POST if self.request.method == "POST" else None
        return {"sections": LegalSectionFormSet(data, instance=self.object, prefix="sections")}

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        kwargs.setdefault("formsets", self.get_formsets())
        context = super().get_context_data(**kwargs)
        with override("en"):
            public = reverse(f"legal:{self.object.kind}")
        suggested = next_version(self.object.version)
        context.update(
            can_edit=self.can("legal.edit"),
            can_publish=self.can("legal.publish"),
            publish_form=kwargs.get("publish_form")
            or LegalPublishForm(
                document=self.object,
                initial={
                    "version": suggested,
                    "effective_date": timezone.localdate(),
                    "is_published": True,
                },
            ),
            suggested_version=suggested,
            public_url=public,
        )
        return context

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        if request.POST.get("action") == "publish":
            return self.publish(request)
        return super().post(request, *args, **kwargs)

    def publish(self, request: HttpRequest) -> HttpResponse:
        self.object = get_object_or_404(LegalDocument, pk=self.kwargs["pk"])
        form = LegalPublishForm(request.POST, document=self.object)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(publish_form=form))
        fields = ["version", "effective_date", "is_published"]
        before = snapshot(self.object, fields)
        for name in fields:
            setattr(self.object, name, form.cleaned_data[name])
        changes = diff(before, snapshot(self.object, fields))
        if not changes:
            messages.info(request, "Nothing changed.")
            return HttpResponseRedirect(self.get_success_url())
        with transaction.atomic():
            self.object.save(update_fields=[*fields, "updated_at"])
            record_audit(request, "legal.publish", self.object, changes=changes)
        if self.object.is_published:
            messages.success(request, f"Version {self.object.version} published.")
        else:
            messages.success(request, "Document taken offline: the site shows the previous text no more.")
        return HttpResponseRedirect(self.get_success_url())
