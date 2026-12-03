"""A signed-in person's access to the backstage, and the hierarchy rules between people and roles.

`access_for(user)` answers once per request: who this is in the console (owner or member), the
resolved codenames and the rank. `None` means "no access", and the console then behaves as if it
did not exist (404).

The rank guard stops privilege escalation, in the same spirit as Diapasão's `authority_level`:

- nobody changes their own role, permissions or status;
- a member manages only members whose rank is strictly below their own (a superuser outranks all);
- a role can be assigned only at or below the assigner's rank, and edited only strictly below it;
- codenames can be granted only by someone who holds them.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from . import permissions as perms
from .models import Membership, Role


@dataclass(frozen=True)
class Access:
    user: Any
    membership: Membership | None
    permissions: frozenset[str]
    rank: int

    @property
    def is_owner(self) -> bool:
        return self.membership is None

    @property
    def role_name(self) -> str:
        return "Dono (superusuário)" if self.membership is None else self.membership.role.name

    def can(self, codename: str) -> bool:
        return codename in self.permissions

    def can_any(self, codenames: Iterable[str]) -> bool:
        return any(code in self.permissions for code in codenames)

    def can_module(self, module: str) -> bool:
        return f"{module}.view" in self.permissions


def access_for(user: Any) -> Access | None:
    if user is None or not user.is_authenticated or not user.is_active:
        return None
    if user.is_superuser:
        return Access(user=user, membership=None, permissions=perms.CATALOG, rank=perms.SUPERUSER_RANK)
    membership = Membership.objects.select_related("role", "user").filter(user=user, is_active=True).first()
    if membership is None:
        return None
    return Access(
        user=user,
        membership=membership,
        permissions=membership.effective_permissions(),
        rank=membership.role.rank,
    )


def rank_of(membership: Membership) -> int:
    return perms.SUPERUSER_RANK if membership.user.is_superuser else membership.role.rank


def can_manage_member(actor: Access, target: Membership) -> bool:
    """`actor` may edit, deactivate or reset `target`."""
    if not actor.can("team.manage"):
        return False
    if target.user_id == actor.user.pk:
        return False
    return rank_of(target) < actor.rank


def can_assign_role(actor: Access, role: Role) -> bool:
    return actor.can("team.manage") and role.rank <= actor.rank


def can_edit_role(actor: Access, role: Role) -> bool:
    return actor.can("team.manage") and not role.is_system and role.rank < actor.rank


def ungrantable(actor: Access, codenames: Iterable[str]) -> list[str]:
    """Codenames in `codenames` that `actor` does not hold and therefore cannot hand out."""
    return sorted(set(codenames) - set(actor.permissions))


def manageable_members(actor: Access):
    """Memberships `actor` may edit: strictly lower rank, not themselves, never a superuser's."""
    if not actor.can("team.manage"):
        return Membership.objects.none()
    return (
        Membership.objects.select_related("role", "user")
        .exclude(user=actor.user)
        .filter(role__rank__lt=actor.rank, user__is_superuser=False)
    )


def assignable_roles(actor: Access):
    return Role.objects.filter(rank__lte=actor.rank) if actor.can("team.manage") else Role.objects.none()


def editable_roles(actor: Access):
    if not actor.can("team.manage"):
        return Role.objects.none()
    return Role.objects.filter(is_system=False, rank__lt=actor.rank)
