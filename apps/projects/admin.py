"""Admin for the projects, laid out for Jazzmin.

Translated fields show as one tab per language (modeltranslation's tabbed admin). The list shows
each project's cover straight from the screenshot manifest (no query), counts its technologies and
screens with annotations, and filters by publication, demo screens, presence of a public site,
missing translations and skill group, with facet counts.

Screens, uploaded files, video conversions and old addresses have their own lists. Uploaded files
and conversions are read-only here: they are written by the upload pipeline and the media worker
(checked bytes, re-encoded images, transcoded videos) and removed through the backstage, which
audits it; the admin only lets you find and inspect them.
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

from apps.core.admin import BaseAdmin, ReadOnlyAdmin, confirm_action, period_filter
from apps.core.cache import bump_version
from apps.skills.models import Skill

from .devices import DEFAULT_DEVICE
from .models import (
    LayerKind,
    Project,
    ProjectFact,
    ProjectHighlight,
    ProjectLayer,
    ProjectScreen,
    ScreenAsset,
    SlugRedirect,
    TranscodeJob,
)
from .shots import shots_for


class PublicSiteFilter(admin.SimpleListFilter):
    title = "public address"
    parameter_name = "public"

    def lookups(self, request, model_admin):
        return (("site", "Live website"), ("repo", "Repository only"), ("none", "Private"))

    def queryset(self, request, queryset):
        match self.value():
            case "site":
                return queryset.exclude(url="")
            case "repo":
                return queryset.filter(url="").exclude(repo="")
            case "none":
                return queryset.filter(url="", repo="")
        return queryset


class TranslationGapFilter(admin.SimpleListFilter):
    """Projects whose Portuguese or Spanish text is missing somewhere (the site falls back to English)."""

    title = "translation"
    parameter_name = "translation"
    FIELDS = ("kind", "tagline", "role", "problem", "built", "runs")

    def lookups(self, request, model_admin):
        return (("pt_br", "Portuguese missing"), ("es", "Spanish missing"), ("complete", "Complete"))

    def _gap(self, code: str) -> Q:
        gap = Q()
        for name in self.FIELDS:
            gap |= Q(**{f"{name}_{code}": ""}) | Q(**{f"{name}_{code}__isnull": True})
        return gap

    def queryset(self, request, queryset):
        match self.value():
            case "pt_br" | "es" as code:
                return queryset.filter(self._gap(code))
            case "complete":
                return queryset.exclude(self._gap("pt_br")).exclude(self._gap("es"))
        return queryset


class HasUploadFilter(admin.SimpleListFilter):
    title = "uploaded files"
    parameter_name = "uploads"

    def lookups(self, request, model_admin):
        return (("yes", "Has uploads"), ("no", "Static captures only"))

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.filter(asset_count__gt=0)
        if self.value() == "no":
            return queryset.filter(asset_count=0)
        return queryset


class MediaTypeFilter(admin.SimpleListFilter):
    title = "media"
    parameter_name = "media"

    def lookups(self, request, model_admin):
        return (("image", "Images"), ("video", "Videos"))

    def queryset(self, request, queryset):
        if self.value() == "image":
            return queryset.filter(kind__in=ScreenAsset.IMAGE_KINDS)
        if self.value() == "video":
            return queryset.filter(kind__in=ScreenAsset.VIDEO_KINDS)
        return queryset


def bytesize(value: int | None) -> str:
    size = float(value or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return "—"


@admin.register(LayerKind)
class LayerKindAdmin(BaseAdmin, TabbedTranslationAdmin):
    list_display = ("name", "key", "usage", "position")
    list_editable = ("position",)
    search_fields = ("name", "key")
    search_help_text = "Search by name or key."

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

    @admin.display(description="projects", ordering="usage_count")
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
    show_change_link = True


class SlugRedirectInline(admin.TabularInline):
    """Old addresses of this project: written by the slug change itself, never typed by hand."""

    model = SlugRedirect
    extra = 0
    fields = ("old_slug", "created_at")
    readonly_fields = fields
    ordering = ("old_slug",)
    verbose_name = "old address"
    verbose_name_plural = "old addresses (they redirect here with a 301)"

    def has_add_permission(self, request: HttpRequest, obj=None) -> bool:
        return False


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
        TranslationGapFilter,
        ("skills__group", admin.RelatedOnlyFieldListFilter),
        "since",
    )
    search_fields = ("name", "^slug", "=code", "kind", "tagline", "host")
    search_help_text = "Search by name, the start of the slug, the exact code, type, tagline or address."
    ordering = ("position", "pk")
    prepopulated_fields = {"slug": ("name",)}
    autocomplete_fields = ("skills",)
    readonly_fields = ("cover_large", "created_at", "updated_at")
    inlines = (HighlightInline, FactInline, LayerInline, ScreenInline, SlugRedirectInline)
    actions = ("publish", "unpublish")
    fieldsets = (
        ("Identity", {"fields": ("cover_large", "name", "slug", "code", "kind", "tagline", "role", "since")}),
        ("Addresses", {"fields": ("url", "repo", "host")}),
        ("Story", {"fields": ("problem", "built", "runs")}),
        ("Monitor", {"fields": ("demo_screens", "illustration"), "classes": ("collapse",)}),
        ("Technologies", {"fields": ("skills",)}),
        ("Publication", {"fields": ("is_published", "position", "created_at", "updated_at")}),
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
        with override("en"):
            return reverse("projects:detail", args=[obj.slug])

    # ---- columns --------------------------------------------------------------------------

    def _cover_src(self, obj: Project) -> str:
        shots = shots_for(obj.slug)
        device = DEFAULT_DEVICE if DEFAULT_DEVICE in shots else next(iter(shots), None)
        if device is None:
            return ""
        first = shots[device][0]
        return first.top or first.full

    @admin.display(description="cover")
    def cover(self, obj: Project) -> str:
        src = self._cover_src(obj)
        if not src:
            return "—"
        return format_html('<img class="admin-cover" src="{}" alt="" width="96" height="60" loading="lazy">', src)

    @admin.display(description="cover")
    def cover_large(self, obj: Project) -> str:
        src = self._cover_src(obj) if obj.pk else ""
        if not src:
            return "No capture in static/shots/ (or upload one in the backstage)."
        return format_html('<img class="admin-cover-large" src="{}" alt="" width="360" loading="lazy">', src)

    @admin.display(description="address", ordering="host")
    def public_address(self, obj: Project) -> str:
        link = obj.url or obj.repo
        if not link:
            return "private"
        return format_html('<a href="{}" rel="noopener noreferrer" target="_blank">{}</a>', link, obj.host or link)

    @admin.display(description="technologies", ordering="skill_total_count")
    def skill_total(self, obj: Project) -> int:
        return obj.skill_total_count  # type: ignore[attr-defined]

    @admin.display(description="screens", ordering="screen_total_count")
    def screen_total(self, obj: Project) -> int:
        return obj.screen_total_count  # type: ignore[attr-defined]

    # ---- actions --------------------------------------------------------------------------

    @admin.action(description="Publish the selected projects", permissions=["change"])
    def publish(self, request: HttpRequest, queryset: QuerySet[Project]) -> None:
        changed = list(queryset.filter(is_published=False))
        Project.objects.filter(pk__in=[p.pk for p in changed]).update(is_published=True)
        bump_version()  # update() sends no signal
        self.log_bulk_change(request, changed, "Published from the list.")
        self.message_user(request, f"{len(changed)} project(s) published.", messages.SUCCESS)

    @admin.action(description="Unpublish the selected projects", permissions=["change"])
    def unpublish(self, request: HttpRequest, queryset: QuerySet[Project]):
        live = queryset.filter(is_published=True)
        page = confirm_action(
            self,
            request,
            live,
            title="Take projects offline",
            consequences=[
                "They leave the site at once: every list that shows projects reads only the published ones.",
                "Their pages answer 404 until they are published again; nothing is deleted.",
            ],
            confirm_label="Take offline",
        )
        if page is not None:
            return page
        changed = list(live)
        Project.objects.filter(pk__in=[p.pk for p in changed]).update(is_published=False)
        bump_version()
        self.log_bulk_change(request, changed, "Taken offline from the list.")
        self.message_user(request, f"{len(changed)} project(s) taken offline.", messages.WARNING)
        return None


# ---- screens, uploaded files, conversions, old addresses ------------------------------------


class ScreenAssetInline(admin.TabularInline):
    model = ScreenAsset
    extra = 0
    fields = ("device", "kind", "file_link", "dimensions", "size", "created_at")
    readonly_fields = fields
    ordering = ("device", "kind")
    can_delete = False

    def has_add_permission(self, request: HttpRequest, obj=None) -> bool:
        return False

    @admin.display(description="file")
    def file_link(self, obj: ScreenAsset) -> str:
        return format_html('<a href="{}" target="_blank" rel="noopener">{}</a>', obj.file.url, obj.file.name)

    @admin.display(description="size")
    def size(self, obj: ScreenAsset) -> str:
        return bytesize(obj.bytes)

    @admin.display(description="pixels")
    def dimensions(self, obj: ScreenAsset) -> str:
        return f"{obj.width}×{obj.height}" if obj.width and obj.height else "—"


@admin.register(ProjectScreen)
class ProjectScreenAdmin(BaseAdmin, TabbedTranslationAdmin):
    list_display = ("caption", "project", "section", "key", "asset_total", "position")
    list_display_links = ("caption",)
    list_editable = ("position",)
    list_filter = ("section", HasUploadFilter, ("project", admin.RelatedOnlyFieldListFilter))
    list_select_related = ("project",)
    search_fields = ("caption", "key", "project__name", "project__slug")
    search_help_text = "Search by caption, file name or project."
    autocomplete_fields = ("project",)
    ordering = ("project__position", "section", "position")
    inlines = (ScreenAssetInline,)
    fieldsets = (
        (None, {"fields": ("project", "section", "key", "position")}),
        ("Caption", {"fields": ("caption",)}),
    )

    def get_queryset(self, request: HttpRequest) -> QuerySet[ProjectScreen]:
        return super().get_queryset(request).annotate(asset_count=Count("assets"))

    def get_readonly_fields(self, request: HttpRequest, obj=None):
        # Section and key name the static capture files: fixed once the screen exists.
        return ("project", "section", "key") if obj is not None else ()

    @admin.display(description="uploaded files", ordering="asset_count")
    def asset_total(self, obj: ProjectScreen) -> int:
        return obj.asset_count  # type: ignore[attr-defined]

    def view_on_site(self, obj: ProjectScreen) -> str:
        with override("en"):
            return reverse("projects:detail", args=[obj.project.slug])


@admin.register(ScreenAsset)
class ScreenAssetAdmin(ReadOnlyAdmin):
    list_display = ("preview", "screen", "project", "device", "kind", "dimensions", "size", "created_at")
    list_display_links = ("preview", "screen")
    list_filter = (
        MediaTypeFilter,
        "kind",
        "device",
        period_filter("created_at"),
        ("screen__project", admin.RelatedOnlyFieldListFilter),
    )
    list_select_related = ("screen__project",)
    date_hierarchy = "created_at"
    search_fields = ("screen__key", "screen__caption", "screen__project__name", "^sha256")
    search_help_text = "Search by screen, caption, project or the start of the SHA-256."
    ordering = ("-created_at", "-pk")
    show_full_result_count = False
    fields = ("preview_large", "screen", "device", "kind", "file", "dimensions", "size", "sha256", "created_at")
    readonly_fields = fields

    @admin.display(description="project", ordering="screen__project__name")
    def project(self, obj: ScreenAsset) -> str:
        return obj.screen.project.name

    @admin.display(description="size", ordering="bytes")
    def size(self, obj: ScreenAsset) -> str:
        return bytesize(obj.bytes)

    @admin.display(description="pixels")
    def dimensions(self, obj: ScreenAsset) -> str:
        return f"{obj.width}×{obj.height}" if obj.width and obj.height else "—"

    @admin.display(description="file")
    def preview(self, obj: ScreenAsset) -> str:
        if obj.is_video:
            return "video"
        return format_html(
            '<img class="admin-cover" src="{}" alt="" width="96" height="60" loading="lazy">', obj.file.url
        )

    @admin.display(description="preview")
    def preview_large(self, obj: ScreenAsset) -> str:
        if obj.is_video:
            return format_html('<a href="{}" target="_blank" rel="noopener">Open the video</a>', obj.file.url)
        return format_html('<img class="admin-cover-large" src="{}" alt="" width="360" loading="lazy">', obj.file.url)

    def view_on_site(self, obj: ScreenAsset) -> str:
        with override("en"):
            return reverse("projects:detail", args=[obj.screen.project.slug])


@admin.register(TranscodeJob)
class TranscodeJobAdmin(ReadOnlyAdmin):
    """The media worker's queue, to read: a stuck or failed conversion is found here."""

    list_display = (
        "created_at",
        "screen",
        "device",
        "kind",
        "status",
        "attempts",
        "size",
        "error_short",
        "finished_at",
    )
    list_filter = ("status", "kind", "device", period_filter("created_at"))
    list_select_related = ("screen__project", "uploaded_by")
    date_hierarchy = "created_at"
    search_fields = ("screen__key", "screen__project__name", "error")
    search_help_text = "Search by screen, project or error."
    ordering = ("-created_at", "-pk")
    fields = (
        "screen",
        "device",
        "kind",
        "status",
        "attempts",
        "error",
        "size",
        "sha256",
        "uploaded_by",
        "run_after",
        "started_at",
        "finished_at",
        "created_at",
    )
    readonly_fields = fields

    @admin.display(description="size", ordering="bytes")
    def size(self, obj: TranscodeJob) -> str:
        return bytesize(obj.bytes)

    @admin.display(description="error")
    def error_short(self, obj: TranscodeJob) -> str:
        return (obj.error[:60] + "…") if len(obj.error) > 60 else (obj.error or "—")


