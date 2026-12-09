// Memory: the records the store holds, a form to add one, and an inline form to correct one.
import { post } from './api.js';
import { chip, esc, highlight, icon, shortDate, short, toast } from './dom.js';
import { build } from './app.js';

const EXAMPLES = [
  { name: 'Dentist', sentence: 'Mira booked the dentist for Friday.', subject: 'Mira', predicate: 'booked', value: 'Friday', day: '2026-10-20' },
  { name: 'Parking', sentence: 'Mira parked in ZoneA.', subject: 'Mira', predicate: 'parked_in', value: 'ZoneA', day: '2026-10-20' },
  { name: 'Train seat', sentence: 'Mira prefers window seats on trains.', subject: 'Mira', predicate: 'prefers', value: 'window seats', day: '2026-10-21' },
  { name: 'Spare key', sentence: 'Mira left the spare key in the blue flowerpot.', subject: 'Mira', predicate: 'left_key_in', value: 'blue flowerpot', day: '2026-10-22' },
];
const MESSAGES = {
  SENTENCE_MUST_CONTAIN_WHO_AND_VALUE: 'The sentence must contain the name in Who and the text in Value.',
  INVALID_SUBJECT: 'Who takes letters, digits and - _ . only, with no spaces.',
  INVALID_PREDICATE: 'Relation takes letters, digits and _ only, for example parked_in.',
  INVALID_SENTENCE: 'Write a sentence of up to 400 characters.',
  INVALID_VALUE: 'Value is the part of the sentence the record states.',
  INVALID_DAY: 'Pick a date.',
};
const say = (code) => MESSAGES[code] || `Norn refused this record (${code}).`;

