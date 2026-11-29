import { h, t, state, GET, POST, PATCH, DEL, mount, icon, badge, empty, field, selectOf, toast, guard, confirmBox, modal, errText,
  ymd, parseD, parseDT, fmtDT, addDays, sameDay, weekStart, fmtDate, fmtTime, fmtDateTime, fmtDur, minutesOf, pad, KIND_CLASS } from './core.js';

const START_H = 7, END_H = 23, PX = 0.8; // 48px per hour
const KINDS = ['lecture', 'section', 'lab', 'quiz', 'exam', 'assignment', 'personal', 'other'];
let view = 'week', anchor = new Date(), preview = null;

export async function render(root) {
  const body = h('div');
  mount(root, body);
  await load();

  async function load() {
    const start = view === 'week' ? weekStart(anchor) : new Date(anchor.getFullYear(), anchor.getMonth(), anchor.getDate());
    const days = view === 'week' ? 7 : 1;
    const [cal, pv] = await Promise.all([GET(`/calendar?start=${ymd(start)}&days=${days}`), preview ? GET(`/planner?start=${ymd(start)}&days=${days}`) : Promise.resolve(null)]);
    if (pv) preview = pv;
    draw(cal, start, days);
  }

  function draw(cal, start, days) {
    const title = days === 1 ? fmtDate(start, { weekday: 'long', day: 'numeric', month: 'long' }) : `${fmtDate(start, { day: 'numeric', month: 'short' })} – ${fmtDate(addDays(start, 6), { day: 'numeric', month: 'short' })}`;
    const nav = (n) => () => { anchor = addDays(anchor, n * days); preview = null; load(); };
    const tools = h('div', { class: 'cal-tools' },
      h('button', { class: 'btn sm', onClick: nav(-1), 'aria-label': t('prev') }, icon('chev', 16)), h('button', { class: 'btn sm', onClick: () => { anchor = new Date(); load(); } }, t('today')),
      h('button', { class: 'btn sm', onClick: nav(1), 'aria-label': t('next') }, icon('chev', 16)), h('b', { class: 'grow' }, title),
      h('div', { class: 'chips' }, ['day', 'week'].map((v) => h('button', { class: 'chip' + (view === v ? ' on' : ''), onClick: () => { view = v; load(); } }, t('cal.' + v)))),
      h('button', { class: 'btn primary', onClick: () => eventForm(null, { date: ymd(anchor) }, load) }, icon('plus', 16), t('cal.add_event')));

    const conflictKeys = new Set(cal.conflicts.flatMap((c) => [c.a, c.b]));
    const cols = [];
    const heads = [h('div', null)];
    for (let i = 0; i < days; i++) {
      const d = addDays(start, i), key = ymd(d);
      heads.push(h('div', { class: sameDay(d, new Date()) ? 'today' : '' }, fmtDate(d, days === 1 ? { weekday: 'long' } : { weekday: 'short', day: 'numeric' })));
      const col = h('div', { class: 'cal-col' + (sameDay(d, new Date()) ? ' today' : ''), dataset: { date: key } });
      col.style.height = (END_H - START_H) * 60 * PX + 'px';
      for (let hr = 1; hr < END_H - START_H; hr++) { const l = h('div', { class: 'cal-line' }); l.style.top = hr * 60 * PX + 'px'; col.append(l); }
      col.addEventListener('dblclick', (e) => { if (e.target !== col && !e.target.classList.contains('cal-line')) return; const y = e.offsetY / PX + START_H * 60; eventForm(null, { date: key, time: `${pad(Math.floor(y / 60))}:${y % 60 < 30 ? '00' : '30'}` }, load); });
      const items = [];
      cal.occurrences.filter((o) => o.date === key).forEach((o) => items.push({ s: minutesOf(o.start_at), e: minutesOf(o.end_at), cls: `${KIND_CLASS[o.kind]}${o.cancelled ? ' cancelled' : ''}${conflictKeys.has(o.key) ? ' conflict' : ''}`, title: o.title, sub: `${fmtTime(o.start_at)}–${fmtTime(o.end_at)}${o.location ? ' · ' + o.location : ''}`, click: () => eventDetails(o, load) }));
      cal.blocks.filter((b) => b.date === key).forEach((b) => items.push({ s: minutesOf(b.start_at), e: minutesOf(b.end_at), cls: 'block' + (b.kind === 'habit' ? ' habit' : '') + (b.done ? ' cancelled' : ''), title: b.title, sub: `${fmtTime(b.start_at)} · ${t('block.' + b.kind)}`, click: () => blockDetails(b, load) }));
      if (preview && preview.blocks) preview.blocks.filter((b) => b.date === key).forEach((b) => items.push({ s: minutesOf(b.start_at), e: minutesOf(b.end_at), cls: 'preview', title: b.title, sub: `${fmtTime(b.start_at)} · ${t('block.' + b.kind)}`, click: () => toast(reasonText(b), 'ok') }));
      cal.deadlines.filter((x) => x.due_at.slice(0, 10) === key && x.status !== 'done').forEach((x) => items.push({ s: minutesOf(x.due_at) - 20, e: minutesOf(x.due_at), cls: 'k-assignment', title: '⏰ ' + x.title, sub: fmtTime(x.due_at), click: () => { location.hash = x.ref_type === 'task' ? '#/tasks' : '#/projects'; } }));
      layout(items).forEach((it) => {
        const top = Math.max(0, (it.s - START_H * 60) * PX), height = Math.max(22, (Math.min(it.e, END_H * 60) - Math.max(it.s, START_H * 60)) * PX - 1);
        const el = h('button', { class: `cal-ev ${it.cls}`, type: 'button', onClick: it.click }, h('b', null, it.title), h('span', null, it.sub));
        el.style.top = top + 'px'; el.style.height = height + 'px';
        el.style.insetInlineStart = (it.lane / it.lanes) * 100 + '%'; el.style.width = (100 / it.lanes) - 1 + '%';
        col.append(el);
      });
      if (sameDay(d, new Date())) { const now = new Date(), m = now.getHours() * 60 + now.getMinutes(); if (m >= START_H * 60 && m <= END_H * 60) { const nl = h('div', { class: 'cal-now' }); nl.style.top = (m - START_H * 60) * PX + 'px'; col.append(nl); } }
      cols.push(col);
    }
    const hours = h('div', { class: 'cal-hours' });
    hours.style.height = (END_H - START_H) * 60 * PX + 'px';
    for (let hr = START_H + 1; hr < END_H; hr++) { const s = h('span', null, fmtTime(new Date(2000, 0, 1, hr, 0))); s.style.top = (hr - START_H) * 60 * PX + 'px'; hours.append(s); }
    const grid = `56px repeat(${days}, minmax(${days === 1 ? 0 : 90}px, 1fr))`;
    const head = h('div', { class: 'cal-head' }, heads); head.style.gridTemplateColumns = grid;
    const cbody = h('div', { class: 'cal-body' }, hours, cols); cbody.style.gridTemplateColumns = grid;
    const wrap = h('div', { class: 'table-wrap' }, h('div', { class: 'cal', style: null }, head, cbody));

    const legend = h('div', { class: 'legend' }, KINDS.slice(0, 6).map((k) => h('span', { class: KIND_CLASS[k] }, h('i', { class: 'kdot', style: null }), t('kind.' + k))), h('span', null, '▨ ' + t('cal.planned')), h('span', null, '◌ ' + t('cal.preview')), h('span', null, '▢ ' + t('cal.conflict')));
    const confPanel = cal.conflicts.length ? h('div', { class: 'card', style: null }, h('header', null, h('h2', null, icon('warn', 18), ' ' + t('cal.conflicts', { n: cal.conflicts.length }))),
      h('ul', { class: 'list' }, cal.conflicts.map((c) => h('li', null, h('b', null, fmtDate(c.date)), h('span', { class: 'grow' }, `${c.a_title} ⟷ ${c.b_title}`), badge(fmtDur(c.minutes), 'bad'))))) : null;
    const planBar = h('div', { class: 'card', style: null }, h('div', { class: 'row between' },
      h('div', null, h('b', null, t('cal.plan_title')), h('div', { class: 'small muted' }, t('cal.plan_sub'))),
      h('div', { class: 'row' }, preview ? [h('button', { class: 'btn amber', onClick: async (e) => { await guard(async () => { const r = await POST('/planner/apply', { start: ymd(start), days }); toast(t('cal.saved_plan', { n: r.saved })); preview = null; load(); }, e.target); } }, t('cal.save_plan')),
        h('button', { class: 'btn', onClick: () => { preview = null; load(); } }, t('cal.hide_preview'))] : h('button', { class: 'btn primary', onClick: async (e) => { await guard(async () => { preview = await GET(`/planner?start=${ymd(start)}&days=${days}`); load(); }, e.target); } }, icon('sparkle', 16), t('cal.make_plan')))),
      preview && preview.adjustments && preview.adjustments.length ? h('ul', { class: 'small muted' }, preview.adjustments.map((a) => h('li', null, adjText(a)))) : null,
      preview && preview.unscheduled && preview.unscheduled.length ? h('p', { class: 'err-msg' }, t('cal.unscheduled', { list: preview.unscheduled.map((u) => `${u.title} (${fmtDur(u.missing_minutes)})`).join('، ') })) : null,
      preview && preview.blocks && !preview.blocks.length ? h('p', { class: 'muted small' }, t('cal.nothing_to_plan')) : null);
    mount(body, tools, wrap, legend, h('p', { class: 'small muted' }, t('cal.hint')), confPanel, planBar);
  }
}

