# How I work

Every commit in this repository is co-authored with Claude Code, and the trailer says so. I don't hide
it. Writing code is now the cheap part of software work. What costs something is deciding what to build,
setting the limits, reviewing what comes back and answering for it in production. This page is about
that part.

## The split

**I decide** what the product is, what it must never do, the architecture, which trade-offs to accept,
and what ships. **The agent** writes most of the code, the tests and the first draft of the docs,
inside rules that live in this repository. **Machines check** both of us: the guards and CI below don't
care who wrote the line.

Some decisions from the history of this site that the agent would not have made alone:

- **Separate apps.** The agent's first restructure put everything in one `portfolio` app. I sent it back:
  home, projects, analytics and the rest each get their own app (`apps/`).
- **English is the source language.** Text, seeds, admin and back office are written in English first.
  Portuguese and Spanish are translations, and a test checks that they keep the same structure.
- **Separate 2FA key.** The back office's 2FA secrets are encrypted with their own key ring, not with
  `DJANGO_SECRET_KEY`, so rotating one never logs anyone out of the other.
- **Build once.** CI builds the image a single time and a release promotes that digest. The server never
  compiles anything.
- **No client data, ever.** Internal screens are captured from demo environments seeded with fictitious
  companies. When a product had no demo data, a fictitious dataset was seeded just for the capture.
  Nothing real is ever blurred, because nothing real is ever captured.
- **Review as an outsider.** Before calling this version done, I had independent agents grade the
  repository the way a hiring manager would, without seeing my reasoning. Their findings became this
  cleanup: duplicated modules merged, import cycles broken, mypy turned on in CI, and this page.

## The rules the agent works under

| File | What it holds |
|---|---|
| [`CLAUDE.md`](../CLAUDE.md) | Short list of rules for every session: public repo, facts need a source, three languages, data in the database, secrets out of git |
| [`.claude/rules/`](../.claude/rules) | Git and worktree discipline, delivery (PR and release), security for a public repo, frontend process, when to delegate to sub-agents |
| [`.claude/skills/`](../.claude/skills) | Conventions loaded by path (models, views, templates, tests, changelog fragments) and the two delivery commands, `/pr` and `/release` |
| [`.claude/agents/`](../.claude/agents) | Reviewers that see only the diff, never the author's justification: `security-reviewer`, `perf-analyzer` |
| [`.claude/hooks/`](../.claude/hooks) | Block edits to `.env`, generated files and `CHANGELOG.md`; scan every write for secrets; refuse to stop with a missing migration |

Most of these files are in Portuguese, the language I work in. The code is in English.

## What every change goes through

1. **Branch and worktree.** One task, one branch, one PR into `main`. Nobody pushes to `main`.
2. **Pre-flight** (`scripts/ci/local_ci.sh --preflight`): lint, format, types, changelog fragment, secrets
   guard and missing migrations, in about a minute.
3. **Diff guard** ([`scripts/ci/check_diff.py`](../scripts/ci/check_diff.py)): blocks secrets, personal
   data, forbidden files, inline scripts and styles, and hard-coded hosts in the diff. An exception needs
   a written reason in an allowlist, and the PR has to cite it.
4. **Audit** (`/audit`): the smallest review panel that covers the diff. Security and performance review
   on every code change, interface review when templates, CSS or JS change. One verdict: block, approve
   with caveats, or approve.
5. **CI** (GitHub-hosted runners) is the gate, not my machine. It runs lint, types, bandit, pip-audit, the
   diff guard, migrations, `check --deploy`, the test suite on Postgres, an image scan with Trivy, and a
   full boot of the production compose file.
6. **Release** is a tag. The workflow verifies the image's provenance and deploys it by digest. It waits
   for `/health/` to report the new commit and rolls back by itself if that never happens.

## When it goes wrong

The first deploy of v2.0.0 took the site down for a few minutes:

- the production nginx refused an inline config;
- the health check sent a `Host` header Django rejects, so the proxy never routed to the new container.

Neither failure could appear in unit tests. Both were fixed in hotfix PRs, and the lesson became a CI
job: `compose-smoke` boots the real production compose file with throwaway secrets and fails unless
every service reports healthy. Every release has to pass it now. The story is in
[`CHANGELOG.md`](../CHANGELOG.md) and the merged pull requests.
