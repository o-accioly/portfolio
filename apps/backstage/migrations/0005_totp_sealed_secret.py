"""The TOTP secret is sealed with `BACKSTAGE_TOTP_KEYS` instead of derived from the `SECRET_KEY`.

Each existing device's secret is computed the old way (`HMAC-SHA256(SECRET_KEY, "backstage-totp:" +
seed)`, first 20 bytes) and sealed with the current backstage key, so authenticators already set up
keep working. Going back drops the devices: their members set the authenticator up again.
"""

import hashlib
import hmac

from django.conf import settings
from django.db import migrations, models


def seal_existing(apps, schema_editor):
    from apps.backstage import keys

    TotpDevice = apps.get_model("backstage", "TotpDevice")
    for device in TotpDevice.objects.all():
        secret = hmac.new(
            settings.SECRET_KEY.encode(), f"backstage-totp:{device.seed}".encode(), hashlib.sha256
        ).digest()[:20]
        device.wrapped_secret = keys.wrap(secret, f"backstage-totp:{device.user_id}")
        device.save(update_fields=["wrapped_secret"])


def drop_devices(apps, schema_editor):
    apps.get_model("backstage", "RecoveryCode").objects.all().delete()
    apps.get_model("backstage", "TotpDevice").objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [("backstage", "0004_system_roles_in_english")]

    operations = [
        migrations.AddField(
            model_name="totpdevice",
            name="wrapped_secret",
            field=models.CharField(
                default="",
                help_text="The authenticator secret, sealed with the current BACKSTAGE_TOTP_KEYS key (AES-GCM).",
                max_length=128,
                verbose_name="sealed secret",
            ),
            preserve_default=False,
        ),
        migrations.RunPython(seal_existing, drop_devices),
        migrations.RemoveField(model_name="totpdevice", name="seed"),
    ]
