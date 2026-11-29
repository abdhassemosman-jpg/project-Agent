import { state, h, $, mount, icon, t, setLang, GET, POST, PATCH, toast, errText, clear } from './js/core.js';
import './js/strings.js';
import { renderAuth } from './js/auth.js';
import * as dashboard from './js/dashboard.js';
import * as advisor from './js/advisor.js';
import * as calendar from './js/calendar.js';
import * as tasks from './js/tasks.js';
import * as projects from './js/projects.js';
import * as assistant from './js/assistant.js';
import * as settings from './js/settings.js';

const PAGES = [
  ['dashboard', 'home', dashboard], ['advisor', 'school', advisor], ['calendar', 'calendar', calendar], ['tasks', 'tasks', tasks],
  ['projects', 'team', projects], ['assistant', 'bot', assistant], ['settings', 'gear', settings],
];
let current = null;
let renderToken = 0;

function route() { const [name, ...rest] = (location.hash.replace(/^#\/?/, '') || 'dashboard').split('/'); return { name, args: rest }; }

async function boot() {
  setLang(state.lang);
  try {
    const { user } = await GET('/me');
    state.user = user; setLang(user.lang);
    await showApp();
  } catch { showAuth(); }
}

function showAuth() {
  state.user = null;
  mount($('#root'), renderAuth(async (user) => { state.user = user; setLang(user.lang); location.hash = '#/dashboard'; await showApp(); }, rerenderAuth));
}
function rerenderAuth() { showAuth(); }

async function showApp() {
  const root = $('#root');
  const nav = h('nav', { class: 'nav', 'aria-label': t('nav.main') },
    PAGES.map(([name, ic]) => h('a', { href: `#/${name}`, dataset: { page: name } }, icon(ic), h('span', null, t('nav.' + name)), name === 'assistant' ? h('span', { class: 'count hidden', id: 'ai-count' }) : null)));
  const langBtn = h('button', { onClick: async () => { const next = state.lang === 'ar' ? 'en' : 'ar'; try { await PATCH('/me', { lang: next }); } catch { /* keep local */ } state.user.lang = next; setLang(next); await showApp(); } },
    state.lang === 'ar' ? 'English' : 'العربية');
  const logout = h('button', { onClick: async () => { try { await POST('/auth/logout'); } catch { /* ignore */ } showAuth(); } }, icon('logout', 16), t('logout'));
  const bell = h('button', { class: 'icon-btn', 'aria-label': t('notifications'), onClick: toggleBell }, icon('bell', 20), h('span', { class: 'dot hidden', id: 'bell-dot' }));
  const popHost = h('div', { class: 'relative' }, bell);
  const title = h('h1', { id: 'page-title' });
  const view = h('div', { id: 'view' });
  mount(root, h('div', { id: 'app' },
    h('aside', { class: 'side' },
      h('div', { class: 'brand' }, h('span', { class: 'mark' }, icon('sparkle', 18)), h('span', null, 'Smart Life')), nav,
      h('div', { class: 'me' }, h('div', null, h('b', null, state.user.name), h('div', { class: 'small', style: null }, state.user.email)), langBtn, logout)),
    h('main', null, h('div', { class: 'topbar' }, title, popHost), view)));
  window.onhashchange = render;
  await render();
  refreshCounts();
}

// Numbers in stat tiles count up once when a page opens.
function countUp(root) {
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  root.querySelectorAll('.stat b, [data-count]').forEach((el) => {
    const txt = el.textContent.trim();
    if (!/^\d+(\.\d+)?$/.test(txt)) return;
    const end = parseFloat(txt), dec = (txt.split('.')[1] || '').length, t0 = performance.now(), dur = 700;
    const tick = (now) => {
      const k = Math.min(1, (now - t0) / dur), v = end * (1 - Math.pow(1 - k, 3));
      el.textContent = v.toFixed(dec);
      if (k < 1) requestAnimationFrame(tick); else el.textContent = txt;
    };
    el.textContent = (0).toFixed(dec); requestAnimationFrame(tick);
  });
}

async function render() {
  if (!state.user) return;
  const { name, args } = route();
  const entry = PAGES.find((p) => p[0] === name) || PAGES[0];
  const token = ++renderToken;
  document.querySelectorAll('.nav a').forEach((a) => (a.dataset.page === entry[0] ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current')));
  $('#page-title').textContent = t('nav.' + entry[0]);
  document.title = `${t('nav.' + entry[0])} — Smart Life`;
  const view = $('#view');
  if (current && current.destroy) current.destroy();
  current = entry[2];
  mount(view, h('p', { class: 'muted' }, t('loading')));
  try {
    const content = h('div');
    await entry[2].render(content, args, () => token === renderToken);
    if (token === renderToken) { content.classList.add('enter'); mount(view, content); countUp(content); }
  } catch (e) {
    if (token === renderToken) mount(view, h('div', { class: 'card' }, h('p', { class: 'err-msg' }, errText(e)), h('button', { class: 'btn', onClick: render }, t('retry'))));
  }
  window.scrollTo(0, 0);
}

async function refreshCounts() {
  try {
    const [{ items }, n] = await Promise.all([GET('/ai/proposals'), GET('/notifications')]);
    const c = $('#ai-count'); if (c) { c.textContent = items.length; c.classList.toggle('hidden', !items.length); }
    const d = $('#bell-dot'); if (d && n.unread > (state.lastUnread || 0)) { const b = d.parentElement; b.classList.remove('bell-ring'); void b.offsetWidth; b.classList.add('bell-ring'); }
    state.lastUnread = n.unread;
    if (d) { d.textContent = n.unread; d.classList.toggle('hidden', !n.unread); }
    state.notifications = n.items;
  } catch { /* offline */ }
}
export { refreshCounts };
window.addEventListener('sl:refresh-counts', refreshCounts);
window.addEventListener('sl:unauth', () => { if (state.user) { toast(t('err.UNAUTHENTICATED'), 'err'); showAuth(); } });

async function toggleBell(ev) {
  const host = ev.currentTarget.parentElement;
  const open = host.querySelector('.pop');
  if (open) { open.remove(); return; }
  await refreshCounts();
  const items = state.notifications || [];
  const pop = h('div', { class: 'pop', role: 'dialog', 'aria-label': t('notifications') },
    h('div', { class: 'item row between' }, h('b', null, t('notifications')), h('button', { class: 'btn sm', onClick: async () => { await POST('/notifications/read-all'); pop.remove(); refreshCounts(); } }, t('mark_all_read'))),
    items.length ? items.map((n) => h('div', { class: 'item' + (n.read ? '' : ' unread'), }, h('b', null, n.title), h('div', { class: 'small muted' }, n.body),
      n.link ? h('a', { href: '#/' + n.link, onClick: () => { POST(`/notifications/${n.id}/read`).then(refreshCounts); pop.remove(); } }, t('open')) : null))
      : h('div', { class: 'empty' }, t('no_notifications')));
  host.append(pop);
  setTimeout(() => document.addEventListener('click', function close(e) { if (!pop.contains(e.target)) { pop.remove(); document.removeEventListener('click', close); } }), 0);
}

boot();
