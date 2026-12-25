// Phase 1 + Auth Integration: shell, routing, theme, navigation, Neon Auth gate, and business selector.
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
const AUTH_ROUTES = new Set(['login', 'register']);
const $ = id => document.getElementById(id);
const store = {
  get: k => { try { return localStorage.getItem(k); } catch { return null; } },
  set: (k, v) => { try { localStorage.setItem(k, v); } catch {} },
  remove: k => { try { localStorage.removeItem(k); } catch {} }
};
const icons = () => window.lucide?.createIcons();
const root = document.documentElement, app = $('app'), mobile = matchMedia('(max-width: 800px)');

const auth = window.OruDeskAuth;
const api = window.OruDeskApi;

const appState = {
  status: 'loading', // 'loading' | 'unauthenticated' | 'authenticated'
  authMode: 'login',
  authMessage: '',
  authMessageIsInfo: false,
  user: null,
  businesses: [],
  selectedBusiness: null,
  businessesLoading: false,
  businessError: '',
  businessMessage: ''
};

function selectedBizStorageKey(userId) {
  return userId ? `od-selected-business:${userId}` : '';
}

function getInitials(user) {
  const source = (user?.name || user?.email || 'OD').trim();
  const parts = source.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
  return source.slice(0, 2).toUpperCase();
}

function formatRole(role) {
  if (!role) return '';
  return role.charAt(0).toUpperCase() + role.slice(1).toLowerCase();
}

function syncPagesContext() {
  window.OruDeskAppContext = {
    authenticated: appState.status === 'authenticated',
    user: appState.user,
    business: appState.selectedBusiness,
    businesses: appState.businesses,
    businessesLoading: appState.businessesLoading,
    businessError: appState.businessError,
    businessMessage: appState.businessMessage,
    refreshBusinesses: loadBusinesses,
    createBusiness: handleCreateBusiness
  };
}

$('nav').innerHTML = ['Workspace','Management'].map(group =>
  `<p>${group}</p>` + Object.entries(PAGES).filter(([, p]) => p[2] === group).map(([id, p]) =>
    `<a href="#${id}" data-id="${id}" title="${p[0]}"><i data-lucide="${p[1]}"></i><span>${p[0]}</span></a>`).join('')).join('');

function renderAuthScreen() {
  const screen = $('authScreen');
  const checking = $('authChecking');
  const formWrap = $('authFormWrap');
  const configNotice = $('authConfigNotice');
  const msgEl = $('authMessage');
  const authState = auth.getState();

  const showAuth = appState.status !== 'authenticated';
  screen.hidden = !showAuth;
  app.hidden = showAuth;
  app.inert = showAuth;

  if (!showAuth) return;

  const isLoading = appState.status === 'loading';
  checking.hidden = !isLoading;
  formWrap.hidden = isLoading;

  if (isLoading) {
    document.title = 'Loading | OruDesk';
    return;
  }

  const isRegister = appState.authMode === 'register';
  $('tabLogin').setAttribute('aria-selected', String(!isRegister));
  $('tabRegister').setAttribute('aria-selected', String(isRegister));
  $('authTitle').textContent = isRegister ? 'Create your OruDesk account' : 'Sign in to OruDesk';
  $('authSub').textContent = isRegister
    ? 'Register with Neon Auth to create or join a business workspace.'
    : 'Use your Neon Auth account to access your businesses.';
  $('authNameField').hidden = !isRegister;
  $('authName').required = isRegister;
  $('authPassword').autocomplete = isRegister ? 'new-password' : 'current-password';
  $('authSubmit').textContent = isRegister ? 'Create account' : 'Sign in';
  document.title = `${isRegister ? 'Create account' : 'Sign in'} | OruDesk`;

  if (!authState.configured) {
    configNotice.hidden = false;
    configNotice.textContent = authState.configError || 'Neon Auth is not configured. Set the orudesk-neon-auth-base meta tag or ORUDESK_RUNTIME_CONFIG.neonAuthBaseUrl.';
  } else {
    configNotice.hidden = true;
    configNotice.textContent = '';
  }

  if (appState.authMessage) {
    msgEl.hidden = false;
    msgEl.textContent = appState.authMessage;
    msgEl.classList.toggle('is-info', appState.authMessageIsInfo);
  } else {
    msgEl.hidden = true;
    msgEl.textContent = '';
    msgEl.classList.remove('is-info');
  }

  $('authSubmit').disabled = !authState.configured;
}

