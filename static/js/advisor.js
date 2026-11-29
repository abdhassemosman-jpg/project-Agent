import { h, t, GET, POST, PUT, DEL, mount, icon, badge, progress, empty, field, selectOf, toast, guard, confirmBox, state, errText, modal } from './core.js';

const LETTERS = ['A+', 'A', 'A-', 'B+', 'B', 'B-', 'C+', 'C', 'C-', 'D+', 'D', 'D-'];
let tab = 'overview';

export async function render(root) {
  const [ov, cat] = await Promise.all([GET('/academic/overview'), GET('/academic/catalog')]);
  const body = h('div');
  const tabs = ['overview', 'courses', 'plan', 'check'];
  const reload = () => render(root).then(() => {});
  const redraw = async () => { const fresh = await GET('/academic/overview'); draw(fresh); };

  function draw(ov) {
    const bar = h('div', { class: 'tabs', role: 'tablist' }, tabs.map((k) => h('button', { role: 'tab', 'aria-selected': String(tab === k), onClick: () => { tab = k; draw(ov); } }, t('adv.tab.' + k))));
    const content = { overview: () => overview(ov, cat, redraw), courses: () => courses(ov, cat, redraw), plan: () => plan(ov, cat), check: () => check(ov, cat) }[tab]();
    mount(body, bar, ov.ready || tab === 'overview' ? content : h('div', { class: 'card' }, empty(t('adv.need_profile'), h('button', { class: 'btn primary', onClick: () => { tab = 'overview'; draw(ov); } }, t('setup')))));
  }
  draw(ov);
  mount(root, body);
}

function regulationNote(ov) {
  return h('div', { class: 'disclaimer' }, ov.disclaimer, ' ', h('span', { class: 'small' }, t('adv.source', { s: ov.regulation.source || '—', d: ov.regulation.updated_at || '—' })));
}

function profileForm(ov, cat, done) {
  const prog = selectOf([['', t('choose')], ...cat.programs.map((p) => [p.code, `${p.name} (${p.code})`])], ov.profile.program_code || '');
  const uid = h('input', { type: 'text', value: ov.profile.university_id || '', maxlength: 30, dir: 'ltr' });
  return h('div', null, field(t('adv.program'), prog), field(t('adv.univ_id'), uid),
    h('div', { class: 'actions' }, h('button', { class: 'btn primary', onClick: async (e) => { await guard(async () => { await PUT('/academic/profile', { program_code: prog.value || null, university_id: uid.value }); toast(t('saved')); done(); }, e.target); } }, t('save'))));
}

function overview(ov, cat, redraw) {
  if (!ov.ready) return h('div', { class: 'stack' }, h('div', { class: 'card' }, h('h2', null, t('adv.setup_title')), h('p', { class: 'muted' }, t('adv.setup_sub')), profileForm(ov, cat, redraw)), regulationNote(ov));
  const s = ov.standing;
  const stat = (label, value, sub) => h('div', { class: 'card' }, h('div', { class: 'muted small' }, label), h('div', { class: 'stat' }, h('b', null, value)), sub ? h('div', { class: 'small muted' }, sub) : null);
  return h('div', { class: 'stack' },
    h('div', { class: 'grid g3', style: null },
      stat(t('cgpa'), s.cgpa == null ? '—' : s.cgpa.toFixed(2), s.on_probation ? t('probation') : null),
      stat(t('adv.passed'), `\u2066${s.passed_credits} / ${ov.program.total_hours}\u2069`, t('adv.remaining_h', { n: s.remaining_credits })),
      stat(t('level'), s.level, s.designation + ' · ' + t('adv.max_load', { n: s.max_credits }))),
    h('div', { class: 'card' }, h('div', { class: 'row between' }, h('b', null, ov.program.name), h('button', { class: 'btn sm', onClick: () => openProfile(ov, cat, redraw) }, icon('edit', 14), t('edit'))),
      progress(s.progress_pct, ''), h('div', { class: 'small muted' }, t('adv.progress', { n: s.progress_pct })),
      s.dismissed ? h('p', { class: 'err-msg' }, t('adv.dismissed')) : null,
      ov.prerequisite_gaps.length ? h('p', { class: 'small muted' }, t('adv.gaps', { n: ov.prerequisite_gaps.length })) : null),
    h('div', { class: 'card' }, h('header', null, h('h2', null, t('adv.plan_map')), legend()),
      h('div', { class: 'plan-terms' }, ov.terms.map((term) => h('div', { class: 'term' }, h('h4', null, h('span', null, t('adv.term', { l: term.level, s: term.semester })), h('span', null, term.credits + ' ' + t('h'))),
        term.slots.map((c) => h('div', { class: 'cc ' + c.state, title: c.name }, h('span', null, c.code || t('adv.elective') + (c.pool ? ` (${c.pool})` : '')), h('span', { class: 'muted' }, c.credits)))))),
      h('p', { class: 'small muted' }, t('adv.in_prog', { n: ov.remaining.in_progress.length })),
      Object.entries(ov.remaining.open_elective_slots).filter(([, v]) => v).length ? h('p', { class: 'small' }, t('adv.open_electives') + ': ' + Object.entries(ov.remaining.open_elective_slots).filter(([, v]) => v).map(([k, v]) => `${k} × ${v}`).join('، ')) : null),
    regulationNote(ov));
}
function openProfile(ov, cat, redraw) { const m = modal(t('adv.program'), profileForm(ov, cat, () => { m.close(); redraw(); })); }
function legend() { return h('div', { class: 'legend' }, ['passed', 'in_progress', 'failed', 'todo'].map((k) => h('span', null, h('i', { class: 'kdot', style: null }), t('state.' + k)))); }

