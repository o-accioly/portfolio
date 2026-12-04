"""The products: each project, its highlights, spec sheet, system layers and captured screens.

The rows ship in `seed/projects.json`, loaded by a data migration; the images and recordings are
files under `static/shots/<slug>/`, and a `ScreenAsset` uploaded in the backstage takes the place
of the static file for the same screen, device and kind.
"""

from __future__ import annotations

import secrets

from django.conf import settings
from django.contrib.postgres.aggregates import JSONBAgg
from django.core.files.storage import default_storage
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models, transaction
from django.db.models import Prefetch, Q
from django.db.models.functions import JSONObject
from django.utils import timezone

from apps.core.models import OrderedModel, TimeStampedModel, lines
from apps.skills.models import Skill

from .devices import DEVICES


class LayerKind(OrderedModel):
    """A rack unit of the system diagram: interface, application, data, AI…"""

    key = models.SlugField("key", max_length=20, unique=True)
    name = models.CharField("name", max_length=60)

    class Meta(OrderedModel.Meta):
        verbose_name = "layer type"
        verbose_name_plural = "layer types"

    def __str__(self) -> str:
        return self.name


class ProjectQuerySet(models.QuerySet["Project"]):
    def published(self) -> ProjectQuerySet:
        return self.filter(is_published=True)

    def for_listing(self) -> ProjectQuerySet:
        """Everything a project card needs, in a fixed number of queries."""
        return self.prefetch_related(
            Prefetch("skills", queryset=Skill.objects.with_group()),
            "highlights",
            Prefetch("screens", queryset=ProjectScreen.objects.with_assets()),
        )

    def for_detail(self) -> ProjectQuerySet:
        return self.for_listing().prefetch_related(
            "facts",
            Prefetch("layers", queryset=ProjectLayer.objects.select_related("kind")),
        )


class Project(OrderedModel, TimeStampedModel):
    slug = models.SlugField("slug", max_length=40, unique=True)
    code = models.CharField(
        "code",
        max_length=2,
        unique=True,
        validators=[RegexValidator(r"^[A-Z]{2}$", "Two uppercase letters.")],
        help_text="Two-letter label in the technology matrix.",
    )
    name = models.CharField("name", max_length=60)
    kind = models.CharField("product type", max_length=60)
    tagline = models.CharField("tagline", max_length=200)
    role = models.CharField("role", max_length=120)
    problem = models.TextField("the problem")
    built = models.TextField("what I built")
    runs = models.TextField("where it runs")
    illustration = models.TextField(
        "illustration",
        blank=True,
        help_text="No public page: one word per line, drawn on the monitor.",
    )
    since = models.PositiveSmallIntegerField(
        "since", null=True, blank=True, validators=[MinValueValidator(2000), MaxValueValidator(2100)]
    )
    url = models.URLField("website", blank=True)
    repo = models.URLField("repository", blank=True)
    host = models.CharField("displayed address", max_length=80, blank=True)
    demo_screens = models.BooleanField(
        "demo screens",
        default=False,
        help_text="The monitor shows the product running locally with sample data.",
    )
    is_published = models.BooleanField("published", default=True)
    skills = models.ManyToManyField(Skill, related_name="projects", blank=True, verbose_name="technologies")

    objects = ProjectQuerySet.as_manager()

    class Meta(OrderedModel.Meta):
        verbose_name = "project"
        verbose_name_plural = "projects"
        indexes = [models.Index(fields=["is_published", "position"], name="project_published_idx")]
        constraints = [
            models.CheckConstraint(
                condition=Q(since__isnull=True) | Q(since__gte=2000), name="project_since_plausible"
            ),
        ]

    def __str__(self) -> str:
        return self.name

    @property
    def illustration_items(self) -> list[str]:
        return lines(self.illustration)


class ProjectHighlight(OrderedModel):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="highlights")
    text = models.CharField("highlight", max_length=200)

    class Meta(OrderedModel.Meta):
        verbose_name = "highlight"
        verbose_name_plural = "highlights"

    def __str__(self) -> str:
        return self.text


class ProjectFact(OrderedModel):
    """A row of the project's spec sheet ("Papel: Fundador")."""

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="facts")
    label = models.CharField("label", max_length=40)
    value = models.CharField("value", max_length=120)

    class Meta(OrderedModel.Meta):
        verbose_name = "spec sheet row"
        verbose_name_plural = "spec sheet"

    def __str__(self) -> str:
        return f"{self.label}: {self.value}"


