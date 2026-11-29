import { h, t, state, GET, POST, PATCH, DEL, mount, icon, badge, progress, empty, field, selectOf, toast, guard, confirmBox, modal, errText, fmtDate, fmtDateTime, fmtDur } from './core.js';

export async function render(root, args) {
  if (args && args[0]) return detail(root, Number(args[0]));
  return list(root);
}

// ---------------------------------------------------------------------------------- list
async function list(root) {
  const { items } = await GET('/projects');
  const create = () => {
    const name = h('input', { type: 'text', maxlength: 120, required: true }), desc = h('textarea', { maxlength: 2000 }), req = h('textarea', { maxlength: 4000 });
    const date = h('input', { type: 'date' }), time = h('input', { type: 'time', value: '23:00' }), skills = h('input', { type: 'text', maxlength: 200, placeholder: 'python, sql, react' });
    const err = h('div', { class: 'err-msg', role: 'alert' }); const save = h('button', { class: 'btn primary' }, t('create'));
    const m = modal(t('proj.new'), h('div', null, field(t('proj.name'), name), field(t('proj.desc'), desc, t('proj.desc_hint')), field(t('proj.req'), req),
      h('div', { class: 'form-grid' }, field(t('f.date'), date), field(t('f.due_time'), time)), field(t('proj.my_skills'), skills, t('proj.skills_hint')), err,
      h('div', { class: 'actions' }, h('button', { class: 'btn', onClick: () => m.close() }, t('cancel')), save)));
    save.onclick = () => guard(async () => {
      try { const r = await POST('/projects', { name: name.value, description: desc.value, requirements: req.value, deadline: `${date.value}T${time.value}`, skills: skills.value }); m.close(); location.hash = `#/projects/${r.id}`; }
      catch (e) { err.textContent = errText(e) + (e.field ? ` — ${t('f.' + e.field)}` : ''); }
    }, save);
  };
  mount(root, h('div', { class: 'row between', style: null }, h('p', { class: 'muted' }, t('proj.sub')), h('button', { class: 'btn primary', onClick: create }, icon('plus', 16), t('proj.new'))),
    items.length ? h('div', { class: 'grid g2' }, items.map((p) => h('a', { class: 'card', href: `#/projects/${p.id}`, style: null },
      h('div', { class: 'row between' }, h('h3', null, p.name), h('div', { class: 'row' }, p.pending_votes ? badge(t('proj.vote_needed'), 'warn') : null, p.deadline_at_risk ? badge(t('at_risk'), 'bad') : badge(t('days_left', { n: p.days_left })))),
      h('div', { class: 'small muted' }, t('proj.deadline') + ': ' + fmtDateTime(p.deadline)), progress(p.progress_pct, p.deadline_at_risk ? 'bad' : ''),
      h('div', { class: 'small muted' }, t('proj.progress_expected', { a: p.progress_pct, b: p.expected_pct }) + ' · ' + t('proj.members_n', { n: p.members }) + ' · ' + t('proj.tasks_n', { n: p.tasks }) + (p.late ? ' · ' + t('proj.late_n', { n: p.late }) : ''))))) : h('div', { class: 'card' }, empty(t('proj.none'))));
}

// ---------------------------------------------------------------------------------- detail
const STATUSES = ['not_started', 'in_progress', 'needs_review', 'done'];

