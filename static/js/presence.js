// Live cursors: who else has this page open, where their pointer is, and how many are on the site.
//
// Positions travel relative to the page section under the pointer (`data-presence-anchor`, or a
// section/article/main with an id, or the header/footer), as fractions of its box. A section keeps
// its content from 1440 px to 390 px, so a cursor over a project stays over that project on a phone.
const STORE_KEY = "studio-cursors";
const SEND_EVERY = 40; // ms: at most 25 moves a second
const PING_EVERY = 15_000;
const ANNOUNCE_EVERY = 15_000;
const MAX_CURSORS = 20;
const BACKOFF_MIN = 1_000;
const BACKOFF_MAX = 60_000;
const FOLLOW = 0.3; // share of the remaining distance a cursor covers each frame
const ANCHORS = "[data-presence-anchor], section[id], article[id], main[id], body > header, body > footer";
const ANCHOR_RE = /^[A-Za-z][A-Za-z0-9_-]{0,47}$/;

const root = document.querySelector("[data-presence]");
const copyNode = document.getElementById("presence-copy");

if (root && copyNode && "WebSocket" in window) start();

function start() {
  const copy = JSON.parse(copyNode.textContent);
  const layer = root.querySelector("[data-presence-layer]");
  const count = root.querySelector("[data-presence-count]");
  const live = root.querySelector("[data-presence-live]");
  const toggle = root.querySelector("[data-presence-toggle]");
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const finePointer = matchMedia("(hover: hover) and (pointer: fine)");

  const cursors = new Map(); // id -> {el, anchor, fx, fy, x, y, placed}
  let socket = null;
  let retry = BACKOFF_MIN;
  let retryTimer = 0;
  let pingTimer = 0;
  let joined = false;
  let here = 0;
  let site = 0;
  let enabled = readEnabled();
  let pointer = null; // last {x, y} in viewport pixels, or null when outside
  let sentAt = 0;
  let sendTimer = 0;
  let shown = false; // is our cursor visible to the others
  let frame = 0;
  let announced = "";
  let announceAt = 0;
  let announceTimer = 0;

  // --- Toggle -------------------------------------------------------------------------------

  function readEnabled() {
    try {
      return localStorage.getItem(STORE_KEY) !== "off";
    } catch {
      return true;
    }
  }

  function applyToggle() {
    // The name stays "Cursors" and aria-pressed carries the state; the title explains it.
    toggle.setAttribute("aria-pressed", String(enabled));
    toggle.title = enabled ? copy.toggle_on : copy.toggle_off;
    layer.hidden = !enabled;
    if (!enabled) hideMine();
  }

  // Focus never rests under the plate (WCAG 2.4.11): a control that lands beneath it scrolls up
  // just clear of it. (Scroll padding alone does not move a control that is already on screen.)
  const chip = root.querySelector(".presence-chip");
  document.addEventListener("focusin", (event) => {
    const target = event.target;
    if (root.hidden || !chip || chip.contains(target) || !(target instanceof Element)) return;
    const box = target.getBoundingClientRect();
    const points = [
      [box.left + box.width / 2, box.top + box.height / 2],
      [box.left + 2, box.bottom - 2],
      [box.right - 2, box.bottom - 2],
    ];
    if (!points.some(([x, y]) => chip.contains(document.elementFromPoint(x, y)))) return;
    scrollBy({ top: box.bottom - chip.getBoundingClientRect().top + 12, behavior: "instant" });
  });

  toggle.addEventListener("click", () => {
    enabled = !enabled;
    try {
      if (enabled) localStorage.removeItem(STORE_KEY);
      else localStorage.setItem(STORE_KEY, "off");
    } catch {
      // Storage blocked: the choice lasts for this page.
    }
    applyToggle();
    if (enabled) schedule();
  });
  applyToggle();

  // --- Connection ---------------------------------------------------------------------------

  function connect() {
    if (socket || document.visibilityState !== "visible") return;
    const scheme = location.protocol === "https:" ? "wss" : "ws";
    socket = new WebSocket(`${scheme}://${location.host}${root.dataset.endpoint}`);
    socket.addEventListener("open", () => {
      send({ t: "join", path: location.pathname, lang: document.documentElement.lang || "en" });
    });
    socket.addEventListener("message", (event) => {
      let message;
      try {
        message = JSON.parse(event.data);
      } catch {
        return;
      }
      receive(message);
    });
    socket.addEventListener("close", (event) => {
      socket = null;
      joined = false;
      shown = false;
      clearInterval(pingTimer);
      clearCursors();
      root.hidden = true;
      if (document.visibilityState !== "visible") return;
      // Too many tabs from here: wait long. Anything else: exponential back-off with jitter.
      const wait = event.code === 4429 ? BACKOFF_MAX : retry;
      retry = Math.min(retry * 2, BACKOFF_MAX);
      retryTimer = setTimeout(connect, wait * (0.75 + Math.random() * 0.5));
    });
  }

  function disconnect() {
    clearTimeout(retryTimer);
    if (socket) socket.close(1000);
  }

  function send(message) {
    if (socket && socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify(message));
  }

  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") {
      retry = BACKOFF_MIN;
      connect();
    } else {
      disconnect();
    }
  });
  addEventListener("pagehide", disconnect);
  addEventListener("pageshow", (event) => {
    if (event.persisted) connect();
  });

  // --- Messages -----------------------------------------------------------------------------

  function receive(message) {
    switch (message.t) {
      case "hello":
        joined = true;
        retry = BACKOFF_MIN;
        clearInterval(pingTimer);
        pingTimer = setInterval(() => send({ t: "ping" }), PING_EVERY);
        queueSend();
        break;
      case "room":
        here = clampCount(message.here);
        if (Array.isArray(message.ids)) {
          const onStage = new Set(message.ids);
          for (const id of [...cursors.keys()]) if (!onStage.has(id)) dropCursor(id);
        }
        renderCount();
        break;
      case "site":
        site = clampCount(message.site);
        renderCount();
        break;
      case "move":
        moveCursor(message);
        break;
      case "hide":
        hideCursor(message.id);
        break;
      case "left":
        dropCursor(message.id);
        break;
    }
  }

  function clampCount(value) {
    return Number.isInteger(value) && value > 0 ? value : 0;
  }

  // --- Counter ------------------------------------------------------------------------------

  function countText() {
    const people = (here === 1 ? copy.here_one : copy.here_other).replace("{n}", here);
    return site > here ? `${people} · ${copy.site.replace("{n}", site)}` : people;
  }

  function renderCount() {
    if (!here) return;
    const text = countText();
    count.textContent = text;
    root.hidden = false;
    announce();
  }

  // Polite and rare: a screen reader hears the count at most every 15 seconds.
  function announce() {
    const wait = announceAt + ANNOUNCE_EVERY - Date.now();
    if (wait > 0) {
      if (!announceTimer) announceTimer = setTimeout(() => ((announceTimer = 0), announce()), wait);
      return;
    }
    const text = countText();
    if (text === announced) return;
    announced = text;
    announceAt = Date.now();
    live.textContent = text;
  }

  // --- Our pointer --------------------------------------------------------------------------

  function sharing() {
    return enabled && joined && finePointer.matches;
  }

  function anchorAt(x, y) {
    const hit = document.elementFromPoint(x, y);
    const anchor = hit && hit.closest(ANCHORS);
    if (!anchor) return { key: "", rect: documentRect() };
    const key = anchor.dataset.presenceAnchor || anchor.id || anchor.localName;
    if (!ANCHOR_RE.test(key)) return { key: "", rect: documentRect() };
    return { key, rect: anchor.getBoundingClientRect() };
  }

  function queueSend() {
    if (!pointer || !sharing() || sendTimer) return;
    const wait = Math.max(0, sentAt + SEND_EVERY - performance.now());
    sendTimer = setTimeout(() => {
      sendTimer = 0;
      requestAnimationFrame(sendPosition);
    }, wait);
  }

  function sendPosition() {
    if (!pointer || !sharing()) return;
    const { key, rect } = anchorAt(pointer.x, pointer.y);
    const fraction = (value, start, size) => (size > 0 ? Math.min(1, Math.max(0, (value - start) / size)) : 0);
    send({
      t: "move",
      a: key,
      x: Math.round(fraction(pointer.x, rect.left, rect.width) * 10_000) / 10_000,
      y: Math.round(fraction(pointer.y, rect.top, rect.height) * 10_000) / 10_000,
    });
    sentAt = performance.now();
    shown = true;
  }

  function hideMine() {
    pointer = null;
    if (shown) send({ t: "leave" });
    shown = false;
  }

  addEventListener(
    "pointermove",
    (event) => {
      if (event.pointerType === "touch") return; // phones and tablets watch, they do not broadcast
      pointer = { x: event.clientX, y: event.clientY };
      queueSend();
    },
    { passive: true },
  );
  // Scrolling under a still pointer moves it over the page, too.
  addEventListener("scroll", () => {
    queueSend();
    schedule();
  }, { passive: true });
  addEventListener("resize", schedule, { passive: true });
  // Leaving the window: no related target on the way out.
  document.addEventListener("pointerout", (event) => {
    if (!event.relatedTarget) hideMine();
  });
  addEventListener("blur", hideMine);

  // --- Their cursors ------------------------------------------------------------------------

  function documentRect() {
    const page = document.documentElement;
    return { left: -scrollX, top: -scrollY, width: page.scrollWidth, height: page.scrollHeight };
  }

  function resolveAnchor(key) {
    if (key) {
      const found =
        document.querySelector(`[data-presence-anchor="${CSS.escape(key)}"]`) ||
        document.getElementById(key) ||
        (key === "header" || key === "footer" ? document.querySelector(`body > ${key}`) : null);
      if (found) return found.getBoundingClientRect();
    }
    return documentRect();
  }

  function makeCursor(message) {
    const el = document.createElement("div");
    el.className = "presence-cursor";
    el.dataset.bus = message.bus;
    const svgNS = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(svgNS, "svg");
    svg.setAttribute("viewBox", "0 0 16 20");
    svg.setAttribute("width", "16");
    svg.setAttribute("height", "20");
    const arrow = document.createElementNS(svgNS, "path");
    arrow.setAttribute("d", "M1.5 1.5v15.2l4.1-3.9 2.7 5.9 2.6-1.2-2.7-5.8h5.6z");
    svg.append(arrow);
    const tag = document.createElement("span");
    tag.className = "presence-tag";
    tag.textContent = Object.hasOwn(copy.instruments, message.name) ? copy.instruments[message.name] : "♪";
    el.append(svg, tag);
    layer.append(el);
    return { el, anchor: "", fx: 0, fy: 0, x: 0, y: 0, placed: false };
  }

  function moveCursor(message) {
    if (typeof message.id !== "string") return;
    let cursor = cursors.get(message.id);
    if (!cursor) {
      if (cursors.size >= MAX_CURSORS) return;
      cursor = makeCursor(message);
      cursors.set(message.id, cursor);
    }
    cursor.anchor = typeof message.a === "string" ? message.a : "";
    cursor.fx = Number(message.x) || 0;
    cursor.fy = Number(message.y) || 0;
    cursor.el.hidden = false;
    schedule();
  }

  function hideCursor(id) {
    const cursor = cursors.get(id);
    if (!cursor) return;
    cursor.el.hidden = true;
    cursor.placed = false; // reappear where they come back, without gliding from here
  }

  function dropCursor(id) {
    const cursor = cursors.get(id);
    if (!cursor) return;
    cursor.el.remove();
    cursors.delete(id);
  }

  function clearCursors() {
    for (const id of [...cursors.keys()]) dropCursor(id);
  }

  function schedule() {
    if (!frame && cursors.size && enabled) frame = requestAnimationFrame(draw);
  }

  // Cursors follow their target in page coordinates, so scrolling never makes them lag.
  function draw() {
    frame = 0;
    let moving = false;
    for (const cursor of cursors.values()) {
      if (cursor.el.hidden) continue;
      const rect = resolveAnchor(cursor.anchor);
      const targetX = rect.left + scrollX + cursor.fx * rect.width;
      const targetY = rect.top + scrollY + cursor.fy * rect.height;
      if (!cursor.placed || reduced.matches) {
        cursor.x = targetX;
        cursor.y = targetY;
        cursor.placed = true;
      } else {
        cursor.x += (targetX - cursor.x) * FOLLOW;
        cursor.y += (targetY - cursor.y) * FOLLOW;
        if (Math.abs(targetX - cursor.x) + Math.abs(targetY - cursor.y) > 0.5) moving = true;
        else {
          cursor.x = targetX;
          cursor.y = targetY;
        }
      }
      cursor.el.style.transform = `translate3d(${cursor.x - scrollX}px, ${cursor.y - scrollY}px, 0)`;
    }
    if (moving) schedule();
  }

  connect();
}