function updateUserChrome() {
  const user = appState.user;
  const initials = getInitials(user);
  const name = user?.name || 'Account';
  const email = user?.email || '';
  const roleLabel = appState.selectedBusiness?.role
    ? formatRole(appState.selectedBusiness.role)
    : (appState.businessesLoading ? 'Loading…' : 'No business');

  $('userInitials').textContent = initials;
  $('menuAvatar').textContent = initials;
  $('userName').textContent = name;
  $('userRole').textContent = roleLabel;
  $('menuUserName').textContent = name;
  $('menuUserEmail').textContent = email;
  $('menuUserRole').textContent = appState.selectedBusiness
    ? `${appState.selectedBusiness.name} (${roleLabel})`
    : roleLabel;
}

function updateBusinessSelector() {
  const select = $('biz');
  const meta = $('bizMeta');
  const badge = $('bizRole');

  if (appState.businessesLoading) {
    select.innerHTML = '<option value="">Loading businesses…</option>';
    select.disabled = true;
    meta.hidden = true;
    updateUserChrome();
    return;
  }

  if (!appState.businesses.length) {
    select.innerHTML = '<option value="">No businesses yet</option>';
    select.disabled = true;
    meta.hidden = true;
    updateUserChrome();
    return;
  }

  select.innerHTML = '';
  appState.businesses.forEach(business => {
    const option = document.createElement('option');
    option.value = business.id;
    option.textContent = business.name;
    option.selected = business.id === appState.selectedBusiness?.id;
    select.append(option);
  });
  select.disabled = false;

  const role = appState.selectedBusiness?.role || '';
  if (role) {
    badge.textContent = formatRole(role);
    badge.classList.toggle('is-owner', role.toLowerCase() === 'owner');
    meta.hidden = false;
  } else {
    meta.hidden = true;
  }

  updateUserChrome();
}

function setAuthMessage(message, { isInfo = false } = {}) {
  appState.authMessage = message || '';
  appState.authMessageIsInfo = isInfo;
}

function clearAuthenticatedState(message = '', { isInfo = false } = {}) {
  const userId = appState.user?.id;
  if (userId) store.remove(selectedBizStorageKey(userId));
  appState.status = 'unauthenticated';
  appState.user = null;
  appState.businesses = [];
  appState.selectedBusiness = null;
  appState.businessesLoading = false;
  appState.businessError = '';
  appState.businessMessage = '';
  appState.authMode = location.hash === '#register' ? 'register' : 'login';
  setAuthMessage(message, { isInfo });
  syncPagesContext();
  updateBusinessSelector();
  renderAuthScreen();
  if (!AUTH_ROUTES.has(location.hash.slice(1))) {
    location.hash = '#login';
  }
}

async function loadBusinesses({ preferredId = '' } = {}) {
  if (appState.status !== 'authenticated') return;
  appState.businessesLoading = true;
  appState.businessError = '';
  syncPagesContext();
  updateBusinessSelector();
  render();

  try {
    const list = await api.listBusinesses();
    appState.businesses = Array.isArray(list) ? list : [];

    const savedId = preferredId || store.get(selectedBizStorageKey(appState.user?.id)) || '';
    const match = appState.businesses.find(b => b.id === savedId) || appState.businesses[0] || null;
    appState.selectedBusiness = match;

    if (match && appState.user?.id) {
      store.set(selectedBizStorageKey(appState.user.id), match.id);
    } else if (appState.user?.id) {
      store.remove(selectedBizStorageKey(appState.user.id));
    }
  } catch (error) {
    if (error?.code === 'session_expired' || error?.code === 'unauthenticated') {
      return;
    }
    appState.businesses = [];
    appState.selectedBusiness = null;
    appState.businessError = error?.message || 'Unable to load your businesses.';
  } finally {
    appState.businessesLoading = false;
    syncPagesContext();
    updateBusinessSelector();
    if (appState.status === 'authenticated') {
      render();
      icons();
    }
  }
}

