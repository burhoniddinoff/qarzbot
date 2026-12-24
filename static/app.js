/* Berdim-oldim Mini App: bosh sahifa, odam sahifasi, yozish/tahrir formasi. Hash yo'llar: #/  #/p/ID  #/new[/ID]  #/edit/PID/OID */
(() => {
'use strict';
const tg = window.Telegram && window.Telegram.WebApp;
const DEV = !tg || !tg.initData;
const root = document.documentElement;
if (DEV) root.classList.add('dev');
const scheme = () => { root.dataset.scheme = (!DEV && tg.colorScheme) || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'); };
scheme();
if (!DEV) { tg.ready(); tg.expand(); tg.onEvent('themeChanged', scheme); try { tg.setHeaderColor('bg_color'); tg.setBackgroundColor('secondary_bg_color'); } catch (e) {} }

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const app = $('#app');
const CURS = ['UZS', 'USD'];
const SIGN = {lend: 1, i_repaid: 1, borrow: -1, repaid: -1};
const KIND = {lend: ['Men berdim', '↑', 'p', 'u sizga qarz bo\'ladi'], borrow: ['Men oldim', '↓', 'm', 'siz qarz bo\'lasiz'],
  repaid: ['U qaytardi', '↩', 'm', 'uning qarzi kamayadi'], i_repaid: ['Men qaytardim', '↪', 'p', 'qarzingiz kamayadi']};
const MON = ['Yanvar', 'Fevral', 'Mart', 'Aprel', 'May', 'Iyun', 'Iyul', 'Avgust', 'Sentabr', 'Oktabr', 'Noyabr', 'Dekabr'];
const MS = ['Yan', 'Fev', 'Mar', 'Apr', 'May', 'Iyn', 'Iyl', 'Avg', 'Sen', 'Okt', 'Noy', 'Dek'];

// ---------- formatlar
const sp = n => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
function fmt(minor, cur, sign) {
  const v = Math.abs(minor);
  let s;
  if (cur === 'USD') { const w = Math.floor(v / 100), c = v % 100; s = '$' + sp(w) + (c ? '.' + String(c).padStart(2, '0') : ''); }
  else s = sp(v) + ' so\'m';
  if (sign && minor) s = (minor > 0 ? '+' : '−') + s;
  return s;
}
const fmtShort = (m, cur) => { const v = Math.abs(m); return cur === 'USD' ? '$' + sp(Math.round(v / 100)) : v >= 1e6 ? String(Math.round(v / 1e5) / 10).replace('.', ',') + ' mln' : v >= 1000 ? Math.round(v / 1000) + ' ming' : v + ' so\'m'; };
const dfmt = iso => iso ? iso.slice(8, 10) + '.' + iso.slice(5, 7) + '.' + iso.slice(0, 4) : '';
const dshort = iso => iso ? iso.slice(8, 10) + '.' + iso.slice(5, 7) : '';
const z2 = n => String(n).padStart(2, '0');
const localISO = d => d.getFullYear() + '-' + z2(d.getMonth() + 1) + '-' + z2(d.getDate());
const addDays = (iso, n) => { const d = new Date(iso + 'T12:00:00'); d.setDate(d.getDate() + n); return localISO(d); };
function addMonths(iso, n) {
  const d = new Date(iso + 'T12:00:00'), day = d.getDate();
  d.setDate(1); d.setMonth(d.getMonth() + n);
  d.setDate(Math.min(day, new Date(d.getFullYear(), d.getMonth() + 1, 0).getDate()));
  return localISO(d);
}
const daysWord = n => n > 0 ? n + ' kun qoldi' : n === 0 ? 'bugun' : (-n) + ' kun o\'tdi';
const hue = s => { let h = 7; for (const c of s) h = (h * 31 + c.codePointAt(0)) % 360; return h; };
const initials = s => { const w = s.trim().split(/\s+/); return ((w[0] || '?')[0] + (w[1] ? w[1][0] : '')).toUpperCase(); };
const av = (name, cls = '') => `<div class="av ${cls}" style="--h:${hue(name)}">${esc(initials(name))}</div>`;
const dative = n => { const l = n.slice(-1).toLowerCase(); return n + (l === 'k' ? 'ka' : l === 'q' ? 'qa' : 'ga'); };
const toMinor = (str, cur) => { const v = parseFloat(String(str).replace(/\s/g, '').replace(',', '.')); return v > 0 ? Math.round(v * (cur === 'USD' ? 100 : 1)) : 0; };
const major = (minor, cur) => cur === 'USD' ? String(minor / 100) : String(minor);
const fmtInput = s => { const t = String(s).replace(/[^\d.,]/g, '').replace(',', '.'); const [a, b] = t.split('.'); return sp(a || '') + (b !== undefined ? '.' + b.slice(0, 2) : ''); };
const hap = t => { try { tg.HapticFeedback.notificationOccurred(t); } catch (e) {} };
const today = () => (H && H.today) || localISO(new Date());

// ---------- server
async function api(path, body) {
  const h = {'Content-Type': 'application/json'};
  if (DEV) h['X-Dev'] = '1'; else h['X-Init-Data'] = tg.initData;
  let r;
  try { r = await fetch(path, {method: body ? 'POST' : 'GET', headers: h, body: body ? JSON.stringify(body) : undefined}); }
  catch (e) { throw new Error('Internet bilan muammo — qayta urinib ko\'ring'); }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || ('Xato ' + r.status));
  return j;
}

// ---------- Telegram tugmalari (brauzerda o'zimizning tugma)
const mb = $('#mb');
let mainFn = null, backTo = null;
function setMain(text, fn) {
  mainFn = fn;
  if (!DEV) tg.MainButton.setParams({text, is_visible: true, is_active: true});
  else { mb.textContent = text; mb.hidden = false; mb.disabled = false; }
}
function hideMain() { mainFn = null; if (!DEV) tg.MainButton.hide(); else mb.hidden = true; }
function mainBusy(on) { if (!DEV) { if (on) tg.MainButton.showProgress(false); else tg.MainButton.hideProgress(); } else mb.disabled = on; }
if (!DEV) { tg.MainButton.onClick(() => mainFn && mainFn()); tg.BackButton.onClick(() => { if (backTo) location.hash = backTo; }); }
mb.addEventListener('click', () => mainFn && mainFn());
function setBack(h) { backTo = h; if (!DEV) { if (h) tg.BackButton.show(); else tg.BackButton.hide(); } }
const ask = msg => (!DEV && tg.showConfirm) ? new Promise(r => tg.showConfirm(msg, r)) : Promise.resolve(window.confirm(msg));

let toastT;
function toast(msg, label, act) {
  const t = $('#toast');
  t.innerHTML = `<span>${esc(msg)}</span>` + (act ? `<button>${esc(label)}</button>` : '');
  t.hidden = false;
  if (act) t.querySelector('button').onclick = () => { t.hidden = true; act(); };
  clearTimeout(toastT);
  toastT = setTimeout(() => { t.hidden = true; }, act ? 6000 : 2600);
}
function sheet(html, bind) {
  const s = $('#sheet'), p = s.querySelector('.sheet-panel');
  p.innerHTML = html; s.hidden = false;
  s.querySelector('.sheet-bg').onclick = closeSheet;
  if (bind) bind(p);
}
function closeSheet() { $('#sheet').hidden = true; }

// ---------- holat va yo'llar
let H = null, P = null;
const ui = {filter: 'open', q: '', cur: null};
async function route() {
  closeSheet();
  const parts = (location.hash.slice(1) || '/').split('/').filter(Boolean);
  try {
    if (parts[0] === 'p') await viewPerson(+parts[1]);
    else if (parts[0] === 'new') await viewForm({pid: parts[1] ? +parts[1] : null});
    else if (parts[0] === 'edit') await viewForm({pid: +parts[1], oid: +parts[2]});
    else await viewHome();
  } catch (e) {
    hideMain();
    app.innerHTML = `<div class="err">⚠️ ${esc(e.message)}<br><br><button class="sbtn" id="rt">Qayta urinish</button></div>`;
    $('#rt').onclick = route;
  }
  window.scrollTo(0, 0);
}
window.addEventListener('hashchange', route);

// ---------- bosh sahifa
async function viewHome() {
  setBack(null);
  H = await api('/api/home');
  renderHome();
  setMain('＋  Yangi yozuv', () => { location.hash = '#/new'; });
}

function sortKey(p) {
  const r = H.rate || 12000;
  const val = Math.abs((p.bal.UZS || 0) + (p.bal.USD || 0) / 100 * r);
  const d = p.due ? p.days : 99999;
  return [d < 0 ? 0 : 1, d, -val];
}
function cmp(a, b) { const x = sortKey(a), y = sortKey(b); for (let i = 0; i < 3; i++) if (x[i] !== y[i]) return x[i] - y[i]; return 0; }

function rowHtml(p) {
  const cs = CURS.filter(c => p.bal[c]);
  const amt = cs.map(c => `<div class="${p.bal[c] > 0 ? 'haq-t' : 'qarz-t'} num">${p.bal[c] < 0 ? '−' : ''}${fmt(p.bal[c], c)}</div>`).join('')
    || '<div style="color:var(--hint);font-weight:500">yopiq</div>';
  let chip = '';
  if (p.due && cs.length) chip = p.days < 0 ? `<span class="chip warn">${-p.days} kun o'tdi</span>`
    : p.days <= 3 ? `<span class="chip soon">${daysWord(p.days)}</span>` : `<span class="chip">${p.next ? '📆' : '📅'} ${dshort(p.due)}</span>`;
  if (p.next && cs.length) chip += `<span class="chip pay">${fmtShort(p.next.rest, p.next.cur)}</span>`;
  const meta = [chip, p.last && !p.next ? 'oxirgi ' + dshort(p.last) : ''].filter(Boolean).join(' ');
  const neg = p.main && p.bal[p.main] < 0;
  const pct = Math.round(p.prog * 100);
  const bar = cs.length && p.base ? `<div class="pbar ${neg ? 'q' : ''}"><i style="width:${pct}%"></i></div>` : '';
  const small = cs.length && p.base ? `<small>${pct}% qaytgan</small>` : '';
  return `<button class="row" data-id="${p.id}">${av(p.name)}<div class="nm">${esc(p.name)}</div><div class="amt">${amt}${small}</div><div><div class="meta">${meta}</div>${bar}</div></button>`;
}

function chartHtml() {
  const months = H.months.slice(-6);
  const tot = c => H.months.reduce((s, m) => s + (m.out[c] || 0) + (m.in[c] || 0), 0) * (c === 'USD' ? (H.rate || 12000) / 100 : 1);
  const curs = CURS.filter(c => tot(c) > 0);
  if (!curs.length) return '';
  if (!ui.cur || !curs.includes(ui.cur)) ui.cur = curs.slice().sort((a, b) => tot(b) - tot(a))[0];
  const c = ui.cur;
  const max = Math.max(1, ...months.flatMap(m => [m.out[c] || 0, m.in[c] || 0]));
  const h = v => Math.max(2, Math.round((v || 0) / max * 100));
  const g = months.reduce((s, m) => s + (m.out[c] || 0), 0), t = months.reduce((s, m) => s + (m.in[c] || 0), 0);
  return `<div class="card chart"><h3>Oylik harakat ${curs.length > 1 ? `<span class="mini-seg">${curs.map(x => `<button data-cur="${x}" class="${x === c ? 'on' : ''}">${x === 'USD' ? '$' : 'so\'m'}</button>`).join('')}</span>` : ''}</h3>
    <div class="bars">${months.map(m => `<div class="bar"><i class="${m.out[c] ? '' : 'z'}" style="height:${h(m.out[c])}%"></i><i class="rx ${m.in[c] ? '' : 'z'}" style="height:${h(m.in[c])}%"></i></div>`).join('')}</div>
    <div class="mlbl">${months.map(m => `<span>${MS[+m.m.slice(5) - 1]}</span>`).join('')}</div>
    <div class="legend"><span>Bergan pulim: <b class="num">${fmt(g, c)}</b></span><span class="rx">Olgan pulim: <b class="num">${fmt(t, c)}</b></span></div></div>`;
}

/* {UZS, USD} -> bitta valyutada, r kursida; o'girilgan dollarda sent ko'rsatilmaydi (core.conv bilan bir xil) */
function conv(d, cur, r = H.rate) {
  if (cur === 'UZS') return (d.UZS || 0) + Math.round((d.USD || 0) / 100 * r);
  const v = (d.USD || 0) + (d.UZS || 0) / r * 100;
  return d.UZS && Math.abs(v) >= 1000 ? Math.round(v / 100) * 100 : Math.round(v);
}
const otherCur = c => c === 'UZS' ? 'USD' : 'UZS';

function renderHome() {
  const s = H.sum, r = H.rate, m = H.main;
  const has = Object.keys(s.cash).length > 0;                     // o'zidagi pul kiritilganmi
  const used = CURS.filter(c => s.haq[c] || s.qarz[c] || s.cash[c]);
  const both = used.length === 2 && r;                           // so'm va dollar aralash — kurs kerak
  const totals = both ? [[conv(s.total, m), m]] : used.map(c => [s.total[c], c]);
  const big = used.length ? totals.map(([v, c]) => `<div class="big ${v >= 0 ? 'haq' : 'qarz'} num">${fmt(v, c, true)}</div>`).join('') : '<div class="big">0 so\'m</div>';
  const netC = CURS.filter(c => s.net[c]);                       // qarzlar bitta valyutada bo'lsa o'girilmaydi
  const net = netC.length === 2 && r ? fmt(conv(s.net, m), m, true) : netC.map(c => fmt(s.net[c], c, true)).join(' · ') || '0';
  const sub = (both ? `<div class="eq num">≈ ${fmt(conv(s.total, otherCur(m)), otherCur(m), true)}</div>` : '')
    + (has && used.length ? `<div>Haq − qarz: <b class="num">${net}</b></div>` : '')
    + (both ? `<button class="kurs" id="kb">1$ = ${fmt(Math.round(r), 'UZS')} · ${H.rate_own ? 'mening kursim' : 'Markaziy bank'} <i>o'zgartirish</i></button>`
      : r ? `<div>1$ = ${fmt(Math.round(r), 'UZS')} · ${H.rate_own ? 'mening kursim' : 'Markaziy bank, ' + dshort(H.rate_day)}</div>` : '');
  const curT = both ? `<span class="mini-seg">${CURS.map(c => `<button data-main="${c}" class="${c === m ? 'on' : ''}">${c === 'USD' ? '$' : 'so\'m'}</button>`).join('')}</span>` : '';
  const cc = CURS.filter(c => s.cash[c]);
  const cashE = both && cc.length === 1 ? `<small class="num">≈ ${conv(s.cash, otherCur(cc[0])) < 0 ? '−' : ''}${fmt(conv(s.cash, otherCur(cc[0])), otherCur(cc[0]))}</small>` : '';
  const cashT = has ? `<button class="tile cash" id="ct"><span>O'zimdagi pul</span><b class="num">${CURS.filter(c => c in s.cash).map(c => (s.cash[c] < 0 ? '−' : '') + fmt(s.cash[c], c)).join('<br>')}</b>${cashE}<em>Yangilash</em></button>`
    : '<button class="tile cash none" id="ct"><b>＋ O\'zimdagi pulni kiritish</b><small>Asosiy qoldiq chiqadi: haqlarim − qarzim + o\'zimdagi pul</small></button>';
  const tile = (k, title, obj, n) => `<button class="tile ${k} ${ui.filter === k ? 'on' : ''}" data-f="${k}"><span>${title}</span>
     <b class="num">${CURS.filter(c => obj[c]).map(c => fmt(obj[c], c)).join('<br>') || '—'}</b><small>${n} kishi</small></button>`;
  const open = H.people.filter(p => Object.keys(p.bal).length);
  const closed = H.people.filter(p => !Object.keys(p.bal).length);
  const f = ui.filter, q = ui.q.trim().toLowerCase();
  let list = f === 'closed' ? closed : open.filter(p => f === 'open' || (f === 'haq' ? Object.values(p.bal).some(v => v > 0) : Object.values(p.bal).some(v => v < 0)));
  if (q) list = (f === 'closed' ? closed : H.people).filter(p => p.name.toLowerCase().includes(q));
  list = list.slice().sort(cmp);
  const segs = [['open', 'Ochiq'], ['haq', 'Haqlarim'], ['qarz', 'Qarzlarim'], ['closed', 'Yopilgan']];
  const emptyAll = !H.people.length;
  app.innerHTML = `
    <section class="hero"><div class="lbl"><span>${has ? 'Asosiy qoldiq' : 'Sof holat'}</span>${curT}</div>${big}<div class="sub">${sub}</div>
      <div class="tiles">${tile('haq', 'Menga qarzdorlar', s.haq, s.nh)}${tile('qarz', 'Mening qarzim', s.qarz, s.nq)}${cashT}</div></section>
    ${s.over ? `<div class="alert">⚠️ ${s.over} ta qarzning muddati o'tgan</div>` : ''}
    ${emptyAll ? `<div class="card"><div class="empty"><b>Daftar hali bo'sh</b>Pastdagi «Yangi yozuv» tugmasini bosing yoki chatga yozing: <code>Ali 500k berdim</code></div></div>` : `
    <div class="tools"><input class="search" id="q" type="search" placeholder="Ism bo'yicha qidirish" value="${esc(ui.q)}" autocomplete="off"></div>
    <div class="seg">${segs.map(([k, t]) => `<button data-f="${k}" class="${f === k ? 'on' : ''}">${t}${k === 'closed' && closed.length ? ' ' + closed.length : ''}</button>`).join('')}</div>
    <div class="card">${list.map(rowHtml).join('') || '<div class="empty">Bu ro\'yxat bo\'sh</div>'}</div>
    ${chartHtml()}
    <div class="card"><button class="xl" id="xl"><b>📄</b><span>Excel fayl<small>butun daftar bot chatiga yuboriladi</small></span></button></div>`}`;
  if ($('#xl')) $('#xl').onclick = () => sendExcel();
  $('#ct').onclick = () => cashSheet().catch(e => toast(e.message));
  if ($('#kb')) $('#kb').onclick = rateSheet;
  $$('[data-main]').forEach(b => { b.onclick = () => { H.main = b.dataset.main; renderHome(); api('/api/rate', {cur: H.main}).catch(e => toast(e.message)); }; });
  $$('[data-f]').forEach(b => { b.onclick = () => { ui.filter = (ui.filter === b.dataset.f && b.classList.contains('tile')) ? 'open' : b.dataset.f; renderHome(); }; });
  $$('.row').forEach(b => { b.onclick = () => { location.hash = '#/p/' + b.dataset.id; }; });
  $$('[data-cur]').forEach(b => { b.onclick = () => { ui.cur = b.dataset.cur; renderHome(); }; });
  const qi = $('#q');
  if (qi) qi.oninput = () => { ui.q = qi.value; const pos = qi.selectionStart; renderHome(); const n = $('#q'); n.focus(); n.setSelectionRange(pos, pos); };
}

async function sendExcel(pid) {
  try { await api('/api/excel', pid ? {pid} : {}); hap('success'); toast('Excel bot chatiga yuborildi ✓'); } catch (e) { toast(e.message); }
}

// ---------- dollar kursi
function rateSheet() {
  const s = H.sum, st = {own: true};
  const cashU = s.cash.UZS > 0 ? s.cash.UZS : 0;
  sheet(`<h3>💱 Dollar kursi</h3>
    <div class="seg" id="ra"><button data-a="1">Mening kursim</button><button data-a="">Markaziy bank</button></div>
    <p class="ph">So'm va dollarni bitta summaga keltirish uchun. Qarzlar o'z valyutasida qoladi.</p>
    <div class="amtrow kursrow"><span>1$ =</span><input class="in num" id="rv" inputmode="decimal" autocomplete="off" value="${sp(Math.round(H.rate))}"><span>so'm</span></div>
    <div class="preview" id="rp"></div>
    <div class="row2"><button class="alt" id="rx">Yopish</button><button id="rs">Saqlash</button></div>`, el => {
    const rv = $('#rv', el);
    const val = () => { if (!st.own) return H.rate_mb; const v = toMinor(rv.value, 'USD') / 100; return v && v < 1000 ? v * 1000 : v; };
    const draw = () => {
      $$('#ra button', el).forEach(b => b.classList.toggle('on', !!b.dataset.a === st.own));
      rv.disabled = !st.own;
      const v = val();
      $('#rp', el).innerHTML = !v ? 'Kursni yozing' : (cashU ? `O'zimdagi ${fmt(cashU, 'UZS')} = <b>${fmt(conv({UZS: cashU}, 'USD', v), 'USD')}</b><br>` : '')
        + `${Object.keys(s.cash).length ? 'Asosiy qoldiq' : 'Sof holat'}: <b>${fmt(conv(s.total, H.main, v), H.main, true)}</b>`;
    };
    $$('#ra button', el).forEach(b => { b.onclick = () => { st.own = !!b.dataset.a; if (!st.own && H.rate_mb) rv.value = sp(Math.round(H.rate_mb)); draw(); if (st.own) { rv.focus(); rv.select(); } }; });
    if (!H.rate_mb) $('#ra', el).hidden = true;
    rv.oninput = () => { const pos = rv.value.length - rv.selectionStart; rv.value = fmtInput(rv.value); const p = Math.max(0, rv.value.length - pos); rv.setSelectionRange(p, p); draw(); };
    draw();
    $('#rx', el).onclick = closeSheet;
    $('#rs', el).onclick = async () => {
      if (!val()) { toast('Kursni yozing'); return; }
      try { await api('/api/rate', {rate: st.own ? val() : null}); hap('success'); closeSheet(); await route(); toast('Saqlandi ✓'); } catch (e) { toast(e.message); }
    };
  });
}

