# Architecture

## Layout

| Path | Holds |
|---|---|
| `config/settings/` | `base.py` (everything, from environment variables), `development.py`, `production.py`, `testing.py` |
| `config/asgi.py` | HTTP to Django, WebSockets to Channels (live cursors); `config/gunicorn.py` runs it on Uvicorn workers |
| `apps/core/` | Leaf app imported by all the others: abstract models, versioned cache, seed loader, admin base classes, HTTP helpers, health check |
| `apps/site/` | The public frame every page shares: interface copy in three languages, page rendering, SEO, Open Graph, sitemap, global context |
| `apps/home/` | Home, author page and stack page |
| `apps/projects/` | Projects, their screens and the 3D device; upload and video transcoding pipeline |
| `apps/skills/`, `apps/profile/` | Skills and their groups; author, company and career |
| `apps/legal/`, `apps/consent/` | Terms and privacy policy, versioned; consent banner with recorded proof |
| `apps/analytics/` | First-party analytics: cookieless aggregates, page reads only with consent |
| `apps/presence/` | Live cursors and visitor count over WebSockets, nothing stored |
| `apps/pwa/` | Manifest, service worker, offline page, icons |
| `apps/backstage/` | The back office: roles, permissions per module and action, 2FA, audit, media |
| `templates/` | One folder per app, outside the Python packages |
| `theme/` | Tailwind sources: tokens and desk parts (`desk.css`), one sheet per feature (`components/`), and two entries: `app.css` (the site) and `backstage.css` (adds the back office, so visitors never download it) |
| `static/js/`, `static/backstage/` | ES modules, no bundler |
| `static/shots/` | Product screens and recordings, with `manifest.json` |
| `scripts/` | Screen capture, share images, icons, portrait; `ci/` guards and `deploy/` client |

Dependencies point one way. `core` imports no other app. Domain apps (projects, skills, profile, legal,
consent, analytics) import `core` and nothing public-facing. `site` composes them. `backstage` reads
through the same selectors and services.

## Request path

A public view gathers what it needs from `selectors.py` and renders a template. It never queries a model.
Each selector caches its projection in Redis, per language and per build (the image's commit), under a
site-wide version number. Signals bump that number when any content model is saved or deleted, and a deploy
never reads what the previous code cached. So a warm page makes zero queries, a cold page
makes a fixed number whatever the amount of data, and an edit shows on the next request. Tests pin both
counts.

## Data

- Postgres with Django's native connection pool (psycopg 3). Constraints live in the database
  (`UniqueConstraint`, `CheckConstraint`), with named indexes and `prefetch_related` on every listing.
- Translated fields get one column per language (django-modeltranslation), with English as the fallback.
- Seeds are JSON per app, loaded by data migrations. `manage.py content_seed --export` writes them back,
  and a test checks that exporting reproduces the file byte for byte.

## Security

- **Headers:** Django 6's CSP with a nonce per request (no `unsafe-inline`), `Permissions-Policy` denying
  every sensitive API, COOP, HSTS, and `Secure`/`HttpOnly`/`SameSite` cookies.
- **Admin:** a secret path from the environment, with a decoy at `/admin/` that answers 404.
- **Visitor POSTs** (consent, analytics beacon): checked by origin rather than a CSRF token, and validated
  in type, size and format.
- **Uploads:** checked by magic bytes, re-encoded by Pillow without metadata, capped in bytes and pixels,
  and never SVG.
- **Back office:** deny by default, a permission per action, IDOR answered with 404, an append-only audit
  log protected by a Postgres trigger, mandatory TOTP with encrypted secrets, and a throttle that fails
  closed when Redis is down.
- **Supply chain:** dependencies installed from a hash-locked file; the image runs without root and
  without pip; Actions pinned by SHA.

## Performance

- **Static files:** WhiteNoise serves them with hashed names, a one-year cache, and `.br`/`.gz` copies
  made at build time. HTML is gzipped.
- **Media:** images are WebP or AVIF with explicit dimensions, lazy below the first screen. Videos have a
  poster and no preload, and the client queue downloads one at a time in page order.
- **Scripts:** ES modules that never block rendering. Animations touch only `transform` and `opacity`,
  and every scene has a complete still state under `prefers-reduced-motion`.
