import { h, t, GET, POST, PATCH, DEL, mount, icon, badge, progress, empty, field, selectOf, toast, guard, confirmBox, modal, errText, ymd, addDays, fmtDate, fmtTime, fmtDateTime, fmtDur, pad, parseD } from './core.js';
import { adjText } from './calendar.js';

let tab = 'tasks', filter = 'all';

export async function render(root) {
  const body = h('div');
  mount(root, body);
  const draw = () => {
    const tabs = h('div', { class: 'tabs', role: 'tablist' }, ['tasks', 'habits', 'weekly'].map((k) => h('button', { role: 'tab', 'aria-selected': String(tab === k), onClick: () => { tab = k; draw(); } }, t('th.' + k))));
    const content = h('div'); mount(body, tabs, content);
    ({ tasks: tasksTab, habits: habitsTab, weekly: weeklyTab })[tab](content);
  };
  draw();
}

// ---------------------------------------------------------------------------------- tasks
async function tasksTab(box) {
  const list = h('div', { class: 'card' });
  const side = h('div', { class: 'stack' });
  async function load() {
    const { items, pace } = await GET('/tasks');
    const shown = filter === 'all' ? items : items.filter((i) => i.status === filter);
    mount(list, h('header', null, h('h2', null, t('th.tasks')), h('div', { class: 'chips' }, ['all', 'todo', 'doing', 'done'].map((f) => h('button', { class: 'chip' + (filter === f ? ' on' : ''), onClick: () => { filter = f; load(); } }, t('ts.' + f))))),
      shown.length ? shown.map((it) => taskRow(it, load)) : empty(t('tasks.none'), h('button', { class: 'btn primary', onClick: () => taskForm(null, load) }, icon('plus', 16), t('add_task'))));
    mount(side, plannerCard(), h('div', { class: 'card' }, h('div', { class: 'row' }, icon('brain', 20), h('b', null, t('pace.title'))),
      h('p', { class: 'small muted' }, pace.samples >= 3 ? t('pace.text', { f: pace.factor, n: pace.samples }) : t('pace.learning', { n: pace.samples }))));
  }
  mount(box, h('div', { class: 'row between' }, h('span'), h('button', { class: 'btn primary', onClick: () => taskForm(null, load) }, icon('plus', 16), t('add_task'))), h('div', { class: 'grid', style: null }, list, side));
  box.firstChild.style.marginBottom = '.8rem'; box.lastChild.style.gridTemplateColumns = 'minmax(0,1.6fr) minmax(0,1fr)';
  if (window.innerWidth < 900) box.lastChild.style.gridTemplateColumns = '1fr';
  await load();
}

function taskRow(it, reload) {
  const isProj = it.ref_type === 'project_task';
  const actions = [];
  if (isProj) {
    const sel = selectOf([['not_started', t('ps.not_started')], ['in_progress', t('ps.in_progress')], ['needs_review', t('ps.needs_review')], ['done', t('ps.done')]], it.raw_status, { 'aria-label': t('status') });
    sel.onchange = () => guard(async () => { await POST(`/project-tasks/${it.id}/status`, { status: sel.value }); reload(); });
    actions.push(sel);
  } else {
    if (it.status === 'todo') actions.push(h('button', { class: 'btn sm', onClick: () => guard(async () => { await POST(`/tasks/${it.id}/status`, { status: 'doing' }); reload(); }) }, icon('play', 14), t('start')));
    if (it.status !== 'done') actions.push(h('button', { class: 'btn sm primary', onClick: () => completeDialog(it, reload) }, icon('check', 14), t('complete')));
    else actions.push(h('button', { class: 'btn sm', onClick: () => guard(async () => { await POST(`/tasks/${it.id}/status`, { status: 'todo' }); reload(); }) }, t('reopen')));
    actions.push(h('button', { class: 'icon-btn', 'aria-label': t('edit'), onClick: () => taskForm(it, reload) }, icon('edit', 16)));
    actions.push(h('button', { class: 'icon-btn', 'aria-label': t('delete'), onClick: async () => { if (await confirmBox(t('confirm_delete'), { danger: true })) { await guard(() => DEL(`/tasks/${it.id}`)); reload(); } } }, icon('trash', 16)));
  }
  return h('div', { class: 'task' + (it.status === 'done' ? ' done' : '') }, h('span', { class: 'prio p' + it.priority, title: t('prio.' + it.priority) }),
    h('div', null, h('div', { class: 'title' }, it.title), h('div', { class: 'small muted' }, [it.due_at ? fmtDateTime(it.due_at) : t('no_deadline'), fmtDur(it.est_minutes), it.course_code, it.project_name ? '👥 ' + it.project_name : null, it.actual_minutes ? t('tasks.actual', { m: fmtDur(it.actual_minutes) }) : null].filter(Boolean).join(' · '),
      it.overdue ? [' ', badge(t('overdue'), 'bad')] : null)),
    h('div', { class: 'row' }, actions));
}