class ProjectLayer(OrderedModel):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="layers")
    kind = models.ForeignKey(LayerKind, on_delete=models.PROTECT, related_name="+", verbose_name="layer")
    parts = models.TextField("components", help_text="One per line.")
    note = models.TextField("what it does here", blank=True)

    class Meta(OrderedModel.Meta):
        verbose_name = "layer"
        verbose_name_plural = "layers"
        constraints = [models.UniqueConstraint(fields=["project", "kind"], name="layer_unique_per_project")]

    def __str__(self) -> str:
        return f"{self.project} · {self.kind}"

    @property
    def part_items(self) -> list[str]:
        return lines(self.parts)


class ProjectScreenQuerySet(models.QuerySet["ProjectScreen"]):
    def with_assets(self) -> ProjectScreenQuerySet:
        """Each screen with `asset_rows`: its uploaded files as a JSON list, so a listing keeps a
        fixed number of queries however many files there are."""
        return self.annotate(
            asset_rows=JSONBAgg(
                JSONObject(
                    device="assets__device",
                    kind="assets__kind",
                    file="assets__file",
                    width="assets__width",
                    height="assets__height",
                ),
                filter=Q(assets__isnull=False),
                default=[],
            )
        )


class ProjectScreen(OrderedModel):
    """A captured page of a project and its caption.

    Its files are the static captures in `static/shots/<slug>/` or, per device and kind, a
    `ScreenAsset` uploaded in the backstage, which wins over the static file.
    """

    class Section(models.TextChoices):
        MONITOR = "monitor", "Page on the monitor"
        INSIDE = "inside", "Inside gallery"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="screens")
    section = models.CharField("where it appears", max_length=10, choices=Section, default=Section.MONITOR)
    key = models.SlugField("file", max_length=40, help_text="Page name in the file name (`laptop-<name>-full.webp`).")
    caption = models.CharField("caption", max_length=120)

    objects = ProjectScreenQuerySet.as_manager()

    class Meta(OrderedModel.Meta):
        verbose_name = "screen"
        verbose_name_plural = "screens"
        constraints = [
            models.UniqueConstraint(fields=["project", "section", "key"], name="screen_unique_per_project"),
        ]

    def __str__(self) -> str:
        return self.caption


def asset_upload_to(instance: ScreenAsset, filename: str) -> str:
    """`projects/<slug>/<random>.<ext>`: nothing of the uploaded file's name reaches the disk.

    The extension is the one the upload pipeline decided from the file's bytes (`instance.extension`),
    never the browser's; the slug comes from the database row, which is a validated `SlugField`.
    """
    return f"projects/{instance.screen.project.slug}/{secrets.token_hex(16)}.{instance.extension}"


class AssetKind(models.TextChoices):
    FULL = "full", "Full page"
    COVER = "cover", "First screen (cover)"
    VIDEO_WEBM = "video_webm", "WebM video"
    VIDEO_MP4 = "video_mp4", "MP4 video"
    POSTER = "poster", "Video poster"
    # Written by the transcoder next to every uploaded video, never uploaded by hand.
    SMALL_WEBM = "small_webm", "WebM video for phones"
    SMALL_MP4 = "small_mp4", "MP4 video for phones"


#: Still images, re-encoded as WebP on upload.
IMAGE_KINDS = frozenset({AssetKind.FULL, AssetKind.COVER, AssetKind.POSTER})
#: The recordings a person uploads; the worker converts each one.
UPLOADED_VIDEO_KINDS = frozenset({AssetKind.VIDEO_WEBM, AssetKind.VIDEO_MP4})
#: The phone renditions the worker writes from an uploaded recording, never uploaded by hand.
DERIVED_KINDS = frozenset({AssetKind.SMALL_WEBM, AssetKind.SMALL_MP4})
VIDEO_KINDS = UPLOADED_VIDEO_KINDS | DERIVED_KINDS


DEVICE_KEYS = [device.key for device in DEVICES]


