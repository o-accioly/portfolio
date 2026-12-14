// One transport for the phones in the project grid. The posters are also the no-script view.
export function initHandsets() {
  const button = document.querySelector("[data-handset-toggle]");
  if (!button || !("IntersectionObserver" in window)) return;
  const videos = [...document.querySelectorAll("video[data-handset-src]")];
  if (!videos.length) return;

  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  const visible = new Set();
  let choice = null;
  const connection = navigator.connection;
  const enabled = () => choice ?? !(motion.matches || connection?.saveData || /^(slow-)?2g$/.test(connection?.effectiveType));

  function sync(video) {
    if (!enabled() || !visible.has(video) || document.hidden) {
      video.pause();
      return;
    }
    if (!video.hasAttribute("src")) video.src = video.dataset.handsetSrc;
    video.play().catch((error) => {
      if (error.name === "NotAllowedError" && enabled() && visible.has(video) && !document.hidden) {
        choice = false;
        update();
      }
    });
  }

  function update() {
    const on = enabled();
    button.setAttribute("aria-pressed", String(on));
    button.querySelector("[data-handset-play]").hidden = on;
    button.querySelector("[data-handset-pause]").hidden = !on;
    for (const video of videos) sync(video);
  }

  const observer = new IntersectionObserver((entries) => {
    for (const { target, intersectionRatio } of entries) {
      if (intersectionRatio >= 0.25) visible.add(target);
      else visible.delete(target);
      sync(target);
    }
  }, { threshold: [0, 0.25] });

  for (const video of videos) {
    video.addEventListener("playing", () => { video.dataset.ready = ""; });
    video.addEventListener("error", () => { delete video.dataset.ready; });
    observer.observe(video);
  }
  button.addEventListener("click", () => {
    choice = !enabled();
    update();
  });
  motion.addEventListener("change", update);
  document.addEventListener("visibilitychange", update);
  button.hidden = false;
  update();
}
