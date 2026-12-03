"""Admin for the projects, laid out for Jazzmin.

Translated fields show as one tab per language (modeltranslation's tabbed admin). The list shows
each project's cover straight from the screenshot manifest (no query), counts its technologies and
screens with annotations, and filters by publication, demo screens, presence of a public site and
skill group, with facet counts.
"""

from __future__ import annotations

from django.contrib import admin, messages
from django.db.models import Count, OuterRef, Q, QuerySet, Subquery
from django.db.models.functions import Coalesce
from django.http import HttpRequest
from django.urls import reverse
from django.utils.html import format_html
from django.utils.translation import override
from modeltranslation.admin import TabbedTranslationAdmin, TranslationStackedInline, TranslationTabularInline

from apps.core.admin import BaseAdmin
from apps.core.cache import bump_version
from apps.skills.models import Skill

from .devices import DEFAULT_DEVICE
from .models import LayerKind, Project, ProjectFact, ProjectHighlight, ProjectLayer, ProjectScreen
from .shots import shots_for


class PublicSiteFilter(admin.SimpleListFilter):
    title = "endereço público"
    parameter_name = "public"

    def lookups(self, request, model_admin):
        return (("site", "Tem site no ar"), ("repo", "Só repositório"), ("none", "Privado"))

    def queryset(self, request, queryset):
        match self.value():
            case "site":
                return queryset.exclude(url="")
            case "repo":
                return queryset.filter(url="").exclude(repo="")
            case "none":
                return queryset.filter(url="", repo="")
        return queryset


@admin.register(LayerKind)
class LayerKindAdmin(BaseAdmin, TabbedTranslationAdmin):
    list_display = ("name", "key", "usage", "position")
    list_editable = ("position",)
    search_fields = ("name", "key")
    search_help_text = "Busca pelo nome ou pela chave."

    def get_queryset(self, request: HttpRequest) -> QuerySet[LayerKind]:
        # ProjectLayer.kind has no reverse accessor (related_name="+"): count with a subquery.
        usage = (
            ProjectLayer.objects.filter(kind=OuterRef("pk"))
            .order_by()
            .values("kind")
            .annotate(n=Count("pk"))
            .values("n")
        )
        return super().get_queryset(request).annotate(usage_count=Coalesce(Subquery(usage), 0))

    @admin.display(description="projetos", ordering="usage_count")
    def usage(self, obj: LayerKind) -> int:
        return obj.usage_count  # type: ignore[attr-defined]


class HighlightInline(TranslationTabularInline):
    model = ProjectHighlight
    extra = 0
    fields = ("position", "text")
    ordering = ("position",)


class FactInline(TranslationTabularInline):
    model = ProjectFact
    extra = 0
    fields = ("position", "label", "value")
    ordering = ("position",)


class LayerInline(TranslationStackedInline):
    model = ProjectLayer
    extra = 0
    fields = ("position", "kind", "parts", "note")
    autocomplete_fields = ("kind",)
    ordering = ("position",)
    classes = ("collapse",)

    def get_queryset(self, request: HttpRequest) -> QuerySet[ProjectLayer]:
        return super().get_queryset(request).select_related("kind")


class ScreenInline(TranslationTabularInline):
    model = ProjectScreen
    extra = 0
    fields = ("position", "section", "key", "caption")
    ordering = ("section", "position")