function completeDialog(it, reload) {
  const actual = h('input', { type: 'number', min: 1, max: 1440, value: it.est_minutes });
  const m = modal(t('complete'), h('div', null, h('p', null, it.title), field(t('tasks.actual_label'), actual, t('tasks.actual_hint')),
    h('div', { class: 'actions' }, h('button', { class: 'btn', onClick: () => m.close() }, t('cancel')),
      h('button', { class: 'btn', onClick: () => guard(async () => { await POST(`/tasks/${it.id}/status`, { status: 'done' }); m.close(); reload(); }) }, t('tasks.skip_time')),
      h('button', { class: 'btn primary', onClick: () => guard(async () => { await POST(`/tasks/${it.id}/status`, { status: 'done', actual_minutes: actual.value }); m.close(); toast(t('tasks.done_toast')); reload(); }) }, t('save')))));
}

function taskForm(it, reload) {
  const title = h('input', { type: 'text', value: it ? it.title : '', maxlength: 200, required: true });
  const date = h('input', { type: 'date', value: it && it.due_at ? it.due_at.slice(0, 10) : '' });
  const time = h('input', { type: 'time', value: it && it.due_at ? it.due_at.slice(11, 16) : '23:00' });
  const est = h('input', { type: 'number', min: 5, max: 1440, step: 5, value: it ? it.est_minutes : 60 });
  const prio = selectOf([[1, t('prio.1')], [2, t('prio.2')], [3, t('prio.3')]], it ? it.priority : 2);
  const course = h('input', { type: 'text', value: it ? it.course_code || '' : '', maxlength: 10, dir: 'ltr', placeholder: 'CSC222' });
  const notes = h('textarea', { maxlength: 2000 }, it ? it.notes || '' : '');
  const err = h('div', { class: 'err-msg', role: 'alert' });
  const save = h('button', { class: 'btn primary' }, t('save'));
  const m = modal(it ? t('edit_task') : t('add_task'), h('div', null, h('div', { class: 'form-grid' }, h('div', { class: 'full' }, field(t('f.title'), title)), field(t('f.due_date'), date), field(t('f.due_time'), time), field(t('f.est'), est, t('tasks.est_hint')), field(t('f.priority'), prio), field(t('adv.course'), course), h('div', { class: 'full' }, field(t('f.notes'), notes))), err,
    h('div', { class: 'actions' }, h('button', { class: 'btn', onClick: () => m.close() }, t('cancel')), save)));
  save.onclick = () => guard(async () => {
    err.textContent = '';
    const body = { title: title.value, due_at: date.value ? `${date.value}T${time.value || '23:00'}` : null, est_minutes: est.value, priority: prio.value, course_code: course.value.trim().toUpperCase() || null, notes: notes.value };
    try { if (it) await PATCH(`/tasks/${it.id}`, body); else await POST('/tasks', body); m.close(); toast(t('saved')); reload(); }
    catch (e) { err.textContent = errText(e) + (e.field ? ` — ${t('f.' + e.field)}` : ''); }
  }, save);
}