async function detail(root, id) {
  const holder = h('div');
  mount(root, holder);
  const load = async () => { const [p, props] = await Promise.all([GET(`/projects/${id}`), GET(`/projects/${id}/proposals`)]); draw(p, props.items); };
  await load();

  function draw(p, proposals) {
    const me = state.user.id;
    const delayOf = Object.fromEntries(p.delays.map((d) => [d.task_id, d]));
    const head = h('div', { class: 'card' }, h('div', { class: 'row between' }, h('div', null, h('a', { href: '#/projects', class: 'small' }, '← ' + t('nav.projects')), h('h2', null, p.name)),
      h('div', { class: 'row' }, p.deadline_at_risk ? badge(t('at_risk'), 'bad') : badge(t('days_left', { n: p.days_left })), p.is_owner ? h('button', { class: 'btn sm danger', onClick: async () => { if (await confirmBox(t('proj.confirm_delete'), { danger: true })) { await guard(() => DEL(`/projects/${id}`)); location.hash = '#/projects'; } } }, icon('trash', 14), t('delete')) : null)),
      p.description ? h('p', { class: 'muted' }, p.description) : null,
      h('div', { class: 'small muted' }, t('proj.deadline') + ': ' + fmtDateTime(p.deadline)), progress(p.progress_pct, p.deadline_at_risk ? 'bad' : ''),
      h('div', { class: 'small muted' }, t('proj.progress_expected', { a: p.progress_pct, b: p.expected_pct })));

    const aiBar = h('div', { class: 'card' }, h('div', { class: 'row' }, icon('bot', 20), h('b', null, t('proj.ai_title')), h('span', { class: 'grow' }),
      p.is_owner ? h('button', { class: 'btn', onClick: () => splitDialog(id, p, load) }, icon('sparkle', 16), t('proj.ai_split')) : null,
      h('button', { class: 'btn', onClick: () => allocDialog(id, 'allocate', load) }, t('proj.ai_allocate')), h('button', { class: 'btn', onClick: () => allocDialog(id, 'rebalance', load) }, t('proj.ai_rebalance'))),
      h('p', { class: 'small muted' }, t('proj.ai_sub')));

    const votes = proposals.filter((x) => x.status === 'pending' || x.i_must_vote).concat(proposals.filter((x) => x.status !== 'pending' && !x.i_must_vote).slice(0, 3));
    const voteCard = proposals.length ? h('div', { class: 'card' }, h('header', null, h('h2', null, t('proj.proposals'))), votes.map((x) => proposalCard(x, load))) : null;

    const memberCard = h('div', { class: 'card' }, h('header', null, h('h2', null, t('proj.members'))),
      h('ul', { class: 'list' }, p.members.map((m) => h('li', null, h('div', { class: 'grow' }, h('b', null, m.name), ' ', m.role === 'owner' ? badge(t('proj.owner'), 'info') : null,
        h('div', { class: 'small muted' }, (m.skills.length ? m.skills.join('، ') : t('proj.no_skills')) + ' · ' + t('proj.open_done', { a: m.open_tasks, b: m.done_tasks }))),
        m.load_pct != null ? h('div', { style: null }, h('div', { class: 'small muted' }, t('proj.load')), progress(Math.min(100, m.load_pct), m.load_pct > 100 ? 'bad' : m.load_pct > 80 ? 'warn' : ''), h('span', { class: 'small' }, m.load_pct + '%')) : h('span', { class: 'small muted' }, h('span', null, icon('lock', 14)), ' ' + t('proj.private')),
        m.user_id === me ? h('button', { class: 'btn sm', onClick: () => skillsDialog(id, m, load) }, t('proj.edit_skills')) : null,
        p.is_owner && m.role !== 'owner' ? h('button', { class: 'icon-btn', 'aria-label': t('proj.remove'), onClick: async () => { if (await confirmBox(t('proj.confirm_remove', { n: m.name }), { danger: true })) { await guard(() => DEL(`/projects/${id}/members/${m.user_id}`)); load(); } } }, icon('trash', 16)) : null))),
      p.invites.length ? h('p', { class: 'small muted' }, t('proj.invited') + ': ' + p.invites.join('، ')) : null,
      p.is_owner ? inviteForm(id, load) : null, h('p', { class: 'small muted' }, icon('lock', 14), ' ' + t('proj.privacy_note')));

    const board = h('div', { class: 'card' }, h('header', null, h('h2', null, t('proj.board')), p.is_owner ? h('button', { class: 'btn sm primary', onClick: () => taskDialog(id, null, p, load) }, icon('plus', 14), t('proj.add_task')) : null),
      p.tasks.length ? h('div', { class: 'board' }, STATUSES.map((s) => { const col = p.tasks.filter((x) => x.status === s); return h('div', { class: 'col' }, h('h4', null, h('span', null, t('ps.' + s)), h('span', null, col.length)), col.map((tk) => taskCard(tk, p, delayOf[tk.id], me, load))); })) : empty(t('proj.no_tasks'), p.is_owner ? h('button', { class: 'btn primary', onClick: () => splitDialog(id, p, load) }, t('proj.ai_split')) : null));
    mount(holder, h('div', { class: 'stack' }, head, aiBar, voteCard, h('div', { class: 'grid g2', style: null }, memberCard, delayCard(p, delayOf)), board));
  }
}

function delayCard(p, delayOf) {
  const titles = Object.fromEntries(p.tasks.map((x) => [x.id, x.title]));
  return h('div', { class: 'card' }, h('header', null, h('h2', null, t('proj.delays'))),
    p.delays.length ? h('ul', { class: 'list small' }, p.delays.map((d) => h('li', null, h('div', { class: 'grow' }, h('b', null, titles[d.task_id] || '?'), h('div', { class: 'muted' }, d.codes.map((c) => t('delay.' + c)).join('، ') + (d.via.length ? ' (' + d.via.map((v) => titles[v]).join('، ') + ')' : '')))))) : h('p', { class: 'muted' }, icon('check', 16), ' ' + t('proj.no_delays')),
    p.deadline_at_risk ? h('p', { class: 'err-msg' }, t('proj.deadline_risk')) : null);
}

