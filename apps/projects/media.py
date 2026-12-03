"""Write side of the screen media: store, replace and remove a `ScreenAsset`.

Every write runs in one transaction with the caller's own bookkeeping (`then`, the backstage's audit
entry), so the row, its file and the record of who did it land together or not at all:

- the new file is written first; if anything after it fails, it is deleted before the error goes on;
- the file it replaces, or the file of a removed asset, is deleted only after the commit
  (`models.remove_file_on_commit`), so a rollback never leaves a row pointing at nothing.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import suppress
from typing import Any

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from django.db.models import Count, Sum

from . import uploads
from .models import AssetKind, ProjectScreen, ScreenAsset, remove_file_on_commit

AfterWrite = Callable[[ScreenAsset, dict[str, list[Any]]], None]


def describe(asset: ScreenAsset | None) -> dict[str, Any] | None:
    """What an audit entry keeps of an asset: never the stored path, only what identifies the content."""
    if asset is None or not asset.pk:
        return None
    return {"bytes": asset.bytes, "sha256": asset.sha256[:16], "width": asset.width, "height": asset.height}


def store(screen: ProjectScreen, device: str, kind: str, upload: UploadedFile, then: AfterWrite) -> ScreenAsset:
    """Validate `upload` and make it the `kind` file of `screen` on `device` (replacing any previous one)."""
    processed = uploads.process(upload, kind)  # ValidationError before any write
    new_name = ""
    try:
        with transaction.atomic():
            asset = ScreenAsset.objects.select_for_update().filter(screen=screen, device=device, kind=kind).first()
            before = describe(asset)
            old_name = asset.file.name if asset else ""
            if asset is None:
                asset = ScreenAsset(screen=screen, device=device, kind=AssetKind(kind))
            asset.extension = processed.extension
            asset.width, asset.height = processed.width, processed.height
            asset.bytes = processed.size
            asset.sha256 = processed.sha256
            asset.file.save("upload", ContentFile(processed.content), save=False)
            new_name = asset.file.name
            asset.save()
            remove_file_on_commit(old_name)
            then(asset, {"file": [before, describe(asset)]})
    except BaseException:
        if new_name:
            with suppress(OSError):
                default_storage.delete(new_name)
        raise
    return asset


def remove(asset: ScreenAsset, then: AfterWrite) -> None:
    """Delete `asset`; its file goes after the commit (see `models._asset_deleted`)."""
    with transaction.atomic():
        before = describe(asset)
        then(asset, {"file": [before, None]})
        asset.delete()


def total_bytes() -> tuple[int, int]:
    """How many uploaded files there are and how much they weigh."""
    totals = ScreenAsset.objects.aggregate(count=Count("pk"), weight=Sum("bytes"))
    return totals["count"] or 0, totals["weight"] or 0
