"""The five screen formats the captures are taken in.

These are capture settings shared with `scripts/capture.py`, not editable content: a new device
needs new captures on disk, so it stays in code.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Device:
    key: str
    width: int  # CSS pixels of the captured viewport
    height: int

    @property
    def ratio(self) -> float:
        return self.width / self.height


DEVICES: tuple[Device, ...] = (
    Device("ultrawide", 2560, 1080),
    Device("desktop", 1920, 1080),
    Device("laptop", 1440, 900),
    Device("tablet", 820, 1180),
    Device("phone", 390, 844),
)
DEVICE_BY_KEY = {device.key: device for device in DEVICES}
DEFAULT_DEVICE = "laptop"
# Devices tried, in order, for the large half of a screen pair.
LARGE_DEVICES = ("laptop", "desktop", "ultrawide", "tablet")
