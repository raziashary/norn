// Recall: ask a question, choose the moment to read the store at, and see the evidence and how it was found.
import { post } from './api.js';
import { chip, esc, highlight, icon, shortDate } from './dom.js';

const STAGES = [
  ['eligible', 'Allowed to read'],
  ['candidates', 'Matched'],
  ['resolved', 'Source re-read'],
  ['final_evidence', 'Returned'],
];
const REASONS = {
  SUFFICIENT: 'Enough stored source text supports an answer.',
  NO_KNOWN_SUPPORT: 'No stored record supports an answer.',
  MISSING_CASE_INPUT: 'Pick a relation so Norn knows which field you ask about. The evidence below is what matched.',
  VERIFICATION_UNAVAILABLE: 'Nothing could be read back from an index. Build the index and ask again.',
  QUERY_DEADLINE: 'The question ran out of time.',
};
const STATUS_TONE = { SUPPORTED: 'green', NOT_ESTABLISHED: 'amber' };
const APPLIES_TONE = { CURRENT: 'green', SUPERSEDED: 'amber', FUTURE: 'blue' };

let last = null; // the latest result, kept while the user moves between views
let form = { text: '', asOf: 'now', predicate: '' };

function options(records) {
  const days = [...new Set(records.filter((r) => r.event_time).map((r) => r.event_time.slice(0, 10)))].sort();
  const predicates = [...new Set(records.filter((r) => r.predicate).map((r) => r.predicate))].sort();
  return { days, predicates };
}

function form_html(records) {
  const { days, predicates } = options(records);
  const words = [...new Set(records.filter((r) => r.value).map((r) => r.predicate))].slice(0, 4);
  return `<form class="card" id="ask-form" autocomplete="off" data-enter>
    <div class="ask"><input id="q" type="search" name="text" placeholder="Ask about something the store holds" value="${esc(form.text)}" aria-label="Question">
      <button class="btn primary" type="submit">${icon('recall')}Recall evidence</button></div>
    <div class="filters">
      <div class="field"><label for="asof">Read the store as of</label><select id="asof" name="asOf">
        <option value="now">Now</option>${days.map((d) => `<option value="${d}"${form.asOf === d ? ' selected' : ''}>${shortDate(`${d}T12:00:00Z`)}</option>`).join('')}</select></div>
      <div class="field"><label for="pred">Relation</label><select id="pred" name="predicate"><option value="">Any relation</option>
        ${predicates.map((p) => `<option value="${esc(p)}"${form.predicate === p ? ' selected' : ''}>${esc(p)}</option>`).join('')}</select></div></div>
    ${words.length ? `<div class="quick"><span>Try</span>${records.filter((r) => r.value).slice(0, 4).map((r) => `<button class="chip" type="button" data-try="${esc(r.predicate)}|${esc(r.value)}">${esc(r.value)}</button>`).join('')}</div>` : ''}</form>`;
}

function evidence(e) {
  const value = (() => { try { return JSON.parse(e.value_json).value; } catch { return ''; } })();
  return `<article class="card lift evidence">
    <div class="rec-top">${chip(e.applicability, APPLIES_TONE[e.applicability] || '')}${chip(e.origin.replace('_', ' ').toLowerCase())}
      <span class="when">${shortDate(JSON.parse(e.event_time).start)}</span></div>
    <p class="sentence">${highlight(e.text, value)}</p>
    <div class="cite">${esc(e.predicate)} → ${esc(value)} · bytes ${e.start_byte} to ${e.end_byte} · sha256 ${esc(e.sha256.slice(0, 12))}</div></article>`;
}

