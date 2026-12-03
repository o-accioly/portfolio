"""Who may do what in the backstage, how they prove it, and the record of what they did.

- `Role`: a named set of codenames from the catalog (`permissions.py`) with a `rank`. System roles
  (Dono, Editor, Revisor, Analista) are created by a data migration and are read-only in the console.
- `Membership`: a user's access. One role, plus codenames granted (`extra_permissions`) or taken
  away (`revoked_permissions`) for that person only. A Django superuser is the owner and needs none.
- `TotpDevice` and `RecoveryCode`: the second factor. The TOTP secret is never stored: the row keeps
  a random seed and the secret is derived from it with the `SECRET_KEY`, so a database dump alone
  does not hand out the codes. Recovery codes are stored as keyed hashes and work once.
- `AuditLog`: append-only. The model refuses updates and deletes, and a database trigger (migration
  0002) refuses them too, except clearing `actor` when that user account is deleted.

Codename lists are checked twice: `clean()` for a readable message and a `CheckConstraint`
generated from the catalog (`<@`, "contained by"), which nothing can bypass.
"""

from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from apps.core.models import TimeStampedModel

from . import permissions as perms

CATALOG_LIST = list(perms.ALL_PERMISSIONS)


def _check_codenames(value, field: str) -> None:
    if not isinstance(value, list):
        raise ValidationError({field: "Lista de permissões inválida."})
    unknown = perms.unknown_codenames(value)
    if unknown:
        raise ValidationError({field: f"Permissões desconhecidas: {', '.join(unknown)}."})


class Role(TimeStampedModel):
    name = models.CharField("nome", max_length=60, unique=True)
    slug = models.SlugField("identificador", max_length=40, unique=True)
    description = models.CharField("descrição", max_length=200, blank=True)
    permissions = models.JSONField("permissões", default=list, blank=True)
    rank = models.PositiveSmallIntegerField(
        "nível", default=10, help_text="Quem tem nível maior gerencia quem tem nível menor (de 1 a 100)."
    )
    is_system = models.BooleanField("papel do sistema", default=False, editable=False)

    class Meta:
        verbose_name = "papel"
        verbose_name_plural = "papéis"
        ordering = ("-rank", "name")
        constraints = [
            models.CheckConstraint(
                condition=Q(permissions__contained_by=CATALOG_LIST), name="backstage_role_permissions_in_catalog"
            ),
            models.CheckConstraint(
                condition=Q(rank__gte=1, rank__lte=perms.OWNER_RANK), name="backstage_role_rank_range"
            ),
        ]

    def __str__(self) -> str:
        return self.name

    def clean(self) -> None:
        super().clean()
        _check_codenames(self.permissions, "permissions")
        self.permissions = perms.clean_codenames(self.permissions)


class MembershipQuerySet(models.QuerySet["Membership"]):
    def active(self) -> MembershipQuerySet:
        return self.filter(is_active=True, user__is_active=True)


class Membership(TimeStampedModel):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="backstage_membership", verbose_name="pessoa"
    )
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="memberships", verbose_name="papel")
    is_active = models.BooleanField("ativo", default=True)
    extra_permissions = models.JSONField("permissões a mais", default=list, blank=True)
    revoked_permissions = models.JSONField("permissões retiradas", default=list, blank=True)
    must_change_password = models.BooleanField(
        "trocar a senha no próximo acesso",
        default=False,
        help_text="Ligado quando a senha foi criada por outra pessoa.",
    )
    notes = models.CharField("observação", max_length=200, blank=True)
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="convidado por",
    )

    objects = MembershipQuerySet.as_manager()

    class Meta:
        verbose_name = "membro"
        verbose_name_plural = "membros"
        ordering = ("-role__rank", "user__username")
        constraints = [
            models.CheckConstraint(
                condition=Q(extra_permissions__contained_by=CATALOG_LIST),
                name="backstage_membership_extra_in_catalog",
            ),
            models.CheckConstraint(
                condition=Q(revoked_permissions__contained_by=CATALOG_LIST),
                name="backstage_membership_revoked_in_catalog",
            ),
        ]
        indexes = [models.Index(fields=["is_active", "role"], name="backstage_member_active_idx")]

    def __str__(self) -> str:
        return f"{self.user} · {self.role}"

    def clean(self) -> None:
        super().clean()
        _check_codenames(self.extra_permissions, "extra_permissions")
        _check_codenames(self.revoked_permissions, "revoked_permissions")
        self.extra_permissions = perms.clean_codenames(self.extra_permissions)
        self.revoked_permissions = perms.clean_codenames(self.revoked_permissions)

    def effective_permissions(self) -> frozenset[str]:
        """`(role ∪ extra) − revoked`, limited to the catalog; nothing when inactive."""
        if not self.is_active or not self.user.is_active:
            return frozenset()
        return perms.resolve(self.role.permissions or [], self.extra_permissions or [], self.revoked_permissions or [])

    def has_perm(self, codename: str) -> bool:
        return codename in self.effective_permissions()

    @property
    def rank(self) -> int:
        return self.role.rank


