import { h, t, state, GET, POST, DEL, mount, clear, icon, badge, empty, toast, guard, confirmBox, errText, fmtDate, fmtTime, fmtDateTime, fmtDur, $ } from './core.js';

const SUGGESTIONS = {
  ar: ['إيه أولوياتي النهارده؟', 'رتبلي يوم بكرة', 'عندي كويز داتابيز يوم الخميس الساعة 10 وعاوز أذاكر', 'المحاضرة اللي الساعة 10 اتلغت', 'جتلي مهمة مستعجلة تسليم تقرير بكره ومحتاجة ساعتين', 'ضيف عادة رياضة 30 دقيقة الساعة 6 مساء', 'باقي ايه من موادي؟', 'اقترح مواد الترم الجاي', 'اقدر اخد AI414؟', 'قسم المشروع', 'وزع المهام على الفريق', 'هل أنا في خطر؟', 'ملخص الأسبوع'],
  en: ["What are my priorities today?", 'Plan tomorrow for me', 'I have a quiz on Thursday at 10 and need to study', 'The 10am lecture is cancelled', 'An urgent report is due tomorrow, needs 2 hours', 'Add a habit: exercise 30 minutes at 6pm', 'What courses do I have left?', 'Suggest courses for next term', 'Can I take AI414?', 'Split the project', 'Allocate tasks to the team', 'Am I at risk?', 'Weekly summary'],
};

