/* oAccioly Faz: service worker, served from /sw.js (scope "/") by apps/pwa/views.py, which
 * prepends `self.CONFIG` (build id, files to keep, offline pages, paths to leave alone).
 *
 * - Pages (navigations under a language prefix): network first; a copy of each page the visitor
 *   opened is kept, so it opens again without network. When the network is slow or gone, the kept
 *   copy answers; with no copy, the offline page in the visitor's language.
 * - /static/: cache first. The files are hashed in production, so a cached file never goes stale;
 *   the cache has a cap on entries and skips large files (screen recordings). In development
 *   (`staticFirst: false`) the network answers first and the cache only covers going offline.
 * - Never touched: anything that is not GET, other origins, the admin, the APIs, the sockets.
 * - Caches carry the build id; a new deploy installs a new worker, which waits until the page
 *   asks it to take over (the "new version" notice) and then removes the old caches.
 */
/* eslint-env serviceworker */
"use strict";

const CONFIG = self.CONFIG || {};
const VERSION = CONFIG.version || "dev";
const CORE_CACHE = `oaf-core-${VERSION}`; // precached at install, never trimmed
const STATIC_CACHE = `oaf-static-${VERSION}`; // filled on demand, capped
const PAGE_CACHE = `oaf-pages-${VERSION}`;
const LIMITS = CONFIG.limits || { static: 160, pages: 40, bytes: 3000000 };

/* ---- routing: a pure function, exercised by apps/pwa/tests -------------------------------- */

function languageOf(pathname, config) {
  const first = pathname.split("/")[1] || "";
  return (config.languages || []).includes(first) ? first : "";
}

/**
 * What to do with a request: "pass" (do not answer, the browser goes to the network), "page"
 * (a page of the site: network first, kept for offline), "navigate" (another document: network,
 * offline page on failure), or "static" (cache first).
 */
function route(href, mode, method, destination, origin, config) {
  if (method !== "GET") return "pass";
  const url = new URL(href);
  if (url.origin !== origin) return "pass";
  const path = url.pathname;
  if ((config.never || []).some((prefix) => path === prefix.replace(/\/$/, "") || path.startsWith(prefix))) {
    return "pass";
  }
  if (mode === "navigate") return languageOf(path, config) ? "page" : "navigate";
  if (destination === "video" || destination === "audio") return "pass";
  if (path.startsWith(config.staticPrefix || "/static/")) return "static";
  return "pass";
}

/* ---- helpers --------------------------------------------------------------------------- */

function preferredLanguage(pathname) {
  const fromPath = languageOf(pathname, CONFIG);
  if (fromPath) return fromPath;
  const wanted = (self.navigator && self.navigator.languages) || [self.navigator && self.navigator.language];
  for (const tag of wanted) {
    const code = String(tag || "").toLowerCase();
    if ((CONFIG.languages || []).includes(code)) return code;
    const base = code.split("-")[0];
    const match = (CONFIG.languages || []).find((language) => language.split("-")[0] === base);
    if (match) return match;
  }
  return CONFIG.fallbackLanguage || "en";
}

function pageKey(url) {
  const clean = new URL(url);
  return clean.origin + clean.pathname;
}

async function trim(cacheName, limit) {
  const cache = await caches.open(cacheName);
  const keys = await cache.keys();
  // Keys come back in insertion order: the oldest go first.
  await Promise.all(keys.slice(0, Math.max(0, keys.length - limit)).map((key) => cache.delete(key)));
}

function keepable(response) {
  return response && response.status === 200 && response.type === "basic" && !response.redirected;
}

async function offlineFallback(pathname) {
  const language = preferredLanguage(pathname);
  const cache = await caches.open(PAGE_CACHE);
  // "/" or "/?source=pwa" redirects to a language; offline, open that language's home if kept.
  if (!languageOf(pathname, CONFIG)) {
    const home = await cache.match(`${self.location.origin}/${language}/`);
    if (home) return home;
  }
  const page = (CONFIG.offline || {})[language] || Object.values(CONFIG.offline || {})[0];
  return (await caches.match(page, { ignoreSearch: true })) || Response.error();
}

