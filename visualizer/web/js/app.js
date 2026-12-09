// The visualizer shell: routing, the shared store state and the theme. Each view lives in its own module.
import { get, post } from './api.js';
import { $, $$, confirmDialog, icon, toast } from './dom.js';
import * as memory from './memory.js';
import * as recall from './recall.js';
import * as privacy from './privacy.js';
import * as research from './research.js';

const VIEWS = {
  memory: { title: 'Memory', icon: 'memory', module: memory },
  recall: { title: 'Recall', icon: 'recall', module: recall },
  privacy: { title: 'Privacy', icon: 'privacy', module: privacy },
  research: { title: 'Research', icon: 'research', module: research },
};

export const store = { exists: false, overview: null, records: [], research: null };

export async function refresh() {
  const [state, listed] = await Promise.all([get('/api/state'), get('/api/records')]);
  store.exists = Boolean(state.exists);
  store.overview = state.exists ? state : null;
  store.records = listed.records || [];
}

export function currentName() {
  const name = location.hash.replace(/^#\//, '');
  return VIEWS[name] ? name : 'memory';
}

export async function show() {
  const name = currentName();
  $$('.nav-item').forEach((el) => {
    const on = el.dataset.view === name;
    el.classList.toggle('active', on);
    if (on) el.setAttribute('aria-current', 'page'); else el.removeAttribute('aria-current');
  });
  document.title = `${VIEWS[name].title} · Norn visualizer`;
  await refresh();
  await VIEWS[name].module.render({ view: $('#view'), panel: $('#panel'), store, rerender: show, refresh });
}

export async function build() {
  const made = await post('/api/project');
  if (made.error) toast(`The index could not be built: ${made.error}`, 'error');
  else toast(`Index built at record ${made.canonical_seq}.`);
  return made;
}

function drawNav() {
  $('#nav').innerHTML = Object.entries(VIEWS).map(([name, v]) => (
    `<a class="nav-item" href="#/${name}" data-view="${name}">${icon(v.icon, 17)}<span>${v.title}</span></a>`)).join('');
}

function theme(next) {
  const root = document.documentElement;
  if (next) { root.dataset.theme = next; localStorage.setItem('norn-theme', next); }
  const dark = root.dataset.theme !== 'light';
  $('#theme').innerHTML = icon(dark ? 'sun' : 'moon', 17);
  $('#theme').setAttribute('aria-label', dark ? 'Switch to the light theme' : 'Switch to the dark theme');
  document.querySelector('meta[name=theme-color]').content = dark ? '#262624' : '#faf9f5';
}

drawNav();
theme(localStorage.getItem('norn-theme') || 'dark');
$('#theme').addEventListener('click', () => theme(document.documentElement.dataset.theme === 'light' ? 'dark' : 'light'));
$('#reset').addEventListener('click', async () => {
  const ok = await confirmDialog('Reset the demo store?', 'This deletes the synthetic store and its backups, and starts an empty one. Nothing outside the demo folder is touched.', 'Reset store');
  if (!ok) return;
  const done = await post('/api/reset');
  if (done.error) toast(`Reset failed: ${done.error}`, 'error'); else toast('Demo store reset.');
  location.hash = '#/memory';
  await show();
});
window.addEventListener('hashchange', show);
await show();
