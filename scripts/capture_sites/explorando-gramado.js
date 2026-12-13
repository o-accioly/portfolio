(name) => {
  if (name === "roteiros") {
    // Keep the public nature itinerary. Other themed rows include portraits of visitors and performers.
    document.querySelectorAll(".rt:not(#rt-natureza)").forEach(row => { row.style.display = "none"; });
    return;
  }
  if (name !== "home") return;
  const map = document.querySelector("[data-dp-map]");
  const theme = map?.querySelector('[data-dp-map-filter="Natureza e mirantes"]');
  if (!theme?.getClientRects().length) return;
  if (theme.getAttribute("aria-pressed") !== "true") theme.click();
  const card = map.querySelector(".dp-map__card");
  if (card?.hidden || card?.querySelector(".dp-map__card-name")?.textContent !== "Parque do Caracol") {
    map.querySelector('[data-dp-name="Parque do Caracol"]')?.click();
  }
}