@admin.register(Project)
class ProjectAdmin(BaseAdmin, TabbedTranslationAdmin):
    list_display = (
        "cover",
        "name",
        "code",
        "kind",
        "since",
        "public_address",
        "is_published",
        "demo_screens",
        "skill_total",
        "screen_total",
        "position",
    )
    list_display_links = ("cover", "name")
    list_editable = ("is_published", "position")
    list_filter = (
        "is_published",
        "demo_screens",
        PublicSiteFilter,
        ("skills__group", admin.RelatedOnlyFieldListFilter),
    )
    search_fields = ("name", "slug", "code", "kind", "tagline", "host")
    search_help_text = "Busca pelo nome, slug, código, tipo, frase ou endereço."
    prepopulated_fields = {"slug": ("name",)}
    autocomplete_fields = ("skills",)
    readonly_fields = ("cover_large", "created_at", "updated_at")
    inlines = (HighlightInline, FactInline, LayerInline, ScreenInline)
    actions = ("publish", "unpublish")
    fieldsets = (
        ("Identidade", {"fields": ("cover_large", "name", "slug", "code", "kind", "tagline", "role", "since")}),
        ("Endereços", {"fields": ("url", "repo", "host")}),
        ("História", {"fields": ("problem", "built", "runs")}),
        ("Monitor", {"fields": ("demo_screens", "illustration"), "classes": ("collapse",)}),
        ("Tecnologias", {"fields": ("skills",)}),
        ("Publicação", {"fields": ("is_published", "position", "created_at", "updated_at")}),
    )

    def get_queryset(self, request: HttpRequest) -> QuerySet[Project]:
        return (
            super()
            .get_queryset(request)
            .annotate(
                skill_total_count=Count("skills", distinct=True),
                screen_total_count=Count("screens", filter=Q(screens__section="monitor"), distinct=True),
            )
        )

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        if db_field.name == "skills":
            kwargs["queryset"] = Skill.objects.with_group()
        return super().formfield_for_manytomany(db_field, request, **kwargs)

    def view_on_site(self, obj: Project) -> str:
        with override("pt-br"):
            return reverse("projects:detail", args=[obj.slug])

    # ---- columns --------------------------------------------------------------------------

    def _cover_src(self, obj: Project) -> str:
        shots = shots_for(obj.slug)
        device = DEFAULT_DEVICE if DEFAULT_DEVICE in shots else next(iter(shots), None)
        if device is None:
            return ""
        first = shots[device][0]
        return first.top or first.full

    @admin.display(description="capa")
    def cover(self, obj: Project) -> str:
        src = self._cover_src(obj)
        if not src:
            return "—"
        return format_html('<img class="admin-cover" src="{}" alt="" width="96" height="60" loading="lazy">', src)

    @admin.display(description="capa")
    def cover_large(self, obj: Project) -> str:
        src = self._cover_src(obj) if obj.pk else ""
        if not src:
            return "Sem captura em static/shots/ (ou envie pelo backstage)."
        return format_html('<img class="admin-cover-large" src="{}" alt="" width="360" loading="lazy">', src)

    @admin.display(description="endereço", ordering="host")
    def public_address(self, obj: Project) -> str:
        link = obj.url or obj.repo
        if not link:
            return "privado"
        return format_html('<a href="{}" rel="noopener noreferrer" target="_blank">{}</a>', link, obj.host or link)

    @admin.display(description="tecnologias", ordering="skill_total_count")
    def skill_total(self, obj: Project) -> int:
        return obj.skill_total_count  # type: ignore[attr-defined]

    @admin.display(description="telas", ordering="screen_total_count")
    def screen_total(self, obj: Project) -> int:
        return obj.screen_total_count  # type: ignore[attr-defined]

    # ---- actions --------------------------------------------------------------------------

    @admin.action(description="Publicar os projetos selecionados", permissions=["change"])
    def publish(self, request: HttpRequest, queryset: QuerySet[Project]) -> None:
        count = queryset.update(is_published=True)
        bump_version()  # update() sends no signal
        self.message_user(request, f"{count} projeto(s) publicado(s).", messages.SUCCESS)

    @admin.action(description="Tirar do ar os projetos selecionados", permissions=["change"])
    def unpublish(self, request: HttpRequest, queryset: QuerySet[Project]) -> None:
        count = queryset.update(is_published=False)
        bump_version()
        self.message_user(request, f"{count} projeto(s) fora do ar.", messages.WARNING)
