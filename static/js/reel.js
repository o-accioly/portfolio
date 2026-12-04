// Screen pairs that play by themselves: each page of the product scrolls to its end, holds, then the
// next page fades in over it, and the reel starts again from the cover.
//
// The cover is already in the markup, so without scripts (or with reduced motion or data saving)
// the pair is a still picture. A reel runs only while it is on screen and the tab is visible, and
// it loads a page only when that page is next. Its key stops and restarts it (WCAG 2.2.2).

const EASE = "cubic-bezier(0.65, 0, 0.35, 1)";
const FADE_MS = 450;
const HOLD_MS = 1600; // also the time the next page has to arrive
const SLOTS = ["l", "p"];

export function initReel() {
  const pairs = [...document.querySelectorAll(".pair[data-reel]")];
  const link = navigator.connection || {};
  const still =
    matchMedia("(prefers-reduced-motion: reduce)").matches ||
    Boolean(link.saveData) ||
    !("IntersectionObserver" in window) ||
    !Element.prototype.animate;
  if (!pairs.length || still) return;

  const players = new Map(pairs.map((pair) => [pair, player(pair)]));
  const observer = new IntersectionObserver(
    (entries) => entries.forEach((entry) => players.get(entry.target).see(entry.isIntersecting)),
    { threshold: 0.35 },
  );
  pairs.forEach((pair) => observer.observe(pair));
  document.addEventListener("visibilitychange", () => players.forEach((p) => p.sync()));
}

function player(pair) {
  const pages = JSON.parse(pair.dataset.reel);
  const screens = {
    l: pair.querySelector(".pair-large .pair-screen"),
    p: pair.querySelector(".pair-phone .pair-screen"),
  };
  const key = pair.parentElement.querySelector("[data-reel-toggle]");
  const running = new Set(); // animations of this reel, paused and resumed together
  let visible = false;
  let stopped = false;
  let started = false;
  let wake = null;

  const playing = () => visible && !stopped && !document.hidden;

  function sync() {
    running.forEach((animation) => (playing() ? animation.play() : animation.pause()));
    if (!playing()) return;
    if (wake) {
      wake();
      wake = null;
    }
    if (!started) {
      started = true;
      loop();
    }
  }

  const gate = () => (playing() ? Promise.resolve() : new Promise((resolve) => (wake = resolve)));

  async function run(animation) {
    running.add(animation);
    if (!playing()) animation.pause();
    try {
      await animation.finished;
    } catch {
      // cancelled: the next step starts from wherever the image is
    } finally {
      running.delete(animation);
    }
  }

  // A pausable wait: an empty animation on the pair itself.
  const hold = (ms) => run(pair.animate([], { duration: ms }));

  function current(slot) {
    const images = screens[slot]?.querySelectorAll("img");
    return images?.length ? images[images.length - 1] : null;
  }

  async function show(slot, shot) {
    const image = current(slot);
    if (!image || !shot || image.getAttribute("src") === shot.src) return;
    const next = image.cloneNode();
    next.removeAttribute("loading");
    next.src = shot.src;
    await next.decode().catch(() => {});
    next.style.opacity = "0";
    image.after(next);
    const fade = next.animate([{ opacity: 0 }, { opacity: 1 }], { duration: FADE_MS, easing: "ease-out", fill: "forwards" });
    await run(fade);
    next.style.opacity = "";
    fade.cancel();
    image.remove();
  }

  function pan(slot, shot, back = false) {
    const image = current(slot);
    if (!image || !shot || !shot.pan) return Promise.resolve();
    const end = `0 ${shot.pan}%`;
    const frames = back ? [{ translate: end }, { translate: "0 0" }] : [{ translate: "0 0" }, { translate: end }];
    const duration = back ? 1400 : shot.dur * 1000;
    return run(image.animate(frames, { duration, easing: EASE, fill: "forwards" }));
  }

  // Only for a reel someone is watching: called once the current page has been on screen a while.
  function preload(page) {
    if (!playing()) return;
    SLOTS.forEach((slot) => {
      if (page?.[slot]) new Image().src = page[slot].src;
    });
  }

  async function loop() {
    for (let index = 0; ; index = (index + 1) % pages.length) {
      const page = pages[index];
      await gate();
      await Promise.all(SLOTS.map((slot) => show(slot, page[slot])));
      await gate();
      await Promise.all(SLOTS.map((slot) => pan(slot, page[slot])));
      // The page scrolled to its end while on screen: now the next one is worth fetching.
      if (pages.length > 1) preload(pages[(index + 1) % pages.length]);
      await hold(HOLD_MS);
      // One page only: scroll back up instead of cutting to the top.
      if (pages.length === 1) {
        await Promise.all(SLOTS.map((slot) => pan(slot, page[slot], true)));
        await hold(HOLD_MS);
      }
    }
  }

  if (key) {
    key.hidden = false;
    key.addEventListener("click", () => {
      stopped = !stopped;
      key.setAttribute("aria-pressed", String(stopped));
      key.querySelector("[data-reel-pause]").hidden = stopped;
      key.querySelector("[data-reel-play]").hidden = !stopped;
      sync();
    });
  }

  return {
    see(isVisible) {
      visible = isVisible;
      sync();
    },
    sync,
  };
}
