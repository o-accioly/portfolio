(name) => {
  // End the public home tour after the product directory, before the news and recipe feeds.
  if (name !== "home") return;
  const directory = document.getElementById("frentes");
  if (!directory) return;
  for (let next = directory.nextElementSibling; next; next = next.nextElementSibling) {
    next.style.display = "none";
  }
  document.querySelector("footer")?.style.setProperty("display", "none");
}
