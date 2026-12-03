"""Forms of the backstage. Translated fields are edited per language column (`_en`, `_pt_br`, `_es`):
the bare field of a modeltranslation model follows the *active* language and is never written here.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from django import forms
from django.contrib.auth import get_user_model, password_validation
from django.core.exceptions import ValidationError
from django.forms import inlineformset_factory
from django.utils import timezone

from apps.legal.models import LegalDocument, LegalSection
from apps.profile.models import CareerTrack, Profile
from apps.projects.devices import DEVICES
from apps.projects.models import (
    AssetKind,
    Project,
    ProjectFact,
    ProjectHighlight,
    ProjectLayer,
    ProjectScreen,
    SlugRedirect,
)
from apps.skills.models import Skill, SkillGroup

from . import permissions as perms
from .models import Role

LANGUAGES = (("en", "English"), ("pt_br", "Portuguese"), ("es", "Spanish"))


def lang_fields(*names: str) -> list[str]:
    return [f"{name}_{code}" for name in names for code, _ in LANGUAGES]


class TranslatedMixin:
    """Groups a form's per-language fields for the language tabs; English (the source) is required."""

    translated: tuple[str, ...] = ()

    def _require_source(self) -> None:
        """The English column is required wherever the model field itself is."""
        model = self._meta.model  # type: ignore[attr-defined]
        for name in self.translated:
            field = self.fields.get(f"{name}_en")  # type: ignore[attr-defined]
            if field is not None and not model._meta.get_field(name).blank:
                field.required = True

    def language_groups(self) -> list[dict[str, Any]]:
        return [
            {
                "code": code,
                "label": label,
                "fields": (fields := [self[f"{name}_{code}"] for name in self.translated]),  # type: ignore[index]
                "invalid": any(bound.errors for bound in fields),
            }
            for code, label in LANGUAGES
        ]

    def plain_fields(self) -> list[Any]:
        names = set(lang_fields(*self.translated))
        return [bound for bound in self if bound.name not in names]  # type: ignore[attr-defined]


# ---- projects ---------------------------------------------------------------------------------


class SkillChoiceField(forms.ModelMultipleChoiceField):
    widget = forms.CheckboxSelectMultiple

    def label_from_instance(self, obj: Skill) -> str:
        return obj.name


class ProjectForm(TranslatedMixin, forms.ModelForm):
    translated = ("kind", "tagline", "role", "problem", "built", "runs", "illustration")

    skills = SkillChoiceField(queryset=Skill.objects.with_group(), required=False, label="Technologies")

    class Meta:
        model = Project
        fields = [
            "name",
            "code",
            "slug",
            "since",
            "url",
            "repo",
            "host",
            "demo_screens",
            "position",
            *lang_fields("kind", "tagline", "role", "problem", "built", "runs", "illustration"),
            "skills",
        ]
        widgets = {
            **{name: forms.Textarea(attrs={"rows": 4}) for name in lang_fields("problem", "built", "runs")},
            **{name: forms.Textarea(attrs={"rows": 3}) for name in lang_fields("illustration")},
        }

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._require_source()
        if self.instance.pk:
            # The slug is in public URLs and in the static capture folder: fixed after creation.
            self.fields["slug"].disabled = True
            self.fields["slug"].help_text = "Fixed once created: it is in the URLs and in the captures folder."

    def skill_groups(self) -> list[dict[str, Any]]:
        """The skills picker, one fieldset per bus."""
        chosen = {str(v) for v in (self["skills"].value() or [])}
        groups: dict[int, dict[str, Any]] = {}
        for skill in self.fields["skills"].queryset:
            group = groups.setdefault(skill.group_id, {"key": skill.group.key, "label": skill.group.name, "skills": []})
            group["skills"].append({"pk": skill.pk, "label": skill.name, "checked": str(skill.pk) in chosen})
        return list(groups.values())


class ProjectCreateForm(ProjectForm):
    pass


def _inline(model, fields: list[str], widgets: dict | None = None):
    return inlineformset_factory(
        Project, model, fields=fields, extra=1, can_delete=True, widgets=widgets or {}, max_num=40, validate_max=True
    )


