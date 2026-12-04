async (name) => {
  // A category tile that says "0 produtos" (tickets, out of season) reads as an empty store.
  document.querySelectorAll('main a[href*="/categoria/"]').forEach(link => {
    if (/^\s*0 produtos?\s*$/m.test(link.innerText)) link.style.setProperty('display', 'none', 'important');
  });
  // The hero carousel cycles through supplier ads; show the store's own slide, then stop the cycle.
  const carousel = document.querySelector('[data-carousel]');
  if (!carousel || carousel.dataset.frozen) return 'skip';
  const items = [...carousel.querySelectorAll('[data-carousel-item]')];
  const index = items.findIndex(item => /Carrousel_odery_inrock/i.test(item.querySelector('img')?.getAttribute('src') || ''));
  if (index < 0) return 'no store slide';
  const image = items[index].querySelector('img');
  image.loading = 'eager';
  carousel.querySelector(`[data-carousel-slide-to="${index}"]`)?.click();
  await new Promise(ok => setTimeout(ok, 1200));
  if (!image.complete) await new Promise(ok => { image.onload = ok; image.onerror = ok; setTimeout(ok, 8000); });
  const frozen = carousel.cloneNode(true);
  frozen.dataset.frozen = '1';
  carousel.replaceWith(frozen);
  return index;
}
