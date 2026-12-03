// The installable app, on the page side: registers the service worker, puts an "Install app" key
// in the bridge only when the browser offers installation (or a hint on iOS, which never does), and
// shows a notice when a new version of the site is waiting. Markup and copy come translated from
// the server in <template id="pwa-ui"> (templates/pwa/_head.html); without JavaScript none of
// this exists and nothing is missing.

const ui = document.getElementById("pwa-ui");
const script = document.querySelector("script[data-pwa-worker]");

function piece(name) {
  const source = ui && ui.content.querySelector(`[data-pwa="${name}"]`);
  return source ? source.cloneNode(true) : null;
}

function standalone() {
  return window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone === true;
}

function isIos() {
  const touchMac = navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1;
  return /iphone|ipad|ipod/i.test(navigator.userAgent) || touchMac;
}

// ---- notice (update and iOS hint share one panel) ------------------------------------------

let notice = null;
// Where focus goes back to when a notice the visitor opened closes (WCAG 2.4.3).
let returnFocus = null;

function closeNotice() {
  if (!notice) return;
  const old = notice;
  notice = null;
  if (returnFocus && old.contains(document.activeElement)) returnFocus.focus({ preventScroll: true });
  returnFocus = null;
  old.dataset.state = "closing";
  const done = () => old.remove();
  old.addEventListener("transitionend", done, { once: true });
  window.setTimeout(done, 400);
}

// `fromVisitor`: the visitor asked for it (the iOS hint), so focus moves in and comes back on
// close. The update notice arrives on its own: it is announced (role="status") and never takes
// focus away from what the visitor is doing (WCAG 3.2.1 / 2.4.3).
function openNotice(name, onAction, fromVisitor = false) {
  closeNotice();
  const panel = piece(name);
  if (!panel) return;
  notice = panel;
  returnFocus = fromVisitor ? document.activeElement : null;
  panel.querySelector("[data-pwa-close]")?.addEventListener("click", closeNotice);
  const action = panel.querySelector("[data-pwa-action]");
  if (action && onAction) action.addEventListener("click", onAction);
  document.body.append(panel);
  requestAnimationFrame(() => {
    panel.dataset.state = "open";
    if (fromVisitor) (action || panel.querySelector("[data-pwa-close]"))?.focus({ preventScroll: true });
  });
}

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") closeNotice();
});

// ---- install key -----------------------------------------------------------------------

let deferred = null;
let key = null;

function placeKey(onPress) {
  if (key || standalone()) return;
  const light = document.querySelector(".bridge [data-light]");
  key = piece("install");
  if (!light || !key) return;
  key.addEventListener("click", onPress);
  light.before(key);
}

function removeKey() {
  key?.remove();
  key = null;
}

window.addEventListener("beforeinstallprompt", (event) => {
  event.preventDefault();
  deferred = event;
  placeKey(async () => {
    if (!deferred) return;
    deferred.prompt();
    const choice = await deferred.userChoice.catch(() => null);
    deferred = null;
    if (choice && choice.outcome === "accepted") removeKey();
  });
});

window.addEventListener("appinstalled", () => {
  deferred = null;
  removeKey();
});

if (isIos() && !standalone() && "serviceWorker" in navigator) {
  placeKey(() => openNotice("ios", null, true));
}

// ---- service worker and the update notice --------------------------------------------------

async function register() {
  if (!("serviceWorker" in navigator) || !script) return;
  let registration;
  try {
    registration = await navigator.serviceWorker.register(script.dataset.pwaWorker, { scope: "/" });
  } catch (error) {
    return;
  }

  let reloading = false;
  let asked = false;
  navigator.serviceWorker.addEventListener("controllerchange", () => {
    // Only after the visitor asked; the first install takes control silently.
    if (!asked || reloading) return;
    reloading = true;
    window.location.reload();
  });

  const offer = (worker) => {
    if (!worker || !navigator.serviceWorker.controller) return;
    openNotice("update", () => {
      asked = true;
      worker.postMessage({ type: "skip-waiting" });
      closeNotice();
    });
  };

  if (registration.waiting) offer(registration.waiting);
  registration.addEventListener("updatefound", () => {
    const incoming = registration.installing;
    incoming?.addEventListener("statechange", () => {
      if (incoming.state === "installed") offer(incoming);
    });
  });

  // A tab left open for hours still learns about a deploy.
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") registration.update().catch(() => {});
  });
}

if (document.readyState === "complete") register();
else window.addEventListener("load", register, { once: true });
