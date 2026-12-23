// Phase 1: shell, routing, theme and navigation.
const PAGES = {
  dashboard: ['Dashboard','layout-dashboard','Workspace','Your business overview arrives in Phase 2.'],
  products: ['Products','package','Workspace','Product management arrives in Phase 3.'],
  inventory: ['Inventory','boxes','Workspace','Stock tracking arrives in Phase 3.'],
  inbox: ['Inbox','message-square','Workspace','Conversations and AI controls arrive in Phase 4.'],
  orders: ['Orders','shopping-bag','Workspace','Order management arrives in Phase 5.'],
  customers: ['Customers','users','Workspace','Customer records arrive in Phase 5.'],
  integrations: ['Integrations','plug','Management','Channel setup arrives in Phase 6. Nothing is connected.'],
  settings: ['Settings','settings','Management','Business settings arrive in Phase 6.']
};
const $ = id => document.getElementById(id);
const store = {
  get: k => { try { return localStorage.getItem(k); } catch { return null; } },
  set: (k, v) => { try { localStorage.setItem(k, v); } catch {} }
};
const icons = () => window.lucide?.createIcons();
const root = document.documentElement, app = $('app'), mobile = matchMedia('(max-width: 800px)');

$('nav').innerHTML = ['Workspace','Management'].map(group =>
  `<p>${group}</p>` + Object.entries(PAGES).filter(([, p]) => p[2] === group).map(([id, p]) =>
    `<a href="#${id}" data-id="${id}" title="${p[0]}"><i data-lucide="${p[1]}"></i><span>${p[0]}</span></a>`).join('')).join('');

function route() {
  const hash = location.hash.slice(1);
  if (hash === 'main') return;
  const id = Object.hasOwn(PAGES, hash) ? hash : 'dashboard';
  const [name, , group] = PAGES[id];
  $('title').textContent = name;
  $('crumb').textContent = `${group} /`;
  document.title = `${name} | OruDesk`;
  document.querySelectorAll('#nav a').forEach(a =>
    a.dataset.id === id ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current'));
  Object.assign(view, {q: '', filter: 'All'});
  scrollTo(0, 0);
  render();
  drawer(false);
  document.querySelectorAll('.dd[open]').forEach(d => d.open = false);
  icons();
}

function drawer(open) {
  app.classList.toggle('open', open);
  $('menu').setAttribute('aria-expanded', open);
  $('side').inert = mobile.matches && !open;
  document.querySelector('.body').inert = mobile.matches && open;
}

function setButton(el, icon, label) {
  el.innerHTML = `<i data-lucide="${icon}"></i>`;
  el.setAttribute('aria-label', label);
  icons();
}
function theme(t) {
  root.dataset.theme = t;
  setButton($('theme'), t === 'dark' ? 'sun' : 'moon', `Switch to ${t === 'dark' ? 'light' : 'dark'} theme`);
}
function collapse(on) {
  app.classList.toggle('mini', on);
  if (mobile.matches) setButton($('collapse'), 'x', 'Close navigation');
  else setButton($('collapse'), on ? 'panel-left-open' : 'panel-left-close', on ? 'Expand sidebar' : 'Collapse sidebar');
}

$('theme').onclick = () => { const t = root.dataset.theme === 'dark' ? 'light' : 'dark'; theme(t); store.set('od-theme', t); };
$('collapse').onclick = () => { if (mobile.matches) { drawer(false); $('menu').focus(); return; } const on = !app.classList.contains('mini'); collapse(on); store.set('od-mini', on ? '1' : ''); };
$('menu').onclick = () => { drawer(true); $('nav').querySelector('a').focus(); };
$('scrim').onclick = () => drawer(false);
$('biz').value = store.get('od-biz') || 'Demo Traders';
$('biz').onchange = e => store.set('od-biz', e.target.value);

const q = $('q'), results = $('results');
q.oninput = () => {
  const term = q.value.trim().toLowerCase();
  const hits = Object.entries(PAGES).filter(([, p]) => p[0].toLowerCase().includes(term));
  results.hidden = !term;
  results.innerHTML = hits.map(([id, p]) => `<a href="#${id}">${p[0]}</a>`).join('') || 'No matching page.';
};
q.onkeydown = e => { if (e.key === 'Enter') results.querySelector('a')?.click(); };
results.onclick = () => { q.value = ''; results.hidden = true; };

document.addEventListener('click', e => {
  document.querySelectorAll('.dd[open]').forEach(d => { if (!d.contains(e.target)) d.open = false; });
  if (!e.target.closest('.search')) results.hidden = true;
});
document.addEventListener('keydown', e => {
  if (e.key !== 'Escape') return;
  if (app.classList.contains('open')) { drawer(false); $('menu').focus(); }
  document.querySelectorAll('.dd[open]').forEach(d => d.open = false);
  results.hidden = true;
});
mobile.addEventListener('change', () => { drawer(false); collapse(!!store.get('od-mini')); });
addEventListener('hashchange', route);
initPages();
theme(root.dataset.theme);
collapse(!!store.get('od-mini'));
route();
