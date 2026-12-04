(name) => {
  // Client testimonials and the partners' names and photos: real people, left out of a public portfolio.
  const out = [];
  for (const heading of document.querySelectorAll('h1, h2, h3')) {
    if (!/o que dizem sobre nós|deixe seu depoimento|fundadores|nossos sócios/i.test(heading.innerText)) continue;
    const section = heading.closest('section') || heading.parentElement;
    if (section.contains(document.querySelector('h1')) || section.getBoundingClientRect().height > 2500) continue;
    section.style.setProperty('display', 'none', 'important');
    out.push(heading.innerText.trim() + ' -> ' + section.tagName + '.' + section.className.toString().slice(0, 50) + ' h=' + Math.round(section.offsetHeight));
  }
  return out;
}
