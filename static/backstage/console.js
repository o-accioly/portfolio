// Backstage console: small additions on top of pages that already work without JavaScript.
// No inline handlers, no eval, no HTML strings: the strict CSP stays untouched.
// - menu: the sidebar as a drawer on narrow screens;
// - light: the same auto / light / dark choice as the public site ("studio-light");
// - tabs: language tabs (all panels stay stacked without JS);
// - lists: search and filters swap only the results region (HX-Request partial), keeping history;
// - bulk: selection count in an aria-live region, the bulk bar shows only with a selection;
// - toasts: Django messages and HX-Trigger toasts, dismissible, auto-hide paused on hover/focus;
// - confirm: the console's own dialog before destructive POSTs (`data-bs-confirm`, Diapasão's name);
// - rows: a table row with `data-rowlink` opens its page (links, keys and checkboxes keep theirs);
// - unsaved: a form with `data-bs-track` says when it has unsaved changes and warns before leaving;
// - palette: Ctrl/Cmd+K or "/" opens the command palette; "N" presses the page's "New" key;
// - upload preview: a local preview of the chosen image (data: URL, allowed by img-src).

const LIGHT_KEY = "studio-light";
const LIGHT_ORDER = ["auto", "light", "dark"];
const LIGHT_LABEL = { auto: "Auto", light: "Light", dark: "Dark" };

function initMenu() {
  const shell = document.querySelector("[data-shell]");
  const toggle = document.querySelector("[data-menu-toggle]");
  if (!shell || !toggle) return;
  const side = document.getElementById(toggle.getAttribute("aria-controls"));
  const set = (open) => {
    shell.dataset.menu = open ? "open" : "closed";
    toggle.setAttribute("aria-expanded", String(open));
    if (open) side?.querySelector("a, button")?.focus();
  };
  toggle.addEventListener("click", () => set(shell.dataset.menu !== "open"));
  document.querySelectorAll("[data-menu-close]").forEach((el) => el.addEventListener("click", () => set(false)));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && shell.dataset.menu === "open") {
      set(false);
      toggle.focus();
    }
  });
}

function initLight() {
  const button = document.querySelector("[data-light]");
  if (!button) return;
  let mode = "auto";
  try {
    const stored = localStorage.getItem(LIGHT_KEY);
    if (stored === "light" || stored === "dark") mode = stored;
  } catch {
    // Storage may be blocked; the choice then lasts for this page.
  }
  const apply = () => {
    const root = document.documentElement;
    if (mode === "auto") delete root.dataset.theme;
    else root.dataset.theme = mode;
    button.querySelector("[data-light-text]").textContent = LIGHT_LABEL[mode];
    button.setAttribute("aria-label", `Light: ${LIGHT_LABEL[mode].toLowerCase()}`);
  };
  apply();
  button.addEventListener("click", () => {
    mode = LIGHT_ORDER[(LIGHT_ORDER.indexOf(mode) + 1) % LIGHT_ORDER.length];
    try {
      if (mode === "auto") localStorage.removeItem(LIGHT_KEY);
      else localStorage.setItem(LIGHT_KEY, mode);
    } catch {
      // see above
    }
    apply();
  });
}

function initTabs(root = document) {
  root.querySelectorAll("[data-tabs]").forEach((box) => {
    if (box.dataset.ready) return;
    box.dataset.ready = "1";
    const tabs = [...box.querySelectorAll('[role="tab"]')];
    const select = (tab, focus = false) => {
      tabs.forEach((other) => {
        const on = other === tab;
        other.setAttribute("aria-selected", String(on));
        other.tabIndex = on ? 0 : -1;
        const panel = document.getElementById(other.getAttribute("aria-controls"));
        if (panel) panel.hidden = !on;
      });
      if (focus) tab.focus();
    };
    // Open the first language with an error, else the selected one.
    select(tabs.find((t) => t.hasAttribute("data-missing")) || tabs.find((t) => t.getAttribute("aria-selected") === "true") || tabs[0]);
    tabs.forEach((tab, index) => {
      tab.addEventListener("click", () => select(tab));
      tab.addEventListener("keydown", (event) => {
        const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
        if (step) {
          event.preventDefault();
          select(tabs[(index + step + tabs.length) % tabs.length], true);
        } else if (event.key === "Home" || event.key === "End") {
          event.preventDefault();
          select(event.key === "Home" ? tabs[0] : tabs[tabs.length - 1], true);
        }
      });
    });
  });
}

// ---- toasts -----------------------------------------------------------------------------------