// ---------- o'zimdagi pul
async function cashSheet() {
  const {cash} = await api('/api/cash'), curs = Object.keys(cash);
  const st = {act: 'set', cur: (curs.length ? curs : CURS.filter(c => H.sum.haq[c] || H.sum.qarz[c]))[0] || 'UZS'};
  const moves = curs.flatMap(c => cash[c].moves.map(m => ({...m, cur: c}))).sort((a, b) => b.ts.localeCompare(a.ts)).slice(0, 6);
  const hint = {set: 'Hozir yoningizda, kartangizda jami qancha bor', in: 'Oylik, savdo va boshqa kirim (qarz emas)', out: 'Xarajat (qarz emas)'};
  sheet(`<h3>💵 O'zimdagi pul</h3>
    <div class="seg" id="sa"><button data-a="set">Hozir bor</button><button data-a="in">＋ Kirim</button><button data-a="out">− Chiqim</button></div>
    <p class="ph" id="sh"></p>
    <div class="amtrow"><input class="in num" id="sv" inputmode="decimal" placeholder="0" autocomplete="off"><div class="cur" id="sc"><button data-c="UZS">so'm</button><button data-c="USD">$</button></div></div>
    <input class="in" id="sn" placeholder="Izoh: oylik, bozor…" autocomplete="off" maxlength="100">
    <div class="preview" id="sp"></div>
    ${moves.length ? `<div class="mhead">Oxirgi harakatlar</div>${moves.map(m => `<div class="mv"><span>${dshort(m.ts)} ${esc(m.name)}</span><b class="num ${m.amount > 0 ? 'haq-t' : 'qarz-t'}">${fmt(m.amount, m.cur, true)}</b></div>`).join('')}<p class="ph" style="margin-top:8px">Qarz berilsa yoki pul qaytsa, bu summa o'zi o'zgaradi.</p>` : ''}
    <div class="row2"><button class="alt" id="sx">Yopish</button><button id="ss">Saqlash</button></div>
    ${curs.length ? '<button class="danger" id="so">Pulimni yuritmaslik</button>' : ''}`, el => {
    const sv = $('#sv', el);
    const draw = () => {
      $$('#sa button', el).forEach(b => b.classList.toggle('on', b.dataset.a === st.act));
      $$('#sc button', el).forEach(b => b.classList.toggle('on', b.dataset.c === st.cur));
      $('#sh', el).textContent = hint[st.act]; $('#sn', el).hidden = st.act === 'set';
      const now = cash[st.cur] ? cash[st.cur].amount : 0, v = toMinor(sv.value, st.cur);
      const next = st.act === 'set' ? (sv.value.trim() ? v : now) : now + (st.act === 'in' ? v : -v);
      $('#sp', el).innerHTML = `${now < 0 ? '−' : ''}${fmt(now, st.cur)}<span class="arrow">→</span><b>${next < 0 ? '−' : ''}${fmt(next, st.cur)}</b>`;
    };
    $$('#sa button', el).forEach(b => { b.onclick = () => { st.act = b.dataset.a; draw(); }; });
    $$('#sc button', el).forEach(b => { b.onclick = () => { st.cur = b.dataset.c; draw(); }; });
    sv.oninput = () => { const pos = sv.value.length - sv.selectionStart; sv.value = fmtInput(sv.value); const p = Math.max(0, sv.value.length - pos); sv.setSelectionRange(p, p); draw(); };
    draw();
    const undo = ids => async () => { await api('/api/cash', {act: 'undo', ids}); route(); };
    $('#sx', el).onclick = closeSheet;
    $('#ss', el).onclick = async () => {
      if (!sv.value.trim() || (st.act !== 'set' && !toMinor(sv.value, st.cur))) { toast('Summani yozing'); return; }
      try {
        const r = await api('/api/cash', {act: st.act, cur: st.cur, amount: major(toMinor(sv.value, st.cur), st.cur), note: $('#sn', el).value});
        hap('success'); closeSheet(); await route(); toast('Saqlandi ✓', 'Bekor qilish', undo(r.ids));
      } catch (e) { toast(e.message); }
    };
    if ($('#so', el)) $('#so', el).onclick = async () => { const r = await api('/api/cash', {act: 'off'}); closeSheet(); await route(); toast('Endi faqat qarzlar hisoblanadi', 'Qaytarish', undo(r.ids)); };
  });
}

