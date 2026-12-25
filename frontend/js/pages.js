// Phases 2-6. Demo data only, saved in this browser. No backend calls.
let db;
const seed = () => ({
  products: [['Steel Water Bottle','SB-01','Kitchen',349,210,42,10],['Cotton Towel Set','TW-02','Home',499,320,6,8],['LED Desk Lamp','LP-03','Electronics',899,610,0,5],['Brass Diya Pair','DY-04','Decor',275,150,64,15]]
    .map(([name,sku,category,price,cost,stock,threshold]) => ({name,sku,category,price,cost,stock,threshold,desc:'',image:''})),
  orders: [['OD-1003','Priya S','Steel Water Bottle',2,698,'UPI','2026-12-24','New'],['OD-1002','Arun K','Brass Diya Pair',4,1100,'Cash on delivery','2026-12-22','Confirmed'],['OD-1001','Meena R','Cotton Towel Set',1,499,'UPI','2026-12-19','Cancelled']]
    .map(([id,customer,product,qty,total,payment,date,status]) => ({id,customer,product,qty,total,payment,date,status})),
  customers: [['Priya S','priya@example.com','Chennai'],['Arun K','arun@example.com','Madurai'],['Meena R','meena@example.com','Trichy']].map(([name,email,city]) => ({name,email,city})),
  chats: [['Priya S','WhatsApp','SB-01','Is the steel bottle available?'],['Arun K','Instagram','DY-04','What is the price of the diya pair?'],['Meena R','Website','LP-03','Do you have the desk lamp?']]
    .map(([name,channel,sku,text],i) => ({name,channel,sku,unread:i<2,msgs:[{from:'them',text,time:'10:1'+i}]})),
  mode: 'Manual', moves: [], log: ['Demo workspace created'], settings: {}, channels: {}
});
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const inr = n => '₹' + Number(n).toLocaleString('en-IN');
const save = note => { if (note) db.log.unshift(note); store.set('od-data', JSON.stringify(db)); };
const state = p => p.stock <= 0 ? 'Out of stock' : p.stock <= p.threshold ? 'Low stock' : 'Available';
const tag = s => `<span class="tag ${/Out|Low|New|Cancel/.test(s) ? 'warn' : ''}">${esc(s)}</span>`;
const table = (heads, rows) => `<div class="scroll" role="region" tabindex="0" aria-label="Scrollable table: ${heads.join(', ')}"><table><thead><tr>${heads.map(h => `<th>${h}</th>`).join('')}</tr></thead><tbody>${rows.map(r => `<tr>${r.map(c => `<td>${c}</td>`).join('')}</tr>`).join('') || `<tr><td class="empty-cell" colspan="${heads.length}">Nothing to show.</td></tr>`}</tbody></table></div>`;
const card = (title, body) => `<section class="card"><h2>${title}</h2>${body}</section>`;
const opts = (list, sel) => list.map(o => `<option ${o === sel ? 'selected' : ''}>${esc(o)}</option>`).join('');
const btn = (act, key, label) => `<button class="act" data-act="${act}" data-key="${esc(key)}">${label}</button>`;
const field = ([key,label,type='text',value='',extra='required']) => `<label>${label}${Array.isArray(type)
  ? `<select name="${key}">${opts(type, value)}</select>`
  : `<input name="${key}" type="${type}" value="${type === 'file' ? '' : esc(value)}" ${type === 'number' ? 'min="0" step="any"' : ''} ${extra}>`}</label>`;