function courses(ov, cat, redraw) {
  const code = h('input', { type: 'text', list: 'course-list', placeholder: 'CSC222', dir: 'ltr', maxlength: 10, autocomplete: 'off' });
  const done = new Set([...(ov.passed_codes || []), ...(ov.in_progress_codes || [])]);
  const dl = h('datalist', { id: 'course-list' }, cat.courses.filter((c) => !done.has(c.code)).map((c) => h('option', { value: c.code }, c.name)));
  const year = h('input', { type: 'number', min: 2000, max: 2100, value: new Date().getFullYear() });
  const season = selectOf([[1, t('season.1')], [2, t('season.2')], [3, t('season.3')]], 3);
  const status = selectOf([['passed', t('st.passed')], ['failed', t('st.failed')], ['in_progress', t('st.in_progress')], ['withdrawn', t('st.withdrawn')]], 'passed');
  const letter = selectOf(LETTERS.map((l) => [l, l]), 'B');
  const letterField = field(t('adv.letter'), letter);
  status.onchange = () => letterField.classList.toggle('hidden', status.value !== 'passed');
  const list = h('div', { class: 'table-wrap' });
  async function load() {
    const { items } = await GET('/academic/records');
    mount(list, items.length ? h('table', null, h('thead', null, h('tr', null, [t('adv.course'), t('adv.term_col'), t('adv.status'), t('adv.grade'), ''].map((x) => h('th', null, x)))),
      h('tbody', null, items.map((r) => h('tr', null, h('td', null, h('b', null, r.course_code), ' ', h('span', { class: 'small muted' }, r.course_name)), h('td', null, r.term_label),
        h('td', null, badge(t('st.' + r.status), r.status === 'passed' ? 'ok' : r.status === 'failed' ? 'bad' : 'info')), h('td', null, r.letter || '—'),
        h('td', null, h('button', { class: 'icon-btn', 'aria-label': t('delete'), onClick: async () => { if (await confirmBox(t('adv.confirm_del', { c: r.course_code }), { danger: true })) { await guard(() => DEL(`/academic/records/${r.id}`)); load(); redraw(); } } }, icon('trash', 16))))))) : empty(t('adv.no_records')));
  }
  load();
  return h('div', { class: 'grid g2' },
    h('div', { class: 'card' }, h('h2', null, t('adv.add_record')), dl, h('div', { class: 'form-grid', style: null }, field(t('adv.course'), code), field(t('adv.year'), year), field(t('adv.season'), season), field(t('adv.status'), status), letterField),
      h('div', { class: 'actions' }, h('button', { class: 'btn primary', onClick: async (e) => { await guard(async () => { await POST('/academic/records', { course_code: code.value.trim(), term_year: year.value, term_season: season.value, status: status.value, letter: status.value === 'passed' ? letter.value : null }); toast(t('saved')); code.value = ''; await load(); redraw(); }, e.target); } }, icon('plus', 16), t('add'))),
      h('p', { class: 'small muted' }, t('adv.record_hint'))),
    h('div', { class: 'card' }, h('h2', null, t('adv.my_courses')), list));
}

