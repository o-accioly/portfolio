# Gabriel Accioly — portfolio

**Live: [oacciolyfaz.com](https://oacciolyfaz.com)** · English, Português, Español

[![Home page of oacciolyfaz.com](static/og/home-en.jpg)](https://oacciolyfaz.com)

The site shows the products I build and run: each one is a channel on a studio mixing desk, and a single
3D device morphs between ultrawide, desktop, laptop, tablet and phone to show the real screens. The
repository is public on purpose: the code is the second half of the portfolio.

Django 6 · Postgres · Redis · Channels · Tailwind CSS v4 (standalone CLI, no Node) · ES modules without a
bundler · Docker · GitHub Actions · Dokploy.

## Where to look

If you have ten minutes, these files say the most about how I work:

| What | Where |
|---|---|
| Build once, promote the digest: provenance verified before release, deploy by digest, health-gated automatic rollback | [`release.yml`](.github/workflows/release.yml), [`scripts/deploy/dokploy.py`](scripts/deploy/dokploy.py) |
| Warm pages make zero queries; an edit shows on the next request (versioned cache bumped by signals) | [`apps/core/cache.py`](apps/core/cache.py), the query-count tests in `apps/*/tests` |
| Back office with role-based access, mandatory TOTP, append-only audit, lockout that fails closed | [`apps/backstage/security.py`](apps/backstage/security.py), [`apps/backstage/editing.py`](apps/backstage/editing.py) |
| A guard that blocks secrets, personal data and hard-coded config before every commit and in CI | [`scripts/ci/check_diff.py`](scripts/ci/check_diff.py) |
| Live cursors over WebSockets with per-IP caps and a token bucket, nothing stored | [`apps/presence/consumers.py`](apps/presence/consumers.py) |
| Consent with recorded proof (LGPD) and first-party analytics that stays aggregate without it | [`apps/consent/`](apps/consent), [`apps/analytics/`](apps/analytics) |
| Video queue on the client: one download at a time, in page order, respecting Save-Data and reduced motion | [`static/js/inside.js`](static/js/inside.js) |
| How the work is done with an AI agent, and what keeps it honest | [`docs/how-i-work.md`](docs/how-i-work.md) |

## Architecture in short

- **Data in the database, interface in code.** Projects, skills, career and profile are models with one
  column per language (django-modeltranslation), edited in the admin or the backstage. Their versioned
  state is a `seed/*.json` per app, loaded by a data migration, so a fresh database shows the whole site.
  Interface copy lives in Python dictionaries, English first, with a test that fails when the Portuguese
  or Spanish structure drifts.
- **Views read selectors, never models.** Selectors cache their projections in Redis under a version that
  a signal bumps on every write.
- **Two admins, on purpose.** The Django admin is customised table by table (facets, query caps, confirmed
  bulk actions that write history). The backstage is my own back office, ported from the pattern I use in
  my SaaS product: permissions per module and action, audit on every write, 2FA keys rotated without
  re-enrolment.
- **Security by default.** Django 6's CSP with nonces, Permissions-Policy, HSTS, COOP, a secret admin path
  with a decoy at `/admin/`, uploads re-encoded by Pillow, a non-root image without pip, and dependencies
  installed from a hash-locked file.
- **Supply chain.** CI builds the image once, publishes it to GHCR with SBOM and SLSA provenance, and a
  release only verifies and promotes that digest. Actions are pinned by SHA; CodeQL, Scorecard, Trivy and
  pip-audit run on every change.

More: [architecture](docs/architecture.md) · [operations and release](docs/operations.md) ·
[screens and content](docs/content.md) · [changelog](CHANGELOG.md).

## Run it

Postgres and Redis run in containers on loopback ports (5442 and 6382):

```bash
docker compose -f docker-compose.dev.yml up -d
python3 -m venv .venv && .venv/bin/pip install -r requirements/development.txt
cp .env.example .env
.venv/bin/python manage.py migrate
.venv/bin/python manage.py tailwind runserver
```

The site is on `http://localhost:8000`; the admin path comes from `DJANGO_ADMIN_URL` and the back office is
at `/backstage/` (`manage.py createsuperuser` first).

## Test

```bash
DJANGO_SETTINGS_MODULE=config.settings.testing .venv/bin/python manage.py test apps
scripts/ci/local_ci.sh          # every CI stage locally: lint, types, guards, migrations, tests
```

Tests run on Postgres, as in production.

## Author

Gabriel Accioly — [LinkedIn](https://www.linkedin.com/in/oaccioly) · [GitHub](https://github.com/o-accioly).
The site runs under my company, **oAccioly Faz** (OACCIOLY FAZ LTDA, CNPJ 65.469.093/0001-43).

Fonts: Anybody, Hanken Grotesk and Mynerve, self-hosted under the SIL Open Font License.