HighlightFormSet = _inline(ProjectHighlight, ["position", *lang_fields("text")])
FactFormSet = _inline(ProjectFact, ["position", *lang_fields("label", "value")])
LayerFormSet = _inline(
    ProjectLayer,
    ["position", "kind", *lang_fields("parts", "note")],
    {name: forms.Textarea(attrs={"rows": 3}) for name in lang_fields("parts", "note")},
)


class BulkPublishForm(forms.Form):
    action = forms.ChoiceField(choices=[("publish", "Go live"), ("unpublish", "Take offline")])
    ids = forms.ModelMultipleChoiceField(
        queryset=Project.objects.all(), error_messages={"required": "Choose at least one project."}
    )


# ---- screens and media --------------------------------------------------------------------------


class ScreenForm(TranslatedMixin, forms.ModelForm):
    translated = ("caption",)

    class Meta:
        model = ProjectScreen
        fields = ["section", "key", *lang_fields("caption")]

    def __init__(self, *args: Any, project: Project, **kwargs: Any) -> None:
        self.project = project
        super().__init__(*args, **kwargs)
        self._require_source()
        if self.instance.pk:
            self.fields["section"].disabled = True
            self.fields["key"].disabled = True

    def clean(self) -> dict[str, Any]:
        data = super().clean()
        if not self.instance.pk and data.get("key") and data.get("section"):
            taken = ProjectScreen.objects.filter(
                project=self.project, section=data["section"], key=data["key"]
            ).exists()
            if taken:
                self.add_error("key", "There is already a screen with this name in this section.")
        return data


class CaptionForm(TranslatedMixin, forms.ModelForm):
    translated = ("caption",)

    class Meta:
        model = ProjectScreen
        fields = lang_fields("caption")

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._require_source()


class UploadForm(forms.Form):
    device = forms.ChoiceField(choices=[(d.key, d.key) for d in DEVICES], label="Device")
    kind = forms.ChoiceField(choices=AssetKind.choices, label="Kind")
    file = forms.FileField(
        label="File",
        widget=forms.ClearableFileInput(attrs={"accept": "image/png,image/jpeg,image/webp,video/webm,video/mp4"}),
    )


# ---- skills, profile, legal ---------------------------------------------------------------------


class SkillForm(TranslatedMixin, forms.ModelForm):
    translated = ("name",)

    class Meta:
        model = Skill
        fields = ["key", "group", "position", "is_build_tool", *lang_fields("name")]

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._require_source()
        self.fields["key"].disabled = True


class SkillCreateForm(SkillForm):
    """A new technology: the key is chosen once (it names the skill in the seed and the CSS)."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["key"].disabled = False
        self.fields["key"].help_text = "Lower case, fixed once created: it names the technology in the seed."
        self.fields["group"].queryset = SkillGroup.objects.order_by("position")
        self.fields["group"].empty_label = None


class SkillGroupForm(TranslatedMixin, forms.ModelForm):
    translated = ("name", "service_title", "service_body", "why")

    class Meta:
        model = SkillGroup
        fields = ["position", *lang_fields("name", "service_title", "service_body", "why")]
        widgets = {name: forms.Textarea(attrs={"rows": 4}) for name in lang_fields("service_body", "why")}

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._require_source()


class ProfileForm(TranslatedMixin, forms.ModelForm):
    translated = ("headline",)

    class Meta:
        model = Profile
        fields = [
            "name",
            "alias",
            "locality",
            "country",
            "school",
            "career_start_year",
            "linkedin_url",
            "github_url",
            "brand_name",
            "company_legal_name",
            "company_cnpj",
            "company_city",
            *lang_fields("headline"),
        ]


class CareerTrackForm(TranslatedMixin, forms.ModelForm):
    translated = ("role",)

    class Meta:
        model = CareerTrack
        fields = ["key", "name", "group", "start", "end", "position", *lang_fields("role")]
        widgets = {"start": forms.DateInput(attrs={"type": "date"}), "end": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._require_source()
        self.fields["group"].queryset = SkillGroup.objects.order_by("position")
        self.fields["group"].empty_label = None
        self.fields["group"].label_from_instance = lambda group: group.name  # type: ignore[attr-defined]
        if self.instance.pk:
            self.fields["key"].disabled = True
            self.fields["key"].help_text = "Fixed once created: it names the track in the seed."

    def clean(self) -> dict[str, Any]:
        data = super().clean()
        start, end = data.get("start"), data.get("end")
        if start and end and end < start:
            self.add_error("end", "The end comes after the start.")
        return data


class LegalDocumentForm(TranslatedMixin, forms.ModelForm):
    translated = ("title", "summary")

    class Meta:
        model = LegalDocument
        fields = lang_fields("title", "summary")
        widgets = {name: forms.Textarea(attrs={"rows": 3}) for name in lang_fields("summary")}

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._require_source()


LegalSectionFormSet = inlineformset_factory(
    LegalDocument,
    LegalSection,
    fields=["position", "anchor", *lang_fields("heading", "body")],
    widgets={name: forms.Textarea(attrs={"rows": 6}) for name in lang_fields("body")},
    extra=0,
    can_delete=False,
    max_num=60,
)


def next_version(current: str, today: date | None = None) -> str:
    """The version to suggest for the next publication: today's date, with `.2`, `.3`… on the same day."""
    stamp = (today or timezone.localdate()).isoformat()
    if not current.startswith(stamp):
        return stamp
    _, _, suffix = current.partition(f"{stamp}.")
    return f"{stamp}.{int(suffix) + 1 if suffix.isdigit() else 2}"


