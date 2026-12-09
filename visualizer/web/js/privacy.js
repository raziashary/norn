// Privacy: deny a record, erase it from the live store, and check the files for its text before and after.
import { get, post } from './api.js';
import { chip, esc, icon, shortDate, toast } from './dom.js';

const REASON_LABELS = {
  'privacy-request': 'Privacy request',
  'wrong-person': 'Wrong person',
  'test-data': 'Test data',
  'retention-expired': 'Retention expired',
};
const flow = { id: null, term: '', first: null, again: null, denied: false, purged: null };

function reset() { Object.assign(flow, { id: null, term: '', first: null, again: null, denied: false, purged: null }); }

const fileRow = (f) => `<tr class="${f.hits ? 'found' : 'clear'}"><td>${esc(f.area)}</td><td>${esc(f.file.length > 30 ? `${f.file.slice(0, 14)}…${f.file.slice(-10)}` : f.file)}</td><td class="hits">${f.hits}</td></tr>`;

function scanTable(scan) {
  if (!scan) return '';
  const found = scan.files.filter((f) => f.hits);
  const clear = scan.files.filter((f) => !f.hits);
  const rows = found.map(fileRow).join('');
  return `<div class="tally"><div class="${scan.live ? 'bad' : 'ok'}"><b>${scan.live}</b><span>matches in the live store</span></div>
    <div><b>${scan.backup}</b><span>matches in backups</span></div></div>
    <table class="scan"><thead><tr><th>Where</th><th>File</th><th style="text-align:right">Matches</th></tr></thead><tbody>${rows || '<tr class="clear"><td colspan="3">No file holds the text.</td></tr>'}</tbody></table>
    ${clear.length ? `<details class="rest"><summary>${clear.length} ${clear.length === 1 ? 'file' : 'files'} without a match</summary><table class="scan"><tbody>${clear.map(fileRow).join('')}</tbody></table></details>` : ''}`;
}

function steps(records) {
  const visible = records.filter((r) => !r.hidden);
  const chosen = records.find((r) => r.event_id === flow.id);
  const stage = !flow.id ? 1 : !flow.first ? 2 : !flow.denied ? 3 : !flow.purged ? 4 : 5;
  const cls = (n) => (n < stage ? 'step done' : n === stage ? 'step now' : 'step off');
  const mark = (n) => (n < stage ? icon('check', 15) : n);
  return `<div class="steps">
    <section class="${cls(1)}" data-enter><span class="num">${mark(1)}</span><h2>Pick a record to erase</h2><div class="body">
      ${visible.length ? `<div class="picker">${visible.map((r) => `<button class="pick" data-pick="${esc(r.event_id)}" aria-pressed="${r.event_id === flow.id}"><span class="sentence">${esc(r.sentence)}</span></button>`).join('')}</div>` : '<p class="hint">No visible record is left to erase.</p>'}</div></section>
    <section class="${cls(2)}"><span class="num">${mark(2)}</span><h2>Look for its text in the store files</h2><div class="body">
      <div class="field"><label for="term">Text to search for</label><input id="term" type="text" value="${esc(flow.term)}"${flow.id ? '' : ' disabled'}></div>
      <div class="row"><button class="btn" id="scan1"${flow.id ? '' : ' disabled'}>${icon('recall', 15)}Scan the store files</button></div>${scanTable(flow.first)}</div></section>
    <section class="${cls(3)}"><span class="num">${mark(3)}</span><h2>Deny access</h2><div class="body">
      <p class="hint">Denying hides the record from every read at once. The files still hold its text until you erase them.</p>
      <div class="row"><select id="reason" aria-label="Reason" style="width:220px"${stage === 3 ? '' : ' disabled'}>${Object.entries(REASON_LABELS).map(([k, v]) => `<option value="${k}">${v}</option>`).join('')}</select>
      <button class="btn danger" id="deny"${stage === 3 ? '' : ' disabled'}>${icon('lock', 15)}Deny access</button></div></div></section>
    <section class="${cls(4)}"><span class="num">${mark(4)}</span><h2>Erase it from the live store</h2><div class="body">
      <p class="hint">Norn first writes a backup, then removes the source file, the sentence and the indexes that hold it. The backup keeps the text.</p>
      <div class="row"><button class="btn danger" id="purge"${stage === 4 ? '' : ' disabled'}>${icon('trash', 15)}Back up and erase</button></div>
      ${flow.purged ? `<div class="tally"><div><b>${flow.purged.erased.events}</b><span>events erased</span></div><div><b>${flow.purged.erased.source_blobs}</b><span>source files</span></div><div><b>${flow.purged.erased.projection_artifacts}</b><span>index files</span></div></div>
      <p class="hint">${esc(flow.purged.note)}</p>` : ''}</div></section>
    <section class="${cls(5)}"><span class="num">${mark(5)}</span><h2>Check the files again</h2><div class="body">
      <div class="row"><button class="btn" id="scan2"${stage === 5 ? '' : ' disabled'}>${icon('recall', 15)}Scan the store files again</button></div>${scanTable(flow.again)}
      ${flow.again ? `<p class="hint">${flow.again.live === 0 ? 'The live store no longer holds the text.' : 'The live store still holds the text.'} ${flow.again.backup ? 'The backup written before the erase still does, so delete it yourself when you are done.' : ''}</p>` : ''}
      ${flow.again ? '<div class="row"><button class="btn" id="again">Erase another record</button></div>' : ''}</div></section></div>
    ${chosen ? '' : ''}`;
}