class TotpDevice(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="backstage_totp", verbose_name="pessoa"
    )
    seed = models.CharField("semente", max_length=64, help_text="O segredo é derivado dela com a SECRET_KEY.")
    confirmed_at = models.DateTimeField("ativado em")
    last_step = models.BigIntegerField("último código usado", default=0, help_text="Impede reusar um código.")

    class Meta:
        verbose_name = "verificação em duas etapas"
        verbose_name_plural = "verificações em duas etapas"

    def __str__(self) -> str:
        return f"2FA · {self.user}"


class RecoveryCode(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="backstage_recovery_codes"
    )
    code_hash = models.CharField("hash", max_length=64, unique=True)
    used_at = models.DateTimeField("usado em", null=True, blank=True)
    created_at = models.DateTimeField("criado em", auto_now_add=True)

    class Meta:
        verbose_name = "código de recuperação"
        verbose_name_plural = "códigos de recuperação"
        indexes = [models.Index(fields=["user", "used_at"], name="backstage_recovery_user_idx")]

    def __str__(self) -> str:
        return f"Código de recuperação · {self.user}"


class AuditLogQuerySet(models.QuerySet["AuditLog"]):
    def update(self, **kwargs):
        raise PermissionError("The audit log is append-only.")

    def delete(self):
        raise PermissionError("The audit log is append-only.")


class AuditLog(models.Model):
    """One row per write in the backstage (and per sign-in event). Written only by `audit.record_audit`."""

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="quem",
    )
    actor_label = models.CharField("quem (no momento)", max_length=150, blank=True)
    action = models.CharField("ação", max_length=40)
    target_type = models.CharField("tipo do alvo", max_length=60, blank=True)
    target_id = models.CharField("id do alvo", max_length=40, blank=True)
    target_repr = models.CharField("alvo", max_length=200, blank=True)
    changes = models.JSONField("mudanças", default=dict, blank=True)
    ip_hash = models.CharField("hash do IP", max_length=64, blank=True)
    user_agent = models.CharField("navegador", max_length=160, blank=True)
    request_id = models.CharField("requisição", max_length=32, blank=True)
    created_at = models.DateTimeField("quando", auto_now_add=True)

    objects = AuditLogQuerySet.as_manager()

    class Meta:
        verbose_name = "registro de auditoria"
        verbose_name_plural = "auditoria"
        ordering = ("-created_at", "-pk")
        indexes = [
            models.Index(fields=["-created_at"], name="backstage_audit_created_idx"),
            models.Index(fields=["actor", "-created_at"], name="backstage_audit_actor_idx"),
            models.Index(fields=["action", "-created_at"], name="backstage_audit_action_idx"),
            models.Index(fields=["target_type", "target_id"], name="backstage_audit_target_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.action} · {self.target_repr}"

    def save(self, *args, **kwargs) -> None:
        if not self._state.adding:
            raise PermissionError("The audit log is append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("The audit log is append-only.")
