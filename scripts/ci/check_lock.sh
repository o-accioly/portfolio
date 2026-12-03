#!/usr/bin/env bash
# The production lock (`requirements/production.lock.txt`, installed with hashes by the Dockerfile) must
# be exactly what pip-compile makes of `requirements/production.txt` + `constraints.txt`. CI and
# `local_ci.sh --only lockfile` run this; pip-tools is pinned in requirements/development.txt.
#
# pip-compile starts from a copy of the committed lock, so it keeps every pin that still satisfies the
# inputs instead of jumping to whatever PyPI released today: a difference means an input changed (or
# someone edited the lock by hand) and the lock was not recompiled. The header names the output file,
# so it is left out of the comparison.
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"
LOCK=requirements/production.lock.txt
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
cp "$LOCK" "$work/lock.txt"

pip-compile --quiet --generate-hashes --allow-unsafe --strip-extras \
  -c requirements/constraints.txt -o "$work/lock.txt" requirements/production.txt

if ! diff -u <(grep -v '^#' "$LOCK") <(grep -v '^#' "$work/lock.txt") >"$work/diff"; then
  cat "$work/diff"
  cat >&2 <<'TXT'

requirements/production.lock.txt está desatualizado em relação a requirements/production.txt.
Recompile e commite o resultado:
  .venv/bin/pip-compile --generate-hashes --allow-unsafe --strip-extras \
    -c requirements/constraints.txt -o requirements/production.lock.txt requirements/production.txt
TXT
  exit 1
fi
echo "lock em dia com requirements/production.txt"
