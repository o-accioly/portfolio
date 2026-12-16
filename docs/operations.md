# Operations and release

## Release

Release notes are built from one-line fragments in `changelog.d/` (rules in that folder's README). Version
`X.Y.Z` is prepared in a release PR (`towncrier build --version X.Y.Z` and `bump-my-version`; the
`/release` skill walks through it). It goes live when the annotated tag `vX.Y.Z` is pushed:

```bash
git tag -a vX.Y.Z -m vX.Y.Z origin/main && git push origin vX.Y.Z
```

**Build once, promote the digest.** Nothing is compiled at deploy time.

1. **CI on `main`** ([`ci.yml`](../.github/workflows/ci.yml)). Every push to `main` runs lint, types,
   tests, Trivy and a full boot of the production compose file. Only after all of them pass does the
   `publish` job build the two images (`runtime` and `worker` targets of the `Dockerfile`) and push them to
   GHCR as `ghcr.io/o-accioly/portfolio` and `ghcr.io/o-accioly/portfolio-worker`. They are tagged
   `sha-<commit>` and ship with SLSA provenance (`mode=max`), an SBOM and signed attestations. The commit
   is baked into the image, and `/health/` answers `{"status", "version", "commit"}`.
2. **Tag `vX.Y.Z`** ([`release.yml`](../.github/workflows/release.yml)). The guard
   (`scripts/ci/release_guard.py`) checks three things:
   - the tag is on `main`;
   - `pyproject.toml` declares the same version;
   - `CHANGELOG.md` has a section for it.

   The `promote` job then waits for the `sha-<tag commit>` images and their attestations (CI pushes an
   image before attesting it), and verifies their provenance with
   `gh attestation verify`: built by `ci.yml`, on `main`, from that commit, on a GitHub runner. It scans
   the digests with Trivy and adds the `vX.Y.Z` tag to the same digest, without rebuilding.
3. **Deploy** (job `deploy`, environment `production`,
   [`scripts/deploy/dokploy.py`](../scripts/deploy/dokploy.py)):
   1. records the digests currently live;
   2. replaces only the `WEB_DIGEST` and `WORKER_DIGEST` lines of the compose environment in Dokploy;
   3. asks for a deploy and waits for it to finish;
   4. waits up to ten minutes for `/health/` to report the tag's commit.
4. **Automatic rollback.** If the deploy fails or the new commit never shows on `/health/`, the same job
   restores the previous digests, redeploys and waits for a healthy site, and the run still ends red. On
   success, the `mark` job tags the digests `production` (and the replaced ones `production-previous`)
   and writes everything to the run summary.

The deploy script never prints the compose environment or API responses, because they carry the site's
secrets. Its tests run in CI (`python -m unittest discover -s scripts/deploy/tests`).

### Manual rollback

- **To an earlier release** made by this flow, run the workflow from the old tag. It repeats that tag's
  promotion and deploy:

  ```bash
  gh workflow run release.yml --ref vX.Y.Z -f tag=vX.Y.Z
  ```

- **Directly in Dokploy**, if GitHub is down: copy the previous digests from the last release summary, or
  get them with `docker buildx imagetools inspect ghcr.io/o-accioly/portfolio:production-previous`. Put
  them in `WEB_DIGEST` and `WORKER_DIGEST` in the compose's Environment tab, deploy, and confirm on
  `/health/` that `commit` changed back.

Migrations do not roll back. Rolling code back over a migrated database is only safe when migrations stay
backwards compatible: add a nullable column, and never rename or drop in the same cycle.

## Production stack

The site runs on Dokploy as a Docker Compose project ([`docker-compose.yml`](../docker-compose.yml)):

| Service | Role |
|---|---|
| `db` | Postgres |
| `redis` | Redis |
| `migrate` | Applies migrations, then exits |
| `web` | Starts after `migrate` finishes; Gunicorn with Uvicorn workers |
| `media_worker` | Transcodes uploaded video; the only image with ffmpeg |
| `media` | Read-only nginx serving uploaded screens |

The production compose builds nothing. `migrate` and `web` run
`ghcr.io/o-accioly/portfolio@${WEB_DIGEST}`, and `media_worker` runs
`ghcr.io/o-accioly/portfolio-worker@${WORKER_DIGEST}`.

The image is multi-stage. A throwaway stage compiles the CSS and collects static files. Dependencies come
from `requirements/production.lock.txt` with every hash checked. The final image runs as an unprivileged
user, with no pip inside. To build locally:

```bash
docker build --target runtime --build-arg GIT_SHA="$(git rev-parse HEAD)" -t portfolio:local .
docker build --target worker -t portfolio-worker:local .
```

Production environment, set in Dokploy's Environment tab (see `.env.example`):

- **Required:** `DJANGO_SECRET_KEY`, `DJANGO_ADMIN_URL`, `BACKSTAGE_TOTP_KEYS`, `POSTGRES_PASSWORD`,
  `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `SITE_URL`, `WEB_DIGEST`, `WORKER_DIGEST`.
- **Optional:** `CONTACT_EMAIL`, `REPO_URL`, `SENTRY_DSN`.

The `www` domain redirects to the root through the `portfolio-www-to-root@docker` middleware declared in
the compose file.

**Scheduled job.** Dokploy runs the following on the `web` service every day at 03:30 (São Paulo time):

```bash
manage.py analytics_purge && manage.py clearsessions
```

It deletes page reads older than `ANALYTICS_RETENTION_DAYS` and expired sessions; daily totals are kept.

### One-time setup

1. **GHCR.** After the first push to `main`, set both packages to **Public** so Dokploy can pull them
   without a credential. In *Manage Actions access*, give the `portfolio` repository write access.
2. **`production` environment.** Limit it to tags matching `v*.*.*`, and add four secrets (not variables):
   - `DOKPLOY_URL`
   - `DOKPLOY_COMPOSE_ID`
   - `DOKPLOY_API_KEY`
   - `SITE_URL`
3. **Tag ruleset** on `v*`: only the owner creates release tags; nobody deletes or rewrites them.
4. **Compose in Dokploy.** Use the *Raw* source with the content of `docker-compose.yml`, and turn
   *Autodeploy* off. The deploy log warns when Dokploy's copy differs from the tag's, so paste the new file
   before pushing a tag that changes it.

## Rotating keys

**Back office 2FA.** The TOTP secrets are encrypted with AES-GCM under `BACKSTAGE_TOTP_KEYS`, separate from
`DJANGO_SECRET_KEY`:

1. Generate a key: `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
2. Put it **first** in `BACKSTAGE_TOTP_KEYS`, keeping the old one after it, and deploy.
3. Re-encrypt every secret with it: `manage.py backstage_rewrap_totp`.
4. Remove the old key and deploy.

**Django secret key.** Move the current value to `DJANGO_SECRET_KEY_FALLBACKS`, set the new one and
deploy. Old sessions and signatures keep working until you empty the list.

## Uploaded video

A video uploaded on the back office's screens page is not converted inside the request. The original waits
in a queue (`TranscodeJob`, outside the public media path), and `manage.py media_worker` does the rest:

- generates WebM and MP4 for desktop and phone, plus a poster;
- publishes everything in one transaction;
- records the audit entry in the uploader's name.

The page shows waiting, converting, or the error. A failure is retried twice, with a growing delay. In
development, with ffmpeg installed, run `manage.py media_worker` (`--once` for a single job).