async function handleBusinessSwitch(businessId) {
  if (!businessId || appState.status !== 'authenticated') return;
  appState.businessError = '';
  appState.businessMessage = '';
  const previous = appState.selectedBusiness;

  try {
    // Re-verify membership and role with FastAPI as the final authority.
    const verified = await api.getBusiness(businessId);
    const index = appState.businesses.findIndex(b => b.id === verified.id);
    if (index >= 0) appState.businesses[index] = verified;
    else appState.businesses.push(verified);
    appState.selectedBusiness = verified;
    if (appState.user?.id) {
      store.set(selectedBizStorageKey(appState.user.id), verified.id);
    }
    syncPagesContext();
    updateBusinessSelector();
    render();
    icons();
  } catch (error) {
    if (error?.code === 'session_expired' || error?.code === 'unauthenticated') {
      return;
    }
    if (error?.status === 403) {
      appState.businessMessage = error.message || 'You are not authorized to access that business.';
      await loadBusinesses({ preferredId: previous?.id || '' });
      return;
    }
    appState.businessMessage = error?.message || 'Could not switch businesses right now.';
    if (previous) $('biz').value = previous.id;
    syncPagesContext();
    render();
    icons();
  }
}

async function handleCreateBusiness(payload) {
  appState.businessError = '';
  appState.businessMessage = '';
  const created = await api.createBusiness(payload);
  await loadBusinesses({ preferredId: created.id });
  return created;
}

async function enterAuthenticatedApp(sessionState) {
  appState.status = 'authenticated';
  appState.user = sessionState.user;
  appState.businessError = '';
  appState.businessMessage = '';
  setAuthMessage('');
  syncPagesContext();
  renderAuthScreen();
  updateUserChrome();

  if (AUTH_ROUTES.has(location.hash.slice(1)) || !location.hash) {
    location.hash = '#dashboard';
  } else {
    route();
  }
  await loadBusinesses();
}

function setAuthMode(mode) {
  appState.authMode = mode === 'register' ? 'register' : 'login';
  setAuthMessage('');
  renderAuthScreen();
  const targetHash = `#${appState.authMode}`;
  if (location.hash !== targetHash) {
    history.replaceState(null, '', targetHash);
  }
}

