"""`AuditedFormMixin`: a create/edit form whose save and audit entry share one transaction.

The view declares `audit_action` (and `audit_create_action` when it also creates). The mixin takes
a snapshot of the form's fields before binding, saves, takes it again and records the diff, so
every audited edit carries `{field: [before, after]}` and nothing else. Formsets (`get_formsets`)
are validated and saved in the same transaction; their changes are summarised per row.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.contrib import messages
from django.db import transaction
from django.forms import BaseInlineFormSet
from django.http import HttpResponse, HttpResponseRedirect

from .audit import diff, record_audit, snapshot

if TYPE_CHECKING:
    from django.views.generic.base import TemplateResponseMixin, View
    from django.views.generic.edit import ModelFormMixin

    class _EditView(TemplateResponseMixin, ModelFormMixin[Any, Any], View):
        """What the mixin relies on: the generic create/update view it is combined with."""

else:
    _EditView = object

FormSets = dict[str, BaseInlineFormSet]


def formset_changes(prefix: str, formset: BaseInlineFormSet) -> dict[str, list[Any]]:
    """`{"<prefix>[n].<field>": [before, after]}` for changed rows, added and removed rows."""
    changes: dict[str, list[Any]] = {}
    for index, form in enumerate(formset.forms):
        if not form.has_changed():
            continue
        label = f"{prefix}[{index}]"
        if form in formset.deleted_forms:
            if form.instance.pk:
                changes[label] = [str(form.instance), None]
            continue
        for name in form.changed_data:
            if name in ("DELETE", "id"):
                continue
            before = form.initial.get(name)
            after = form.cleaned_data.get(name)
            changes[f"{label}.{name}"] = [before, after]
    return changes


class AuditedFormMixin(_EditView):
    audit_action = ""
    audit_create_action = ""
    success_message = "Changes saved."

    def get_formsets(self) -> FormSets:
        return {}

    def audited_fields(self, form) -> list[str]:
        return [name for name in form.fields if name in {f.name for f in form._meta.model._meta.get_fields()}]

    def post(self, request, *args: Any, **kwargs: Any) -> HttpResponse:
        self.object = self.load_object()
        form = self.get_form()
        formsets = self.get_formsets()
        if form.is_valid() and all(fs.is_valid() for fs in formsets.values()):
            return self.save_all(form, formsets)
        return self.render_to_response(self.get_context_data(form=form, formsets=formsets))

    def load_object(self):
        """The row being edited (None on a create view). Must apply the same scope as GET."""
        return self.get_object() if "pk" in self.kwargs else None

    def before_save(self, form) -> None:
        """Hook to adjust `form.instance` before it is saved."""

    def save_all(self, form, formsets: FormSets) -> HttpResponse:
        creating = form.instance.pk is None
        if not creating and not form.has_changed() and not any(fs.has_changed() for fs in formsets.values()):
            # Nothing to write: no save (not even `updated_at`), so no audit entry either.
            messages.info(self.request, "Nothing changed.")
            return HttpResponseRedirect(self.get_success_url())
        fields = self.audited_fields(form)
        before = {} if creating else snapshot(type(form.instance).objects.get(pk=form.instance.pk), fields)
        with transaction.atomic():
            self.before_save(form)
            self.object = form.save()
            changes = diff(before, snapshot(self.object, fields))
            for prefix, formset in formsets.items():
                formset.instance = self.object
                changes.update(formset_changes(prefix, formset))
                formset.save()
            action = self.audit_create_action if creating and self.audit_create_action else self.audit_action
            record_audit(self.request, action, self.object, changes=changes)
        messages.success(self.request, self.success_message)
        return HttpResponseRedirect(self.get_success_url())