function wireToast(toast) {
  let timer;
  const close = () => toast.remove();
  const arm = () => {
    clearTimeout(timer);
    timer = setTimeout(close, toast.dataset.level === "error" ? 10000 : 6000);
  };
  toast.querySelector("[data-toast-close]")?.addEventListener("click", close);
  toast.addEventListener("mouseenter", () => clearTimeout(timer));
  toast.addEventListener("mouseleave", arm);
  toast.addEventListener("focusin", () => clearTimeout(timer));
  toast.addEventListener("focusout", arm);
  arm();
}

export function toast(message, level = "info") {
  const region = document.querySelector("[data-toasts]");
  const template = document.querySelector("[data-toast-template]");
  if (!region || !template) return;
  const node = template.content.firstElementChild.cloneNode(true);
  node.dataset.level = level;
  node.querySelector("[data-toast-text]").textContent = message;
  region.append(node);
  wireToast(node);
}

function initToasts() {
  document.querySelectorAll("[data-toasts] [data-toast]").forEach(wireToast);
}

function toastFromHeader(response) {
  const header = response.headers.get("HX-Trigger");
  if (!header) return false;
  try {
    const data = JSON.parse(header);
    if (data?.toast?.message) {
      toast(String(data.toast.message), data.toast.level === "error" ? "error" : "info");
      return true;
    }
  } catch {
    // not ours
  }
  return false;
}

// ---- lists ------------------------------------------------------------------------------------

let listController;

async function loadResults(url, { push = true } = {}) {
  const region = document.querySelector("[data-list-results]");
  if (!region) return false;
  listController?.abort();
  listController = new AbortController();
  region.setAttribute("aria-busy", "true");
  try {
    const response = await fetch(url, {
      headers: { "HX-Request": "true" },
      credentials: "same-origin",
      signal: listController.signal,
    });
    if (!response.ok) {
      if (!toastFromHeader(response)) toast("The list could not be updated.", "error");
      return true;
    }
    // Same-origin HTML rendered by our own templates (autoescaped); parsed, never executed.
    const doc = new DOMParser().parseFromString(await response.text(), "text/html");
    region.replaceChildren(...doc.body.childNodes);
    if (push) history.replaceState(null, "", url);
    initBulk(region);
    return true;
  } catch (error) {
    if (error.name !== "AbortError") window.location.assign(url);
    return true;
  } finally {
    region.removeAttribute("aria-busy");
  }
}

function initLists() {
  const form = document.querySelector("[data-list-form]");
  const region = document.querySelector("[data-list-results]");
  if (!form || !region) return;
  const urlFor = () => {
    const params = new URLSearchParams(new FormData(form));
    for (const [key, value] of [...params.entries()]) if (!value) params.delete(key);
    const query = params.toString();
    return `${window.location.pathname}${query ? `?${query}` : ""}`;
  };
  let timer;
  form.addEventListener("input", (event) => {
    if (event.target.name !== "q") return;
    clearTimeout(timer);
    timer = setTimeout(() => loadResults(urlFor()), 280);
  });
  form.addEventListener("change", (event) => {
    if (event.target.tagName === "SELECT") loadResults(urlFor());
  });
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    loadResults(urlFor());
  });
  form.querySelector("[data-list-submit]")?.classList.add("sr-only");
  // Sort headers, chips and pager links inside the region (and chips above it).
  document.addEventListener("click", (event) => {
    const link = event.target.closest("a[data-list-link]");
    if (!link || event.metaKey || event.ctrlKey || event.shiftKey) return;
    event.preventDefault();
    const url = new URL(link.href, window.location.href);
    syncForm(form, url.searchParams);
    loadResults(`${url.pathname}${url.search}`);
  });
}

function syncForm(form, params) {
  form.querySelectorAll("input[name], select[name]").forEach((field) => {
    if (field.type === "hidden" && field.name !== "o") return;
    field.value = params.get(field.name) ?? "";
  });
}

// ---- bulk selection ---------------------------------------------------------------------------