function layout(items) {
  items.sort((a, b) => a.s - b.s || b.e - a.e);
  const lanesEnd = []; const groupOf = [];
  items.forEach((it) => { let lane = lanesEnd.findIndex((e) => e <= it.s); if (lane === -1) { lane = lanesEnd.length; lanesEnd.push(it.e); } else lanesEnd[lane] = it.e; it.lane = lane; });
  // lanes = max concurrent in the cluster
  items.forEach((it) => { it.lanes = Math.max(1, ...items.filter((o) => o.s < it.e && o.e > it.s).map((o) => o.lane + 1)); });
  return items;
}

export function adjText(a) {
  const k = { HABIT_SHORTENED_FOR_EXAM: 'adj.exam', HABIT_SHORTENED_NO_SLOT: 'adj.slot', HABIT_MOVED: 'adj.moved', HABIT_SKIPPED_NO_SLOT: 'adj.skipped' }[a.code];
  return k ? t(k, { habit: a.habit, minutes: a.minutes ?? '', date: a.date, from: a.from ?? '', to: a.to ?? '' }) : a.code;
}
function reasonText(b) { const c = b.reason && b.reason.code; return c ? t('reason.' + c) : b.title; }

function blockDetails(b, reload) {
  const m = modal(b.title, h('div', { class: 'stack' }, h('p', null, fmtDateTime(b.start_at), ' – ', fmtTime(b.end_at)), badge(t('block.' + b.kind), 'info'),
    h('div', { class: 'actions' }, h('button', { class: 'btn', onClick: async (e) => { await guard(() => POST(`/blocks/${b.id}/done`, { done: !b.done })); m.close(); reload(); } }, b.done ? t('cal.undo_done') : t('cal.mark_done')))));
}

