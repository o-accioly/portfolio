"""`BackstageListView`: search, filters with removable chips, sortable columns and pagination.

Every list of the console is one of these, so they all read the same query string:

- `q`: free text, split in words; each word must match one of `search_fields` (`icontains`);
- one parameter per `Filter`; a value outside the filter's choices is ignored, never trusted;
- `o`: a key of `sorts`, `-` in front for descending; anything else falls back to `default_sort`;
- `page`: clamped to the last page instead of answering 404.

A request from the console's script (`HX-Request: true`) gets only the results region
(`partial_template_name`), so typing in the search box swaps the table without reloading the page.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from django.db.models import Q, QuerySet
from django.http import QueryDict
from django.views.generic import ListView

from apps.core import periods

from .mixins import Gated, is_partial

SEARCH_MAX = 100


@dataclass(frozen=True)
class Filter:
    param: str
    label: str
    choices: Callable[[], Sequence[tuple[str, str]]]
    apply: Callable[[QuerySet, str], QuerySet]
    extra: dict[str, Any] = field(default_factory=dict)


def boolean_filter(param: str, label: str, lookup: str, yes: str = "Yes", no: str = "No") -> Filter:
    return Filter(
        param=param,
        label=label,
        choices=lambda: [("1", yes), ("0", no)],
        apply=lambda qs, value: qs.filter(**{lookup: value == "1"}),
    )


def period_filter(lookup: str) -> Filter:
    """`?period=` over a datetime field: the shared `periods.CHOICES`."""
    return Filter(
        param="period",
        label="Period",
        choices=lambda: periods.CHOICES,
        apply=lambda qs, value: qs.filter(**{f"{lookup}__gte": periods.since(int(value))}),
    )


def _url(params: QueryDict, **changes: str | None) -> str:
    query = params.copy()
    for key, value in changes.items():
        if value is None:
            query.pop(key, None)
        else:
            query[key] = value
    query.pop("page", None)
    encoded = query.urlencode()
    return f"?{encoded}" if encoded else "?"


class BackstageListView(Gated, ListView):
    paginate_by = 25
    search_fields: tuple[str, ...] = ()
    search_label = "Search"
    filters: tuple[Filter, ...] = ()
    #: `param -> (label, order_by expression)`.
    sorts: dict[str, tuple[str, str]] = {}
    default_sort = ""
    partial_template_name = ""
    #: Table caption (also read by screen readers as the table's name).
    caption = ""

    # ---- query ----------------------------------------------------------------------------------

    def search_term(self) -> str:
        return (self.request.GET.get("q") or "").strip()[:SEARCH_MAX]

    def active_filters(self) -> list[tuple[Filter, str, str]]:
        """`(filter, value, label)` for every filter whose value is one of its choices."""
        active = []
        for spec in self.filters:
            value = self.request.GET.get(spec.param)
            if value is None or value == "":
                continue
            labels = dict(spec.choices())
            if value in labels:
                active.append((spec, value, labels[value]))
        return active

    def sort_key(self) -> str:
        wanted = self.request.GET.get("o") or self.default_sort
        return wanted if wanted.lstrip("-") in self.sorts else self.default_sort

    def get_queryset(self) -> QuerySet:
        qs = self.base_queryset()
        term = self.search_term()
        if term and self.search_fields:
            for word in term.split()[:6]:
                match = Q()
                for name in self.search_fields:
                    match |= Q(**{f"{name}__icontains": word})
                qs = qs.filter(match)
        for spec, value, _ in self.active_filters():
            qs = spec.apply(qs, value)
        key = self.sort_key()
        if key:
            expression = self.sorts[key.lstrip("-")][1]
            descending = key.startswith("-") != expression.startswith("-")
            column = expression.lstrip("-")
            qs = qs.order_by(f"-{column}" if descending else column, "-pk" if descending else "pk")
        return qs

    def base_queryset(self) -> QuerySet:
        raise NotImplementedError

    def paginate_queryset(self, queryset, page_size):
        paginator = self.get_paginator(queryset, page_size)
        page = paginator.get_page(self.request.GET.get("page"))
        return paginator, page, page.object_list, page.has_other_pages()

    # ---- presentation ---------------------------------------------------------------------------

    def get_template_names(self) -> list[str]:
        if is_partial(self.request) and self.partial_template_name:
            return [self.partial_template_name]
        return super().get_template_names()

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        params = self.request.GET
        active = self.active_filters()
        selected = {spec.param: value for spec, value, _ in active}
        key = self.sort_key()
        sort_links = {}
        for name, (label, _) in self.sorts.items():
            state = "ascending" if key == name else "descending" if key == f"-{name}" else "none"
            sort_links[name] = {
                "label": label,
                "state": state,
                "url": _url(params, o=f"-{name}" if state == "ascending" else name),
            }
        context.update(
            search=self.search_term(),
            search_label=self.search_label,
            filter_specs=[
                {
                    "param": spec.param,
                    "label": spec.label,
                    "options": [
                        {"value": v, "label": lbl, "selected": selected.get(spec.param) == v}
                        for v, lbl in spec.choices()
                    ],
                }
                for spec in self.filters
            ],
            chips=[
                {"label": spec.label, "value": label, "remove": _url(params, **{spec.param: None})}
                for spec, _, label in active
            ]
            + (
                [{"label": "Search", "value": self.search_term(), "remove": _url(params, q=None)}]
                if self.search_term()
                else []
            ),
            clear_url=_url(QueryDict(mutable=True), o=params.get("o") or None)
            if (active or self.search_term())
            else "",
            sort_links=sort_links,
            sort=key,
            caption=self.caption,
            filtered=bool(active or self.search_term()),
            result_count=context["paginator"].count if context.get("paginator") else len(context["object_list"]),
        )
        return context