export async function render(root) {
  const msgs = h('div', { class: 'msgs', 'aria-live': 'polite' });
  const traceBox = h('div', { class: 'trace' });
  const input = h('input', { type: 'text', placeholder: t('ai.placeholder'), maxlength: 1000, 'aria-label': t('ai.placeholder'), autocomplete: 'off' });
  const sendBtn = h('button', { class: 'btn primary', type: 'submit' }, icon('send', 16), t('send'));
  let showing = null;

  function showTrace(trace, label) {
    showing = trace;
    mount(traceBox, label ? h('div', { class: 'small muted' }, label) : null, trace && trace.length ? trace.map(stepNode) : h('p', { class: 'muted small' }, t('ai.trace_empty')));
  }
  const stepNode = (s) => h('div', { class: 'step ' + s.kind },
    h('span', null, icon({ thought: 'brain', action: 'gear', observation: 'check', message: 'send', question: 'warn', decision: 'lock' }[s.kind] || 'sparkle', 16)),
    h('div', null, h('div', { class: 'who' }, `${t('agent.' + s.agent)} · ${t('step.' + s.kind)}${s.to ? ' → ' + t('agent.' + s.to) : ''}`), s.text, s.tool ? [' ', h('code', null, s.tool)] : null, s.blocked ? ' 🚫' : null));

  function addUser(text) { msgs.append(h('div', { class: 'msg user' }, text)); scroll(); }
  function addBot(m) {
    const bubble = h('div', { class: 'msg bot' }, m.content || m.reply);
    const tr = m.trace || [];
    msgs.append(bubble);
    if (tr.length) bubble.append(h('div', null, h('button', { class: 'btn sm ghost', onClick: () => showTrace(tr, t('ai.trace_of')) }, icon('brain', 14), t('ai.show_trace'))));
    (m.proposals || []).forEach((p) => p && p.id && msgs.append(proposalNode(p)));
    if (tr.length) showTrace(tr, t('ai.trace_of'));
    scroll();
  }
  const scroll = () => { msgs.scrollTop = msgs.scrollHeight; };

  async function send(text) {
    text = text.trim(); if (!text) return;
    input.value = ''; addUser(text); sendBtn.disabled = true;
    const wait = h('div', { class: 'msg bot muted' }, t('ai.thinking')); msgs.append(wait); scroll();
    try { const r = await POST('/ai/chat', { message: text }); wait.remove(); addBot(r); window.dispatchEvent(new Event('sl:refresh-counts')); }
    catch (e) { wait.remove(); msgs.append(h('div', { class: 'msg bot err-msg' }, errText(e))); }
    finally { sendBtn.disabled = false; input.focus(); }
  }

  function proposalNode(p) {
    const wrap = h('div', { class: 'proposal' + (p.destructive ? ' danger' : '') + (p.status !== 'pending' ? ' done' : '') });
    let optionId = p.options ? p.options[0].id : null;
    const edits = {};
    function draw() {
      const actions = p.options ? p.options.find((o) => o.id === optionId).actions : p.actions;
      const resolved = p.status !== 'pending';
      mount(wrap,
        h('h4', null, icon(p.destructive ? 'warn' : 'sparkle', 18), p.title, ' ', badge(t('agent.' + p.agent), 'info'), resolved ? badge(t('pst.' + p.status), p.status === 'accepted' ? 'ok' : 'bad') : badge(t('ai.needs_approval'), 'warn')),
        h('div', { class: 'small' }, p.summary), p.destructive && !resolved ? h('div', { class: 'small err-msg' }, t('ai.destructive_note')) : null,
        p.options ? h('div', { class: 'stack' }, p.options.map((o) => h('label', { class: 'opt' }, h('input', { type: 'radio', name: 'opt' + p.id, checked: o.id === optionId, disabled: resolved, onChange: () => { optionId = o.id; draw(); } }), h('div', null, h('b', null, o.title), h('div', { class: 'small muted' }, o.summary))))) : null,
        h('div', { class: 'pv' }, actions.map(previewNode)),
        !resolved && p.editable && p.editable.length && !p.options ? h('details', null, h('summary', { class: 'small' }, t('ai.edit_before')), p.editable.map((ed) => h('div', { class: 'form-grid' }, ed.fields.map((f) => editField(ed, f, edits)))) ) : null,
        resolved ? (p.status === 'accepted' ? h('a', { class: 'small', href: '#/calendar' }, t('ai.see_calendar')) : null) : h('div', { class: 'actions' },
          h('button', { class: 'btn', onClick: (e) => guard(async () => { await POST(`/ai/proposals/${p.id}/reject`); p.status = 'rejected'; draw(); window.dispatchEvent(new Event('sl:refresh-counts')); }, e.target) }, icon('x', 16), t('ai.reject')),
          h('button', { class: p.destructive ? 'btn danger' : 'btn amber', onClick: async (e) => {
            if (p.destructive && !(await confirmBox(p.summary || p.title, { danger: true, okText: t('ai.accept') }))) return;
            await guard(async () => {
              const overrides = Object.entries(edits).map(([index, args]) => ({ index: Number(index), args })).filter((o) => Object.keys(o.args).length);
              const r = await POST(`/ai/proposals/${p.id}/accept`, { option_id: optionId, overrides });
              p.status = r.proposal.status; toast(t('ai.applied')); draw(); window.dispatchEvent(new Event('sl:refresh-counts'));
            }, e.target);
          } }, icon('check', 16), t('ai.accept'))));
    }
    draw();
    return wrap;
  }

  function editField(ed, f, edits) {
    const val = ed.values[f];
    const set = (v) => { (edits[ed.index] = edits[ed.index] || {})[f] = v; };
    const type = /_at$/.test(f) ? 'datetime-local' : f === 'preferred_time' ? 'time' : ['est_minutes', 'duration_min', 'priority'].includes(f) ? 'number' : 'text';
    const el = h('input', { type, value: val ?? '', onChange: (e) => set(type === 'number' ? Number(e.target.value) : e.target.value) });
    return h('label', { class: 'field' }, h('span', { class: 'lbl' }, t('f.' + f)), el);
  }

  function previewNode(a) {
    const g = a.args;
    switch (a.type) {
      case 'plan.apply': {
        const byDay = {}; (g.blocks || []).forEach((b) => (byDay[b.date] = byDay[b.date] || []).push(b));
        return h('div', null, h('b', null, t('act.plan.apply', { n: (g.blocks || []).length })), Object.entries(byDay).map(([d, bs]) => h('div', null, h('span', { class: 'muted' }, fmtDate(d) + ': '), bs.map((b) => `${fmtTime(b.start_at)} ${b.title}`).join(' · '))));
      }
      case 'event.create': return h('div', null, '➕ ', t('act.event.create'), ': ', h('b', null, g.title), ' ', g.start_at ? fmtDateTime(g.start_at) : '', g.kind ? ` (${t('kind.' + g.kind)})` : '');
      case 'event.cancel_occurrence': return h('div', null, '✖ ', t('act.event.cancel_occurrence'), ' ', g.date);
      case 'event.delete': return h('div', null, '🗑 ', t('act.event.delete'));
      case 'task.create': return h('div', null, '➕ ', t('act.task.create'), ': ', h('b', null, g.title), ' ', fmtDur(g.est_minutes || 60), g.due_at ? ' · ' + fmtDateTime(g.due_at) : '');
      case 'task.delete': return h('div', null, '🗑 ', t('act.task.delete'));
      case 'habit.create': return h('div', null, '➕ ', t('act.habit.create'), ': ', h('b', null, g.name), ' ', g.preferred_time || '', ' · ', fmtDur(g.duration_min || 30));
      case 'habit.delete': return h('div', null, '🗑 ', t('act.habit.delete'));
      case 'wishlist.set': return h('div', null, '⭐ ', t('act.wishlist.set'), ': ', (g.codes || []).join('، '));
      case 'project.split_apply': return h('div', null, h('b', null, t('act.project.split_apply', { n: (g.tasks || []).length })), (g.tasks || []).map((x) => h('div', null, `• [${x.phase}] ${x.title}`)));
      case 'project.allocate': case 'project.rebalance': return h('div', null, '👥 ', t('act.' + a.type, { n: g.changes }));
      default: return h('div', null, a.type);
    }
  }

  const form = h('form', { class: 'composer', onSubmit: (e) => { e.preventDefault(); send(input.value); } }, input, sendBtn);
  const chips = h('div', { class: 'chips chips-suggest' }, (SUGGESTIONS[state.lang] || SUGGESTIONS.ar).slice(0, 8).map((s) => h('button', { class: 'chip', type: 'button', onClick: () => send(s) }, s)));
  const clearBtn = h('button', { class: 'btn sm ghost', onClick: async () => { if (await confirmBox(t('ai.confirm_clear'), { danger: true })) { await guard(() => DEL('/ai/history')); render(root); } } }, icon('trash', 14), t('ai.clear'));
  mount(root, h('div', { class: 'assistant' },
    h('section', { class: 'card chat' }, h('div', { class: 'row between', style: null }, h('div', { class: 'row', style: null }, icon('bot', 20), h('b', null, t('ai.title'))), clearBtn), msgs, chips, form),
    h('aside', { class: 'card' }, h('header', null, h('h2', null, icon('brain', 18), ' ', t('ai.trace_title'))), h('p', { class: 'small muted' }, t('ai.trace_sub')), traceBox)));
  document.querySelectorAll('.chat > .row').forEach((r) => (r.style.padding = '.6rem .9rem'));

  const { items } = await GET('/ai/history?limit=40');
  if (!items.length) msgs.append(h('div', { class: 'msg bot' }, t('ai.welcome', { n: state.user.name })));
  items.forEach((m) => (m.role === 'user' ? addUser(m.content) : addBot(m)));
  if (!items.some((m) => m.trace)) showTrace(null);
  else { const last = [...items].reverse().find((m) => m.trace); showTrace(last.trace, t('ai.trace_of')); }
  const pre = sessionStorage.getItem('sl_prefill');
  if (pre) { sessionStorage.removeItem('sl_prefill'); send(pre); } else input.focus();
}