@admin.register(SlugRedirect)
class SlugRedirectAdmin(BaseAdmin):
    """A project's previous addresses. Deleting one makes its old links answer 404."""

    list_display = ("old_address", "project", "new_address", "created_at")
    list_filter = (("project", admin.RelatedOnlyFieldListFilter), period_filter("created_at"))
    list_select_related = ("project",)
    search_fields = ("old_slug", "project__slug", "project__name")
    search_help_text = "Search by the old slug or the project."
    autocomplete_fields = ("project",)
    date_hierarchy = "created_at"
    ordering = ("old_slug",)
    readonly_fields = ("created_at", "updated_at")
    fieldsets = (
        (None, {"fields": ("old_slug", "project")}),
        ("Record", {"fields": ("created_at", "updated_at"), "classes": ("collapse",)}),
    )

    @admin.display(description="old address", ordering="old_slug")
    def old_address(self, obj: SlugRedirect) -> str:
        return f"/projects/{obj.old_slug}/"

    @admin.display(description="now", ordering="project__slug")
    def new_address(self, obj: SlugRedirect) -> str:
        return f"/projects/{obj.project.slug}/"

    def view_on_site(self, obj: SlugRedirect) -> str:
        """The old address itself: following it proves the 301."""
        with override("en"):
            return reverse("projects:detail", args=[obj.old_slug])