class LegalPublishForm(forms.Form):
    """A publication: a new effective date always comes with a new version, so each text has one name."""

    version = forms.CharField(
        max_length=20, label="Version", help_text="Suggested: today's date. A new effective date needs a new version."
    )
    effective_date = forms.DateField(label="Effective from", widget=forms.DateInput(attrs={"type": "date"}))
    is_published = forms.BooleanField(required=False, initial=True, label="Published")

    def __init__(self, *args: Any, document: LegalDocument | None = None, **kwargs: Any) -> None:
        self.document = document
        super().__init__(*args, **kwargs)

    def clean_version(self) -> str:
        version = self.cleaned_data["version"].strip()
        if not version or any(ch.isspace() for ch in version):
            raise ValidationError("Use a version without spaces, like 2026-12-03.")
        return version

    def clean(self) -> dict[str, Any]:
        data = super().clean()
        doc = self.document
        if doc is None or "version" not in data or "effective_date" not in data:
            return data
        if data["version"] == doc.version and data["effective_date"] != doc.effective_date:
            self.add_error("version", f"A new effective date needs a new version (now {doc.version}).")
        return data


class RedirectDeleteForm(forms.Form):
    ids = forms.ModelMultipleChoiceField(
        queryset=SlugRedirect.objects.all(), error_messages={"required": "Choose at least one address."}
    )


# ---- team and roles -----------------------------------------------------------------------------


class PermissionsField(forms.MultipleChoiceField):
    widget = forms.CheckboxSelectMultiple

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(choices=[(code, code) for code in perms.ALL_PERMISSIONS], required=False, **kwargs)


class RoleForm(forms.ModelForm):
    permissions = PermissionsField(label="Permissions")

    class Meta:
        model = Role
        fields = ["name", "slug", "description", "rank", "permissions"]

    def __init__(self, *args: Any, actor, **kwargs: Any) -> None:
        self.actor = actor
        super().__init__(*args, **kwargs)
        self.fields[
            "rank"
        ].help_text = f"From 1 to {min(actor.rank - 1, perms.OWNER_RANK)}: always below your own rank."

    def clean_rank(self) -> int:
        rank = self.cleaned_data["rank"]
        if rank >= self.actor.rank or rank < 1:
            raise ValidationError("The rank must be below your own.")
        return rank

    def clean_permissions(self) -> list[str]:
        chosen = set(perms.clean_codenames(self.cleaned_data["permissions"]))
        held = set(self.actor.permissions)
        current = set(self.instance.permissions or []) if self.instance.pk else set()
        beyond = sorted(chosen - held - current)
        if beyond:
            raise ValidationError(f"You cannot grant what you do not have: {', '.join(beyond)}.")
        # Codenames the viewer does not hold are locked in the matrix (not posted): they stay as they were.
        return perms.clean_codenames((chosen & held) | (current - held))


User = get_user_model()