function initBulk(root = document) {
  root.querySelectorAll("[data-bulk]").forEach((form) => {
    const items = () => [...form.querySelectorAll("[data-bulk-item]")];
    const all = form.querySelector("[data-bulk-all]");
    const bar = form.querySelector("[data-bulk-bar]");
    const count = form.querySelector("[data-bulk-count]");
    const update = () => {
      const chosen = items().filter((box) => box.checked).length;
      if (bar) {
        if (chosen) bar.dataset.active = "";
        else delete bar.dataset.active;
      }
      if (count) count.textContent = chosen ? `${chosen} ${bar?.dataset.noun || "rows"} selected` : "Nothing selected";
      if (all) {
        all.checked = chosen > 0 && chosen === items().length;
        all.indeterminate = chosen > 0 && chosen < items().length;
      }
      form.querySelectorAll("[data-bulk-submit]").forEach((button) => {
        button.disabled = chosen === 0;
      });
    };
    all?.addEventListener("change", () => {
      items().forEach((box) => {
        box.checked = all.checked;
      });
      update();
    });
    form.addEventListener("change", (event) => {
      if (event.target.matches("[data-bulk-item]")) update();
    });
    form.querySelector("[data-bulk-clear]")?.addEventListener("click", () => {
      items().forEach((box) => {
        box.checked = false;
      });
      update();
      (all || items()[0])?.focus();
    });
    update();
  });
}

// ---- confirmation and upload preview ---------------------------------------------------------

// ---- confirmation dialog ------------------------------------------------------------------

/** Ask in the console's dialog; resolves true on "Confirm". Falls back to the browser's own. */
export function bsConfirm(message, { title = "Are you sure?", ok = "Confirm", tone = "danger" } = {}) {
  const dialog = document.querySelector("[data-bs-ask]");
  if (!dialog || typeof dialog.showModal !== "function") {
    // eslint-disable-next-line no-alert
    return Promise.resolve(window.confirm(message));
  }
  dialog.querySelector("[data-ask-title]").textContent = title;
  dialog.querySelector("[data-ask-text]").textContent = message;
  const okKey = dialog.querySelector("[data-ask-ok]");
  okKey.textContent = ok;
  okKey.dataset.tone = tone;
  dialog.querySelector("[data-ask-lamp]").dataset.tone = tone;
  const opener = document.activeElement;
  dialog.returnValue = "cancel";
  dialog.showModal();
  // Focus starts on Cancel: Enter never confirms by accident.
  dialog.querySelector("[data-ask-cancel]").focus();
  return new Promise((resolve) => {
    dialog.addEventListener(
      "close",
      () => {
        if (opener instanceof HTMLElement) opener.focus();
        resolve(dialog.returnValue === "ok");
      },
      { once: true },
    );
  });
}

function confirmSpec(form, submitter) {
  const source = submitter?.dataset.bsConfirm ? submitter : form;
  const message = source.dataset.bsConfirm || source.dataset.confirm;
  if (!message) return null;
  return {
    message,
    title: source.dataset.bsConfirmTitle,
    ok: source.dataset.bsConfirmOk,
    tone: source.dataset.bsConfirmTone || "danger",
  };
}

function initConfirm() {
  document.querySelector("[data-bs-ask]")?.addEventListener("click", (event) => {
    // A click on the backdrop (outside the panel) cancels.
    if (event.target === event.currentTarget) event.currentTarget.close("cancel");
  });
  document.addEventListener("submit", (event) => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement) || form.method === "dialog") return;
    if (form.dataset.confirmed === "1") {
      delete form.dataset.confirmed;
      return;
    }
    const spec = confirmSpec(form, event.submitter);
    if (!spec) return;
    event.preventDefault();
    const submitter = event.submitter;
    bsConfirm(spec.message, spec).then((yes) => {
      if (!yes) return;
      form.dataset.confirmed = "1";
      form.requestSubmit(submitter && submitter.form === form ? submitter : undefined);
    });
  });
  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-confirm-click]");
    // eslint-disable-next-line no-alert
    if (button && !window.confirm(button.dataset.confirmClick)) event.preventDefault();
  });
  // Type-to-confirm pages: the delete key wakes up only when the word matches.
  document.querySelectorAll("[data-confirm-word]").forEach((input) => {
    const go = input.form?.querySelector("[data-confirm-go]");
    if (!go) return;
    const sync = () => {
      go.disabled = input.value.trim() !== input.dataset.confirmWord;
    };
    input.addEventListener("input", sync);
    sync();
  });
}

// ---- rows that open a page ---------------------------------------------------------------

function initRowLinks() {
  document.addEventListener("click", (event) => {
    const row = event.target.closest("tr[data-rowlink]");
    if (!row || event.defaultPrevented || event.button !== 0) return;
    if (event.target.closest("a, button, input, label, select, textarea, summary, [data-norow]")) return;
    if (window.getSelection()?.toString()) return; // selecting text is not a click
    const url = row.dataset.rowlink;
    if (event.metaKey || event.ctrlKey) window.open(url, "_blank", "noopener");
    else window.location.assign(url);
  });
}

// ---- unsaved changes ---------------------------------------------------------------------