function route() {
  const hash = location.hash.slice(1);
  if (hash === 'main') return;

  if (appState.status === 'loading') {
    renderAuthScreen();
    return;
  }

  if (appState.status !== 'authenticated') {
    appState.authMode = hash === 'register' ? 'register' : 'login';
    renderAuthScreen();
    return;
  }

  if (AUTH_ROUTES.has(hash)) {
    location.hash = '#dashboard';
    return;
  }

  const id = Object.hasOwn(PAGES, hash) ? hash : 'dashboard';
  const [name, , group] = PAGES[id];
  $('title').textContent = name;
  $('crumb').textContent = `${group} /`;
  document.title = `${name} | OruDesk`;
  document.querySelectorAll('#nav a').forEach(a =>
    a.dataset.id === id ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current'));
  Object.assign(view, {q: '', filter: 'All'});
  scrollTo(0, 0);
  syncPagesContext();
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
  const label = `Switch to ${t === 'dark' ? 'light' : 'dark'} theme`;
  const icon = t === 'dark' ? 'sun' : 'moon';
  setButton($('theme'), icon, label);
  setButton($('authTheme'), icon, label);
}
function toggleTheme() {
  const t = root.dataset.theme === 'dark' ? 'light' : 'dark';
  theme(t);
  store.set('od-theme', t);
}
function collapse(on) {
  app.classList.toggle('mini', on);
  if (mobile.matches) setButton($('collapse'), 'x', 'Close navigation');
  else setButton($('collapse'), on ? 'panel-left-open' : 'panel-left-close', on ? 'Expand sidebar' : 'Collapse sidebar');
}

$('theme').onclick = toggleTheme;
$('authTheme').onclick = toggleTheme;
$('collapse').onclick = () => { if (mobile.matches) { drawer(false); $('menu').focus(); return; } const on = !app.classList.contains('mini'); collapse(on); store.set('od-mini', on ? '1' : ''); };
$('menu').onclick = () => { drawer(true); $('nav').querySelector('a').focus(); };
$('scrim').onclick = () => drawer(false);
$('biz').onchange = e => handleBusinessSwitch(e.target.value);

$('tabLogin').onclick = () => setAuthMode('login');
$('tabRegister').onclick = () => setAuthMode('register');

$('authForm').onsubmit = async e => {
  e.preventDefault();
  const submit = $('authSubmit');
  const isRegister = appState.authMode === 'register';
  const name = $('authName').value.trim();
  const email = $('authEmail').value.trim();
  const password = $('authPassword').value;

  setAuthMessage('');
  renderAuthScreen();

  submit.disabled = true;
  submit.textContent = isRegister ? 'Creating account…' : 'Signing in…';

  try {
    const result = isRegister
      ? await auth.signUp({ name, email, password })
      : await auth.signIn({ email, password });

    $('authPassword').value = '';

    if (result?.requiresVerification) {
      setAuthMode('login');
      setAuthMessage('Account created. Check your email to verify your account, then sign in.', { isInfo: true });
      renderAuthScreen();
      return;
    }

    await enterAuthenticatedApp(result);
  } catch (error) {
    $('authPassword').value = '';
    setAuthMessage(error?.message || 'Authentication failed. Please try again.');
    renderAuthScreen();
  } finally {
    if (appState.status !== 'authenticated') {
      submit.disabled = !auth.getState().configured;
      submit.textContent = appState.authMode === 'register' ? 'Create account' : 'Sign in';
    }
  }
};

$('authForm').addEventListener('click', e => {
  const toggle = e.target.closest?.('[data-password-toggle]');
  if (!toggle) return;

  const input = toggle.parentElement.querySelector('input[type="password"], input[type="text"]');
  if (!input) return;

  window.OruDeskPasswordToggle.togglePasswordVisibility(input, toggle);
  icons();
});

$('logoutBtn').onclick = async () => {
  $('logoutBtn').disabled = true;
  const { error } = await auth.signOut();
  $('logoutBtn').disabled = false;
  document.querySelectorAll('.dd[open]').forEach(d => d.open = false);
  clearAuthenticatedState(
    error ? 'Signed out of this browser. The auth server could not be reached.' : 'You have been signed out.',
    { isInfo: true }
  );
};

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

api.setUnauthorizedHandler(error => {
  if (appState.status === 'unauthenticated') return;
  clearAuthenticatedState(error?.message || 'Your session has expired. Please sign in again.');
});

async function initializeApp() {
  initPages();
  theme(root.dataset.theme);
  collapse(!!store.get('od-mini'));
  syncPagesContext();
  renderAuthScreen();

  if (!auth.getState().configured) {
    appState.status = 'unauthenticated';
    appState.authMode = location.hash === '#register' ? 'register' : 'login';
    renderAuthScreen();
    return;
  }

  try {
    const session = await auth.getSession();
    if (session?.authenticated) {
      await enterAuthenticatedApp(session);
    } else {
      clearAuthenticatedState();
    }
  } catch (error) {
    clearAuthenticatedState(
      error?.message || 'Could not restore your session. Please sign in again.'
    );
  }
}

initializeApp();