function taskCard(tk, p, delay, me, reload) {
  const canStatus = tk.assignee_id === me || p.is_owner;
  const sel = canStatus ? selectOf(STATUSES.map((s) => [s, t('ps.' + s)]), tk.status, { 'aria-label': t('status') }) : null;
  if (sel) sel.onchange = () => guard(async () => {
    let body = { status: sel.value };
    if (sel.value === 'done') { const v = prompt(t('tasks.actual_label') + ` (${t('tasks.actual_hint')})`, tk.est_minutes); if (v) body.actual_minutes = v; }
    await POST(`/project-tasks/${tk.id}/status`, body); reload();
  });
  const late = delay && delay.codes.includes('OVERDUE');
  return h('div', { class: 'tcard' + (late ? ' late' : '') }, h('b', null, tk.title), h('div', { class: 'small muted' }, [tk.phase, fmtDur(tk.est_minutes), tk.due_at ? fmtDateTime(tk.due_at) : null].filter(Boolean).join(' · ')),
    h('div', { class: 'small' }, tk.assignee_name ? '👤 ' + tk.assignee_name : badge(t('proj.unassigned'), 'warn')),
    delay ? h('div', { class: 'chips', style: null }, delay.codes.map((c) => badge(t('delay.' + c), c === 'OVERDUE' ? 'bad' : 'warn'))) : null,
    sel, p.is_owner ? h('button', { class: 'btn sm ghost', onClick: () => taskDialog(p.id, tk, p, reload) }, icon('edit', 14), t('edit')) : null);
}

function inviteForm(id, reload) {
  const email = h('input', { type: 'email', placeholder: 'name@example.com', dir: 'ltr' }), skills = h('input', { type: 'text', placeholder: t('proj.skills_ph') });
  return h('div', { class: 'stack', style: null }, h('b', { class: 'small' }, t('proj.invite')), h('div', { class: 'row' }, h('div', { class: 'grow' }, email), h('div', { class: 'grow' }, skills),
    h('button', { class: 'btn primary', onClick: (e) => guard(async () => { const r = await POST(`/projects/${id}/members`, { email: email.value, skills: skills.value }); toast(r.invited ? t('proj.invited_toast') : t('proj.added_toast')); reload(); }, e.target) }, t('proj.add'))));
}

function skillsDialog(id, m, reload) {
  const sk = h('input', { type: 'text', value: m.skills.join(', '), maxlength: 200 });
  const md = modal(t('proj.edit_skills'), h('div', null, field(t('proj.my_skills'), sk, t('proj.skills_hint')), h('div', { class: 'actions' }, h('button', { class: 'btn primary', onClick: () => guard(async () => { await PATCH(`/projects/${id}/members/me`, { skills: sk.value }); md.close(); reload(); }) }, t('save')))));
}

function taskDialog(pid, tk, p, reload) {
  const title = h('input', { type: 'text', value: tk ? tk.title : '', maxlength: 200 }), phase = h('input', { type: 'text', value: tk ? tk.phase : '', maxlength: 60 });
  const est = h('input', { type: 'number', min: 15, max: 2400, step: 15, value: tk ? tk.est_minutes : 120 });
  const date = h('input', { type: 'date', value: tk && tk.due_at ? tk.due_at.slice(0, 10) : '' }), time = h('input', { type: 'time', value: tk && tk.due_at ? tk.due_at.slice(11, 16) : '23:00' });
  const prio = selectOf([[1, t('prio.1')], [2, t('prio.2')], [3, t('prio.3')]], tk ? tk.priority : 2);
  const who = selectOf([['', t('proj.unassigned')], ...p.members.map((m) => [m.user_id, m.name])], tk ? tk.assignee_id || '' : '');
  const err = h('div', { class: 'err-msg', role: 'alert' });
  const md = modal(tk ? t('edit_task') : t('proj.add_task'), h('div', null, h('div', { class: 'form-grid' }, h('div', { class: 'full' }, field(t('f.title'), title)), field(t('proj.phase'), phase), field(t('f.est'), est), field(t('f.due_date'), date), field(t('f.due_time'), time), field(t('f.priority'), prio), tk ? field(t('proj.assignee'), who, t('proj.assign_hint')) : null), err,
    h('div', { class: 'actions' }, h('button', { class: 'btn', onClick: () => md.close() }, t('cancel')), h('button', { class: 'btn primary', onClick: (e) => guard(async () => {
      const body = { title: title.value, phase: phase.value, est_minutes: est.value, priority: prio.value, due_at: date.value ? `${date.value}T${time.value}` : null };
      try { if (tk) { await PATCH(`/project-tasks/${tk.id}`, body); if (String(who.value) !== String(tk.assignee_id || '')) await POST(`/project-tasks/${tk.id}/assign`, { user_id: who.value || null }); } else await POST(`/projects/${pid}/tasks`, body); md.close(); reload(); }
      catch (ex) { err.textContent = errText(ex); }
    }, e.target) }, t('save')))));
}