function result(r) {
  if (!r) {
    return `<div class="empty" data-enter><h2>Nothing asked yet</h2><p>Ask in plain words. Norn answers only with stored source text it can read back, or says it cannot.</p></div>`;
  }
  if (r.error) return `<div class="empty"><h2>Recall was refused</h2><p class="mono">${esc(r.error)}</p></div>`;
  const behind = r.unindexed_records > 0 || r.projection_state !== 'READY';
  return `<div class="verdict">${chip(r.status.replace('_', ' '), STATUS_TONE[r.status] || '')}
      <span class="why">${esc(REASONS[r.reason] || r.reason)}</span></div>
    ${behind ? `<div class="card" style="border-color:var(--amber)"><div class="row"><span class="grow">${chip(r.projection_state, 'amber')} ${r.unindexed_records} newer ${r.unindexed_records === 1 ? 'record is' : 'records are'} not in the index, so they may be missing here.</span>
      <button class="btn small" id="rebuild">${icon('refresh', 14)}Build index</button></div></div>` : ''}
    <div class="list">${r.evidence.map(evidence).join('') || ''}</div>
    ${r.evidence.length ? '' : '<div class="empty"><p>No evidence came back for this question at this moment.</p></div>'}`;
}

function inspector(r) {
  if (!r || r.error) {
    return `<div data-enter><h2>Inside a recall</h2><p class="sub">Run a question to see how many records survived each stage.</p></div>`;
  }
  const counts = r.trace.stage_counts;
  const top = Math.max(1, ...STAGES.map(([k]) => counts[k] || 0));
  return `<div><h2>Inside this recall</h2><p class="sub">Records left at each stage, after the permission check.</p></div>
    <div class="funnel">${STAGES.map(([k, name]) => `<div class="stage"><span class="name">${name}</span>
      <span class="bar"><i style="--w:${Math.round(((counts[k] || 0) / top) * 100)}%"></i></span><span class="n">${counts[k] || 0}</span></div>`).join('')}</div>
    <div class="row">${chip(r.coverage.replaceAll('_', ' ').toLowerCase(), r.coverage === 'CONSISTENT_READY' ? 'green' : 'amber')}${chip(`index ${r.projection_state.toLowerCase()}`, r.projection_state === 'READY' ? 'green' : 'amber')}${chip('no action authorized', '')}</div>
    <dl class="facts"><dt>Took</dt><dd>${r.trace.usage.elapsed_ms} ms</dd><dt>Model calls</dt><dd>${r.trace.usage.model_calls}</dd>
      <dt>Read as of</dt><dd>${shortDate(r.valid_at)}</dd><dt>Snapshot</dt><dd>${r.snapshot}</dd><dt>Security epoch</dt><dd>${r.security_epoch}</dd>
      <dt>Arm</dt><dd>${esc(r.arm)}</dd></dl>`;
}

export async function render({ view, panel, store, rerender }) {
  view.innerHTML = `<div class="page"><div class="page-head" data-enter><h1>Recall</h1>
    <p>Ask what the store holds. Pick a date to read it as it stood then: a later correction will not show.</p></div>
    ${form_html(store.records)}<div id="out" class="stack"></div></div>`;
  const paint = () => { view.querySelector('#out').innerHTML = result(last); panel.innerHTML = inspector(last); };
  paint();
  const f = view.querySelector('#ask-form');
  const ask = async () => {
    const data = Object.fromEntries(new FormData(f));
    form = { text: data.text, asOf: data.asOf, predicate: data.predicate };
    if (!form.text.trim()) { f.querySelector('#q').focus(); return; }
    const body = { text: form.text };
    if (form.predicate) body.predicates = [form.predicate];
    if (form.asOf !== 'now') body.valid_at = `${form.asOf}T23:59:59+00:00`;
    f.querySelector('button[type=submit]').classList.add('busy');
    last = await post('/api/recall', body);
    f.querySelector('button[type=submit]').classList.remove('busy');
    paint();
  };
  f.addEventListener('submit', (ev) => { ev.preventDefault(); ask(); });
  f.querySelectorAll('[data-try]').forEach((b) => b.addEventListener('click', () => {
    const [predicate, value] = b.dataset.try.split('|');
    f.elements.text.value = value;
    f.elements.predicate.value = predicate;
    ask();
  }));
  f.querySelector('#asof').addEventListener('change', () => { if (f.elements.text.value.trim()) ask(); });
  // After the index is rebuilt (the shared Build index button re-renders this view), ask the same question again.
  const publication = store.overview?.audit.publication;
  if (last && !last.error && form.text.trim() && publication === 'CURRENT' && (last.unindexed_records > 0 || last.projection_state !== 'READY')) ask();
}
