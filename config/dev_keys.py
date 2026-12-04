"""Throwaway keys for development and tests, importable by the settings files without loading an app.

The deploy check (`apps.backstage.checks`) refuses them, so a production that forgot its own key
does not start.
"""

#: The backstage's `BACKSTAGE_TOTP_KEYS` outside production.
DEV_TOTP_KEY = "dev-only-backstage-totp-key-not-a-secret-0123456789"