function modal(title, html, onSave) {
  const d = document.createElement('dialog');
  d.innerHTML = `<form><h2>${esc(title)}</h2>${html}<p class="err" role="alert"></p><menu><button type="button" class="act">Close</button>${onSave ? '<button type="submit" class="act primary">Save</button>' : ''}</menu></form>`;
  document.body.append(d);
  d.querySelector('[type=button]').onclick = () => d.close();
  d.onclose = () => d.remove();
  d.querySelector('form').onsubmit = async e => {
    e.preventDefault();
    const submit = e.target.querySelector('[type=submit]');
    const close = e.target.querySelector('[type=button]');
    const errorBox = d.querySelector('.err');
    submit.disabled = true;
    close.disabled = true;
    submit.textContent = 'Saving…';
    errorBox.textContent = '';
    try {
      const error = await onSave(Object.fromEntries(new FormData(e.target)));
      if (error) errorBox.textContent = error;
      else { d.close(); render(); }
    } catch {
      errorBox.textContent = 'Could not save this change. Please try again.';
    } finally {
      if (d.open && submit.isConnected) {
        submit.disabled = false;
        close.disabled = false;
        submit.textContent = 'Save';
      }
    }
  };
  d.showModal();
}
const shrink = file => new Promise((done, fail) => {
  const img = new Image();
  img.onload = () => { const c = document.createElement('canvas'); c.width = c.height = 96; const s = Math.min(img.width, img.height); c.getContext('2d').drawImage(img, (img.width-s)/2, (img.height-s)/2, s, s, 0, 0, 96, 96); URL.revokeObjectURL(img.src); done(c.toDataURL('image/jpeg', .8)); };
  img.onerror = fail; img.src = URL.createObjectURL(file);
});
function productForm(sku) {
  const p = db.products.find(x => x.sku === sku);
  const f = [['name','Product name'],['desc','Description','text',p?.desc,''],['category','Category'],['sku','SKU'],['price','Selling price (₹)','number'],['cost','Cost price (₹)','number'],['stock','Stock quantity','number'],['threshold','Low-stock threshold','number'],['image','Product image','file','','accept="image/*"']];
  modal(p ? 'Edit product' : 'Add product', f.map(([k,l,t,v,x]) => field([k,l,t,v ?? p?.[k],x])).join(''), async v => {
    if (!v.name.trim() || !v.sku.trim()) return 'Name and SKU cannot be blank.';
    if (db.products.some(x => x !== p && x.sku === v.sku.trim())) return 'That SKU is already in use.';
    for (const k of ['price','cost','stock','threshold']) v[k] = Number(v[k]);
    if (!Number.isInteger(v.stock) || !Number.isInteger(v.threshold)) return 'Stock values must be whole numbers.';
    try { v.image = v.image.size ? await shrink(v.image) : p?.image || ''; } catch { return 'That image could not be read.'; }
    v.sku = v.sku.trim();
    if (p) { if (p.stock !== v.stock) db.moves.unshift([p.name, v.stock-p.stock, 'Product edit', new Date().toLocaleString('en-IN')]); db.chats.forEach(c => { if (c.sku === p.sku) c.sku = v.sku; }); Object.assign(p, v); }
    else db.products.push(v);
    save(`${p ? 'Updated' : 'Added'} ${v.name}`);
  });
}
function importCSV(text) {
  const [head, ...rows] = text.trim().split(/\r?\n/).map(l => [...l.matchAll(/("(?:[^"]|"")*"|[^,]*)(,|$)/g)].map(m => m[1].replace(/^"|"$/g,'').replace(/""/g,'"').trim()));
  let added = 0;
  for (const r of rows) {
    const o = Object.fromEntries(head.map((h,i) => [h.toLowerCase(), r[i]]));
    const nums = ['price','cost','stock','threshold'].map(k => Number(o[k] || NaN));
    if (!o.name || !o.sku || nums.some(n => !(n >= 0)) || db.products.some(p => p.sku === o.sku)) continue;
    const [price,cost,stock,threshold] = nums;
    db.products.push({name:o.name,sku:o.sku,category:o.category||'General',price,cost,stock,threshold,desc:'',image:''}); added++;
  }
  save(`Imported ${added} products`); render();
  modal('Import finished', `<p>${added} added, ${rows.length-added} skipped (missing values or duplicate SKU).</p>`);
}
const view = {q:'', filter:'All', chat:0};
const match = (...v) => v.join(' ').toLowerCase().includes(view.q.toLowerCase());
const tools = (filters, extra='') => `<div class="tools"><input id="find" type="search" placeholder="Search" aria-label="Search this page" value="${esc(view.q)}"><select id="filter" aria-label="Filter">${opts(['All',...filters], view.filter)}</select>${extra}</div>`;

const VIEWS = {
  dashboard() {
    const low = db.products.filter(p => state(p) !== 'Available');
    const stats = [['Total products',db.products.length],['Inventory value (at cost)',inr(db.products.reduce((a,p) => a+p.cost*p.stock,0))],['Pending orders',db.orders.filter(o => o.status === 'New').length],['Customer enquiries',db.chats.length]];
    return `<div class="stats">${stats.map(([l,v]) => `<div class="card"><small>${l}</small><b>${v}</b></div>`).join('')}</div><div class="grid">`
      + card('Low-stock products', table(['Product','Stock','Status'], low.map(p => [esc(p.name),p.stock,tag(state(p))])))
      + card('Recent orders', table(['Order','Customer','Total'], db.orders.slice(0,5).map(o => [esc(o.id),esc(o.customer),inr(o.total)])))
      + card('Recent conversations', table(['Customer','Last message'], db.chats.map(c => [esc(c.name),esc(c.msgs.at(-1).text)])))
      + card('Business activity', `<ul>${db.log.slice(0,6).map(l => `<li>${esc(l)}</li>`).join('')}</ul>`) + '</div>';
  },
  products() {
    const list = db.products.filter(p => match(p.name,p.sku) && (view.filter === 'All' || p.category === view.filter));
    return tools([...new Set(db.products.map(p => p.category))], btn('add','','Add product') + '<label class="act">Import CSV<input id="csv" type="file" accept=".csv" class="sr"></label>')
      + '<p class="hint">CSV columns: name, sku, category, price, cost, stock, threshold. Save Excel files as CSV first.</p>'
      + table(['Product','SKU','Category','Price','Cost','Stock','Availability','Actions'], list.map(p => [(p.image ? `<img class="thumb" src="${esc(p.image)}" alt="">` : '') + esc(p.name), esc(p.sku), esc(p.category), inr(p.price), inr(p.cost), p.stock, tag(state(p)), btn('edit',p.sku,'Edit') + btn('del',p.sku,'Delete')]));
  },
  inventory() {
    const list = db.products.filter(p => match(p.name,p.sku) && (view.filter === 'All' || state(p) === view.filter));
    return tools(['Available','Low stock','Out of stock']) + table(['Product','SKU','Stock','Status','Actions'], list.map(p => [esc(p.name),esc(p.sku),p.stock,tag(state(p)),btn('adjust',p.sku,'Adjust stock')]))
      + card('Stock movement history', table(['Product','Change','Reason','When'], db.moves.map(m => m.map(esc))));
  },
  inbox() {
    db.chats[view.chat].unread = false;
    const c = db.chats[view.chat], p = db.products.find(x => x.sku === c.sku), auto = db.mode === 'Automatic';
    return `<div class="modes" role="group" aria-label="Reply mode">${['Automatic','Manual'].map(m => `<button data-act="mode" data-key="${m}" aria-pressed="${db.mode === m}">${m}</button>`).join('')}<span>${auto ? 'Demo AI replies using your product data.' : 'You reply to customers yourself.'}</span></div><div class="inbox">
    <div class="card list">${db.chats.map((x,i) => `<button data-act="chat" data-key="${i}" aria-current="${i === view.chat}"><span class="av">${esc(x.name[0])}</span><span><b>${esc(x.name)}${x.unread ? ' <i class="dot" title="Unread"></i>' : ''}</b><small>${esc(x.channel)}, ${esc(x.msgs.at(-1).time)}</small><small>${esc(x.msgs.at(-1).text)}</small></span></button>`).join('')}</div>
    <div class="card talk"><h2>${esc(c.name)}</h2><div class="msgs">${c.msgs.map(m => `<p class="${m.from}">${esc(m.text)}<small>${m.from === 'ai' ? 'Demo AI, ' : ''}${esc(m.time)}</small></p>`).join('')}</div>
    <form id="send"><input name="text" required aria-label="Message" placeholder="${auto ? 'Switch to Manual to reply' : 'Write a reply'}" ${auto ? 'disabled' : ''}><button class="act primary" ${auto ? 'disabled' : ''}>Send</button></form>${btn('simulate','','Simulate customer message')}</div>
    <div class="card"><h2>Customer</h2>${profile(c.name)}<h3>Product in discussion</h3><p>${p ? `${esc(p.name)}, ${inr(p.price)}, ${p.stock} in stock` : 'Product no longer listed.'}</p><h3>Conversation</h3><p>${esc(c.channel)}, ${c.msgs.length} messages</p></div></div>`;
  },
  orders() {
    const list = db.orders.filter(o => match(o.id,o.customer,o.product) && (view.filter === 'All' || o.status === view.filter));
    return tools(['New','Confirmed','Cancelled']) + table(['Order ID','Customer','Product','Qty','Total','Payment','Date','Status'], list.map(o => [esc(o.id),esc(o.customer),esc(o.product),o.qty,inr(o.total),esc(o.payment),esc(o.date),`<select data-order="${esc(o.id)}" aria-label="Status of ${esc(o.id)}">${['New','Confirmed','Cancelled'].map(s => `<option value="${s}" ${s === o.status ? 'selected' : ''}>${s === 'New' ? 'New / Pending Review' : s}</option>`).join('')}</select>`]));
  },
  customers() {
    const has = n => db.orders.some(o => o.customer === n);
    const list = db.customers.filter(c => match(c.name,c.email,c.city) && (view.filter === 'All' || has(c.name) === (view.filter === 'With orders')));
    return tools(['With orders','Without orders']) + table(['Name','Email','City','Orders',''], list.map(c => [esc(c.name),esc(c.email),esc(c.city),db.orders.filter(o => o.customer === c.name).length,btn('customer',c.name,'View history')]));
  },
  integrations: () => `<div class="grid">${['WhatsApp Business','Instagram','Website Chat Widget'].map(n => card(n, `<p>${tag('Not connected')}</p><p class="hint">${db.channels[n] ? 'Details saved for later setup.' : 'Placeholder until the backend supports it.'}</p>${btn('channel',n,'Configure')}`)).join('')}</div>`,
  settings() {
    const s = db.settings;
    const groups = {'Business profile':[['name','Business name'],['owner','Owner name']],'Business information':[['type','Business type',['Retailer','Vendor','Manufacturer','Independent']]],'Store details':[['address','Address'],['phone','Phone','tel']],'Operating hours':[['open','Opens','time'],['close','Closes','time']],'AI response settings':[['tone','Tone',['Friendly','Formal']]],'Customer support preferences':[['language','Language',['English','Tamil']]],'Account settings':[['email','Email','email'],['layout','Navigation position',['Side','Top']]]};
    return `<form id="settings">${Object.entries(groups).map(([g,f]) => card(g, f.map(([k,l,t]) => field([k,l,t,s[k]])).join(''))).join('')}<button class="act primary">Save settings</button> <span id="saved" role="status"></span></form>`;
  }
};
function profile(name) {
  const c = db.customers.find(x => x.name === name);
  return `<p><b>${esc(name)}</b><br>${esc(c?.email)}<br>${esc(c?.city)}</p><h3>Previous orders</h3><ul>${db.orders.filter(o => o.customer === name).map(o => `<li>${esc(o.id)}: ${esc(o.product)} (${esc(o.status)})</li>`).join('') || '<li>None yet</li>'}</ul>`;
}
const current = () => { const h = location.hash.slice(1); return Object.hasOwn(VIEWS, h) ? h : 'dashboard'; };
function renderBusinessGate(ctx) {
  const main = $('main');
  if (ctx.businessesLoading) {
    main.innerHTML = `<section class="card auth-empty-state" role="status"><h2>Loading businesses…</h2><p class="hint">Checking your authorized OruDesk workspaces.</p></section>`;
    return true;
  }

  if (ctx.businessError) {
    main.innerHTML = `<section class="card auth-empty-state"><h2>Could not load businesses</h2><p class="err" role="alert">${esc(ctx.businessError)}</p><div class="auth-empty-actions"><button type="button" class="act primary" id="retryBusinesses">Try again</button></div></section>`;
    $('retryBusinesses').onclick = () => ctx.refreshBusinesses();
    return true;
  }

  if (!ctx.business) {
    main.innerHTML = `<section class="card auth-empty-state">
      <h2>No business workspace yet</h2>
      <p class="hint">Your account is signed in, but it does not belong to any business yet. Create your first business to continue.</p>
      <form id="createBusinessForm">
        ${field(['name', 'Business name', 'text', '', 'required maxlength="255"'])}
        ${field(['business_type', 'Business type', 'text', 'retail', 'required maxlength="100"'])}
        ${field(['description', 'Description (optional)', 'text', '', ''])}
        <p class="err" id="createBusinessErr" role="alert"></p>
        <div class="auth-empty-actions">
          <button type="submit" class="act primary" id="createBusinessBtn">Create business</button>
          <button type="button" class="act" id="refreshBusinessesBtn">Refresh</button>
        </div>
      </form>
    </section>`;
    $('refreshBusinessesBtn').onclick = () => ctx.refreshBusinesses();
    $('createBusinessForm').onsubmit = async e => {
      e.preventDefault();
      const form = e.target;
      const errEl = $('createBusinessErr');
      const submitBtn = $('createBusinessBtn');
      const values = Object.fromEntries(new FormData(form));
      const name = String(values.name || '').trim();
      const businessType = String(values.business_type || '').trim();
      const description = String(values.description || '').trim();
      if (!name || !businessType) {
        errEl.textContent = 'Business name and type are required.';
        return;
      }
      errEl.textContent = '';
      submitBtn.disabled = true;
      submitBtn.textContent = 'Creating…';
      try {
        await ctx.createBusiness({
          name,
          business_type: businessType,
          description: description || null
        });
      } catch (error) {
        errEl.textContent = error?.message || 'Unable to create business.';
        submitBtn.disabled = false;
        submitBtn.textContent = 'Create business';
      }
    };
    return true;
  }

  return false;
}

function render() {
  const ctx = window.OruDeskAppContext;
  if (!ctx?.authenticated) return;
  if (renderBusinessGate(ctx)) return;

  const focused = document.activeElement?.id;
  const notice = ctx.businessMessage
    ? `<div class="auth-banner is-error" role="alert"><span>${esc(ctx.businessMessage)}</span></div>`
    : '';
  const roleText = ctx.business.role ? ` · Role: ${esc(ctx.business.role)}` : '';
  $('main').innerHTML = `${notice}<p class="hint">Signed in to ${esc(ctx.business.name)}${roleText}. Page records below are local browser demo data until module APIs are connected.</p>${VIEWS[current()]()}`;
  document.body.classList.toggle('topnav', db.settings.layout === 'Top');
  const el = focused && $(focused);
  if (el) { el.focus(); if (el.type === 'search') el.setSelectionRange(el.value.length, el.value.length); }
  const m = document.querySelector('.msgs'); if (m) m.scrollTop = m.scrollHeight;
}
const now = () => new Date().toLocaleTimeString('en-IN', {hour:'2-digit', minute:'2-digit'});
const actions = {
  add: () => productForm(),
  edit: productForm,
  del: sku => { const p = db.products.find(x => x.sku === sku); modal('Delete product', `<p>Delete ${esc(p.name)}? Choose Save to confirm.</p>`, () => { db.products = db.products.filter(x => x !== p); save(`Deleted ${p.name}`); }); },
  adjust: sku => { const p = db.products.find(x => x.sku === sku); modal(`Adjust ${p.name}`, field(['change','Change (use - to remove)','number','','required']).replace('min="0" step="any"','step="1"') + field(['reason','Reason',['Restock','Sale','Damage','Correction']]), v => {
    const n = Number(v.change);
    if (!n || p.stock + n < 0) return 'Enter a non-zero change that keeps stock at 0 or more.';
    p.stock += n; db.moves.unshift([p.name,n,v.reason,new Date().toLocaleString('en-IN')]); save(`Stock of ${p.name} changed by ${n}`); }); },
  mode: m => { db.mode = m; save(`Reply mode set to ${m}`); render(); },
  chat: i => { view.chat = +i; db.chats[i].unread = false; save(); render(); },
  simulate: () => {
    const c = db.chats[view.chat], p = db.products.find(x => x.sku === c.sku);
    c.msgs.push({from:'them', text:'Is it in stock, and what is the price?', time:now()});
    if (db.mode === 'Automatic') c.msgs.push({from:'ai', time:now(), text: !p ? 'The shop owner will confirm this for you.' : p.stock > 0 ? `${p.name} is in stock (${p.stock} available) at ${inr(p.price)}.` : `${p.name} is out of stock right now.`});
    save(); render();
  },
  customer: n => modal('Customer history', profile(n) + '<h3>Conversation history</h3><ul>' + db.chats.filter(c => c.name === n).flatMap(c => c.msgs).map(m => `<li>${esc(m.text)}</li>`).join('') + '</ul>'),
  channel: n => modal(n, field(['handle','Business number, handle or website','text',db.channels[n]]) + '<p class="hint">Do not enter passwords or API tokens. This does not connect anything.</p>', v => { db.channels[n] = v.handle; save(`Saved ${n} details`); })
};
function initPages() {
  try { db = JSON.parse(store.get('od-data')) || seed(); } catch { db = seed(); }
  const main = $('main');
  main.onclick = e => { const b = e.target.closest('[data-act]'); if (b) actions[b.dataset.act](b.dataset.key); };
  main.oninput = e => { if (e.target.id === 'find') { view.q = e.target.value; render(); } };
  main.onchange = async e => {
    const t = e.target;
    if (t.id === 'filter') { view.filter = t.value; render(); }
    if (t.id === 'csv' && t.files[0]) importCSV(await t.files[0].text());
    if (t.dataset.order) { db.orders.find(o => o.id === t.dataset.order).status = t.value; save(`${t.dataset.order} marked ${t.value}`); render(); }
  };
  main.onsubmit = e => {
    e.preventDefault();
    const v = Object.fromEntries(new FormData(e.target));
    if (e.target.id === 'send' && v.text?.trim()) { db.chats[view.chat].msgs.push({from:'me', text:v.text.trim(), time:now()}); save(); render(); }
    if (e.target.id === 'settings') { db.settings = v; save('Settings saved'); render(); $('saved').textContent = 'Saved'; }
  };
}