// ---------- bo'lib to'lash
const planLine = its => {
  const last = its[its.length - 1], same = last.amount === its[0].amount;
  return `<b>${its.length} × ${fmt(its[0].amount, its.cur)}</b>${same ? '' : `, oxirgisi ${fmt(last.amount, its.cur)}`}<br>${dfmt(its[0].day)} → ${dfmt(last.day)}`;
};
/* n (nechta) + birinchi sana tanlagichi; ikkala joyda (yangi yozuv va odam sahifasi) bir xil ishlaydi */
function planPicker(el, st, getSum, onChange) {
  const ns = [2, 3, 4, 6, 10, 12];
  el.innerHTML = `<div class="chips pn">${ns.map(n => `<button data-n="${n}">${n} oy</button>`).join('')}<input class="in nin" inputmode="numeric" placeholder="necha oy" aria-label="Necha oy" maxlength="2"></div>
    <div class="pfirst"><span>Birinchi to'lov</span><input type="date" class="in"></div><div class="pprev"></div>`;
  const nin = $('.nin', el), fd = $('.pfirst input', el), prev = $('.pprev', el);
  let seq = 0, tm;
  const draw = () => {
    $$('[data-n]', el).forEach(b => b.classList.toggle('on', +b.dataset.n === st.n));
    if (document.activeElement !== nin) nin.value = st.n && !ns.includes(st.n) ? st.n : '';
    if (fd.value !== (st.first || '')) fd.value = st.first || '';
  };
  const load = () => { clearTimeout(tm); tm = setTimeout(async () => {
    const {amount, cur, day} = getSum(), my = ++seq;
    if (!st.n || !amount) { prev.innerHTML = `<span class="h">${amount ? 'Necha oyga bo\'lishni tanlang' : 'Avval summani yozing'}</span>`; st.ok = false; return; }
    try {
      const r = await api('/api/plan_preview', {amount: major(amount, cur), cur, day, plan: {n: st.n, first: st.first || null, per: st.per || null}});
      if (my !== seq) return;
      st.ok = r.items.length > 1;
      r.items.cur = cur;
      if (st.ok && !st.first) { st.first = r.items[0].day; draw(); }
      prev.innerHTML = st.ok ? planLine(r.items) : '<span class="h">2 dan 60 tagacha to\'lov bo\'lsin</span>';
    } catch (e) { prev.textContent = e.message; }
    if (onChange) onChange();
  }, 200); };
  $$('[data-n]', el).forEach(b => { b.onclick = () => { st.n = +b.dataset.n; st.per = null; draw(); load(); }; });
  nin.oninput = () => { nin.value = nin.value.replace(/\D/g, ''); st.n = +nin.value || null; st.per = null; draw(); load(); };
  fd.min = today(); fd.onchange = () => { st.first = fd.value; load(); };
  draw(); load();
  return {draw, load};
}
function planSheet(p, cur) {
  const cs = CURS.filter(c => p.bal[c]);
  cur = cur || p.main;
  const has = P.sched.find(i => i.rest && i.cur === cur);
  const st = {n: null, first: has && has.days > 0 ? has.day : null, per: null};
  sheet(`<h3>📆 ${esc(p.name)} — bo'lib to'lash</h3>
    ${cs.length > 1 ? `<div class="chips" id="pc">${cs.map(c => `<button data-c="${c}" class="${c === cur ? 'on' : ''}">${fmt(p.bal[c], c)}</button>`).join('')}</div>` : `<p class="ph">${fmt(p.bal[cur], cur)} teng to'lovlarga bo'linadi</p>`}
    <div id="pk"></div><div class="row2"><button class="alt" id="pn">Bekor</button><button id="ps">Saqlash</button></div>`, el => {
    $$('#pc button', el).forEach(b => { b.onclick = () => planSheet(p, b.dataset.c); });
    planPicker($('#pk', el), st, () => ({amount: Math.abs(p.bal[cur]), cur}));
    $('#pn', el).onclick = closeSheet;
    $('#ps', el).onclick = async () => {
      if (!st.n) { toast('Necha oyga bo\'lishni tanlang'); return; }
      try { await api(`/api/person/${p.id}/plan`, {cur, n: st.n, first: st.first || null}); hap('success'); closeSheet(); await route(); toast('Jadval tuzildi ✓'); } catch (e) { toast(e.message); }
    };
  });
}
/* to'lovni belgilash: shu qatorgacha bo'lgan qoldiq «qaytardi» deb yoziladi (server ham eng yaqin sanadan yopadi) */
async function payUpTo(p, it) {
  const due = P.sched.filter(i => i.rest && i.cur === it.cur && i.dir === it.dir);
  const sum = due.slice(0, due.findIndex(i => i.id === it.id) + 1).reduce((s, i) => s + i.rest, 0);
  const r = await api('/api/op', {pid: p.id, kind: it.dir > 0 ? 'repaid' : 'i_repaid', amount: major(sum, it.cur), cur: it.cur, note: 'bo\'lib to\'lash'});
  hap('success'); closeSheet(); await route();
  toast(`${fmt(sum, it.cur)} yozildi ✓`, 'Bekor qilish', async () => { await api(`/api/op/${r.oid}/del`, {}); route(); });
}
function itemSheet(p, it, no) {
  const before = P.sched.filter(i => i.rest && i.cur === it.cur && i.dir === it.dir && i.id !== it.id && (i.day < it.day || (i.day === it.day && i.id < it.id)));
  const sum = it.rest + before.reduce((s, i) => s + i.rest, 0), word = it.dir > 0 ? 'To\'ladi' : 'To\'ladim';
  sheet(`<h3>${no}-to'lov · ${fmt(it.amount, it.cur)}</h3>
    <button class="paybtn" id="ip">✓ ${word}: ${fmt(sum, it.cur)}${before.length ? `<small>oldingi ${before.length} ta to'lov bilan birga</small>` : ''}</button>
    <label class="fl">Sanasini surish</label><div class="chips">${[['3 kun', 3], ['1 hafta', 7], ['2 hafta', 14]].map(([l, n]) => [l, addDays(it.day < today() ? today() : it.day, n)]).concat([['1 oy', addMonths(it.day < today() ? today() : it.day, 1)]]).map(([l, d]) => `<button data-d="${d}">+${l} · ${dshort(d)}</button>`).join('')}</div>
    <input type="date" class="in" id="id" value="${it.day}" min="${today()}">
    <label class="chk"><input type="checkbox" id="ia"> Keyingi to'lovlar ham shunchaga surilsin</label>
    <div class="row2"><button class="alt" id="ic">Yopish</button><button id="is">Sanani saqlash</button></div>`, el => {
    $('#ic', el).onclick = closeSheet;
    $('#ip', el).onclick = async e => { e.currentTarget.disabled = true; try { await payUpTo(p, it); } catch (x) { toast(x.message); } };
    $$('[data-d]', el).forEach(b => { b.onclick = () => { $('#id', el).value = b.dataset.d; $$('[data-d]', el).forEach(x => x.classList.toggle('on', x === b)); }; });
    $('#is', el).onclick = async () => {
      const d = $('#id', el).value;
      if (!d || d === it.day) { toast('Yangi sanani tanlang'); return; }
      try { await api('/api/item/' + it.id, {day: d, all: $('#ia', el).checked}); hap('success'); closeSheet(); await route(); toast('Sana surildi ✓'); } catch (e) { toast(e.message); }
    };
  });
}
function planCard(p) {
  if (!P.sched.length) return '';
  return CURS.filter(c => P.sched.some(i => i.cur === c && i.rest)).map(c => {
    const its = P.sched.filter(i => i.cur === c), nx = its.find(i => i.rest);
    const tot = its.reduce((s, i) => s + i.amount, 0), paid = its.reduce((s, i) => s + i.paid, 0), done = its.filter(i => !i.rest).length;
    const short = !ui.plan && its.length > 7, from = Math.max(0, Math.min(its.indexOf(nx) - 1, its.length - 5));
    const list = short ? its.slice(from, from + 5) : its;
    return `<div class="card plan"><div class="plh"><div><b>📆 Bo'lib to'lash</b><small>${done} / ${its.length} to'lov · ${fmt(paid, c)} / ${fmt(tot, c)}</small></div><button data-pe="${c}">O'zgartirish</button></div>
      <div class="segs">${its.map(i => `<i class="${!i.rest ? 'ok' : i.days < 0 ? 'late' : ''}"><u style="width:${Math.round(i.paid * 100 / i.amount)}%"></u></i>`).join('')}</div>
      ${list.map(i => { const no = its.indexOf(i) + 1, cls = !i.rest ? 'ok' : i.days < 0 ? 'late' : i === nx ? 'nx' : '';
        const sub = !i.rest ? 'to\'landi' : (i.paid ? `qoldi ${fmt(i.rest, c)} · ` : '') + (i === nx || i.days <= 3 ? daysWord(i.days) : 'kutilmoqda');
        return `<button class="pi ${cls}" ${i.rest ? `data-i="${i.id}" data-no="${no}"` : 'disabled'}><span class="pno">${!i.rest ? '✓' : no}</span><span class="pd">${dfmt(i.day)}<small>${sub}</small></span><span class="pa num">${fmt(i.amount, c)}</span></button>`; }).join('')}
      ${its.length > 7 ? `<button class="pmore" data-more>${ui.plan ? 'Yig\'ish' : `Hammasi (${its.length} ta)`}</button>` : ''}
      <button class="paybtn" data-pay="${nx.id}">✓ ${nx.dir > 0 ? 'To\'ladi' : 'To\'ladim'}: ${fmt(nx.rest, c)}</button></div>`;
  }).join('');
}
function bindPlan(p) {
  $$('[data-i]').forEach(b => { b.onclick = () => itemSheet(p, P.sched.find(i => i.id === +b.dataset.i), b.dataset.no); });
  $$('[data-pay]').forEach(b => { b.onclick = async () => { b.disabled = true; try { await payUpTo(p, P.sched.find(i => i.id === +b.dataset.pay)); } catch (e) { b.disabled = false; toast(e.message); } }; });
  $$('[data-more]').forEach(b => { b.onclick = () => { ui.plan = !ui.plan; renderPerson(); }; });
  $$('[data-pe]').forEach(b => { b.onclick = () => sheet(`<h3>📆 Bo'lib to'lash jadvali</h3><div class="menu"><button id="e1">✏️ Qoldiqni qayta bo'lish</button><button class="d" id="e2">❌ Jadvalni olib tashlash</button><button id="e3">Yopish</button></div>`, el => {
    $('#e1', el).onclick = () => planSheet(p, b.dataset.pe);
    $('#e2', el).onclick = async () => {
      closeSheet();
      if (!await ask('Jadval olib tashlansinmi? Qarz va to\'lovlar o\'zgarmaydi, oxirgi sana umumiy muddat bo\'lib qoladi.')) return;
      try { await api(`/api/person/${p.id}/plan`, {off: true}); hap('success'); route(); } catch (e) { toast(e.message); }
    };
    $('#e3', el).onclick = closeSheet;
  }); });
}

