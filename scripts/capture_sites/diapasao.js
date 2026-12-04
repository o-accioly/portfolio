(name) => {
  document.querySelectorAll('.mk-walk__step').forEach(step => step.classList.add('is-on'));
  document.querySelectorAll('[data-reveal]').forEach(el => el.classList.remove('is-pending'));
  if (name === 'crm' && !document.body.dataset.swapped) {
    // The hero frame shows the inbox; the CRM page has its own client-record screen further down.
    const frames = [...document.querySelectorAll('figure.mk-frame')];
    const hero = frames[0];
    const crm = frames.find(f => /CRM\s*·\s*funil/i.test(f.querySelector(".mk-frame__bar")?.innerText || ''));
    if (hero && crm && hero !== crm) {
      const mark = document.createElement('span');
      crm.replaceWith(mark); hero.replaceWith(crm); mark.replaceWith(hero);
      document.body.dataset.swapped = '1';
    }
  }
  return true;
}
