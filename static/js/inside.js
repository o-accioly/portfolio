// Recordings of the product's own screens, light and in order.
//
// The still under each video is its poster, and all there is without JavaScript. Sources wait in
// `data-src` until this module schedules them, so the page itself never waits for a recording:
// - nothing loads before the page is idle (after `load`, then an idle callback);
// - then the first recording of the page is fetched, and every other one once it comes within about
//   one screen of the viewport. A single queue in page order fetches one recording at a time; the next
//   starts when the previous one can play through (or after a timeout);
// - a recording plays only while at least half of it is on screen and pauses when it leaves; one that
//   goes far out of view before it could play has its download dropped;
// - with reduced motion, data saving or a 2G link nothing loads or plays by itself: the key under each
//   recording loads it on demand. Phones (and slow links) get the lighter copy.
// Each recording has a key to stop and restart it (WCAG 2.2.2); one the visitor stopped stays stopped.

const SMALL = "(max-width: 700px)";
const NEAR = "100% 0px"; // one viewport above and below
const READY_TIMEOUT = 8000;
const HAVE_FUTURE_DATA = 3;

export function initInside() {
  const videos = [...document.querySelectorAll("[data-inside-video]")];
  if (!videos.length) return;

  const link = navigator.connection || {};
  const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const frugal = Boolean(link.saveData) || /(^|-)2g$/.test(link.effectiveType || "");
  const observing = "IntersectionObserver" in window;
  const auto = observing && !reduced && !frugal;
  const lighter = frugal || link.effectiveType === "3g";

  // video -> { first, seen, near, visible, status: idle|loading|ready|failed, stopped, wanted, timer }
  const state = new Map(videos.map((video, index) => [video, { first: index === 0, status: "idle" }]));
  const frames = new Map(videos.map((video) => [video.closest("[data-inside-frame]") || video, video]));
  let current = null; // the recording downloading now
  let started = false; // the page went idle

  const keyOf = (video) => video.closest("figure")?.querySelector("[data-inside-toggle]");

  function reflect(video) {
    const key = keyOf(video);
    if (!key) return;
    const playing = !video.paused;
    key.setAttribute("aria-pressed", String(playing));
    key.querySelector("[data-inside-play]").hidden = playing;
    key.querySelector("[data-inside-pause]").hidden = !playing;
  }

  // Keep only the sources for this screen (browsers that ignore `media` on video sources included).
  function attach(video) {
    const sources = [...video.querySelectorAll("source[data-src]")];
    const small = sources.filter((source) => source.hasAttribute("media"));
    const useSmall = small.length > 0 && (lighter || matchMedia(SMALL).matches);
    for (const source of sources) {
      if (source.hasAttribute("media") === useSmall) {
        source.removeAttribute("media");
        source.src = source.dataset.src;
      } else {
        source.remove();
      }
    }
  }

  function settle(video) {
    const s = state.get(video);
    clearTimeout(s.timer);
    if (current === video) current = null;
    pump();
  }

  function load(video) {
    const s = state.get(video);
    s.status = "loading";
    current = video;
    attach(video);
    video.hidden = false;
    video.preload = "auto";
    video.load();
    s.timer = setTimeout(() => current === video && settle(video), READY_TIMEOUT);
  }

  function abort(video) {
    const s = state.get(video);
    s.status = "idle";
    s.first = false;
    for (const source of video.querySelectorAll("source")) source.removeAttribute("src");
    video.removeAttribute("src");
    video.preload = "none";
    video.load();
    settle(video);
  }

  function pump() {
    if (!started || current) return;
    const pending = videos.filter((video) => {
      const s = state.get(video);
      return s.status === "idle" && (s.wanted || (auto && (s.first || s.near)));
    });
    const next = pending.find((video) => state.get(video).visible) || pending[0];
    if (next) load(next);
  }

  function play(video) {
    const s = state.get(video);
    const allowed = s.wanted || (auto && !s.stopped);
    if (!allowed || (observing && !s.visible && !s.wanted) || video.readyState < HAVE_FUTURE_DATA) return;
    video.play().catch(() => {
      s.wanted = false;
      reflect(video);
    });
  }

  for (const video of videos) {
    const s = state.get(video);
    video.addEventListener("canplaythrough", () => {
      if (s.status !== "loading") return;
      s.status = "ready";
      settle(video);
      play(video);
    });
    video.addEventListener("canplay", () => s.status !== "idle" && play(video));
    video.addEventListener("playing", () => {
      video.dataset.ready = "";
      keyOf(video)?.removeAttribute("aria-busy");
    });
    video.addEventListener("play", () => reflect(video));
    video.addEventListener("pause", () => reflect(video));
    // Errors of <source> elements do not bubble: listen while they go down.
    video.addEventListener(
      "error",
      () => {
        if (s.status !== "loading" || video.networkState !== HTMLMediaElement.NETWORK_NO_SOURCE) return;
        s.status = "failed";
        video.hidden = true;
        keyOf(video)?.setAttribute("hidden", "");
        settle(video);
      },
      true,
    );

    const key = keyOf(video);
    if (key) {
      key.hidden = false;
      key.addEventListener("click", () => {
        if (video.paused) {
          s.stopped = false;
          s.wanted = true;
          if (s.status === "idle") {
            key.setAttribute("aria-busy", "true");
            load(video); // the visitor asked: it goes now, even beside another download
          } else {
            play(video);
          }
        } else {
          s.stopped = true;
          s.wanted = false;
          video.pause();
        }
      });
    }
    reflect(video);
  }

  if (observing) {
    // Near: schedule what is about to be seen, drop what was left far behind before it could play.
    const near = new IntersectionObserver(
      (entries) => {
        for (const { target, isIntersecting } of entries) {
          const video = frames.get(target);
          const s = state.get(video);
          s.near = isIntersecting;
          if (isIntersecting) s.seen = true;
          else if (s.seen && s.status === "loading" && !s.wanted) abort(video);
        }
        pump();
      },
      { rootMargin: NEAR },
    );
    // On screen: play while at least half of it shows.
    const screen = new IntersectionObserver(
      (entries) => {
        for (const { target, intersectionRatio } of entries) {
          const video = frames.get(target);
          const s = state.get(video);
          s.visible = intersectionRatio >= 0.5;
          if (s.visible) play(video);
          else if (!video.paused) {
            video.pause();
          }
        }
      },
      { threshold: [0, 0.5] },
    );
    for (const frame of frames.keys()) {
      if (auto) near.observe(frame);
      screen.observe(frame);
    }
  }

  // Leaving the page: stop the download in flight; coming back from the cache: carry on.
  addEventListener("pagehide", () => current && abort(current));
  addEventListener("pageshow", (event) => event.persisted && pump());

  const begin = () => {
    started = true;
    pump();
  };
  const idle = () => ("requestIdleCallback" in window ? requestIdleCallback(begin, { timeout: 3000 }) : setTimeout(begin, 300));
  if (document.readyState === "complete") idle();
  else addEventListener("load", idle, { once: true });
}