// ---------- odam sahifasi
const kindTitle = (k, name) => ({lend: 'Siz berdingiz', borrow: 'Siz oldingiz', repaid: name + ' qaytardi', i_repaid: 'Siz qaytardingiz'}[k]);

async function viewPerson(pid) {
  setBack('#/');
  [P, H] = await Promise.all([api('/api/person/' + pid), H ? Promise.resolve(H) : api('/api/home')]);
  renderPerson();
  setMain('＋  Yozuv qo\'shish', () => { location.hash = '#/new/' + pid; });
}

function renderPerson() {
  const p = P.p, cs = CURS.filter(c => p.bal[c]);
  const signs = cs.map(c => Math.sign(p.bal[c]));
  const sentence = !cs.length ? 'Hisob yopiq — hech kim qarz emas'
    : signs.every(x => x > 0) ? `${esc(p.name)} sizga qarz` : signs.every(x => x < 0) ? `Siz ${esc(dative(p.name))} qarzsiz` : 'Ikki valyutada ikki tomonga qarz';
  const neg = p.main && p.bal[p.main] < 0, pct = Math.round(p.prog * 100);
  const prog = cs.length && p.base ? `<div class="prog"><div class="pbar big ${neg ? 'q' : ''}"><i style="width:${pct}%"></i></div>
     <div class="pl"><span>${fmt(p.back, p.main)} ${neg ? 'qaytardingiz' : 'qaytardi'}</span><span>${fmt(p.base, p.main)} dan · ${pct}%</span></div></div>` : '';
  const due = cs.length && !P.sched.length ? `<button class="due ${p.due && p.days < 0 ? 'warn' : ''}" id="due"><div>📅 ${p.due ? `Muddat: <b>${dfmt(p.due)}</b> · ${daysWord(p.days)}` : 'Qaytarish muddati qo\'yilmagan'}</div><span>${p.due ? 'O\'zgartirish' : 'Qo\'yish'}</span></button>` : '';
  const groups = {};
  P.ops.forEach(o => { (groups[o.day.slice(0, 7)] = groups[o.day.slice(0, 7)] || []).push(o); });
  const tl = Object.keys(groups).map(m => `<div class="mhead">${MON[+m.slice(5) - 1]} ${m.slice(0, 4)}</div><div class="card" style="margin-top:0">${groups[m].map(o => {
    const s = SIGN[o.kind];
    return `<button class="op" data-o="${o.id}"><div class="oi ${s > 0 ? 'p' : 'm'}">${KIND[o.kind][1]}</div><div class="ot">${esc(kindTitle(o.kind, p.name))}</div>
      <div class="oa ${s > 0 ? 'haq-t' : 'qarz-t'} num">${s > 0 ? '+' : '−'}${fmt(o.amount, o.cur)}</div>
      <div class="on2">${dfmt(o.day)}${o.note ? ' · ' + esc(o.note) : ''}${o.photo ? ' · 📎 chek' : ''}</div></button>`;
  }).join('')}</div>`).join('');
  app.innerHTML = `<section class="phead">${av(p.name, 'big')}<h1>${esc(p.name)}</h1>
      <div class="pbal num">${cs.map(c => `<div class="${p.bal[c] > 0 ? 'haq-t' : 'qarz-t'}">${fmt(p.bal[c], c)}</div>`).join('') || '<div style="color:var(--hint)">0</div>'}</div>
      <div class="psub">${sentence}</div>${prog}${due}
      <div class="acts"><button id="a1"><b>＋</b>Yozuv</button>${cs.length ? '<button id="a2"><b>✓</b>Hisobni yopish</button>' : '<button disabled style="opacity:.4"><b>✓</b>Yopiq</button>'}<button id="a3"><b>⋯</b>Boshqa</button></div></section>
    ${planCard(p)}${tl || '<div class="card"><div class="empty">Yozuv yo\'q</div></div>'}<div style="height:8px"></div>`;
  bindPlan(p);
  $$('.op').forEach(b => { b.onclick = () => { location.hash = `#/edit/${p.id}/${b.dataset.o}`; }; });
  $('#a1').onclick = () => { location.hash = '#/new/' + p.id; };
  if ($('#due')) $('#due').onclick = () => dueSheet(p);
  if ($('#a2')) $('#a2').onclick = async () => {
    if (!await ask(`${p.name} bilan hisob to'liq yopilsinmi? Qoldiq «qaytarildi» deb yoziladi.`)) return;
    const r = await api(`/api/person/${p.id}/settle`, {});
    hap('success'); await route();
    toast('Hisob yopildi 🎉', 'Bekor qilish', async () => { await api(`/api/person/${p.id}/unsettle`, {grp: r.grp, due: r.due}); route(); });
  };
  $('#a3').onclick = () => sheet(`<h3>${esc(p.name)}</h3><div class="menu"><button id="m1">✏️ Ismini o'zgartirish</button>${cs.length && !P.sched.length ? '<button id="m4">📆 Bo\'lib to\'lash</button>' : ''}<button id="m5">📄 Excel (bot chatiga)</button><button class="d" id="m2">🗑 Odamni o'chirish</button><button id="m3">Yopish</button></div>`, el => {
    $('#m3', el).onclick = closeSheet;
    if ($('#m4', el)) $('#m4', el).onclick = () => planSheet(p);
    $('#m5', el).onclick = () => { closeSheet(); sendExcel(p.id); };
    $('#m1', el).onclick = () => sheet(`<h3>Yangi ism</h3><input class="in" id="nn" value="${esc(p.name)}" autocomplete="off"><div class="row2"><button class="alt" id="nc">Bekor</button><button id="ns">Saqlash</button></div>`, e2 => {
      $('#nc', e2).onclick = closeSheet;
      $('#ns', e2).onclick = async () => {
        try { await api('/api/person/' + p.id, {name: $('#nn', e2).value}); hap('success'); closeSheet(); H = null; route(); } catch (e) { toast(e.message); }
      };
    });
    $('#m2', el).onclick = async () => {
      closeSheet();
      if (!await ask(`${p.name} va uning barcha yozuvlari o'chirilsinmi?`)) return;
      await api(`/api/person/${p.id}/delete`, {});
      location.hash = '#/';
      toast(p.name + ' o\'chirildi', 'Qaytarish', async () => { await api(`/api/person/${p.id}/restore`, {}); route(); });
    };
  });
}