function plan(ov, cat) {
  const out = h('div', { class: 'stack' });
  let summer = false, graduating = false;
  async function load() {
    mount(out, h('p', { class: 'muted' }, t('loading')));
    try {
      const sc = await GET(`/academic/plan?summer=${summer}&graduating=${graduating}`);
      mount(out, h('div', { class: 'card' }, h('div', { class: 'row between' }, h('div', null, h('h2', null, t('adv.next_term', { t: sc.term })), h('div', { class: 'muted small' }, t('adv.max_load', { n: sc.max_credits }) + ' · ' + t('adv.suggest_only'))),
        h('div', { class: 'row' }, toggleBtn(t('adv.summer'), summer, (v) => { summer = v; load(); }), toggleBtn(t('adv.graduating'), graduating, (v) => { graduating = v; load(); }))),
        sc.notes.map((n) => h('p', { class: 'err-msg', style: null }, '⚠ ' + n))),
        h('div', { class: 'grid g2' }, sc.scenarios.map((s) => h('div', { class: 'scn' }, h('div', { class: 'row between' }, h('h3', null, s.title), badge(`${s.total_credits} ${t('h')}`, 'info')), h('p', { class: 'small muted' }, s.summary),
          s.courses.length ? h('ul', { class: 'list' }, s.courses.map((c) => h('li', null, h('div', { class: 'grow' }, h('b', null, c.code), ' ', c.name, ' ', h('span', { class: 'muted' }, `(${c.credits})`), h('div', { class: 'small muted' }, c.reason.text)), c.wished ? badge(t('adv.wished')) : null))) : empty(t('adv.none')),
          h('button', { class: 'btn amber', onClick: async (e) => { await guard(async () => { await PUT('/academic/wishlist', { codes: s.courses.map((c) => c.code) }); toast(t('adv.saved_picks')); }, e.target); } }, t('adv.save_picks'))))),
        sc.blocked.length ? h('div', { class: 'card' }, h('h3', null, t('adv.blocked')), h('ul', { class: 'list small' }, sc.blocked.map((b) => h('li', null, h('b', null, b.code), h('span', { class: 'grow' }, ' ' + b.name), h('span', { class: 'muted' }, t('adv.needs') + ' ' + b.missing_prerequisites.join('، ')))))) : null,
        h('div', { class: 'disclaimer' }, sc.disclaimer));
    } catch (e) { mount(out, h('p', { class: 'err-msg' }, errText(e))); }
  }
  load();
  return out;
}
function toggleBtn(label, on, set) { return h('button', { class: 'chip' + (on ? ' on' : ''), 'aria-pressed': String(on), onClick: () => set(!on) }, label); }

function check(ov, cat) {
  const wish = h('input', { type: 'text', list: 'course-list2', placeholder: 'AI224, CSC222, …', dir: 'ltr' });
  const done = new Set([...(ov.passed_codes || []), ...(ov.in_progress_codes || [])]);
  const dl = h('datalist', { id: 'course-list2' }, cat.courses.filter((c) => !done.has(c.code)).map((c) => h('option', { value: c.code }, c.name)));
  const result = h('div', { class: 'stack' });
  const pre = h('input', { type: 'text', placeholder: 'AI414', dir: 'ltr', maxlength: 10 });
  const preOut = h('div');
  let opts = { summer: false, graduating: false, allow_improvement: false };
  GET('/academic/wishlist').then(({ codes }) => { wish.value = codes.join(', '); }).catch(() => {});
  return h('div', { class: 'grid g2' },
    h('div', { class: 'card' }, h('h2', null, t('adv.validate_title')), h('p', { class: 'muted small' }, t('adv.validate_sub')), dl, field(t('adv.codes'), wish),
      h('div', { class: 'chips' }, [['summer', t('adv.summer')], ['graduating', t('adv.graduating')], ['allow_improvement', t('adv.improvement')]].map(([k, l]) => toggleChip(l, opts[k], (v) => { opts[k] = v; }))),
      h('div', { class: 'actions' }, h('button', { class: 'btn primary', onClick: async (e) => {
        const codes = wish.value.split(/[,\s،]+/).filter(Boolean).map((c) => c.toUpperCase());
        await guard(async () => {
          const r = await POST('/academic/validate', { codes, ...opts });
          mount(result, h('div', { class: 'row' }, badge(r.ok ? t('adv.valid') : t('adv.invalid'), r.ok ? 'ok' : 'bad'), h('span', null, t('adv.total', { a: r.total_credits, b: r.max_credits }))),
            r.violations.length ? h('ul', { class: 'list' }, r.violations.map((v) => h('li', null, badge(v.severity === 'error' ? t('adv.error') : t('adv.warning'), v.severity === 'error' ? 'bad' : 'warn'), h('span', null, v.text)))) : null, h('div', { class: 'disclaimer' }, r.disclaimer));
        }, e.target); } }, t('adv.check'))), result),
    h('div', { class: 'card' }, h('h2', null, t('adv.prereq_title')), field(t('adv.course'), pre, t('adv.prereq_hint')),
      h('div', { class: 'actions' }, h('button', { class: 'btn primary', onClick: async (e) => { await guard(async () => {
        const r = await GET('/academic/prereq/' + encodeURIComponent(pre.value.trim().toUpperCase()));
        mount(preOut, h('p', null, h('b', null, r.course.code), ' ', r.course.name, ' (', r.course.credits, ' ', t('h'), ')'), r.ok ? badge(t('adv.prereq_ok'), 'ok') : [badge(t('adv.prereq_missing'), 'bad'), ' ', r.missing.join('، ')],
          r.course.prerequisites.length ? h('p', { class: 'small muted' }, t('adv.requires') + ': ' + r.course.prerequisites.join('، ')) : null);
      }, e.target); } }, t('adv.check'))), preOut));
}
function toggleChip(label, on, set) { const b = h('button', { class: 'chip' + (on ? ' on' : ''), 'aria-pressed': String(on), onClick: () => { on = !on; b.classList.toggle('on', on); b.setAttribute('aria-pressed', String(on)); set(on); } }, label); return b; }
