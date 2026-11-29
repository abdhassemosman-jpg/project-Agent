// Core helpers: DOM builder, API client, i18n, dates, toasts and modals. No external dependencies.

export const state = { user: null, lang: localStorage.getItem('sl_lang') || 'ar', settings: null };

// ---------------------------------------------------------------------------------- DOM
export function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  if (attrs) for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k.startsWith('on')) el.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k === 'value') el.value = v;
    else if (k === 'checked' || k === 'disabled' || k === 'selected' || k === 'open') el[k] = !!v;
    else if (k === 'dataset') Object.assign(el.dataset, v);
    else el.setAttribute(k, v === true ? '' : v);
  }
  append(el, children);
  return el;
}
function append(el, children) {
  for (const c of children.flat(Infinity)) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c.nodeType ? c : document.createTextNode(String(c)));
  }
}
export const $ = (sel, root = document) => root.querySelector(sel);
export function clear(el) { while (el.firstChild) el.removeChild(el.firstChild); return el; }
export function mount(el, ...children) { clear(el); append(el, children); return el; }

const ICONS = {
  home: 'M3 11l9-8 9 8v9a1 1 0 01-1 1h-5v-6H9v6H4a1 1 0 01-1-1z', school: 'M12 3l10 5-10 5L2 8zM6 11v5c0 1.5 3 3 6 3s6-1.5 6-3v-5',
  calendar: 'M5 4h14a2 2 0 012 2v13a2 2 0 01-2 2H5a2 2 0 01-2-2V6a2 2 0 012-2zM3 9h18M8 2v4M16 2v4', tasks: 'M9 6h11M9 12h11M9 18h11M4 6l1 1 2-2M4 12l1 1 2-2M4 18l1 1 2-2',
  team: 'M16 11a3 3 0 100-6 3 3 0 000 6zM8 12a3 3 0 100-6 3 3 0 000 6zM2 20c0-3 3-5 6-5s6 2 6 5M14 15c3 0 8 1 8 5', bot: 'M12 3v3M5 8h14a2 2 0 012 2v7a2 2 0 01-2 2H5a2 2 0 01-2-2v-7a2 2 0 012-2zM8.5 13h.01M15.5 13h.01M9 17h6',
  gear: 'M12 15a3 3 0 100-6 3 3 0 000 6zM19 12a7 7 0 00-.1-1.2l2-1.6-2-3.4-2.4 1a7 7 0 00-2-1.2L14 3h-4l-.4 2.6a7 7 0 00-2 1.2l-2.4-1-2 3.4 2 1.6A7 7 0 005 12c0 .4 0 .8.1 1.2l-2 1.6 2 3.4 2.4-1a7 7 0 002 1.2L10 21h4l.4-2.6a7 7 0 002-1.2l2.4 1 2-3.4-2-1.6c.1-.4.2-.8.2-1.2z',
  bell: 'M6 8a6 6 0 0112 0c0 7 3 8 3 8H3s3-1 3-8zM10 20a2 2 0 004 0', check: 'M5 13l4 4L19 7', plus: 'M12 5v14M5 12h14', x: 'M6 6l12 12M18 6L6 18',
  warn: 'M12 3l10 18H2zM12 10v5M12 18h.01', send: 'M3 11l18-8-8 18-2-8z', play: 'M7 4l13 8-13 8z', trash: 'M4 7h16M9 7V4h6v3M6 7l1 14h10l1-14', edit: 'M4 20h4L19 9l-4-4L4 16z',
  chev: 'M9 6l6 6-6 6', logout: 'M15 4h4a1 1 0 011 1v14a1 1 0 01-1 1h-4M10 8l-4 4 4 4M6 12h11', brain: 'M9 4a3 3 0 00-3 3 3 3 0 00-2 5 3 3 0 002 5 3 3 0 006 0V7a3 3 0 00-3-3zM15 4a3 3 0 013 3 3 3 0 012 5 3 3 0 01-2 5 3 3 0 01-6 0',
  clock: 'M12 7v5l3 2M12 21a9 9 0 100-18 9 9 0 000 18z', sparkle: 'M12 3l2 6 6 2-6 2-2 6-2-6-6-2 6-2z', lock: 'M6 11h12v9H6zM8 11V8a4 4 0 018 0v3',
};
export function icon(name, size = 18) {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('viewBox', '0 0 24 24'); svg.setAttribute('width', size); svg.setAttribute('height', size);
  svg.setAttribute('fill', 'none'); svg.setAttribute('stroke', 'currentColor'); svg.setAttribute('stroke-width', '1.8');
  svg.setAttribute('stroke-linecap', 'round'); svg.setAttribute('stroke-linejoin', 'round'); svg.setAttribute('aria-hidden', 'true');
  const p = document.createElementNS(ns, 'path'); p.setAttribute('d', ICONS[name] || ''); svg.append(p);
  svg.classList.add('ico');
  return svg;
}

