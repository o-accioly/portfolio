"""Read side of the author: the profile row and the career timeline."""

from __future__ import annotations

from datetime import date
from typing import Any

from apps.core.cache import cached

from .models import CareerTrack, Profile


def profile() -> Profile:
    return cached("profile", Profile.get_solo, language="all")


def timeline(today: date, now_label: str, start: date) -> dict[str, Any]:
    def build():
        return [
            {
                "key": t.key,
                "name": t.name,
                "role": t.role,
                "bus": t.group.key,
                "start": t.start,
                "end": t.end,
            }
            for t in CareerTrack.objects.select_related("group")
        ]

    tracks = cached("tracks", build)
    span = (today - start).days
    lanes = []
    for track in tracks:
        end = track["end"] or today
        lanes.append(
            {
                **track,
                # CSS values are built here: a template would localise the decimal mark.
                "left": f"{(track['start'] - start).days / span * 100:.3f}%",
                "width": f"{(end - track['start']).days / span * 100:.3f}%",
                "from": track["start"].year,
                "to": track["end"].year if track["end"] else now_label,
                "running": track["end"] is None,
            }
        )
    years = [
        {"year": year, "left": f"{(date(year, 1, 1) - start).days / span * 100:.3f}%"}
        for year in range(start.year, today.year + 1)
    ]
    return {"lanes": lanes, "years": years, "year_step": f"{365.25 / span * 100:.3f}%"}