function plannerCard() {
  const out = h('div'); let days = 3;
  const card = h('div', { class: 'card' });
  async function make() {
    const p = await GET(`/planner?days=${days}`);
    const byDay = {}; p.blocks.forEach((b) => (byDay[b.date] = byDay[b.date] || []).push(b));
    mount(out, Object.keys(byDay).length ? Object.entries(byDay).map(([d, bs]) => h('div', null, h('b', { class: 'small' }, fmtDate(d)), h('ul', { class: 'list small' }, bs.map((b) => h('li', null, h('span', { class: 'nowrap muted' }, `${fmtTime(b.start_at)}–${fmtTime(b.end_at)}`), h('span', { class: 'grow' }, b.title), badge(t('block.' + b.kind), b.kind === 'review' ? 'warn' : 'info')))))) : empty(t('cal.nothing_to_plan')),
      p.adjustments.length ? h('ul', { class: 'small muted' }, p.adjustments.map((a) => h('li', null, adjText(a)))) : null,
      p.unscheduled.length ? h('p', { class: 'err-msg' }, t('cal.unscheduled', { list: p.unscheduled.map((u) => `${u.title} (${fmtDur(u.missing_minutes)})`).join('، ') })) : null,
      p.blocks.length ? h('div', { class: 'actions' }, h('button', { class: 'btn amber', onClick: (e) => guard(async () => { const r = await POST('/planner/apply', { days }); toast(t('cal.saved_plan', { n: r.saved })); }, e.target) }, t('cal.save_plan'))) : null);
  }
  mount(card, h('header', null, h('h2', null, t('tasks.study_plan')), h('div', { class: 'chips' }, [1, 3, 7].map((n) => h('button', { class: 'chip' + (days === n ? ' on' : ''), onClick: (e) => { days = n; card.querySelectorAll('.chip').forEach((c) => c.classList.remove('on')); e.target.classList.add('on'); guard(make); } }, t('tasks.days', { n }))))),
    h('p', { class: 'small muted' }, t('tasks.study_sub')), out);
  guard(make);
  return card;
}

// ---------------------------------------------------------------------------------- habits
async function habitsTab(box) {
  const list = h('div', { class: 'grid g2' });
  async function load() {
    const { items } = await GET('/habits');
    mount(list, items.length ? items.map((hb) => habitCard(hb, load)) : h('div', { class: 'card' }, empty(t('habits.none'))));
  }
  mount(box, h('div', { class: 'row between', style: null }, h('p', { class: 'muted small' }, t('habits.sub')), h('button', { class: 'btn primary', onClick: () => habitForm(null, load) }, icon('plus', 16), t('habits.add'))), list);
  await load();
}

function habitCard(hb, reload) {
  const rate = hb.adherence && hb.adherence.rate != null ? Math.round(hb.adherence.rate * 100) : null;
  const dots = hb.week.map((d) => {
    const cls = !d.due ? 'off' : d.done === true ? 'ok' : d.done === false ? 'bad' : 'idle';
    const b = h('button', { class: 'chip', type: 'button', 'aria-label': `${fmtDate(d.date)}: ${d.due ? (d.done ? t('done') : t('habits.mark')) : '—'}`, disabled: !d.due, onClick: () => guard(async () => { await POST(`/habits/${hb.id}/log`, { date: d.date, done: d.done !== true }); reload(); }) }, d.done === true ? '✓' : fmtDate(d.date, { weekday: 'narrow' }));
    if (d.done === true) b.classList.add('on');
    return b;
  });
  return h('div', { class: 'card' }, h('div', { class: 'row between' }, h('h3', null, hb.name), h('div', { class: 'row' }, badge(t('hc.' + hb.category)), h('button', { class: 'icon-btn', 'aria-label': t('edit'), onClick: () => habitForm(hb, reload) }, icon('edit', 16)),
    h('button', { class: 'icon-btn', 'aria-label': t('delete'), onClick: async () => { if (await confirmBox(t('confirm_delete'), { danger: true })) { await guard(() => DEL(`/habits/${hb.id}`)); reload(); } } }, icon('trash', 16)))),
    h('div', { class: 'small muted' }, `${hb.preferred_time || t('habits.auto_time')} · ${fmtDur(hb.duration_min)} · ${hb.days_list.length === 7 ? t('habits.every_day') : hb.days_list.map((d) => t('wd.' + d)).join('، ')}`),
    h('div', { class: 'chips', style: null }, dots), rate !== null ? h('div', null, progress(rate, rate < 40 ? 'bad' : rate < 70 ? 'warn' : ''), h('div', { class: 'small muted' }, t('habits.adherence', { n: rate }))) : h('div', { class: 'small muted' }, t('habits.new')));
}