class MemberCreateForm(forms.Form):
    username = forms.CharField(max_length=150, label="Username", help_text="Letters, numbers and @ . + - _")
    first_name = forms.CharField(max_length=150, required=False, label="Name")
    email = forms.EmailField(required=False, label="Email")
    role = forms.ModelChoiceField(queryset=Role.objects.none(), label="Role")
    notes = forms.CharField(max_length=200, required=False, label="Notes")

    def __init__(self, *args: Any, roles, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["role"].queryset = roles

    def clean_username(self) -> str:
        username = self.cleaned_data["username"].strip()
        validator = User._meta.get_field("username").validators
        for check in validator:
            check(username)
        if User.objects.filter(username__iexact=username).exists():
            raise ValidationError("This username is taken.")
        return username


class MemberForm(forms.Form):
    role = forms.ModelChoiceField(queryset=Role.objects.none(), label="Role")
    is_active = forms.BooleanField(required=False, label="Access active")
    extra_permissions = PermissionsField(label="Extra permissions")
    revoked_permissions = PermissionsField(label="Revoked permissions")
    notes = forms.CharField(max_length=200, required=False, label="Notes")

    def __init__(self, *args: Any, actor, roles, current_extra: list[str] | None = None, **kwargs: Any) -> None:
        self.actor = actor
        self.current_extra = set(current_extra or [])
        super().__init__(*args, **kwargs)
        self.fields["role"].queryset = roles

    def clean_extra_permissions(self) -> list[str]:
        chosen = set(perms.clean_codenames(self.cleaned_data["extra_permissions"]))
        held = set(self.actor.permissions)
        beyond = sorted(chosen - held - self.current_extra)
        if beyond:
            raise ValidationError(f"You cannot grant what you do not have: {', '.join(beyond)}.")
        # Grants the viewer cannot hand out are shown locked (and not posted): keep them as they were.
        return perms.clean_codenames((chosen & held) | (self.current_extra - held))

    def clean_revoked_permissions(self) -> list[str]:
        return perms.clean_codenames(self.cleaned_data["revoked_permissions"])


# ---- account ------------------------------------------------------------------------------------


class LoginForm(forms.Form):
    username = forms.CharField(
        max_length=150,
        label="Username",
        widget=forms.TextInput(attrs={"autocomplete": "username", "autocapitalize": "none", "spellcheck": "false"}),
    )
    password = forms.CharField(
        max_length=128,
        label="Password",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )
    # Honeypot: hidden from people, filled in by naive bots. Any value fails the sign-in.
    website = forms.CharField(
        required=False, label="Website", widget=forms.TextInput(attrs={"autocomplete": "off", "tabindex": "-1"})
    )


class CodeForm(forms.Form):
    code = forms.CharField(
        max_length=11,
        label="Code",
        widget=forms.TextInput(
            attrs={"autocomplete": "one-time-code", "inputmode": "numeric", "pattern": "[0-9 ]*", "spellcheck": "false"}
        ),
    )


class RecoveryForm(forms.Form):
    recovery = forms.CharField(
        max_length=11,
        label="Recovery code",
        widget=forms.TextInput(attrs={"autocomplete": "off", "spellcheck": "false"}),
    )


class PasswordForm(forms.Form):
    current = forms.CharField(
        label="Current password", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "current-password"})
    )
    new1 = forms.CharField(
        label="New password", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"})
    )
    new2 = forms.CharField(
        label="Repeat the new password", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"})
    )

    def __init__(self, *args: Any, user, **kwargs: Any) -> None:
        self.user = user
        super().__init__(*args, **kwargs)
        self.fields["new1"].help_text = "At least 12 characters, not a common one and not like the username."

    def clean_current(self) -> str:
        value = self.cleaned_data["current"]
        if not self.user.check_password(value):
            raise ValidationError("Wrong current password.")
        return value

    def clean(self) -> dict[str, Any]:
        data = super().clean()
        new1, new2 = data.get("new1"), data.get("new2")
        if new1 and new2 and new1 != new2:
            self.add_error("new2", "The two passwords do not match.")
        elif new1:
            if new1 == data.get("current"):
                self.add_error("new1", "Choose a password different from the current one.")
            else:
                try:
                    password_validation.validate_password(new1, self.user)
                except ValidationError as error:
                    self.add_error("new1", error)
        return data
