# Content, screens and share images

## Content lives in two places

- **Data** (projects, skills, career, profile, legal documents) is in the database, with one column per
  language. The versioned state is each app's `seed/*.json`, loaded by a data migration. After editing in
  the admin or the back office, write it back and commit the JSON:

  ```bash
  .venv/bin/python manage.py content_seed --export
  ```

- **Interface copy** is in Python dictionaries under `apps/site/content/`. English is the source;
  `pt_br.py` and `es.py` mirror it key by key, and `test_content.py` fails on a missing key or a lost
  placeholder. Django still owns language detection and URL prefixes; gettext is not used.

## Screens

Public pages are captured by script:

```bash
.venv/bin/pip install pillow playwright
.venv/bin/python scripts/capture.py              # what already exists is skipped; --force <slug> redoes it
.venv/bin/python scripts/capture.py --manifest   # rebuild static/shots/manifest.json
```

`SITES` in the script lists each product's pages. The first one, `home`, is the cover; the device
can navigate to every captured page. `FEATURED_PAGES` picks the opening example per project in priority order, using the first one captured on the selected device. An uploaded home cover retains precedence for its device. Per product, `scripts/capture_sites/<slug>.css` hides what is not part of
the page (trial bars, floating chat buttons, cookie cards, testimonials that name or show real people)
and `<slug>.js` settles what a still needs (scroll reveals, one carousel slide). A device whose layout
the product itself breaks is listed in `SKIP_DEVICES` and is never captured, so the selector disables
it instead of showing it broken. The script reports any image that failed to load.

Each project can also have a silent portrait film for the home grid. Store it as
`handset.mp4` (390 × 844) beside its opening frame `handset.webp`, record both origins in the
manifest and run `scripts/capture.py --manifest`. Keep each scene in the phone viewport.
An uploaded phone capture takes precedence over the bundled film and poster.

Screens behind a login are captured only from environments seeded with fictitious data. No client data
enters this repository. They go in one of two places:

- **The "Inside" gallery** of a project page: `static/shots/<slug>/inside-<device>-<name>.webp`. A `.webm`
  or `.mp4` with the same name plays instead of the image. The caption is a screen in the project's admin
  page, keyed by `<name>`.
- **The 3D device**, as product pages: `<device>-home.webp` (first screen) and
  `<device>-<page>-full.webp`. Tick "demo screens" on the project. Device sizes without a capture are
  disabled in the selector.

Screens can also be uploaded in the back office. Uploaded images are re-encoded to WebP without metadata,
and uploaded video goes through the transcoding queue ([operations](operations.md#uploaded-video)). Video
committed to `static/shots/` goes through `scripts/compress_media.py`.

## Share images

The Open Graph cards are rendered from the site's own templates, tokens and screens. Start the
development server first, because the `/og/<key>/` routes only exist with `DEBUG`. Then:

```bash
.venv/bin/python scripts/og_images.py
```

Run it again after changing a project's cover, the first-screen copy or the project list.

## Author portrait

```bash
.venv/bin/python scripts/portrait.py <photo>
```

It writes square AVIF and WebP files at 240, 480 and 800 px to `static/brand/author/`. Every pixel is
copied into a fresh image, so no metadata survives. The source photo never enters the repository.