function initTracking() {
  const forms = [...document.querySelectorAll("form[data-bs-track]")];
  if (!forms.length) return;
  let dirty = false;
  forms.forEach((form) => {
    const note = form.querySelector("[data-dirty-note]");
    const mark = () => {
      dirty = true;
      if (note) note.hidden = false;
    };
    form.addEventListener("input", mark);
    form.addEventListener("change", mark);
    form.addEventListener("submit", () => {
      dirty = false;
    });
  });
  window.addEventListener("beforeunload", (event) => {
    if (!dirty) return;
    event.preventDefault();
    event.returnValue = "";
  });
}

// ---- command palette and keyboard shortcuts -----------------------------------------------

function typing(target) {
  return target instanceof HTMLElement && (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName));
}

function initPalette() {
  const dialog = document.querySelector("[data-palette]");
  const input = dialog?.querySelector("[data-palette-input]");
  if (!dialog || !input || typeof dialog.showModal !== "function") {
    document.querySelector("[data-palette-open]")?.setAttribute("hidden", "");
    return;
  }
  const items = [...dialog.querySelectorAll("[data-palette-item]")];
  const groups = [...dialog.querySelectorAll("[data-palette-group]")];
  const none = dialog.querySelector("[data-palette-none]");
  const texts = new Map(items.map((item) => [item, item.dataset.text.toLowerCase()]));
  let shown = items;
  let current = -1;

  const select = (index) => {
    shown.forEach((item, i) => item.setAttribute("aria-selected", String(i === index)));
    current = index;
    const item = shown[index];
    if (item) {
      input.setAttribute("aria-activedescendant", item.id);
      item.scrollIntoView({ block: "nearest" });
    } else {
      input.removeAttribute("aria-activedescendant");
    }
  };
  const filter = () => {
    const words = input.value.toLowerCase().trim().split(/\s+/).filter(Boolean);
    shown = [];
    items.forEach((item) => {
      const hit = words.every((word) => texts.get(item).includes(word));
      item.hidden = !hit;
      if (hit) shown.push(item);
    });
    groups.forEach((group) => {
      group.hidden = !group.querySelector("[data-palette-item]:not([hidden])");
    });
    none.hidden = shown.length > 0;
    select(shown.length ? 0 : -1);
  };
  const open = () => {
    if (dialog.open) return;
    input.value = "";
    filter();
    dialog.showModal();
    input.focus();
  };

  input.addEventListener("input", filter);
  input.addEventListener("keydown", (event) => {
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    if (step && shown.length) {
      event.preventDefault();
      select((current + step + shown.length) % shown.length);
    } else if (event.key === "Enter" && shown[current]) {
      event.preventDefault();
      window.location.assign(shown[current].href);
    }
  });
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
  dialog.querySelectorAll("[data-palette-item]").forEach((item) => {
    item.addEventListener("mousemove", () => {
      const index = shown.indexOf(item);
      if (index !== current) select(index);
    });
  });
  document.querySelectorAll("[data-palette-open]").forEach((key) => key.addEventListener("click", open));
  document.addEventListener("keydown", (event) => {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
      event.preventDefault();
      if (dialog.open) dialog.close();
      else open();
      return;
    }
    if (event.metaKey || event.ctrlKey || event.altKey || typing(event.target) || document.querySelector("dialog[open]")) return;
    if (event.key === "/") {
      event.preventDefault();
      open();
    } else if (event.key === "n" || event.key === "N") {
      const key = document.querySelector("[data-shortcut-new]");
      if (key) {
        event.preventDefault();
        key.click();
      }
    }
  });
}

function initUploadPreview() {
  document.addEventListener("change", (event) => {
    const input = event.target.closest("[data-preview-input]");
    if (!input) return;
    const box = input.form?.querySelector("[data-preview]");
    if (!box) return;
    box.replaceChildren();
    box.hidden = true;
    const file = input.files?.[0];
    if (!file) return;
    const note = document.createElement("p");
    note.className = "bs-help";
    note.textContent = `${file.name} · ${(file.size / 1048576).toFixed(1)} MB`;
    box.append(note);
    box.hidden = false;
    if (!/^image\/(png|jpeg|webp)$/.test(file.type) || file.size > 15 * 1048576) return;
    const reader = new FileReader();
    reader.addEventListener("load", () => {
      const image = document.createElement("img");
      image.alt = "Preview of the chosen file";
      image.src = String(reader.result);
      box.prepend(image);
    });
    reader.readAsDataURL(file);
  });
}

initMenu();
initLight();
initTabs();
initToasts();
initLists();
initBulk();
initConfirm();
initRowLinks();
initTracking();
initPalette();
initUploadPreview();
