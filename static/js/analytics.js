// Reading measurement, only with consent: time engaged and scroll depth, sent to the site itself
// when the page is hidden or left. Nothing runs, and nothing is stored in the browser, until the
// visitor accepts "Measurement"; withdrawing stops it on the spot and forgets the visit id. The
// server checks the consent cookie again before storing anything, so this file alone cannot
// record a visitor who said no.

const ENDPOINT = "/api/analytics/beacon/";
const VISIT_KEY = "studio-visit";
const dialog = document.querySelector("[data-consent]");

const randomId = () => {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
};

let active = false;
let pageId = "";
let visitId = "";
let startedAt = 0;
let engagedMs = 0;
let visibleSince = 0;
let maxScroll = 0;

function visitIdentifier() {
  try {
    let id = sessionStorage.getItem(VISIT_KEY);
    if (!id || !/^[a-f0-9]{32}$/.test(id)) {
      id = randomId();
      sessionStorage.setItem(VISIT_KEY, id);
    }
    return id;
  } catch {
    return randomId(); // storage blocked: one visit per page
  }
}

function measureScroll() {
  // Share of the page that has been on screen: the bottom edge of the viewport over the height.
  const height = document.documentElement.scrollHeight;
  const depth = height <= 0 ? 100 : Math.round(((window.scrollY + window.innerHeight) / height) * 100);
  if (depth > maxScroll) maxScroll = Math.min(100, Math.max(0, depth));
}

function send() {
  if (!active) return;
  measureScroll(); // the layout may have settled since the last scroll event
  if (visibleSince) {
    engagedMs += performance.now() - visibleSince;
    visibleSince = document.visibilityState === "visible" ? performance.now() : 0;
  }
  const body = JSON.stringify({
    page: pageId,
    session: visitId,
    path: location.pathname,
    referrer: document.referrer,
    duration: Math.round(performance.now() - startedAt),
    engaged: Math.round(engagedMs),
    scroll: maxScroll,
    viewport: window.innerWidth,
  });
  navigator.sendBeacon(ENDPOINT, new Blob([body], { type: "text/plain" }));
}

function onVisibility() {
  if (document.visibilityState === "hidden") send();
  else if (active) visibleSince = performance.now();
}

function start() {
  if (active) return;
  active = true;
  pageId = randomId();
  visitId = visitIdentifier();
  startedAt = performance.now();
  engagedMs = 0;
  visibleSince = document.visibilityState === "visible" ? performance.now() : 0;
  maxScroll = 0;
  measureScroll();
  window.addEventListener("scroll", measureScroll, { passive: true });
  document.addEventListener("visibilitychange", onVisibility);
  window.addEventListener("pagehide", send);
}

function stop() {
  active = false;
  window.removeEventListener("scroll", measureScroll);
  document.removeEventListener("visibilitychange", onVisibility);
  window.removeEventListener("pagehide", send);
  forget();
}

function forget() {
  try {
    sessionStorage.removeItem(VISIT_KEY);
  } catch {
    // storage blocked: nothing was kept
  }
}

if (dialog && "sendBeacon" in navigator) {
  if (dialog.dataset.analytics === "on") start();
  else forget(); // consent withdrawn elsewhere (another tab, the no-JS form): drop the visit id
  document.addEventListener("consent:change", (event) => (event.detail.analytics ? start() : stop()));
}