function eventDetails(o, reload) {
  const m = modal(o.title, h('div', { class: 'stack' },
    h('div', { class: 'row' }, badge(t('kind.' + o.kind)), o.course_code ? badge(o.course_code, 'info') : null, o.recurring ? badge(t('cal.weekly')) : null, o.cancelled ? badge(t('cal.cancelled'), 'bad') : null),
    h('p', null, fmtDateTime(o.start_at), ' – ', fmtTime(o.end_at), o.location ? ' · ' + o.location : ''),
    h('div', { class: 'actions' },
      h('button', { class: 'btn', onClick: async () => { const { items } = await GET('/events'); const ev = items.find((x) => x.id === o.event_id); m.close(); if (ev) eventForm(ev, {}, reload); } }, icon('edit', 14), t('edit')),
      o.cancelled ? h('button', { class: 'btn', onClick: async (e) => { await guard(() => POST(`/events/${o.event_id}/restore`, { date: o.date })); m.close(); reload(); } }, t('cal.restore'))
        : h('button', { class: 'btn', onClick: async () => { if (await confirmBox(t('cal.confirm_cancel'), { danger: true })) { await guard(() => POST(`/events/${o.event_id}/cancel`, { date: o.date })); m.close(); toast(t('cal.cancel_done')); reload(); } } }, t('cal.cancel_one')),
      h('button', { class: 'btn danger', onClick: async () => { if (await confirmBox(o.recurring ? t('cal.confirm_delete_series') : t('confirm_delete'), { danger: true })) { await guard(() => DEL(`/events/${o.event_id}`)); m.close(); reload(); } } }, icon('trash', 14), o.recurring ? t('cal.delete_series') : t('delete')))));
}

