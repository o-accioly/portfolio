"""The products: each project, its highlights, spec sheet, system layers and captured screens.

The rows ship in `seed/projects.json`, loaded by a data migration; the images and recordings are
files under `static/shots/<slug>/`, and a `ScreenAsset` uploaded in the backstage takes the place
of the static file for the same screen, device and kind.
"""

from __future__ import annotations

import secrets

from django.core.files.storage import default_storage
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models, transaction
from django.db.models import Prefetch, Q
from django.db.models.signals import post_delete

from apps.core.models import OrderedModel, TimeStampedModel, lines
from apps.skills.models import Skill

from .devices import DEVICES


class LayerKind(OrderedModel):
    """A rack unit of the system diagram: interface, application, data, AI…"""

    key = models.SlugField("chave", max_length=20, unique=True)
    name = models.CharField("nome", max_length=60)

    class Meta(OrderedModel.Meta):
        verbose_name = "tipo de camada"
        verbose_name_plural = "tipos de camada"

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
            "screens",
        )

    def for_detail(self) -> ProjectQuerySet:
        return self.for_listing().prefetch_related(
            "facts",
            Prefetch("layers", queryset=ProjectLayer.objects.select_related("kind")),
        )


class Project(OrderedModel, TimeStampedModel):
    slug = models.SlugField("slug", max_length=40, unique=True)
    code = models.CharField(
        "código",
        max_length=2,
        unique=True,
        validators=[RegexValidator(r"^[A-Z]{2}$", "Duas letras maiúsculas.")],
        help_text="Legenda de duas letras na matriz de tecnologias.",
    )
    name = models.CharField("nome", max_length=60)
    kind = models.CharField("tipo de produto", max_length=60)
    tagline = models.CharField("frase", max_length=200)
    role = models.CharField("papel", max_length=120)
    problem = models.TextField("o problema")
    built = models.TextField("o que construí")
    runs = models.TextField("onde roda")
    illustration = models.TextField(
        "ilustração",
        blank=True,
        help_text="Sem página pública: uma palavra por linha, desenhadas no monitor.",
    )
    since = models.PositiveSmallIntegerField(
        "desde", null=True, blank=True, validators=[MinValueValidator(2000), MaxValueValidator(2100)]
    )
    url = models.URLField("site", blank=True)
    repo = models.URLField("repositório", blank=True)
    host = models.CharField("endereço exibido", max_length=80, blank=True)
    demo_screens = models.BooleanField(
        "telas de demonstração",
        default=False,
        help_text="O monitor mostra o produto rodando localmente com dados fictícios.",
    )
    is_published = models.BooleanField("publicado", default=True)
    skills = models.ManyToManyField(Skill, related_name="projects", blank=True, verbose_name="tecnologias")

    objects = ProjectQuerySet.as_manager()

    class Meta(OrderedModel.Meta):
        verbose_name = "projeto"
        verbose_name_plural = "projetos"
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
    text = models.CharField("destaque", max_length=200)

    class Meta(OrderedModel.Meta):
        verbose_name = "destaque"
        verbose_name_plural = "destaques"

    def __str__(self) -> str:
        return self.text


class ProjectFact(OrderedModel):
    """A row of the project's spec sheet ("Papel: Fundador")."""

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="facts")
    label = models.CharField("rótulo", max_length=40)
    value = models.CharField("valor", max_length=120)

    class Meta(OrderedModel.Meta):
        verbose_name = "item da ficha"
        verbose_name_plural = "ficha"

    def __str__(self) -> str:
        return f"{self.label}: {self.value}"


class ProjectLayer(OrderedModel):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="layers")
    kind = models.ForeignKey(LayerKind, on_delete=models.PROTECT, related_name="+", verbose_name="camada")
    parts = models.TextField("componentes", help_text="Um por linha.")
    note = models.TextField("o que ela faz aqui", blank=True)

    class Meta(OrderedModel.Meta):
        verbose_name = "camada"
        verbose_name_plural = "camadas"
        constraints = [models.UniqueConstraint(fields=["project", "kind"], name="layer_unique_per_project")]

    def __str__(self) -> str:
        return f"{self.project} · {self.kind}"

    @property
    def part_items(self) -> list[str]:
        return lines(self.parts)


class ProjectScreen(OrderedModel):
    """The caption of a captured page. The images themselves are files in `static/shots/<slug>/`."""

    class Section(models.TextChoices):
        MONITOR = "monitor", "Página no monitor"
        INSIDE = "inside", "Galeria por dentro"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="screens")
    section = models.CharField("onde aparece", max_length=10, choices=Section, default=Section.MONITOR)
    key = models.SlugField("arquivo", max_length=40, help_text="Nome da página no arquivo (`laptop-<nome>-full.webp`).")
    caption = models.CharField("legenda", max_length=120)

    class Meta(OrderedModel.Meta):
        verbose_name = "tela"
        verbose_name_plural = "telas"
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
    FULL = "full", "Página inteira"
    COVER = "cover", "Primeira tela (capa)"
    VIDEO_WEBM = "video_webm", "Vídeo WebM"
    VIDEO_MP4 = "video_mp4", "Vídeo MP4"
    POSTER = "poster", "Pôster do vídeo"


DEVICE_KEYS = [device.key for device in DEVICES]


class ScreenAsset(TimeStampedModel):
    """A file uploaded in the backstage for one screen, device and kind.

    When it exists it wins over the static capture of the same screen (`static/shots/`); removing it
    brings the static file back. Files are written only by `apps.projects.uploads` (re-encoded images,
    magic-byte-checked videos) and removed from disk once the transaction that dropped them commits.
    """

    Kind = AssetKind
    IMAGE_KINDS = frozenset({AssetKind.FULL, AssetKind.COVER, AssetKind.POSTER})
    VIDEO_KINDS = frozenset({AssetKind.VIDEO_WEBM, AssetKind.VIDEO_MP4})
    #: Set by the upload pipeline before saving; read by `asset_upload_to`.
    extension = "bin"

    screen = models.ForeignKey(ProjectScreen, on_delete=models.CASCADE, related_name="assets", verbose_name="tela")
    device = models.CharField("formato", max_length=10, choices=[(key, key) for key in DEVICE_KEYS])
    kind = models.CharField("tipo de arquivo", max_length=12, choices=AssetKind)
    file = models.FileField("arquivo", upload_to=asset_upload_to, max_length=200)
    width = models.PositiveIntegerField("largura", null=True, blank=True)
    height = models.PositiveIntegerField("altura", null=True, blank=True)
    bytes = models.PositiveIntegerField("tamanho (bytes)")
    sha256 = models.CharField("SHA-256", max_length=64)

    class Meta:
        verbose_name = "arquivo de tela"
        verbose_name_plural = "arquivos de tela"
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
        return self.kind in self.VIDEO_KINDS


def remove_file_on_commit(name: str) -> None:
    """Delete a stored file once the surrounding transaction commits (never on a rollback)."""
    if name:
        transaction.on_commit(lambda: default_storage.delete(name))


def _asset_deleted(sender, instance: ScreenAsset, **kwargs) -> None:
    # Also covers cascades (a screen or a project removed): the row goes, its file follows.
    remove_file_on_commit(instance.file.name)


post_delete.connect(_asset_deleted, sender=ScreenAsset, dispatch_uid="projects-screen-asset-file")
