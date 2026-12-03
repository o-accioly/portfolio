"""Proof of consent: one append-only row per choice a visitor makes.

LGPD art. 8 § 2 puts the burden of proof on the controller, so every accept, reject, custom save
and withdrawal is recorded. The record is minimised: a random id shared with the visitor's consent
cookie (never a name or account), the categories, the policy version, a keyed hash of the IP
(never the IP itself) and a truncated User-Agent. Rows are never edited: `save()` refuses updates
and the admin is read-only.
"""

from __future__ import annotations

from django.db import models

USER_AGENT_LENGTH = 160


class ConsentRecord(models.Model):
    class Action(models.TextChoices):
        ACCEPT = "accept", "Aceitou"
        REJECT = "reject", "Recusou"
        CUSTOM = "custom", "Personalizou"
        WITHDRAW = "withdraw", "Retirou o consentimento"

    anon_id = models.CharField("identificador anônimo", max_length=32)
    action = models.CharField("ação", max_length=10, choices=Action.choices)
    categories = models.JSONField("categorias", default=dict)
    policy_version = models.CharField("versão da política", max_length=20)
    ip_hash = models.CharField("hash do IP", max_length=64, blank=True)
    user_agent = models.CharField("navegador", max_length=USER_AGENT_LENGTH, blank=True)
    created_at = models.DateTimeField("registrado em", auto_now_add=True)

    class Meta:
        verbose_name = "registro de consentimento"
        verbose_name_plural = "registros de consentimento"
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=["-created_at"], name="consent_created_idx"),
            models.Index(fields=["anon_id", "-created_at"], name="consent_anon_idx"),
            models.Index(fields=["action"], name="consent_action_idx"),
            models.Index(fields=["policy_version"], name="consent_version_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.get_action_display()} · {self.created_at:%Y-%m-%d %H:%M}"

    def save(self, *args, **kwargs) -> None:
        if not self._state.adding:
            raise ValueError("Consent records are append-only.")
        super().save(*args, **kwargs)

    @property
    def analytics(self) -> bool:
        return bool((self.categories or {}).get("analytics"))