function limits() {
  return `<div data-enter><h2>What erasing does</h2><p class="sub">Read this before relying on it.</p></div>
    <ul class="limits"><li>It removes what a denial names from the <b>live store</b>: the sentence, its source file and the index files built from it.</li>
    <li>Identifiers and digests stay, so the store can still prove something was there.</li>
    <li>Backups and earlier copies still hold the text. A backup is written first, on purpose.</li>
    <li>It does not overwrite disk blocks the file system may keep.</li>
    <li>Norn never reports a physical purge as complete, and neither does this page.</li></ul>`;
}

export async function render({ view, panel, store, rerender }) {
  panel.innerHTML = limits();
  const paint = () => {
    view.innerHTML = `<div class="page"><div class="page-head" data-enter><h1>Privacy</h1>
      <p>Hide a record, erase it from the live store and prove it with a search of the files.</p></div>${steps(store.records)}</div>`;
    wire();
  };
  const scan = async () => get(`/api/scan?term=${encodeURIComponent(flow.term)}`);
  const wire = () => {
    view.querySelectorAll('[data-pick]').forEach((b) => b.addEventListener('click', () => {
      const r = store.records.find((x) => x.event_id === b.dataset.pick);
      Object.assign(flow, { id: r.event_id, term: r.value, first: null, again: null, denied: false, purged: null });
      paint();
    }));
    view.querySelector('#term')?.addEventListener('input', (e) => { flow.term = e.target.value; });
    const guarded = (selector, action) => view.querySelector(selector)?.addEventListener('click', async (e) => {
      e.currentTarget.classList.add('busy');
      await action();
      paint();
    });
    guarded('#scan1', async () => {
      const out = await scan();
      if (out.error) toast(`Scan refused: ${out.error}`, 'error'); else flow.first = out;
    });
    guarded('#deny', async () => {
      const made = await post('/api/deny', { event_id: flow.id, reason: view.querySelector('#reason').value });
      if (made.error) toast(`Deny failed: ${made.error}`, 'error');
      else { flow.denied = true; toast('Access denied. The record is hidden from every read.'); store.records = (await get('/api/records')).records; }
    });
    guarded('#purge', async () => {
      const made = await post('/api/purge', { event_id: flow.id });
      if (made.error) toast(`Erase failed: ${made.error}`, 'error');
      else { flow.purged = made; store.records = (await get('/api/records')).records; }
    });
    guarded('#scan2', async () => {
      const out = await scan();
      if (out.error) toast(`Scan refused: ${out.error}`, 'error'); else flow.again = out;
    });
    view.querySelector('#again')?.addEventListener('click', () => { reset(); paint(); });
  };
  if (flow.id && !store.records.some((r) => r.event_id === flow.id)) reset();
  paint();
}
