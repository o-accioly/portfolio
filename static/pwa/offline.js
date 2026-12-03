// The offline page: applies the visitor's light choice and lists the pages this device kept, read
// straight from the service worker's page cache. Without it the page still says what happened.

const root = document.documentElement;
root.classList.replace("no-js", "js");
try {
  const stored = localStorage.getItem("studio-light");
  if (stored === "light" || stored === "dark") root.dataset.theme = stored;
} catch (error) {
  // Storage blocked: the system light applies.
}

const list = document.querySelector("[data-saved]");
const empty = document.querySelector("[data-saved-empty]");

async function titleOf(response) {
  try {
    const html = await response.text();
    const match = html.match(/<title>([\s\S]*?)<\/title>/i);
    if (!match) return "";
    const box = document.createElement("textarea");
    box.innerHTML = match[1].trim();
    return box.value;
  } catch (error) {
    return "";
  }
}

async function listSaved() {
  if (!list || !("caches" in window)) return;
  const names = (await caches.keys()).filter((name) => name.startsWith("oaf-pages-"));
  const language = list.dataset.language;
  const items = [];
  for (const name of names) {
    const cache = await caches.open(name);
    for (const request of await cache.keys()) {
      const url = new URL(request.url);
      if (url.origin !== location.origin) continue;
      const response = await cache.match(request);
      const title = response ? await titleOf(response) : "";
      items.push({ path: url.pathname, title: title || url.pathname, own: url.pathname.startsWith(`/${language}/`) });
    }
  }
  // Pages in the visitor's language first, then the rest, each group by address.
  items.sort((a, b) => Number(b.own) - Number(a.own) || a.path.localeCompare(b.path));
  for (const item of items) {
    const li = document.createElement("li");
    const link = document.createElement("a");
    link.className = "nav-link";
    link.href = item.path;
    link.textContent = item.title;
    li.append(link);
    list.append(li);
  }
  if (items.length && empty) empty.hidden = true;
}

listSaved();

// "Try again" reloads the address the visitor asked for (the worker answered it with this page).
document.querySelector("[data-retry]")?.addEventListener("click", (event) => {
  event.preventDefault();
  location.reload();
});
