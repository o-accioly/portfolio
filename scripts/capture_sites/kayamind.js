(name) => {
  // The latest blog posts carry news photos of real people (crowds, group shots) and celebrity names.
  const heading = [...document.querySelectorAll('h1, h2, h3')].find(h => /últimas publicações/i.test(h.innerText));
  const section = heading && heading.closest('.elementor-top-section, section');
  if (!section) return 'no blog section';
  const hidden = [section];
  let next = section.nextElementSibling;
  while (next && !/\S/.test(next.innerText.replace(/\s+/g, '')) === false && next.querySelector('article, .elementor-post, .elementor-posts-container, [class*="loop"], [class*="post"]') && hidden.length < 3) {
    hidden.push(next);
    next = next.nextElementSibling;
  }
  hidden.forEach(el => el.style.setProperty('display', 'none', 'important'));
  return hidden.map(el => el.className.slice(0, 60) + ' :: ' + el.innerText.replace(/\s+/g, ' ').slice(0, 80));
}
