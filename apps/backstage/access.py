"""A signed-in person's access to the backstage, and the hierarchy rules between people and roles.

`access_for(user)` answers once per request: who this is in the console (owner or member), the
resolved codenames and the rank. `None` means "no access", and the console then behaves as if it
did not exist (404).

The rank guard stops privilege escalation:

- nobody changes their own role, permissions or status;
- a member manages only members whose rank is strictly below their own (a superuser outranks all);
- a role can be assigned only at or below the assigner's rank, and edited only strictly below it;
- codenames can be granted only by someone who holds them.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from django.contrib.auth.models import User

from . import permissions as perms
from .models import Membership, Role


@dataclass(frozen=True)
class Access:
    user: User
    membership: Membership | None
    permissions: frozenset[str]
    rank: int

    @property
    def is_owner(self) -> bool:
        return self.membership is None

    @property
    def role_name(self) -> str:
        return "Owner (superuser)" if self.membership is None else self.membership.role.name

    def can(self, codename: str) -> bool:
        return codename in self.permissions

    @property
    def perms(self) -> MemberPerms:
        """`{% if perms_backstage.projects.publish %}` in templates (see `MemberPerms`)."""
        return MemberPerms(self)


class _ModulePerms:
    """One module's actions as attributes: `.publish` is True when the person holds `<module>.publish`."""

    __slots__ = ("_access", "_module")

    def __init__(self, access: Access, module: str) -> None:
        self._access = access
        self._module = module

    def __getattr__(self, action: str) -> bool:
        if action.startswith("_"):
            raise AttributeError(action)
        return self._access.can(f"{self._module}.{action}")


class MemberPerms:
    """The template side of `Access.can`.

    `perms_backstage.<module>.<action>` is True or False; an unknown module or action is False, never
    an error, so a typo hides a control instead of showing one. Templates hide every control the
    person could not use, and the view checks again: a hidden button never answers 403.
    """

    __slots__ = ("_access",)

    def __init__(self, access: Access) -> None:
        self._access = access

    def __getattr__(self, module: str) -> _ModulePerms:
        if module.startswith("_") or module not in perms.MODULES:
            raise AttributeError(module)
        return _ModulePerms(self._access, module)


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


def can_edit_role(actor: Access, role: Role) -> bool:
    return actor.can("team.manage") and not role.is_system and role.rank < actor.rank


def grantable(actor: Access, chosen: Iterable[str], current: Iterable[str]) -> tuple[list[str], list[str]]:
    """`(kept, refused)` when `actor` submits `chosen` codenames over the `current` ones.

    Codenames the actor does not hold are shown locked and are not posted, so they keep their current
    state; a newly chosen one the actor does not hold is refused.
    """
    chosen_set, current_set = set(perms.clean_codenames(chosen)), set(current)
    held = actor.permissions
    refused = sorted(chosen_set - held - current_set)
    return perms.clean_codenames((chosen_set & held) | (current_set - held)), refused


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