function dueSheet(p) {
  const t = today();
  const opts = [['1 hafta', addDays(t, 7)], ['2 hafta', addDays(t, 14)], ['1 oy', addMonths(t, 1)], ['3 oy', addMonths(t, 3)]];
  sheet(`<h3>📅 ${esc(p.name)} — qaytarish muddati</h3>
    <div class="chips">${opts.map(([l, d]) => `<button data-d="${d}">${l} · ${dshort(d)}</button>`).join('')}</div>
    <input type="date" class="in" id="dd" value="${p.due || ''}" min="${t}">
    <button class="planlink" id="dp">📆 Oylarga bo'lib to'lash</button>
    <div class="row2"><button class="alt" id="dn">Muddatsiz</button><button id="ds">Saqlash</button></div>`, el => {
    $$('[data-d]', el).forEach(b => { b.onclick = () => { $('#dd', el).value = b.dataset.d; $$('[data-d]', el).forEach(x => x.classList.toggle('on', x === b)); }; });
    const save = async d => { try { await api('/api/person/' + p.id, {due: d || ''}); hap('success'); closeSheet(); route(); } catch (e) { toast(e.message); } };
    $('#dp', el).onclick = () => planSheet(p);
    $('#ds', el).onclick = () => save($('#dd', el).value);
    $('#dn', el).onclick = () => save('');
  });
}

