"""Gate before a production deploy (stdlib only, runs on the CI runner).

    python scripts/ci/release_guard.py --tag v1.2.0

Refuses to deploy unless:
- the tag looks like `vX.Y.Z`;
- the tagged commit is on `origin/main`;
- `pyproject.toml` at that commit declares the same version;
- `CHANGELOG.md` at that commit has a section for it.
Prints the previous release tag (the rollback target) on success.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tomllib

TAG = re.compile(r"^v(?P<version>\d+\.\d+\.\d+)$")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout.strip()


def check(tag: str, branch: str = "origin/main") -> tuple[list[str], str]:
    match = TAG.match(tag)
    if not match:
        return [f"{tag}: expected vX.Y.Z"], ""
    version = match["version"]
    errors = []
    commit = git("rev-list", "-n", "1", tag)
    if subprocess.run(["git", "merge-base", "--is-ancestor", commit, branch], check=False).returncode != 0:
        errors.append(f"{tag} is not on {branch}")
    declared = tomllib.loads(git("show", f"{commit}:pyproject.toml"))["project"]["version"]
    if declared != version:
        errors.append(f"pyproject.toml at {tag} says {declared}")
    if f"## [{version}]" not in git("show", f"{commit}:CHANGELOG.md"):
        errors.append(f"CHANGELOG.md at {tag} has no section for {version}")
    tags = [t for t in git("tag", "--list", "v*", "--sort=-v:refname").split() if t != tag and TAG.match(t)]
    return errors, (tags[0] if tags else "")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--branch", default="origin/main")
    args = parser.parse_args(argv)
    errors, previous = check(args.tag, args.branch)
    for error in errors:
        print(f"release guard: {error}", file=sys.stderr)
    if not errors:
        print(f"previous={previous}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
