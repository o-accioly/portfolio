"""Ratchet for release-note fragments (stdlib only, runs in CI before Django is set up).

    python scripts/ci/changelog_lint.py [--base origin/main]

Checks every fragment in `changelog.d/`:
- the name is `<kebab-slug>.<type>.md` with a known type;
- the text is one line, written for the visitor (no commit-style verbs, no code);
and, when `--base` is given, that a branch touching production code carries a fragment.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FRAGMENTS = ROOT / "changelog.d"
NAME = re.compile(r"^(?P<slug>[a-z0-9]+(?:-[a-z0-9]+)*)\.(?P<type>[a-z]+)\.md$")
# Commit-style openings: the note describes the site, not the change to the code.
COMMIT_VERBS = re.compile(
    r"^(adiciona|corrige|implementa|cria|remove|refatora|atualiza|ajusta|add|fix|implement|refactor)\b", re.I
)
CODE = re.compile(r"`|\b(def|class|import|settings|\.py|\.js|\.html)\b")
MAX_LENGTH = 220
# Paths whose change is visible to the visitor and so needs a fragment.
PRODUCT_PATHS = ("apps/", "templates/", "static/", "theme/", "config/")


def fragment_types() -> set[str]:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return {entry["directory"] for entry in config["tool"]["towncrier"]["type"]}


def check_fragments() -> list[str]:
    errors = []
    types = fragment_types()
    for path in sorted(FRAGMENTS.glob("*.md")):
        if path.name == "README.md" or path.name.startswith("."):
            continue
        match = NAME.match(path.name)
        if not match or match["type"] not in types:
            errors.append(f"{path.name}: use <slug>.<{'|'.join(sorted(types))}>.md")
            continue
        text = path.read_text(encoding="utf-8").strip()
        if not text:
            errors.append(f"{path.name}: empty")
        elif "\n" in text:
            errors.append(f"{path.name}: one line only")
        elif len(text) > MAX_LENGTH:
            errors.append(f"{path.name}: {len(text)} characters, keep it under {MAX_LENGTH}")
        elif COMMIT_VERBS.match(text):
            errors.append(f"{path.name}: describe what the visitor gets, not the commit ({text.split()[0]!r})")
        elif CODE.search(text):
            errors.append(f"{path.name}: no code or file names in a release note")
    return errors


def check_branch(base: str) -> list[str]:
    diff = subprocess.run(
        ["git", "diff", "--name-only", f"{base}...HEAD"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.split()
    touches_product = any(path.startswith(PRODUCT_PATHS) and "/tests/" not in path for path in diff)
    has_fragment = any(path.startswith("changelog.d/") and NAME.match(Path(path).name) for path in diff)
    # A release branch consumes the fragments into CHANGELOG.md (towncrier build): that counts.
    is_release = "CHANGELOG.md" in diff
    if touches_product and not (has_fragment or is_release):
        return ["this branch changes the site but adds no fragment to changelog.d/"]
    return []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", help="Compare the branch with this ref and require a fragment.")
    args = parser.parse_args(argv)
    errors = check_fragments() + (check_branch(args.base) if args.base else [])
    for error in errors:
        print(f"changelog: {error}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
