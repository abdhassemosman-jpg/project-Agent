import { h, t, GET, POST, mount, icon, badge, progress, empty, fmtDate, fmtTime, fmtDateTime, fmtDur, state, toast, errText, guard, KIND_CLASS, PATCH } from './core.js';

export async function render(root) {
  const d = await GET('/dashboard');
  const refresh = () => render(root).then(() => {});
  const draw = async () => { const fresh = await GET('/dashboard'); view(fresh); };

  const quick = h('input', { type: 'text', placeholder: t('dash.quick_ph'), 'aria-label': t('dash.quick'), maxlength: 1000 });
  const ask = (text) => { if (!text.trim()) return; sessionStorage.setItem('sl_prefill', text); location.hash = '#/assistant'; };

  function view(d) {
    const risk = d.risk, lvlName = t('risk.' + risk.level);
    const todayItems = [
      ...d.today_events.map((e) => ({ at: e.start_at, node: h('div', { class: 'ev event ' + (KIND_CLASS[e.kind] || '') }, h('b', null, `${fmtTime(e.start_at)}–${fmtTime(e.end_at)}`), ' ', e.title, ' ', badge(t('kind.' + e.kind)), e.location ? h('span', { class: 'small muted' }, ' · ' + e.location) : null) })),
      ...d.today_plan.map((b) => ({ at: b.start_at, node: h('div', { class: 'ev' }, h('b', null, `${fmtTime(b.start_at)}–${fmtTime(b.end_at)}`), ' ', b.title, ' ', badge(t('block.' + b.kind), 'info')) })),
    ].sort((a, b) => a.at.localeCompare(b.at));
    const habitRows = d.habits_today.map((x) => h('li', null,
      h('input', { type: 'checkbox', checked: x.done, 'aria-label': x.name, onChange: async (e) => { await guard(() => POST(`/habits/${x.id}/log`, { done: e.target.checked })); } }),
      h('span', { class: 'grow' }, x.name), h('span', { class: 'small muted' }, (x.preferred_time || '') + ' · ' + fmtDur(x.duration_min))));
    mount(root,
      d.counts.pending_proposals ? h('a', { class: 'card', href: '#/assistant', style: null }, h('div', { class: 'row' }, h('span', { class: 'badge warn' }, d.counts.pending_proposals), h('b', null, t('dash.pending')), h('span', { class: 'grow' }), h('span', { class: 'muted' }, t('review')))) : null,
      h('div', { class: 'card', style: null }, h('div', { class: 'row' }, icon('bot', 20), quick,
        h('button', { class: 'btn primary', onClick: () => ask(quick.value) }, icon('send', 16), t('ask')))),
      h('div', { class: 'grid dash', style: null },
        h('section', { class: 'card s7' }, h('header', null, h('h2', null, t('dash.today')), h('span', { class: 'muted small' }, fmtDate(d.now.slice(0, 10), { weekday: 'long', day: 'numeric', month: 'long' }))),
          todayItems.length ? h('div', { class: 'timeline' }, todayItems.map((x) => x.node)) : empty(t('dash.nothing_today')),
          d.plan_adjustments.length ? h('p', { class: 'small muted' }, t('dash.habit_adjusted', { n: d.plan_adjustments.length })) : null),
        h('section', { class: 'card s5' }, h('header', null, h('h2', null, t('dash.risk'))),
          h('div', { class: 'risk-meter' }, h('div', { class: 'score lvl-' + risk.level }, risk.score), h('div', { class: 'grow' }, h('b', { class: 'lvl-' + risk.level }, lvlName), progress(risk.score, risk.level === 'high' ? 'bad' : risk.level === 'medium' ? 'warn' : ''))),
          risk.factor_texts.length ? h('ul', { class: 'list small' }, risk.factor_texts.map((x) => h('li', null, icon('warn', 16), x))) : h('p', { class: 'muted small' }, t('risk.none')),
          risk.suggestion_texts.length ? h('div', null, h('b', { class: 'small' }, t('risk.suggest')), h('ul', { class: 'list small' }, risk.suggestion_texts.map((x) => h('li', null, icon('check', 16), x)))) : null,
          risk.level !== 'low' ? h('button', { class: 'btn amber sm', onClick: () => ask(state.lang === 'ar' ? 'هل أنا في خطر؟' : 'Am I at risk?') }, t('dash.ask_risk')) : null),
        h('section', { class: 'card s6' }, h('header', null, h('h2', null, t('dash.priorities')), h('a', { href: '#/tasks' }, t('all'))),
          d.priorities.length ? d.priorities.map((p) => h('div', { class: 'task' }, h('span', { class: 'prio p' + p.priority, title: t('prio.' + p.priority) }),
            h('div', null, h('div', { class: 'title' }, p.title), h('div', { class: 'small muted' }, (p.due_at ? fmtDateTime(p.due_at) : t('no_deadline')) + ' · ' + fmtDur(p.est) + (p.project_name ? ' · ' + p.project_name : ''))),
            p.ref_type === 'task' ? h('button', { class: 'btn sm', onClick: async () => { await guard(() => POST(`/tasks/${p.ref_id}/status`, { status: 'doing' })); toast(t('started')); draw(); } }, icon('play', 14), t('start')) : h('a', { class: 'btn sm', href: '#/projects' }, t('open'))))
            : empty(t('dash.no_tasks'), h('a', { class: 'btn', href: '#/tasks' }, t('add_task')))),
        h('section', { class: 'card s6' }, h('header', null, h('h2', null, t('dash.upcoming'))),
          d.upcoming.length ? h('ul', { class: 'list' }, d.upcoming.map((u) => h('li', null, badge(u.kind === 'task' ? t('task') : t('kind.' + u.kind), u.kind === 'exam' ? 'bad' : u.kind === 'quiz' ? 'warn' : ''), h('span', { class: 'grow' }, u.title), h('span', { class: 'small muted nowrap' }, fmtDateTime(u.at))))) : empty(t('dash.no_upcoming'))),
        h('section', { class: 'card s4' }, h('header', null, h('h2', null, t('dash.habits')), h('a', { href: '#/tasks' }, t('all'))),
          habitRows.length ? h('ul', { class: 'list' }, habitRows) : empty(t('dash.no_habits'))),
        h('section', { class: 'card s4' }, h('header', null, h('h2', null, t('nav.advisor')), h('a', { href: '#/advisor' }, t('open'))),
          d.academic ? h('div', { class: 'stack' }, h('div', { class: 'stat' }, h('b', null, d.academic.cgpa == null ? '—' : d.academic.cgpa.toFixed(2)), h('span', { class: 'muted' }, t('cgpa'))),
            progress(d.academic.progress_pct), h('div', { class: 'small muted' }, t('dash.credits', { a: d.academic.passed_credits, b: d.academic.total_hours }) + ' · ' + t('level') + ' ' + d.academic.level),
            d.academic.on_probation ? badge(t('probation'), 'bad') : null)
            : empty(t('dash.no_academic'), h('a', { class: 'btn', href: '#/advisor' }, t('setup')))),
        h('section', { class: 'card s4' }, h('header', null, h('h2', null, t('nav.projects')), h('a', { href: '#/projects' }, t('all'))),
          d.projects.length ? d.projects.map((p) => h('a', { href: `#/projects/${p.id}`, class: 'stack', style: null },
            h('div', { class: 'row between' }, h('b', null, p.name), p.deadline_at_risk ? badge(t('at_risk'), 'bad') : badge(t('days_left', { n: p.days_left }))), progress(p.progress_pct, p.deadline_at_risk ? 'bad' : ''))) : empty(t('dash.no_projects'))),
        h('section', { class: 'card s12' }, h('div', { class: 'row' }, icon('brain', 20), h('b', null, t('pace.title')),
          h('span', { class: 'muted' }, d.pace.samples >= 3 ? t('pace.text', { f: d.pace.factor, n: d.pace.samples }) : t('pace.learning', { n: d.pace.samples }))))));
  }
  view(d);
}
