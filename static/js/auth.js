import { h, icon, t, setLang, state, POST, errText, field, guard } from './core.js';

export function renderAuth(onDone, rerender) {
  let mode = 'login';
  const err = h('div', { class: 'err-msg', role: 'alert' });
  const form = h('form', { novalidate: true });
  const box = h('div', { class: 'formbox' });

  function draw() {
    const name = h('input', { type: 'text', autocomplete: 'name', required: true, maxlength: 80 });
    const email = h('input', { type: 'email', autocomplete: 'email', required: true, dir: 'ltr' });
    const pass = h('input', { type: 'password', autocomplete: mode === 'login' ? 'current-password' : 'new-password', required: true, minlength: 8, dir: 'ltr' });
    const btn = h('button', { class: 'btn primary', type: 'submit', style: null }, mode === 'login' ? t('login') : t('register'));
    form.onsubmit = async (e) => {
      e.preventDefault(); err.textContent = '';
      const body = mode === 'login' ? { email: email.value, password: pass.value } : { name: name.value, email: email.value, password: pass.value, lang: state.lang };
      await guard(async () => {
        try { const { user } = await POST(mode === 'login' ? '/auth/login' : '/auth/register', body); await onDone(user); }
        catch (ex) { err.textContent = errText(ex) + (ex.field ? ` — ${t('f.' + ex.field)}` : ''); }
      }, btn);
    };
    form.replaceChildren(
      mode === 'register' ? field(t('f.name'), name) : null, field(t('f.email'), email), field(t('f.password'), pass, mode === 'register' ? t('password_hint') : null),
      err, h('div', { class: 'actions', style: null }, btn));
    box.replaceChildren(
      h('h2', null, mode === 'login' ? t('login_title') : t('register_title')), h('p', { class: 'muted' }, t('auth_sub')), form,
      h('p', { class: 'small' }, mode === 'login' ? t('no_account') : t('have_account'), ' ',
        h('a', { href: '#', onClick: (e) => { e.preventDefault(); mode = mode === 'login' ? 'register' : 'login'; err.textContent = ''; draw(); } }, mode === 'login' ? t('register') : t('login'))),
      h('p', { class: 'small' }, h('a', { href: '#', onClick: (e) => { e.preventDefault(); setLang(state.lang === 'ar' ? 'en' : 'ar'); rerender(); } }, state.lang === 'ar' ? 'English' : 'العربية')));
  }
  draw();
  const points = [['school', 'hero.advisor'], ['calendar', 'hero.planner'], ['team', 'hero.team'], ['bot', 'hero.agent'], ['lock', 'hero.privacy']];
  return h('div', { class: 'auth' },
    h('section', { class: 'hero' }, h('h1', null, t('hero.title')), h('p', null, t('hero.sub')),
      h('ul', null, points.map(([ic, k]) => h('li', null, icon(ic, 20), h('span', null, t(k)))))),
    h('section', { class: 'formside' }, box));
}
