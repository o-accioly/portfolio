// Recordings of the product's own screens: each plays only while it is on screen.
// With reduced motion nothing plays by itself; the visitor gets the player's controls.
// Otherwise each recording has a key under it to stop and restart it (WCAG 2.2.2): a recording
// the visitor stopped stays stopped when it scrolls back into view.

export function initInside() {
  const videos = [...document.querySelectorAll("[data-inside-video]")];
  if (!videos.length) return;

  if (matchMedia("(prefers-reduced-motion: reduce)").matches || !("IntersectionObserver" in window)) {
    for (const video of videos) video.controls = true;
    return;
  }

  const stopped = new WeakSet();
  const keyOf = (video) => video.closest("figure")?.querySelector("[data-inside-toggle]");

  function reflect(video) {
    const key = keyOf(video);
    if (!key) return;
    const playing = !video.paused;
    key.setAttribute("aria-pressed", String(playing));
    key.querySelector("[data-inside-play]").hidden = playing;
    key.querySelector("[data-inside-pause]").hidden = !playing;
  }

  const observer = new IntersectionObserver(
    (entries) => {
      for (const { target, isIntersecting } of entries) {
        if (isIntersecting && !stopped.has(target)) target.play().catch(() => (target.controls = true));
        else target.pause();
      }
    },
    { threshold: 0.45 },
  );

  for (const video of videos) {
    video.addEventListener("play", () => reflect(video));
    video.addEventListener("pause", () => reflect(video));
    const key = keyOf(video);
    if (key) {
      key.hidden = false;
      key.addEventListener("click", () => {
        if (video.paused) {
          stopped.delete(video);
          video.play().catch(() => (video.controls = true));
        } else {
          stopped.add(video);
          video.pause();
        }
      });
    }
    reflect(video);
    observer.observe(video);
  }
}
