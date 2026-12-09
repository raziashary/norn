// Research: what the project asked, measured and kept, from the shipped summary file.
import { get } from './api.js';
import { chip, esc } from './dom.js';

const TONE = { NULL: 'amber', INCONCLUSIVE: 'blue', PARTIAL: 'amber', 'NO ADVANTAGE': 'amber', MEASURED: 'green', 'NOT RUN': '' };

export async function render({ view, panel, store }) {
  store.research ||= await get('/api/research');
  const r = store.research;
  view.innerHTML = `<div class="page"><div class="page-head" data-enter><h1>Research</h1><p>${esc(r.intro)}</p></div>
    <div class="rows">${r.rows.map((row) => `<article class="card lift res"><span class="phase">${esc(row.phase)}</span>
      <div><h2>${esc(row.question)}</h2>
      <div class="meta">${chip(row.outcome, TONE[row.outcome] || '')}<span class="kept">Kept: <b>${esc(row.kept)}</b></span></div>
      <p style="margin-top:8px">${esc(row.finding)}</p>
      <p class="mono" style="margin-top:6px;color:var(--muted)">${esc(row.evidence)}</p></div></article>`).join('')}</div></div>`;
  panel.innerHTML = `<div data-enter><h2>How to read this</h2><p class="sub">Outcomes are the project's own words.</p></div>
    <div class="legend">
      <div>${chip('NULL', 'amber')}<span>The new method did not beat the baseline by the margin fixed in advance. The baseline stays.</span></div>
      <div>${chip('INCONCLUSIVE', 'blue')}<span>The evidence cannot separate the methods.</span></div>
      <div>${chip('PARTIAL', 'amber')}<span>Part of the capability exists. The rest is open.</span></div>
      <div>${chip('NOT RUN', '')}<span>No result yet. Nothing is claimed.</span></div></div>
    <p class="sub">All figures come from synthetic data. They do not show production readiness, semantic accuracy outside the fixtures, or any benefit over a simpler method.</p>`;
}