// ---------------------------------------------------------------------------------- i18n
const S = {};
export function addStrings(obj) { Object.assign(S, obj); }
export function t(key, vars) {
  const entry = S[key];
  let s = entry ? entry[state.lang === 'en' ? 1 : 0] : key;
  if (vars) for (const [k, v] of Object.entries(vars)) s = s.replaceAll(`{${k}}`, v);
  return s;
}
export function setLang(lang) {
  state.lang = lang === 'en' ? 'en' : 'ar';
  localStorage.setItem('sl_lang', state.lang);
  document.documentElement.lang = state.lang;
  document.documentElement.dir = state.lang === 'ar' ? 'rtl' : 'ltr';
}
export const errText = (e) => (e && e.code && S['err.' + e.code]) ? t('err.' + e.code) : t('err.generic') + (e && e.code ? ` (${e.code})` : '');

// ---------------------------------------------------------------------------------- API
export class ApiError extends Error { constructor(code, status, field) { super(code); this.code = code; this.status = status; this.field = field; } }
export async function api(method, path, body) {
  const opts = { method, headers: { 'X-Requested-With': 'smartlife' }, credentials: 'same-origin' };
  if (body !== undefined) { opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(body); }
  let res;
  try { res = await fetch('/api' + path, opts); } catch { throw new ApiError('NETWORK', 0); }
  let data = null;
  try { data = await res.json(); } catch { /* empty body */ }
  if (!res.ok) {
    const e = (data && data.error) || { code: 'INTERNAL_ERROR' };
    if (res.status === 401 && path !== '/auth/login' && path !== '/auth/register') window.dispatchEvent(new CustomEvent('sl:unauth'));
    throw new ApiError(e.code, res.status, e.field);
  }
  return data;
}
export const GET = (p) => api('GET', p), POST = (p, b) => api('POST', p, b ?? {}), PATCH = (p, b) => api('PATCH', p, b ?? {}), PUT = (p, b) => api('PUT', p, b ?? {}), DEL = (p, b) => api('DELETE', p, b);