function habitForm(hb, reload) {
  const name = h('input', { type: 'text', value: hb ? hb.name : '', maxlength: 200, required: true });
  const cat = selectOf(['personal', 'exercise', 'reading', 'study', 'sleep', 'health'].map((c) => [c, t('hc.' + c)]), hb ? hb.category : 'personal');
  const time = h('input', { type: 'time', value: hb && hb.preferred_time ? hb.preferred_time : '' });
  const dur = h('input', { type: 'number', min: 5, max: 720, step: 5, value: hb ? hb.duration_min : 30 });
  const days = new Set(hb ? hb.days_list : [1, 2, 3, 4, 5, 6, 7]);
  const dayBtns = [6, 7, 1, 2, 3, 4, 5].map((d) => { const b = h('button', { type: 'button', class: 'chip' + (days.has(d) ? ' on' : ''), 'aria-pressed': String(days.has(d)), onClick: () => { days.has(d) ? days.delete(d) : days.add(d); b.classList.toggle('on', days.has(d)); b.setAttribute('aria-pressed', String(days.has(d))); } }, t('wd.' + d)); return b; });
  const err = h('div', { class: 'err-msg', role: 'alert' });
  const save = h('button', { class: 'btn primary' }, t('save'));
  const m = modal(hb ? t('habits.edit') : t('habits.add'), h('div', null, h('div', { class: 'form-grid' }, h('div', { class: 'full' }, field(t('f.name'), name)), field(t('f.category'), cat), field(t('habits.time'), time, t('habits.time_hint')), field(t('habits.duration'), dur), h('div', { class: 'full' }, field(t('habits.days'), h('div', { class: 'chips' }, dayBtns)))), err,
    h('div', { class: 'actions' }, h('button', { class: 'btn', onClick: () => m.close() }, t('cancel')), save)));
  save.onclick = () => guard(async () => {
    err.textContent = '';
    const body = { name: name.value, category: cat.value, days: [...days].sort(), preferred_time: time.value || null, duration_min: dur.value };
    try { if (hb) await PATCH(`/habits/${hb.id}`, body); else await POST('/habits', body); m.close(); toast(t('saved')); reload(); } catch (e) { err.textContent = errText(e) + (e.field ? ` — ${t('f.' + e.field)}` : ''); }
  }, save);
}

// ---------------------------------------------------------------------------------- weekly summary
async function weeklyTab(box) {
  const w = await GET('/habits/weekly');
  const stat = (label, value) => h('div', { class: 'card' }, h('div', { class: 'muted small' }, label), h('div', { class: 'stat' }, h('b', null, value)));
  mount(box, h('div', { class: 'grid g3', style: null }, stat(t('weekly.done'), w.tasks_done), stat(t('weekly.focus'), fmtDur(w.focus_minutes)), stat(t('weekly.open'), w.tasks_open)),
    h('div', { class: 'grid g2', style: null },
      h('div', { class: 'card' }, h('h2', null, t('weekly.habits')), w.habits.length ? w.habits.map((x) => h('div', { class: 'stack', style: null }, h('div', { class: 'row between' }, h('span', null, x.name), h('span', { class: 'muted small' }, x.rate == null ? '—' : `${x.done}/${x.planned} (${Math.round(x.rate * 100)}%)`)), x.rate == null ? null : progress(x.rate * 100, x.rate < 0.4 ? 'bad' : x.rate < 0.7 ? 'warn' : ''))) : empty(t('habits.none'))),
      h('div', { class: 'card' }, h('h2', null, t('weekly.reflection')), h('p', { class: 'muted small' }, t('weekly.reflection_sub')),
        w.pace.samples ? h('p', null, t('pace.text', { f: w.pace.factor, n: w.pace.samples })) : h('p', { class: 'muted' }, t('pace.learning', { n: 0 })),
        Object.entries(w.course_pace).length ? h('ul', { class: 'list small' }, Object.entries(w.course_pace).map(([c, p]) => h('li', null, h('b', null, c), h('span', { class: 'grow' }, `${p.factor}×`), h('span', { class: 'muted' }, t('weekly.samples', { n: p.samples }))))) : null,
        h('p', null, t('weekly.risk'), ' ', badge(t('risk.' + w.risk.level), w.risk.level === 'high' ? 'bad' : w.risk.level === 'medium' ? 'warn' : 'ok'), ` ${w.risk.score}/100`))));
}
