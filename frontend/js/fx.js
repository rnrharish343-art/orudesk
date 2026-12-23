// Visual effects only: scroll reveal and cursor spotlight.
(() => {
  const calm = matchMedia('(prefers-reduced-motion: reduce)');
  let watcher;
  function reveal() {
    watcher?.disconnect();
    if (calm.matches || !window.IntersectionObserver) return;
    let order = 0;
    watcher = new IntersectionObserver(entries => entries.filter(e => e.isIntersecting).forEach((e, i) => {
      watcher.unobserve(e.target);
      e.target.style.opacity = '';
      e.target.animate([{opacity: 0, transform: 'translateY(14px)'}, {opacity: 1, transform: 'none'}],
        {duration: 520, delay: Math.min(i * 60, 300), easing: 'cubic-bezier(.2,.8,.2,1)', fill: 'backwards'});
    }));
    document.querySelectorAll('#main .card, #main > .scroll, #main form > .card').forEach(el => {
      el.style.opacity = 0;
      watcher.observe(el);
    });
  }
  document.getElementById('main').addEventListener('pointermove', e => {
    if (e.pointerType !== 'mouse' || calm.matches) return;
    const card = e.target.closest('.stats .card, .grid .card');
    if (!card) return;
    const box = card.getBoundingClientRect();
    card.style.setProperty('--x', `${e.clientX - box.left}px`);
    card.style.setProperty('--y', `${e.clientY - box.top}px`);
  });
  addEventListener('hashchange', reveal);
  reveal();
})();
