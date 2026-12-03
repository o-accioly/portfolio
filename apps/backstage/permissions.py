"""The backstage's permission catalog: what can be done, by module, and the roles that ship with it.

A permission is a codename `"<module>.<action>"` (`"projects.publish"`). The catalog below is the
single source: role and member grants are validated against it (in `clean()` and by a database
check constraint generated from it), the navigation and every view declare one of its codenames, and
the route ratchet test (`tests/test_ratchet.py`) fails when a screen escapes it.

Resolution, the same as Diapasão's tenancy (`Membership.effective_permissions`):

    owner (superuser)  -> every codename in the catalog
    member             -> (role.permissions ∪ extra) − revoked, ∩ catalog
    inactive / none    -> nothing

Hierarchy is a number (`rank`): a member manages only members and roles strictly below their own rank,
assigns roles at or below it, and grants only codenames they hold themselves (see `rank.py`).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import TypedDict


class Module(TypedDict):
    label: str
    actions: tuple[str, ...]
    help: dict[str, str]


ACTION_LABELS: dict[str, str] = {
    "view": "Ver",
    "add": "Criar",
    "edit": "Editar",
    "publish": "Publicar",
    "delete": "Apagar",
    "upload": "Enviar",
    "export": "Exportar",
    "manage": "Gerenciar",
}

MODULES: dict[str, Module] = {
    "projects": {
        "label": "Projetos",
        "actions": ("view", "add", "edit", "publish", "delete"),
        "help": {
            "view": "Abre a lista e a ficha de cada projeto.",
            "add": "Cria projetos novos (nascem fora do ar).",
            "edit": "Muda texto, ficha, camadas, tecnologias e legendas das telas.",
            "publish": "Põe um projeto no ar ou tira do ar.",
            "delete": "Apaga um projeto com tudo o que é dele.",
        },
    },
    "media": {
        "label": "Telas e mídia",
        "actions": ("view", "upload", "delete"),
        "help": {
            "view": "Vê as telas de cada projeto e os arquivos enviados.",
            "upload": "Envia ou troca imagens e vídeos das telas.",
            "delete": "Remove arquivos enviados e telas (volta o print estático, se houver).",
        },
    },
    "skills": {
        "label": "Tecnologias",
        "actions": ("view", "edit"),
        "help": {"view": "Vê barramentos e tecnologias.", "edit": "Muda nomes, textos e ordem."},
    },
    "profile": {
        "label": "Perfil",
        "actions": ("view", "edit"),
        "help": {"view": "Vê o perfil e a trajetória.", "edit": "Muda o perfil do autor e da empresa."},
    },
    "legal": {
        "label": "Documentos legais",
        "actions": ("view", "edit", "publish"),
        "help": {
            "view": "Lê termos, privacidade e cookies.",
            "edit": "Muda o texto dos tópicos e o resumo.",
            "publish": "Publica uma nova versão (muda a data em vigor).",
        },
    },
    "analytics": {
        "label": "Audiência",
        "actions": ("view",),
        "help": {"view": "Vê as contagens diárias, sem nada que identifique quem visitou."},
    },
    "consent": {
        "label": "Consentimentos",
        "actions": ("view", "export"),
        "help": {
            "view": "Vê os registros de consentimento (identificador anônimo, nunca IP).",
            "export": "Baixa os registros em CSV, como prova para a LGPD.",
        },
    },
    "team": {
        "label": "Equipe",
        "actions": ("view", "manage"),
        "help": {
            "view": "Vê quem tem acesso e com qual papel.",
            "manage": "Convida, muda papel e permissões, desativa membros e edita papéis abaixo do seu.",
        },
    },
    "audit": {
        "label": "Auditoria",
        "actions": ("view",),
        "help": {"view": "Lê o registro de tudo o que foi feito no backstage."},
    },
}

ALL_PERMISSIONS: tuple[str, ...] = tuple(
    f"{module}.{action}" for module, spec in MODULES.items() for action in spec["actions"]
)
CATALOG = frozenset(ALL_PERMISSIONS)

#: Rank of a Django superuser: above every role, so only another superuser can touch one.
SUPERUSER_RANK = 1000
OWNER_RANK = 100


def codenames(module: str, *actions: str) -> list[str]:
    return [f"{module}.{action}" for action in actions]


class SystemRole(TypedDict):
    slug: str
    name: str
    rank: int
    description: str
    permissions: list[str]


SYSTEM_ROLES: tuple[SystemRole, ...] = (
    {
        "slug": "owner",
        "name": "Dono",
        "rank": OWNER_RANK,
        "description": "Tudo, inclusive equipe, papéis e auditoria.",
        "permissions": list(ALL_PERMISSIONS),
    },
    {
        "slug": "editor",
        "name": "Editor",
        "rank": 60,
        "description": "Cuida do conteúdo e das telas e publica; não apaga nem mexe na equipe.",
        "permissions": [
            *codenames("projects", "view", "add", "edit", "publish"),
            *codenames("media", "view", "upload"),
            *codenames("skills", "view", "edit"),
            *codenames("profile", "view", "edit"),
            *codenames("legal", "view"),
        ],
    },
    {
        "slug": "reviewer",
        "name": "Revisor",
        "rank": 20,
        "description": "Lê tudo para revisar; não muda nada, não exporta e não vê a equipe.",
        "permissions": [
            *codenames("projects", "view"),
            *codenames("media", "view"),
            *codenames("skills", "view"),
            *codenames("profile", "view"),
            *codenames("legal", "view"),
            *codenames("analytics", "view"),
            *codenames("consent", "view"),
            *codenames("audit", "view"),
        ],
    },
    {
        "slug": "analyst",
        "name": "Analista",
        "rank": 10,
        "description": "Só a audiência e os consentimentos, para leitura.",
        "permissions": [*codenames("analytics", "view"), *codenames("consent", "view")],
    },
)


def clean_codenames(values: Iterable[str] | None) -> list[str]:
    """Known codenames only, deduplicated, in catalog order."""
    wanted = set(values or ())
    return [code for code in ALL_PERMISSIONS if code in wanted]


def unknown_codenames(values: Iterable[str] | None) -> list[str]:
    return sorted({str(value) for value in values or ()} - CATALOG)


def resolve(role: Iterable[str], extra: Iterable[str], revoked: Iterable[str]) -> frozenset[str]:
    """`(role ∪ extra) − revoked`, limited to the catalog."""
    return frozenset((set(role) | set(extra)) - set(revoked)) & CATALOG


def matrix() -> list[dict]:
    """The catalog as rows for the permission matrix: one row per module, one cell per known action."""
    actions = list(ACTION_LABELS)
    rows = []
    for key, spec in MODULES.items():
        rows.append(
            {
                "key": key,
                "label": spec["label"],
                "cells": [
                    {"action": action, "code": f"{key}.{action}", "help": spec["help"].get(action, "")}
                    if action in spec["actions"]
                    else None
                    for action in actions
                ],
            }
        )
    return rows
