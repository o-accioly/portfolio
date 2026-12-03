// Privacy notice: submit in place, keep focus where the visitor is, reopen from the footer.
// The form already works without this file (it posts and comes back); this only adds.
// Announces every saved choice as a `consent:change` event on document, which analytics.js
// listens to: measurement starts or stops in the same page, without a reload.

const dialog = document.querySelector("[data-consent]");

if (dialog) {
  const form = dialog.querySelector("[data-consent-form]");
  const closeKey = dialog.querySelector("[data-consent-close]");
  const errorBox = dialog.querySelector("[data-consent-error]");
  const live = document.querySelector("[data-consent-live]");
  const status = dialog.querySelector("[data-consent-status]");
  const openers = document.querySelectorAll("[data-consent-open]");
  let returnFocus = null;

  const isOpen = () => !dialog.hidden;

  function reflect(analytics) {
    dialog.dataset.analytics = analytics ? "on" : "off";
    dialog.dataset.needsChoice = "false";
    for (const lamp of document.querySelectorAll("[data-consent-lamp]")) lamp.dataset.on = String(analytics);
    if (status) status.textContent = analytics ? dialog.dataset.statusOn : dialog.dataset.statusOff;
    const box = form?.querySelector('input[name="analytics"]');
    if (box) box.checked = analytics;
  }

  function open(trigger) {
    returnFocus = trigger || document.activeElement;
    dialog.hidden = false;
    closeKey.hidden = false;
    dialog.focus();
  }

  function close() {
    // A first visit cannot dismiss the notice without choosing: there is nothing to fall back on.
    if (dialog.dataset.needsChoice === "true") return;
    dialog.hidden = true;
    const target = returnFocus && document.contains(returnFocus) ? returnFocus : document.getElementById("main");
    if (target === document.getElementById("main")) target.setAttribute("tabindex", "-1");
    target?.focus({ preventScroll: true });
    returnFocus = null;
  }

  for (const opener of openers) {
    opener.setAttribute("aria-haspopup", "dialog");
    opener.setAttribute("aria-controls", dialog.id);
    opener.addEventListener("click", (event) => {
      event.preventDefault();
      open(opener);
    });
  }

  // The notice is non-modal: the page behind it stays reachable, so a control focused under it
  // scrolls up clear of it instead of staying hidden (WCAG 2.4.11).
  document.addEventListener("focusin", (event) => {
    const target = event.target;
    if (!isOpen() || dialog.contains(target) || !(target instanceof Element)) return;
    const box = target.getBoundingClientRect();
    const points = [
      [box.left + box.width / 2, box.top + box.height / 2],
      [box.left + 2, box.bottom - 2],
      [box.right - 2, box.bottom - 2],
    ];
    if (!points.some(([x, y]) => dialog.contains(document.elementFromPoint(x, y)))) return;
    scrollBy({ top: box.bottom - dialog.getBoundingClientRect().top + 12, behavior: "instant" });
  });

  closeKey?.addEventListener("click", close);
  dialog.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && isOpen()) {
      event.stopPropagation();
      close();
    }
  });
  if (dialog.dataset.needsChoice === "false") closeKey.hidden = false;

  form?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const submitter = event.submitter;
    const data = new FormData(form, submitter);
    const keys = form.querySelectorAll("button");
    for (const key of keys) key.disabled = true;
    errorBox.hidden = true;
    try {
      const response = await fetch(form.action, {
        method: "POST",
        body: data,
        credentials: "same-origin",
        headers: { Accept: "application/json" },
      });
      if (!response.ok) throw new Error(String(response.status));
      const result = await response.json();
      reflect(result.analytics);
      if (live) live.textContent = result.analytics ? dialog.dataset.savedOn : dialog.dataset.savedOff;
      document.dispatchEvent(new CustomEvent("consent:change", { detail: { analytics: result.analytics } }));
      close();
    } catch {
      errorBox.textContent = dialog.dataset.error;
      errorBox.hidden = false;
    } finally {
      for (const key of keys) key.disabled = false;
    }
  });
}