/* ---- strategies ------------------------------------------------------------------------ */

async function servePage(event) {
  const { request } = event;
  const url = new URL(request.url);
  const cache = await caches.open(PAGE_CACHE);
  const network = (async () => {
    const preloaded = await event.preloadResponse;
    const response = preloaded || (await fetch(request));
    const type = response.headers.get("content-type") || "";
    if (keepable(response) && type.includes("text/html")) {
      await cache.put(pageKey(url), response.clone());
      await trim(PAGE_CACHE, LIMITS.pages);
    }
    return response;
  })();
  // The network keeps going after a timeout: the next visit gets the fresh copy.
  event.waitUntil(network.catch(() => undefined));

  const kept = await cache.match(pageKey(url));
  if (!kept) {
    try {
      return await network;
    } catch (error) {
      return offlineFallback(url.pathname);
    }
  }
  const wait = CONFIG.networkTimeout ?? 3500;
  const racers = wait > 0 ? [network, new Promise((resolve) => setTimeout(() => resolve(kept), wait))] : [network];
  try {
    return await Promise.race(racers);
  } catch (error) {
    return kept;
  }
}

async function serveNavigation(event) {
  try {
    return (await event.preloadResponse) || (await fetch(event.request));
  } catch (error) {
    return offlineFallback(new URL(event.request.url).pathname);
  }
}

async function serveStatic(event) {
  const { request } = event;
  const cached = (await caches.match(request, { cacheName: CORE_CACHE })) || (await caches.match(request, { cacheName: STATIC_CACHE }));
  if (cached && CONFIG.staticFirst !== false) return cached;
  const cache = await caches.open(STATIC_CACHE);
  let response;
  try {
    response = await fetch(request);
  } catch (error) {
    if (cached) return cached;
    throw error;
  }
  const size = Number(response.headers.get("content-length") || 0);
  if (keepable(response) && size <= LIMITS.bytes) {
    event.waitUntil(
      cache.put(request, response.clone()).then(() => trim(STATIC_CACHE, LIMITS.static)),
    );
  }
  return response;
}

/* ---- lifecycle ------------------------------------------------------------------------- */

self.addEventListener("install", (event) => {
  event.waitUntil(
    (async () => {
      const cache = await caches.open(CORE_CACHE);
      // The offline pages must be there; a missing asset must not block the install.
      await cache.addAll(Object.values(CONFIG.offline || {}));
      await Promise.all((CONFIG.precache || []).map((url) => cache.add(url).catch(() => undefined)));
    })(),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      const keys = await caches.keys();
      await Promise.all(
        keys
          .filter((key) => key.startsWith("oaf-") && ![CORE_CACHE, STATIC_CACHE, PAGE_CACHE].includes(key))
          .map((key) => caches.delete(key)),
      );
      if (self.registration.navigationPreload) await self.registration.navigationPreload.enable();
      await self.clients.claim();
    })(),
  );
});

self.addEventListener("message", (event) => {
  const data = event.data || {};
  if (data.type === "skip-waiting") self.skipWaiting();
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  const kind = route(request.url, request.mode, request.method, request.destination, self.location.origin, CONFIG);
  if (kind === "page") event.respondWith(servePage(event));
  else if (kind === "navigate") event.respondWith(serveNavigation(event));
  else if (kind === "static") event.respondWith(serveStatic(event));
  else if (request.mode === "navigate") {
    // Left to the network (the admin, for instance), but the preload already started: use it.
    event.respondWith(Promise.resolve(event.preloadResponse).then((preloaded) => preloaded || fetch(request)));
  }
});

if (typeof module !== "undefined") module.exports = { route, languageOf };
