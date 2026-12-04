// A non-modal overlay leaves the page behind it reachable, so focus must never rest under it
// (WCAG 2.4.11): a control that lands beneath it scrolls up just clear of it. Scroll padding alone
// does not move a control that is already on screen.

export function keepFocusClear(overlay, isShown = () => !overlay.hidden) {
  document.addEventListener("focusin", (event) => {
    const target = event.target;
    if (!isShown() || overlay.contains(target) || !(target instanceof Element)) return;
    const box = target.getBoundingClientRect();
    const points = [
      [box.left + box.width / 2, box.top + box.height / 2],
      [box.left + 2, box.bottom - 2],
      [box.right - 2, box.bottom - 2],
    ];
    if (!points.some(([x, y]) => overlay.contains(document.elementFromPoint(x, y)))) return;
    scrollBy({ top: box.bottom - overlay.getBoundingClientRect().top + 12, behavior: "instant" });
  });
}