async function splitDialog(id, p, reload) {
  const s = await guard(() => GET(`/projects/${id}/ai/split`)); if (!s) return;
  const md = modal(t('proj.split_title'), h('div', null, h('p', { class: 'muted small' }, t('proj.split_sub', { type: t('ptype.' + s.type) })), s.tight_deadline ? h('p', { class: 'err-msg' }, t('proj.tight')) : null,
    p.tasks.length ? h('p', { class: 'small' }, t('proj.split_replace')) : null,
    h('div', { class: 'table-wrap' }, h('table', null, h('thead', null, h('tr', null, [t('proj.phase'), t('f.title'), t('f.est'), t('proj.after'), t('f.due_date')].map((x) => h('th', null, x)))),
      h('tbody', null, s.tasks.map((x) => h('tr', null, h('td', null, x.phase), h('td', null, h('b', null, `${x.idx + 1}. ${x.title}`)), h('td', null, fmtDur(x.est_minutes)), h('td', null, x.depends_on.map((d) => d + 1).join(', ') || '—'), h('td', null, fmtDate(x.due_at))))))),
    h('div', { class: 'actions' }, h('button', { class: 'btn', onClick: () => md.close() }, t('cancel')), h('button', { class: 'btn amber', onClick: (e) => guard(async () => { await POST(`/projects/${id}/ai/split`); md.close(); toast(t('proj.split_done')); reload(); }, e.target) }, t('proj.apply_split')))), { wide: true });
}

async function allocDialog(id, mode, reload) {
  const r = await guard(() => GET(`/projects/${id}/ai/allocate?mode=${mode}`)); if (!r) return;
  const md = modal(t(mode === 'allocate' ? 'proj.ai_allocate' : 'proj.ai_rebalance'), h('div', null, r.changes.length ? [h('p', { class: 'muted small' }, t('proj.alloc_sub')),
    h('ul', { class: 'list' }, r.changes.map((c) => h('li', null, h('b', { class: 'grow' }, c.title), h('span', { class: 'muted' }, c.from_name ? `${c.from_name} → ` : ''), badge(c.to_name || '?', 'info'))))] : empty(t('proj.alloc_none')),
    h('div', { class: 'actions' }, h('button', { class: 'btn', onClick: () => md.close() }, t('cancel')), r.changes.length ? h('button', { class: 'btn amber', onClick: (e) => guard(async () => { await POST(`/projects/${id}/ai/allocate`, { mode }); md.close(); toast(t('proj.proposal_sent')); reload(); }, e.target) }, t('proj.send_proposal')) : null)));
}

function proposalCard(x, reload) {
  const reason = h('input', { type: 'text', placeholder: t('proj.reason_ph'), maxlength: 300 });
  const vote = (approve) => (e) => guard(async () => { await POST(`/proposals/${x.id}/vote`, { approve, reason: reason.value }); toast(t('proj.voted')); reload(); }, e.target);
  return h('div', { class: 'proposal' + (x.status !== 'pending' ? ' done' : '') }, h('h4', null, icon('team', 18), t('proj.round', { n: x.round }), ' ', badge(t('pst.' + x.status), x.status === 'approved' ? 'ok' : x.status === 'pending' ? 'warn' : 'bad')),
    h('div', { class: 'pv' }, x.changes.map((c) => h('div', null, `${c.title}: ${c.from_name || t('proj.unassigned')} → ${c.to_name || t('proj.unassigned')}`))),
    h('div', { class: 'chips' }, x.required.map((r) => badge(`${r.name}: ${r.vote === null ? t('proj.waiting') : r.vote ? t('proj.yes') : t('proj.no')}`, r.vote === true ? 'ok' : r.vote === false ? 'bad' : ''))),
    x.required.filter((r) => r.reason).map((r) => h('div', { class: 'small muted' }, `${r.name}: “${r.reason}”`)),
    x.i_must_vote ? h('div', { class: 'stack' }, reason, h('div', { class: 'row' }, h('button', { class: 'btn primary', onClick: vote(true) }, icon('check', 16), t('proj.approve')), h('button', { class: 'btn danger', onClick: vote(false) }, icon('x', 16), t('proj.reject')))) : null,
    x.status === 'escalated' ? h('p', { class: 'small' }, t('proj.escalated')) : null);
}