function eventForm(ev, pre, reload) {
  const kind = selectOf(KINDS.map((k) => [k, t('kind.' + k)]), ev ? ev.kind : 'lecture');
  const title = h('input', { type: 'text', value: ev ? ev.title : '', maxlength: 200, required: true });
  const course = h('input', { type: 'text', value: ev ? ev.course_code || '' : '', maxlength: 10, dir: 'ltr', placeholder: 'CSC222' });
  const date = h('input', { type: 'date', value: ev ? ev.start_at.slice(0, 10) : pre.date || ymd(new Date()) });
  const st = h('input', { type: 'time', value: ev ? ev.start_at.slice(11, 16) : pre.time || '09:00' });
  const en = h('input', { type: 'time', value: ev ? ev.end_at.slice(11, 16) : pre.time ? `${pad(Math.min(23, +pre.time.slice(0, 2) + 1))}:${pre.time.slice(3)}` : '10:00' });
  const rep = selectOf([['none', t('cal.once')], ['weekly', t('cal.weekly')]], ev ? ev.repeat : 'none');
  const until = h('input', { type: 'date', value: ev ? ev.repeat_until || '' : '' });
  const loc = h('input', { type: 'text', value: ev ? ev.location || '' : '', maxlength: 200 });
  const err = h('div', { class: 'err-msg', role: 'alert' });
  const save = h('button', { class: 'btn primary' }, t('save'));
  const m = modal(ev ? t('cal.edit_event') : t('cal.add_event'), h('div', null,
    h('div', { class: 'form-grid' }, field(t('f.kind'), kind), field(t('f.title'), title), field(t('adv.course'), course), field(t('f.date'), date), field(t('f.start'), st), field(t('f.end'), en), field(t('cal.repeat'), rep), field(t('cal.repeat_until'), until), h('div', { class: 'full' }, field(t('f.location'), loc))), err,
    h('div', { class: 'actions' }, h('button', { class: 'btn', onClick: () => m.close() }, t('cancel')), save)));
  save.onclick = () => guard(async () => {
    err.textContent = '';
    const body = { kind: kind.value, title: title.value, course_code: course.value.trim().toUpperCase() || null, start_at: `${date.value}T${st.value}`, end_at: `${date.value}T${en.value}`, repeat: rep.value, repeat_until: until.value || null, location: loc.value || null };
    try {
      const r = ev ? await PATCH(`/events/${ev.id}`, body) : await POST('/events', body);
      m.close(); toast(t('saved'));
      if (r.conflicts && r.conflicts.length) toast(t('cal.new_conflict', { a: r.conflicts[0].a_title, b: r.conflicts[0].b_title }), 'err');
      reload();
    } catch (e) { err.textContent = errText(e) + (e.field ? ` — ${t('f.' + e.field)}` : ''); }
  }, save);
}