class ScreenAsset(TimeStampedModel):
    """A file uploaded in the backstage for one screen, device and kind.

    When it exists it wins over the static capture of the same screen (`static/shots/`); removing it
    brings the static file back. Files are written only by `apps.projects.uploads` (re-encoded images;
    magic-byte-checked videos, transcoded into large and phone renditions plus a poster) and removed
    from disk once the transaction that dropped them commits.
    """

    Kind = AssetKind
    #: Set by the upload pipeline before saving; read by `asset_upload_to`.
    extension = "bin"

    screen = models.ForeignKey(ProjectScreen, on_delete=models.CASCADE, related_name="assets", verbose_name="screen")
    device = models.CharField("device", max_length=10, choices=[(key, key) for key in DEVICE_KEYS])
    kind = models.CharField("file type", max_length=12, choices=AssetKind)
    file = models.FileField("file", upload_to=asset_upload_to, max_length=200)
    width = models.PositiveIntegerField("width", null=True, blank=True)
    height = models.PositiveIntegerField("height", null=True, blank=True)
    bytes = models.PositiveIntegerField("size (bytes)")
    sha256 = models.CharField("SHA-256", max_length=64)

    class Meta:
        verbose_name = "screen file"
        verbose_name_plural = "screen files"
        ordering = ("screen", "device", "kind")
        constraints = [
            models.UniqueConstraint(fields=["screen", "device", "kind"], name="screen_asset_unique"),
            models.CheckConstraint(condition=Q(device__in=DEVICE_KEYS), name="screen_asset_device_valid"),
            models.CheckConstraint(condition=Q(kind__in=AssetKind.values), name="screen_asset_kind_valid"),
            models.CheckConstraint(condition=Q(bytes__gt=0), name="screen_asset_not_empty"),
        ]
        indexes = [models.Index(fields=["-created_at"], name="screen_asset_recent_idx")]

    def __str__(self) -> str:
        return f"{self.screen} · {self.device} · {self.get_kind_display()}"

    @property
    def is_video(self) -> bool:
        return self.kind in VIDEO_KINDS


def job_upload_to(instance: TranscodeJob, filename: str) -> str:
    """`transcode/<random>.<ext>`: outside `projects/`, so the public media server never serves it."""
    return f"transcode/{secrets.token_hex(16)}.{instance.extension}"


class TranscodeJob(TimeStampedModel):
    """An uploaded recording waiting for `manage.py media_worker` to turn it into web video.

    The web process only validates the upload (magic bytes, size) and stores the original here; the
    worker, the only process with ffmpeg, claims the oldest pending job, writes the renditions and
    the poster as `ScreenAsset`s and removes the original in the same transaction.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting"
        RUNNING = "running", "Converting"
        DONE = "done", "Done"
        FAILED = "failed", "Failed"

    MAX_ATTEMPTS = 3
    #: Set by the upload pipeline before saving; read by `job_upload_to`.
    extension = "bin"

    screen = models.ForeignKey(ProjectScreen, on_delete=models.CASCADE, related_name="jobs", verbose_name="screen")
    device = models.CharField("device", max_length=10, choices=[(key, key) for key in DEVICE_KEYS])
    kind = models.CharField(
        "uploaded as",
        max_length=12,
        choices=[(AssetKind.VIDEO_WEBM, AssetKind.VIDEO_WEBM.label), (AssetKind.VIDEO_MP4, AssetKind.VIDEO_MP4.label)],
    )
    original = models.FileField("original", upload_to=job_upload_to, max_length=200, blank=True)
    bytes = models.PositiveIntegerField("size (bytes)")
    sha256 = models.CharField("SHA-256", max_length=64)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="uploaded by",
    )
    status = models.CharField("status", max_length=8, choices=Status, default=Status.PENDING)
    error = models.CharField("error", max_length=200, blank=True)
    attempts = models.PositiveSmallIntegerField("attempts", default=0)
    run_after = models.DateTimeField("not before", default=timezone.now)
    started_at = models.DateTimeField("started", null=True, blank=True)
    finished_at = models.DateTimeField("finished", null=True, blank=True)

    class Meta:
        verbose_name = "video conversion"
        verbose_name_plural = "video conversions"
        ordering = ("created_at",)
        indexes = [models.Index(fields=["status", "run_after"], name="transcode_job_queue_idx")]
        constraints = [
            models.CheckConstraint(condition=Q(device__in=DEVICE_KEYS), name="transcode_job_device_valid"),
            models.CheckConstraint(
                condition=Q(kind__in=[AssetKind.VIDEO_WEBM, AssetKind.VIDEO_MP4]), name="transcode_job_kind_valid"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.screen} · {self.device} · {self.get_status_display()}"


def remove_file_on_commit(name: str | None) -> None:
    """Delete a stored file once the surrounding transaction commits (never on a rollback)."""
    if name:
        transaction.on_commit(lambda: default_storage.delete(name))


class SlugRedirect(TimeStampedModel):
    """A project's previous address. Renaming a slug keeps every old link alive with a 301."""

    old_slug = models.SlugField("old slug", max_length=40, unique=True)
    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="slug_redirects", verbose_name="project"
    )

    class Meta:
        verbose_name = "slug redirect"
        verbose_name_plural = "slug redirects"
        ordering = ("old_slug",)

    def __str__(self) -> str:
        return f"{self.old_slug} → {self.project.slug}"