// ---------- yozish / tahrir formasi
async function viewForm({pid, oid}) {
  const [home, per] = await Promise.all([api('/api/home'), pid ? api('/api/person/' + pid) : Promise.resolve(null)]);
  H = home; P = per;
  const person = per && per.p, op = oid ? (per.ops.find(o => o.id === oid) || null) : null;
  if (oid && !op) throw new Error('Yozuv topilmadi');
  setBack(pid ? '#/p/' + pid : '#/');
  const f = {pid: person ? person.id : null, name: person ? person.name : '', kind: op ? op.kind : null,
    amount: op ? fmtInput(major(op.amount, op.cur)) : '', cur: op ? op.cur : (person && person.main) || 'UZS',
    day: op ? op.day : today(), due: null, dueSet: false, plan: null, note: op ? (op.note || '') : ''};
  const recent = H.people.slice().sort((a, b) => (b.last || '').localeCompare(a.last || '')).slice(0, 6);
  const t = today();
  const dueOpts = [['Yo\'q', ''], ['1 hafta', addDays(t, 7)], ['1 oy', addMonths(t, 1)], ['3 oy', addMonths(t, 3)]];
  app.innerHTML = `<div class="form">
    ${op ? '' : `<div class="quick"><input class="in" id="qt" placeholder="Tez yozish: Ali 500k berdim 20.12 gacha" autocomplete="off" enterkeyhint="done">
      <div class="qhint" id="qh">Bir gap yozing — maydonlar o'zi to'ladi</div></div>`}
    <label class="fl">Kim bilan</label>
    ${op ? `<div class="in" style="display:flex;align-items:center;font-weight:600">${esc(person.name)}</div>`
      : `<input class="in" id="fn" placeholder="Ism" value="${esc(f.name)}" autocomplete="off"><div class="sugg" id="sg"></div>`}
    <label class="fl">Nima bo'ldi</label>
    <div class="kinds" id="kd">${Object.entries(KIND).map(([k, [ti, ic, c, hi]]) => `<button data-k="${k}" class="${c}"><b>${ic}</b><span>${ti}<small>${hi}</small></span></button>`).join('')}</div>
    <label class="fl">Summa</label>
    <div class="amtrow"><input class="in num" id="fa" inputmode="decimal" placeholder="0" value="${esc(f.amount)}" autocomplete="off">
      <div class="cur" id="fc"><button data-c="UZS">so'm</button><button data-c="USD">$</button></div></div>
    <label class="fl">Sana</label><input type="date" class="in" id="fd" value="${f.day}" max="${t}">
    ${op ? '' : `<div id="dw"><label class="fl">Qaytarish muddati${person && person.due ? ` (hozir ${dfmt(person.due)})` : ''}</label>
      <div class="chips" id="dc">${person && person.due ? '<button data-du="keep" class="on">O\'zgarmasin</button>' : ''}${dueOpts.map(([l, d]) => `<button data-du="${d}">${l}${d ? ' · ' + dshort(d) : ''}</button>`).join('')}<button data-du="plan">📆 Bo'lib to'lash</button></div>
      <input type="date" class="in" id="fdu" min="${t}"><div id="pp" class="pp" hidden></div></div>`}
    <label class="fl">Izoh</label><input class="in" id="fno" placeholder="masalan: telefon uchun" value="${esc(f.note)}" autocomplete="off">
    <label class="chk" id="cw" hidden><input type="checkbox" id="cc" ${op && op.nocash ? '' : 'checked'}> <span>O'zimdagi puldan hisoblansin<small id="ct2"></small></span></label>
    <div class="preview" id="pv"></div>
    ${op && op.photo ? '<button class="danger" style="color:var(--link)" id="ph">📎 Chekni ko\'rish</button>' : ''}
    ${op ? '<button class="danger" id="del">🗑 Yozuvni o\'chirish</button>' : ''}
  </div>`;

  const fa = $('#fa'), fn = $('#fn');
  const sync = () => {
    $$('#kd button').forEach(b => b.classList.toggle('on', b.dataset.k === f.kind));
    $$('#fc button').forEach(b => b.classList.toggle('on', b.dataset.c === f.cur));
    if ($('#dw')) {                                    // qaytarishda bo'lish yo'q; jadvalli odamda muddat ham so'ralmaydi
      $('#dw').hidden = isBack() && hasPlan(); $('#dc [data-du=plan]').hidden = isBack(); $('#pp').hidden = isBack() || !f.plan;
    }
    if (picker) picker.load();
    preview();
  };
  let picker = null;
  const isBack = () => f.kind === 'repaid' || f.kind === 'i_repaid';
  const hasPlan = () => { const x = H.people.find(q => q.id === f.pid); return !!(x && x.next); };
  function sugg(cands) {
    if (!fn) return;
    const q = fn.value.trim().toLowerCase();
    let list = cands || (q ? H.people.filter(p => p.name.toLowerCase().includes(q)).slice(0, 6) : recent);
    const exact = H.people.find(p => p.name.toLowerCase() === q);
    if (exact) f.pid = exact.id; else if (!cands) f.pid = null;
    f.name = fn.value.trim();
    $('#sg').innerHTML = list.map(p => `<button data-p="${p.id}" class="${p.id === f.pid ? 'on' : ''}">${esc(p.name)}</button>`).join('')
      + (q && !exact ? `<button class="new on">🆕 Yangi: ${esc(fn.value.trim())}</button>` : '');
    $$('#sg [data-p]').forEach(b => { b.onclick = () => { const p = H.people.find(x => x.id === +b.dataset.p); fn.value = p.name; f.pid = p.id; f.name = p.name; if (!f.amount && p.main) f.cur = p.main; sugg(); sync(); }; });
    preview();
  }
  /* o'zidagi pul shu valyutada kiritilgan va yozuv undan keyingi bo'lsa — hisoblash belgisi */
  const cashOn = () => f.cur in H.sum.cash && $('#fd').value >= H.cash_from[f.cur] && (!op || op.cash_ok || op.cur !== f.cur);
  function preview() {
    const minor = toMinor(fa.value, f.cur);
    $('#cw').hidden = !cashOn();
    if (cashOn()) {
      const cnt = v => $('#cc').checked && f.kind ? -SIGN[f.kind] * v : 0;
      const old = op && op.cash_ok && op.cur === f.cur && !op.nocash && op.day >= H.cash_from[f.cur] ? -SIGN[op.kind] * op.amount : 0;
      const now = H.sum.cash[f.cur], v = now - old + cnt(minor), m = x => (x < 0 ? '−' : '') + fmt(x, f.cur);
      $('#ct2').textContent = v === now ? `O'zingizda: ${m(now)}` : `O'zingizda: ${m(now)} → ${m(v)}`;
    }
    const pp = f.pid && H.people.find(p => p.id === f.pid);
    const name = pp ? pp.name : (f.name || 'Yangi odam');
    let b = pp ? (pp.bal[f.cur] || 0) : 0;
    if (op && op.cur === f.cur) b -= SIGN[op.kind] * op.amount;
    const before = op ? (pp ? (pp.bal[f.cur] || 0) : 0) : b;
    const bt = v => v > 0 ? `<b class="haq-t">sizga ${fmt(v, f.cur)} qarz</b>` : v < 0 ? `<b class="qarz-t">siz ${fmt(v, f.cur)} qarzsiz</b>` : `<b>${fmt(0, f.cur)}</b>`;
    $('#pv').innerHTML = f.kind && minor ? `${esc(name)}: ${bt(before)}<span class="arrow">→</span>${bt(b + SIGN[f.kind] * minor)}`
      : '<span style="color:var(--hint)">Nima bo\'lganini va summani tanlang — natija shu yerda ko\'rinadi</span>';
  }
  $$('#kd button').forEach(b => { b.onclick = () => { f.kind = b.dataset.k; sync(); }; });
  $$('#fc button').forEach(b => { b.onclick = () => { f.cur = b.dataset.c; sync(); }; });
  fa.oninput = () => { const pos = fa.value.length - fa.selectionStart; fa.value = fmtInput(fa.value); const p = Math.max(0, fa.value.length - pos); fa.setSelectionRange(p, p); f.amount = fa.value; preview(); if (picker) picker.load(); };
  if (fn) { fn.oninput = () => sugg(); sugg(); }
  $('#fd').onchange = e => { f.day = e.target.value; preview(); if (picker) { f.plan.first = null; picker.load(); } };
  $('#cc').onchange = () => preview();
  $('#fno').oninput = e => { f.note = e.target.value; };
  if (!op) {
    const fdu = $('#fdu');
    const usePlan = (n, first, per) => {
      f.plan = {n: n || null, first: first || null, per: per || null}; f.dueSet = false; f.due = null; fdu.value = ''; fdu.hidden = true; $('#pp').hidden = false;
      $$('#dc button').forEach(b => b.classList.toggle('on', b.dataset.du === 'plan'));
      picker = planPicker($('#pp'), f.plan, () => ({amount: toMinor(fa.value, f.cur), cur: f.cur, day: f.day}));
    };
    const pick = v => { if (v === 'plan') { usePlan(); return; } f.plan = null; picker = null; fdu.hidden = false; $('#pp').hidden = true; f.dueSet = v !== 'keep'; f.due = v === 'keep' ? null : v; fdu.value = v === 'keep' ? '' : v; $$('#dc button').forEach(b => b.classList.toggle('on', b.dataset.du === v)); };
    $$('#dc button').forEach(b => { b.onclick = () => pick(b.dataset.du); });
    fdu.onchange = () => { f.dueSet = true; f.due = fdu.value; $$('#dc button').forEach(b => b.classList.remove('on')); };
    if (!(person && person.due)) pick('');
    const qt = $('#qt'), qh = $('#qh');
    let qtT;
    qt.oninput = () => { clearTimeout(qtT); qtT = setTimeout(doParse, 450); };
    qt.onkeydown = e => { if (e.key === 'Enter') { clearTimeout(qtT); doParse(); qt.blur(); } };
    async function doParse() {
      const text = qt.value.trim();
      if (text.length < 3) { qh.className = 'qhint'; qh.textContent = 'Bir gap yozing — maydonlar o\'zi to\'ladi'; return; }
      let r;
      try { r = await api('/api/parse', {text}); } catch (e) { qh.textContent = e.message; return; }
      if (r.remain) { qh.className = 'qhint'; qh.textContent = '«qoldi» — qoldiqni tekshirishni chatda yozing'; return; }
      if (r.name || r.pid) { fn.value = r.pid ? r.name : r.name; }
      if (r.amount) { f.amount = fmtInput(r.amount); fa.value = f.amount; }
      if (r.cur) f.cur = r.cur; else if (r.amount) f.cur = 'UZS';
      if (r.kind) f.kind = r.kind;
      if (r.plan) usePlan(r.plan.n, r.plan.first, r.plan.per);
      else if (r.due) { pick(''); f.dueSet = true; f.due = r.due; fdu.value = r.due; $$('#dc button').forEach(b => b.classList.remove('on')); }
      if (r.day) { f.day = r.day; $('#fd').value = r.day; }
      if (r.note) { f.note = r.note; $('#fno').value = r.note; }
      if (r.cands.length && !r.pid) sugg(r.cands.map(c => H.people.find(p => p.id === c.id)).filter(Boolean)); else sugg();
      sync();
      const miss = [!fn.value.trim() && 'ism', !r.amount && 'summa', !f.kind && 'nima bo\'lgani'].filter(Boolean);
      if (r.unsure) {
        qh.className = 'qhint';
        qh.innerHTML = `«${esc(r.amount)}» qaysi? <span class="sugg" style="display:inline-flex;margin:0"><button data-u="k">${fmt(Math.round(+r.amount * 1000), 'UZS')}</button><button data-u="usd">$${esc(r.amount)}</button></span>`;
        $$('[data-u]', qh).forEach(b => { b.onclick = () => { if (b.dataset.u === 'k') { fa.value = fmtInput(String(Math.round(+r.amount * 1000))); f.cur = 'UZS'; } else f.cur = 'USD'; f.amount = fa.value; qh.className = 'qhint ok'; qh.textContent = '✓ Tushunildi — tekshirib, «Saqlash»ni bosing'; sync(); }; });
      } else if (miss.length) { qh.className = 'qhint'; qh.textContent = 'Topilmadi: ' + miss.join(', ') + ' — pastdan tanlang'; }
      else { qh.className = 'qhint ok'; qh.textContent = '✓ Tushunildi — tekshirib, «Saqlash»ni bosing'; }
    }
  }
  if ($('#ph')) $('#ph').onclick = async () => {
    try {
      const h = DEV ? {'X-Dev': '1'} : {'X-Init-Data': tg.initData};
      const r = await fetch('/api/photo/' + op.id, {headers: h});
      if (!r.ok) throw new Error('Rasm ochilmadi');
      const url = URL.createObjectURL(await r.blob());
      sheet(`<img class="photo-view" src="${url}" alt="Chek"><div class="row2"><button class="alt" id="pc">Yopish</button></div>`, el => { $('#pc', el).onclick = closeSheet; });
    } catch (e) { toast(e.message); }
  };
  if ($('#del')) $('#del').onclick = async () => {
    if (!await ask('Bu yozuv o\'chirilsinmi?')) return;
    const r = await api(`/api/op/${op.id}/del`, {});
    hap('success');
    location.replace(r.person_gone ? '#/' : '#/p/' + pid);
    toast('Yozuv o\'chirildi', 'Qaytarish', async () => { await api(`/api/op/${op.id}/restore`, {}); route(); });
  };
  sync();
  let busy = false;
  setMain(op ? 'Saqlash' : 'Yozish', async () => {
    if (busy) return;
    const minor = toMinor(fa.value, f.cur);
    const err = !op && !f.pid && !(fn && fn.value.trim()) ? 'Ismni yozing' : !f.kind ? 'Nima bo\'lganini tanlang' : !minor ? 'Summani yozing'
      : f.plan && !isBack() && !f.plan.n ? 'Necha oyga bo\'lishni tanlang' : null;
    if (err) { toast(err); hap('error'); return; }
    busy = true; mainBusy(true);
    try {
      const amount = String(minor / (f.cur === 'USD' ? 100 : 1));
      if (op) {
        await api('/api/op/' + op.id, {kind: f.kind, amount, cur: f.cur, day: $('#fd').value, note: $('#fno').value, ...(cashOn() ? {nocash: !$('#cc').checked} : {})});
        hap('success'); location.replace('#/p/' + pid); toast('Saqlandi ✓');
      } else {
        const body = {kind: f.kind, amount, cur: f.cur, day: $('#fd').value || today(), note: $('#fno').value, nocash: cashOn() && !$('#cc').checked};
        if (f.pid) body.pid = f.pid; else body.name = fn.value.trim();
        if (f.plan && !isBack()) body.plan = {n: f.plan.n, first: f.plan.first, per: f.plan.per};
        else if (f.dueSet && f.due && !(isBack() && hasPlan())) body.due = f.due;
        const r = await api('/api/op', body);
        if (!f.plan && f.dueSet && !f.due && person && person.due && !person.next) await api('/api/person/' + r.pid, {due: ''});
        hap('success'); location.replace('#/p/' + r.pid);
        toast('Yozildi ✓', 'Bekor qilish', async () => { await api(`/api/op/${r.oid}/del`, {}); route(); });
      }
    } catch (e) { toast(e.message); hap('error'); }
    finally { busy = false; mainBusy(false); }
  });
}

route();
})();