// ---------------------------------------------------------------------------------- dates (naive local strings: YYYY-MM-DDTHH:MM)
export const pad = (n) => String(n).padStart(2, '0');
export const ymd = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
export const parseD = (s) => { const [y, m, d] = s.slice(0, 10).split('-').map(Number); return new Date(y, m - 1, d); };
export const parseDT = (s) => { const [y, mo, d] = s.slice(0, 10).split('-').map(Number); const [h, mi] = (s.slice(11, 16) || '00:00').split(':').map(Number); return new Date(y, mo - 1, d, h, mi); };
export const fmtDT = (d) => `${ymd(d)}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
export const addDays = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
export const sameDay = (a, b) => ymd(a) === ymd(b);
export const loc = () => (state.lang === 'ar' ? 'ar-EG-u-nu-latn' : 'en-GB');
export const fmtDate = (d, opts = { weekday: 'short', day: 'numeric', month: 'short' }) => new Intl.DateTimeFormat(loc(), opts).format(typeof d === 'string' ? parseD(d) : d);
export const fmtTime = (s) => new Intl.DateTimeFormat(loc(), { hour: 'numeric', minute: '2-digit', hour12: true }).format(typeof s === 'string' ? parseDT(s) : s);
export const fmtDateTime = (s) => `${fmtDate(s)} ${fmtTime(s)}`;
export function fmtDur(min) {
  min = Math.round(min);
  if (min < 60) return t('dur.min', { n: min });
  const hh = Math.floor(min / 60), mm = min % 60;
  return mm ? t('dur.hm', { h: hh, m: mm }) : t('dur.h', { n: hh });
}
export function weekStart(d) { const x = new Date(d.getFullYear(), d.getMonth(), d.getDate()); return addDays(x, -((x.getDay() + 1) % 7)); } // Saturday-based week
export const minutesOf = (s) => { const d = parseDT(s); return d.getHours() * 60 + d.getMinutes(); };

// ---------------------------------------------------------------------------------- toasts & modals
export function toast(msg, kind = 'ok') {
  const root = $('#toasts');
  const el = h('div', { class: `toast ${kind}`, role: kind === 'err' ? 'alert' : 'status' }, msg);
  root.append(el);
  setTimeout(() => el.remove(), kind === 'err' ? 6000 : 3500);
}
export function modal(title, body, { wide = false, onClose } = {}) {
  const root = $('#modal-root');
  const prevFocus = document.activeElement;
  const close = () => { overlay.remove(); document.removeEventListener('keydown', onKey); if (prevFocus && prevFocus.focus) prevFocus.focus(); if (onClose) onClose(); };
  const onKey = (e) => { if (e.key === 'Escape') close(); };
  const overlay = h('div', { class: 'overlay', onClick: (e) => { if (e.target === overlay) close(); } },
    h('div', { class: 'modal' + (wide ? ' wide' : ''), role: 'dialog', 'aria-modal': 'true', 'aria-label': title },
      h('header', null, h('h3', null, title), h('button', { class: 'icon-btn', 'aria-label': t('close'), onClick: close }, icon('x'))),
      h('div', { class: 'modal-body' }, body)));
  document.addEventListener('keydown', onKey);
  root.append(overlay);
  const first = overlay.querySelector('input,select,textarea,button.primary');
  if (first) first.focus();
  return { close, el: overlay };
}
export function confirmBox(message, { danger = false, okText } = {}) {
  return new Promise((resolve) => {
    const m = modal(t('confirm'), h('div', null,
      h('p', null, message),
      h('div', { class: 'actions' },
        h('button', { class: 'btn', onClick: () => { m.close(); resolve(false); } }, t('cancel')),
        h('button', { class: 'btn ' + (danger ? 'danger' : 'primary'), onClick: () => { m.close(); resolve(true); } }, okText || t('ok')))), { onClose: () => resolve(false) });
  });
}

// ---------------------------------------------------------------------------------- form helpers
export function field(label, input, hint) { return h('label', { class: 'field' }, h('span', { class: 'lbl' }, label), input, hint ? h('span', { class: 'hint' }, hint) : null); }
export function selectOf(options, value, attrs = {}) {
  return h('select', attrs, options.map(([v, text]) => h('option', { value: v, selected: String(v) === String(value) }, text)));
}
export function toggle(checked, onChange, label) {
  const input = h('input', { type: 'checkbox', checked, onChange: (e) => onChange(e.target.checked) });
  return h('label', { class: 'switch' }, input, h('span', { class: 'track' }), label ? h('span', null, label) : null);
}
export async function guard(fn, btn) {
  if (btn) btn.disabled = true;
  try { return await fn(); } catch (e) { toast(errText(e), 'err'); return undefined; } finally { if (btn) btn.disabled = false; }
}
export function empty(text, action) { return h('div', { class: 'empty' }, h('p', null, text), action || null); }
export function badge(text, kind = '') { return h('span', { class: 'badge ' + kind }, text); }
export function progress(pct, kind = '') { const fill = h('i', { class: kind }); fill.style.width = Math.max(0, Math.min(100, pct)) + '%'; return h('div', { class: 'bar', role: 'progressbar', 'aria-valuenow': Math.round(pct), 'aria-valuemin': 0, 'aria-valuemax': 100 }, fill); }
export const KIND_CLASS = { lecture: 'k-lecture', section: 'k-section', lab: 'k-lab', quiz: 'k-quiz', exam: 'k-exam', assignment: 'k-assignment', personal: 'k-personal', other: 'k-other' };
