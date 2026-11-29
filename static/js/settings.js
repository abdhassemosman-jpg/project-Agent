import { h, t, state, setLang, GET, POST, PATCH, DEL, mount, icon, badge, empty, field, selectOf, toggle, toast, guard, confirmBox, modal, errText, fmtDateTime, ymd } from './core.js';

export async function render(root) {
  const { settings: s } = await GET('/settings');
  const save = (patch) => guard(async () => { await PATCH('/settings', patch); toast(t('saved')); });
  const sw = (key, label, hint) => h('div', { class: 'stack', style: null }, toggle(!!s[key], (v) => { s[key] = v ? 1 : 0; save({ [key]: v }); }, label), hint ? h('div', { class: 'small muted' }, hint) : null);

  const name = h('input', { type: 'text', value: state.user.name, maxlength: 80 });
  const lang = selectOf([['ar', 'العربية'], ['en', 'English']], state.lang);
  const profile = h('section', { class: 'card' }, h('h2', null, t('set.profile')), h('div', { class: 'form-grid', style: null }, field(t('f.name'), name), field(t('set.lang'), lang)),
    h('div', { class: 'actions' }, h('button', { class: 'btn primary', onClick: (e) => guard(async () => { const r = await PATCH('/me', { name: name.value, lang: lang.value }); state.user = { ...state.user, ...r.user }; setLang(r.user.lang); toast(t('saved')); location.reload(); }, e.target) }, t('save'))));

  const cur = h('input', { type: 'password', autocomplete: 'current-password', dir: 'ltr' }), nw = h('input', { type: 'password', autocomplete: 'new-password', dir: 'ltr', minlength: 8 });
  const pwd = h('section', { class: 'card' }, h('h2', null, t('set.password')), h('div', { class: 'form-grid', style: null }, field(t('set.current_pw'), cur), field(t('set.new_pw'), nw, t('password_hint'))),
    h('div', { class: 'actions' }, h('button', { class: 'btn', onClick: (e) => guard(async () => { await POST('/auth/password', { current: cur.value, new: nw.value }); cur.value = nw.value = ''; toast(t('saved')); }, e.target) }, t('set.change_pw'))));

  const ds = h('input', { type: 'time', value: s.day_start }), de = h('input', { type: 'time', value: s.day_end }), mf = h('input', { type: 'number', min: 60, max: 720, step: 30, value: s.max_focus_minutes });
  const hours = h('section', { class: 'card' }, h('h2', null, t('set.hours')), h('p', { class: 'small muted' }, t('set.hours_sub')), h('div', { class: 'form-grid', style: null }, field(t('set.day_start'), ds), field(t('set.day_end'), de), field(t('set.max_focus'), mf, t('set.max_focus_hint'))),
    h('div', { class: 'actions' }, h('button', { class: 'btn primary', onClick: (e) => guard(async () => { await PATCH('/settings', { day_start: ds.value, day_end: de.value, max_focus_minutes: mf.value }); toast(t('saved')); }, e.target) }, t('save'))));

  const mb = h('input', { type: 'number', min: 5, max: 1440, step: 5, value: s.notif_minutes_before, onChange: () => save({ notif_minutes_before: mb.value }) });
  const notif = h('section', { class: 'card' }, h('h2', null, t('set.notifications')), h('p', { class: 'small muted' }, t('set.notif_sub')),
    h('div', { class: 'stack' }, sw('notif_event_reminders', t('set.n_events')), field(t('set.n_minutes'), mb), sw('notif_task_deadlines', t('set.n_tasks')), sw('notif_risk_alerts', t('set.n_risk')), sw('notif_project_alerts', t('set.n_projects'))));

  const privacy = h('section', { class: 'card' }, h('h2', null, icon('lock', 18), ' ', t('set.privacy')), h('p', { class: 'small muted' }, t('set.privacy_sub')),
    h('div', { class: 'stack' }, sw('share_availability_with_team', t('set.share_avail'), t('set.share_avail_hint')),
      h('ul', { class: 'small muted' }, ['set.priv1', 'set.priv2', 'set.priv3', 'set.priv4'].map((k) => h('li', null, t(k))))));

  const ai = h('section', { class: 'card' }, h('h2', null, icon('bot', 18), ' ', t('set.agents')), h('p', { class: 'small muted' }, t('set.agents_sub')),
    h('div', { class: 'stack' }, ['calendar', 'tasks', 'habits', 'projects', 'academic'].map((k) => sw('perm_' + k, t('set.perm.' + k), t('set.perm.' + k + '_hint'))), h('hr'),
      sw('ai_llm_enabled', t('set.llm'), t('set.llm_hint'))),
    h('p', { class: 'small muted' }, t('set.allowlist')));

  const auditBox = h('div');
  const data = h('section', { class: 'card' }, h('h2', null, t('set.data')), h('p', { class: 'small muted' }, t('set.data_sub')),
    h('div', { class: 'row' },
      h('button', { class: 'btn', onClick: (e) => guard(async () => { const d = await GET('/export'); const url = URL.createObjectURL(new Blob([JSON.stringify(d, null, 2)], { type: 'application/json' })); const a = h('a', { href: url, download: `smart-life-${ymd(new Date())}.json` }); document.body.append(a); a.click(); a.remove(); URL.revokeObjectURL(url); }, e.target) }, t('set.export')),
      h('button', { class: 'btn', onClick: (e) => guard(async () => { const { items } = await GET('/audit?limit=100'); mount(auditBox, items.length ? h('div', { class: 'table-wrap' }, h('table', null, h('thead', null, h('tr', null, [t('audit.when'), t('audit.action'), t('audit.entity'), t('audit.via')].map((x) => h('th', null, x)))), h('tbody', null, items.map((a) => h('tr', null, h('td', { class: 'nowrap' }, fmtDateTime(a.created_at)), h('td', null, a.action), h('td', null, a.entity + (a.entity_id ? ' #' + a.entity_id : '')), h('td', null, badge(t('via.' + a.via), a.via === 'agent' ? 'warn' : ''))))))) : empty(t('audit.none'))); }, e.target) }, t('set.audit')),
      h('button', { class: 'btn', onClick: async () => { if (await confirmBox(t('ai.confirm_clear'), { danger: true })) await guard(async () => { await DEL('/ai/history'); toast(t('saved')); }); } }, t('ai.clear'))), auditBox);

  const pw = h('input', { type: 'password', autocomplete: 'current-password', dir: 'ltr' });
  const danger = h('section', { class: 'card', style: null }, h('h2', { class: 'lvl-high' }, t('set.danger')), h('p', { class: 'small muted' }, t('set.delete_sub')),
    h('div', { class: 'row' }, h('div', { class: 'grow' }, field(t('f.password'), pw)), h('button', { class: 'btn danger', onClick: async () => { if (await confirmBox(t('set.delete_confirm'), { danger: true })) await guard(async () => { await DEL('/me', { password: pw.value }); toast(t('set.deleted')); setTimeout(() => location.reload(), 800); }); } }, icon('trash', 16), t('set.delete'))));

  mount(root, h('div', { class: 'grid g2' }, h('div', { class: 'stack' }, profile, pwd, hours, notif), h('div', { class: 'stack' }, privacy, ai, data, danger)));
}