const statusTone = (r) => (r.hidden ? 'red' : r.applicability === 'CURRENT' ? 'green' : r.applicability === 'SUPERSEDED' ? 'amber' : 'blue');
const nextDay = (records) => {
  const days = records.filter((r) => r.event_time).map((r) => r.event_time.slice(0, 10)).sort();
  if (!days.length) return '2026-10-20';
  const d = new Date(`${days.at(-1)}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + 1);
  return d.toISOString().slice(0, 10);
};

function composer(day) {
  return `
  <form class="card" id="add" autocomplete="off" data-enter>
    <h2>Add a record</h2>
    <div class="quick"><span>Fill from an example</span>${EXAMPLES.map((e, i) => `<button class="chip" type="button" data-example="${i}">${esc(e.name)}</button>`).join('')}</div>
    <div class="fields">
      <div class="field wide"><label for="f-sentence">Sentence</label><textarea id="f-sentence" name="sentence" rows="2" placeholder="Write one plain sentence"></textarea></div>
      <div class="field"><label for="f-subject">Who</label><input id="f-subject" name="subject" type="text" placeholder="Mira"></div>
      <div class="field"><label for="f-predicate">Relation</label><input class="mono" id="f-predicate" name="predicate" type="text" placeholder="parked_in"></div>
      <div class="field"><label for="f-value">Value</label><input id="f-value" name="value" type="text" placeholder="ZoneA"></div>
      <div class="field half"><label for="f-day">Happened on</label><input id="f-day" name="day" type="date" value="${day}"></div>
    </div>
    <div class="row"><button class="btn primary" type="submit">${icon('plus')}Save record</button><span class="error" id="add-error" role="alert"></span></div>
  </form>`;
}

function card(r) {
  if (r.hidden) {
    return `<article class="card rec hidden"><div class="rec-top">${chip(r.purged ? 'Erased' : 'Hidden', 'red')}
      ${r.denied ? chip(`denied: ${r.denied.reason}`, '') : ''}<span class="when mono">#${r.seq}</span></div>
      <p class="sentence">${r.purged ? 'The text of this record was erased from the live store.' : 'Access to this record is denied.'}</p>
      <div class="triple">event ${esc(short(r.event_id))}</div></article>`;
  }
  return `<article class="card rec lift" data-event="${esc(r.event_id)}">
    <div class="rec-top">${chip(r.applicability, statusTone(r))}${chip(r.origin.replace('_', ' ').toLowerCase(), '')}
      <span class="when">${shortDate(r.event_time)} · <span class="mono">#${r.seq}</span></span></div>
    <p class="sentence">${highlight(r.sentence, r.value)}</p>
    <div class="triple">${esc(r.predicate)} → <b>${esc(r.value)}</b></div>
    <div class="row"><button class="btn small" data-act="correct">${icon('edit', 14)}Correct this record</button>
      <button class="btn small" data-act="source">${icon('doc', 14)}Show source</button></div>
    <div data-slot></div></article>`;
}

function sourceBlock(r) {
  return `<dl class="source"><dt>Source bytes</dt><dd>${r.span[0]} to ${r.span[1]} of the stored file</dd>
    <dt>SHA-256</dt><dd>${esc(r.digest.slice(0, 32))}…</dd><dt>Event</dt><dd>${esc(short(r.event_id, 24))}</dd>
    <dt>Atom</dt><dd>${esc(short(r.atom_id, 24))}</dd><dt>Recorded</dt><dd>${esc(r.recorded_at.slice(0, 19).replace('T', ' '))} UTC</dd></dl>`;
}

function correctionForm(r, day) {
  return `<form class="inline-form" autocomplete="off"><div class="fields">
    <div class="field wide"><label>New sentence</label><textarea name="sentence" rows="2">${esc(r.sentence)}</textarea></div>
    <div class="field"><label>Who</label><input name="subject" type="text" value="${esc(r.sentence.split(' ')[0])}"></div>
    <div class="field"><label>Value</label><input name="value" type="text" value="${esc(r.value)}"></div>
    <div class="field"><label>Takes effect on</label><input name="day" type="date" value="${day}"></div></div>
    <div class="row" style="margin-top:12px"><button class="btn primary small" type="submit">${icon('check', 14)}Save correction</button>
    <button class="btn small" type="button" data-act="cancel">Cancel</button><span class="error" role="alert"></span></div></form>`;
}

async function save(ctx, data, errorEl) {
  const made = await post('/api/write', data);
  if (made.error) { errorEl.textContent = say(made.error); return false; }
  return true;
}

export async function render({ view, panel, store, rerender }) {
  const records = [...store.records].sort((a, b) => b.seq - a.seq);
  const day = nextDay(store.records);

  if (!store.exists) {
    view.innerHTML = `<div class="page"><div class="page-head" data-enter><h1>Memory</h1>
      <p>Records the store holds, each tied to the sentence it came from.</p></div>
      <div class="card welcome" data-enter><h2>Start a demo store</h2>
      <p>This creates an empty Norn store in a local folder. Everything in it is synthetic, and no model is called.</p>
      <button class="btn primary" id="create">${icon('plus')}Create the demo store</button></div></div>`;
    view.querySelector('#create').addEventListener('click', async (e) => {
      e.currentTarget.classList.add('busy');
      const made = await post('/api/create');
      if (made.error) toast(`Could not create the store: ${made.error}`, 'error');
      await rerender();
    });
    panel.innerHTML = side(store);
    return;
  }

  view.innerHTML = `<div class="page">
    <div class="page-head" data-enter><h1>Memory</h1><p>Records the store holds, each tied to the sentence it came from. A correction replaces a record without deleting it.</p></div>
    ${composer(day)}
    <div class="row"><h2 class="grow" style="font-size:20px">${records.length ? `${records.length} ${records.length === 1 ? 'record' : 'records'}` : 'No records yet'}</h2>
      <button class="btn small" id="examples">${icon('plus', 14)}Load four example records</button></div>
    <div class="list" id="records">${records.map(card).join('')}</div></div>`;
  panel.innerHTML = side(store);

  const form = view.querySelector('#add');
  const err = view.querySelector('#add-error');
  form.querySelectorAll('[data-example]').forEach((b) => b.addEventListener('click', () => {
    const e = EXAMPLES[Number(b.dataset.example)];
    for (const key of ['sentence', 'subject', 'predicate', 'value', 'day']) form.elements[key].value = e[key];
    err.textContent = '';
  }));
  form.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    err.textContent = '';
    const data = Object.fromEntries(new FormData(form));
    if (await save(null, data, err)) { toast('Record saved. The index is behind until you build it.'); await rerender(); }
  });
  view.querySelector('#examples').addEventListener('click', async (ev) => {
    ev.currentTarget.classList.add('busy');
    for (const e of EXAMPLES) {
      const made = await post('/api/write', e);
      if (made.error && made.error !== 'DUPLICATE_DELIVERY') { toast(say(made.error), 'error'); break; }
    }
    await build();
    await rerender();
  });
  view.querySelectorAll('#records article[data-event]').forEach((el) => {
    const r = records.find((x) => x.event_id === el.dataset.event);
    const slot = el.querySelector('[data-slot]');
    el.addEventListener('click', async (ev) => {
      const act = ev.target.closest('[data-act]')?.dataset.act;
      if (!act) return;
      if (act === 'source') slot.innerHTML = slot.firstElementChild?.matches('.source') ? '' : sourceBlock(r);
      if (act === 'cancel') slot.innerHTML = '';
      if (act === 'correct') {
        slot.innerHTML = correctionForm(r, day);
        slot.querySelector('textarea').focus();
        const f = slot.querySelector('form');
        f.addEventListener('submit', async (e2) => {
          e2.preventDefault();
          const d = Object.fromEntries(new FormData(f));
          const out = f.querySelector('.error');
          if (await save(null, { ...d, predicate: r.predicate, correct: { atom_id: r.atom_id } }, out)) {
            toast('Correction saved. The old record is superseded, not deleted.');
            await rerender();
          }
        });
      }
    });
  });
}

const INDEX_TONE = { CURRENT: ['green', 'Index current'], BEHIND: ['amber', 'Index behind'], NONE: ['', 'No index yet'] };

export function side(store) {
  const o = store.overview;
  if (!o) return '<h2>Store</h2><p class="sub">Nothing to inspect yet.</p>';
  const a = o.audit;
  const [tone, label] = INDEX_TONE[a.publication] || ['', a.publication];
  return `<div data-enter><h2>Store</h2><p class="sub">Counts only: no text and no names.</p></div>
    <dl class="facts" data-enter><dt>Events</dt><dd>${a.events}</dd><dt>Denials</dt><dd>${a.denials}</dd>
      <dt>Security epoch</dt><dd>${a.security_epoch}</dd><dt>Pending erasures</dt><dd>${a.pending_purges}</dd>
      <dt>Refused attempts</dt><dd>${a.refused_attempts}</dd></dl>
    <div class="row">${chip(label, tone)}${a.publication === 'CURRENT' ? '' : `<button class="btn small" id="rebuild">${icon('refresh', 14)}Build index</button>`}</div>
    <div><h2>Commit log</h2><p class="sub">The last ten changes, newest last.</p></div>
    <div class="log">${o.journal.map((e) => `<div><b>#${e.seq}</b>${esc(e.operation.toLowerCase())}<em>${e.objects} ${e.objects === 1 ? 'object' : 'objects'}</em></div>`).join('')}</div>`;
}

document.addEventListener('click', async (ev) => {
  const button = ev.target.closest('#rebuild');
  if (!button) return;
  button.classList.add('busy');
  await build();
  const { show } = await import('./app.js');
  await show();
});
