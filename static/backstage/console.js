// Backstage console: small additions on top of pages that already work without JavaScript.
// No inline handlers, no eval, no HTML strings: the strict CSP stays untouched.
// - menu: the sidebar as a drawer on narrow screens;
// - light: the same auto / light / dark choice as the public site ("studio-light");
// - tabs: language tabs (all panels stay stacked without JS);
// - lists: search and filters swap only the results region (HX-Request partial), keeping history;
// - bulk: selection count in an aria-live region, the bulk bar shows only with a selection;
// - toasts: Django messages and HX-Trigger toasts, dismissible, auto-hide paused on hover/focus;
// - confirm: a native confirmation before a few destructive POSTs;
// - upload preview: a local preview of the chosen image (data: URL, allowed by img-src).

const LIGHT_KEY = "studio-light";
const LIGHT_ORDER = ["auto", "light", "dark"];
const LIGHT_LABEL = { auto: "Auto", light: "Clara", dark: "Escura" };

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
    button.setAttribute("aria-label", `Luz: ${LIGHT_LABEL[mode].toLowerCase()}`);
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
      if (!toastFromHeader(response)) toast("Não foi possível atualizar a lista.", "error");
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
      if (count) count.textContent = chosen ? `${chosen} selecionado${chosen > 1 ? "s" : ""}` : "Nenhum projeto selecionado";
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
    update();
  });
}

// ---- confirmation and upload preview ---------------------------------------------------------

function initConfirm() {
  document.addEventListener("submit", (event) => {
    const form = event.target.closest("form[data-confirm]");
    // eslint-disable-next-line no-alert
    if (form && !window.confirm(form.dataset.confirm)) event.preventDefault();
  });
  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-confirm-click]");
    // eslint-disable-next-line no-alert
    if (button && !window.confirm(button.dataset.confirmClick)) event.preventDefault();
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
    note.textContent = `${file.name} · ${(file.size / 1048576).toFixed(1).replace(".", ",")} MB`;
    box.append(note);
    box.hidden = false;
    if (!/^image\/(png|jpeg|webp)$/.test(file.type) || file.size > 15 * 1048576) return;
    const reader = new FileReader();
    reader.addEventListener("load", () => {
      const image = document.createElement("img");
      image.alt = "Prévia do arquivo escolhido";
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
initUploadPreview();
