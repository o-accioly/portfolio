"""Re-seal every TOTP device with the current `BACKSTAGE_TOTP_KEYS` key.

Part of a key rotation: put the new key first in `BACKSTAGE_TOTP_KEYS` (keep the old one after it),
deploy, run this, then drop the old key. Devices sealed with an old key are also re-sealed on their
next good code, so this only saves waiting for everyone to sign in. Authenticators keep working:
the secret itself does not change, only the key that seals it.
"""

from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError

from apps.backstage import security


class Command(BaseCommand):
    help = "Re-seal every backstage TOTP device with the current BACKSTAGE_TOTP_KEYS key."

    def handle(self, *args, **options) -> None:
        done, unreadable = security.rewrap_all()
        self.stdout.write(f"Re-sealed {done} device(s) with the current key.")
        if unreadable:
            raise CommandError(
                f"{unreadable} device(s) do not open with any configured key: keep the old key listed, "
                "or reset those members' second factor in the console."
            )
