// Records the real Norn visualizer for the demo video: each segment drives the running app through Chrome's
// DevTools Protocol and keeps every screencast frame with its timestamp, plus the pointer and typing events
// the composition uses to draw the cursor and captions.
//
//   node visualizer/demo/capture.mjs            # every segment, from an empty demo store
//   node visualizer/demo/capture.mjs recall     # one segment (it needs the records the earlier segments leave)
//
// The visualizer must already be running (visualizer/README.md, "Run it"). Synthetic data only, no model, no key.
import { mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { launch } from './cdp.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const OUT = join(HERE, 'out', 'clips');
const UI = process.env.NORN_UI || 'http://127.0.0.1:8766';
const VIEW = { width: 1440, height: 900, scale: 1.5 };
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const now = () => Date.now() / 1000;

class Recorder {
  constructor(page) {
    this.page = page;
    this.active = false;
    page.on('Page.screencastFrame', (frame) => this.frame(frame));
  }

  frame({ data, metadata, sessionId }) {
    this.page.send('Page.screencastFrameAck', { sessionId }).catch(() => {});
    if (!this.active) return;
    const file = `f${String(this.frames.length).padStart(5, '0')}.jpg`;
    writeFileSync(join(this.dir, file), Buffer.from(data, 'base64'));
    this.frames.push({ file, t: metadata.timestamp });
  }

  async start(name) {
    this.name = name;
    this.dir = join(OUT, name);
    rmSync(this.dir, { recursive: true, force: true });
    mkdirSync(this.dir, { recursive: true });
    this.frames = [];
    this.events = [];
    this.begin = now();
    this.active = true;
    await this.page.send('Page.startScreencast', { format: 'jpeg', quality: 92, maxWidth: VIEW.width * VIEW.scale, maxHeight: VIEW.height * VIEW.scale });
  }

  mark(kind, data = {}) { this.events.push({ t: now(), kind, ...data }); }

  async stop() {
    const end = now();
    await this.page.send('Page.stopScreencast');
    this.active = false;
    const manifest = { name: this.name, begin: this.begin, end, view: VIEW, frames: this.frames, events: this.events };
    writeFileSync(join(this.dir, 'manifest.json'), JSON.stringify(manifest, null, 1));
    console.log(`${this.name}: ${this.frames.length} frames, ${(end - this.begin).toFixed(1)} s, ${this.events.length} events`);
  }
}

// Targets are { css } or { text, css? }: the first visible element matching css whose text includes text.
const FIND = `(t) => {
  const all = [...document.querySelectorAll(t.css || 'button, a, summary, label, input, textarea, select, [role=button]')];
  return all.find((el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && !el.disabled && (!t.text || el.textContent.includes(t.text)); });
}`;

class Driver {
  constructor(page, recorder) { this.page = page; this.rec = recorder; }

  async rect(target) {
    return this.page.eval(`(() => { const el = (${FIND})(${JSON.stringify(target)}); if (!el) return null;
      const r = el.getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2, top: r.top, bottom: r.bottom }; })()`);
  }

  // Scrolls the element into view smoothly when it is outside the visible area, so the video never jumps.
  async reveal(target) {
    const r = await this.rect(target);
    if (!r) throw new Error(`not found: ${JSON.stringify(target)}`);
    if (r.top >= 70 && r.bottom <= VIEW.height - 60) return r;
    await this.page.eval(`(() => { const el = (${FIND})(${JSON.stringify(target)}); el.scrollIntoView({ behavior: 'smooth', block: 'center' }); })()`);
    await sleep(900);
    return this.rect(target);
  }

  async click(target, { travel = 750, after = 450 } = {}) {
    const r = await this.reveal(target);
    this.rec.mark('cursor', { x: r.x, y: r.y });
    await sleep(travel);
    await this.page.send('Input.dispatchMouseEvent', { type: 'mouseMoved', x: r.x, y: r.y });
    await this.page.send('Input.dispatchMouseEvent', { type: 'mousePressed', x: r.x, y: r.y, button: 'left', clickCount: 1 });
    await this.page.send('Input.dispatchMouseEvent', { type: 'mouseReleased', x: r.x, y: r.y, button: 'left', clickCount: 1 });
    this.rec.mark('click', { x: r.x, y: r.y });
    await sleep(after);
  }

  async type(text, { delay = 42 } = {}) {
    this.rec.mark('type-start');
    for (const ch of text) {
      await this.page.send('Input.insertText', { text: ch });
      await sleep(delay + (ch === ' ' ? 30 : Math.random() * 25));
    }
    this.rec.mark('type-end');
  }

  async selectAll() {
    await this.page.send('Input.dispatchKeyEvent', { type: 'keyDown', key: 'a', code: 'KeyA', modifiers: 2, windowsVirtualKeyCode: 65 });
    await this.page.send('Input.dispatchKeyEvent', { type: 'keyUp', key: 'a', code: 'KeyA', modifiers: 2, windowsVirtualKeyCode: 65 });
  }

  async enter() {
    for (const type of ['keyDown', 'keyUp']) {
      await this.page.send('Input.dispatchKeyEvent', { type, key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13, ...(type === 'keyDown' ? { text: '\r' } : {}) });
    }
    this.rec.mark('enter');
  }

  // Smoothly scrolls the element matched by css by dy pixels over ms.
  async scroll(css, dy, ms) {
    await this.page.eval(`new Promise((done) => { const el = document.querySelector(${JSON.stringify(css)}); const from = el.scrollTop; const t0 = performance.now();
      const step = (t) => { const k = Math.min(1, (t - t0) / ${ms}); const e = k < .5 ? 2 * k * k : 1 - (-2 * k + 2) ** 2 / 2; el.scrollTop = from + ${dy} * e; k < 1 ? requestAnimationFrame(step) : done(); };
      requestAnimationFrame(step); })`);
  }

  // A select has no pointer-driven picker in headless Chrome, so the value is set the way a person's choice would.
  async choose(css, value) {
    await this.page.eval(`(() => { const el = document.querySelector(${JSON.stringify(css)}); el.value = ${JSON.stringify(value)}; el.dispatchEvent(new Event('change', { bubbles: true })); })()`);
  }

  async open(hash) {
    await this.page.goto(`${UI}/${hash}`);
    await this.page.waitFor(`document.querySelector('#view').children.length > 0`, 20000, 'the view');
    await sleep(1100);
  }

  async see(expression, label, timeoutMs = 30000) { await this.page.waitFor(expression, timeoutMs, label); }
}

const post = (path, body = {}) => fetch(`${UI}${path}`, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Norn-UI': '1' }, body: JSON.stringify(body) }).then((r) => r.json());
const SENTENCE = 'Mira booked the dentist for Friday.';
const MOVED = 'Mira moved the dentist to Monday.';
const text = (needle) => `document.body.innerText.includes(${JSON.stringify(needle)})`;

const SEGMENTS = {
  // An empty store, then the first record typed by hand and three more from the examples.
  async memory(d, rec) {
    await d.open('/#/memory');
    await rec.start('memory');
    await sleep(1800);
    await d.click({ text: 'Create the demo store' }, { after: 1600 });
    await d.see(text('Add a record'), 'the empty store');
    await sleep(800);
    await d.click({ css: '#f-sentence' });
    await d.type(SENTENCE, { delay: 38 });
    await d.click({ css: '#f-subject' }, { travel: 600 });
    await d.type('Mira', { delay: 60 });
    await d.click({ css: '#f-predicate' }, { travel: 500 });
    await d.type('booked', { delay: 60 });
    await d.click({ css: '#f-value' }, { travel: 500 });
    await d.type('Friday', { delay: 60 });
    await sleep(500);
    await d.click({ text: 'Save record' }, { after: 1400 });
    await d.see(text('1 record'), 'the first record');
    await sleep(1200);
    for (const name of ['Parking', 'Spare key']) {
      await d.click({ css: 'button.chip', text: name }, { after: 500 });
      await d.click({ text: 'Save record' }, { after: 1200 });
    }
    await d.see(text('3 records'), 'three records');
    await sleep(1500);
    await d.click({ css: 'button', text: 'Show source' }, { after: 1800 });
    await sleep(1200);
    await d.click({ css: '#rebuild' }, { after: 1500 });
    await d.see(text('Index current'), 'the index');
    await sleep(2200);
    await rec.stop();
  },

  async recall(d, rec) {
    await d.open('/#/recall');
    await rec.start('recall');
    await sleep(1400);
    await d.click({ css: '#q' });
    await d.type('dentist', { delay: 70 });
    await sleep(300);
    await d.click({ css: '#pred' }, { after: 200 });
    await d.choose('#pred', 'booked');
    await sleep(900);
    rec.mark('enter');
    await d.click({ css: 'button[type=submit]', text: 'Recall evidence' }, { after: 200 });
    rec.mark('result');
    await d.see(text('Inside this recall'), 'the funnel');
    await d.see(`!!document.querySelector('.evidence')`, 'the evidence');
    await sleep(3600);
    await rec.stop();
  },

  // Correct the dentist record, see the stale index warning, rebuild, then read the store as of an earlier day.
  async correct(d, rec) {
    await d.open('/#/memory');
    await rec.start('correct');
    await sleep(1400);
    await d.page.eval(`[...document.querySelectorAll('article[data-event]')].find((c) => c.textContent.includes('dentist')).querySelector('[data-act=correct]').dataset.demo = 'dentist'`);
    await d.click({ css: 'button[data-demo=dentist]' }, { after: 600 });
    await d.see(`!!document.querySelector('.inline-form')`, 'the correction form');
    await d.click({ css: '.inline-form textarea' }, { travel: 500 });
    await d.selectAll();
    await d.type(MOVED, { delay: 38 });
    await d.click({ css: '.inline-form input[name=value]' }, { travel: 500 });
    await d.selectAll();
    await d.type('Monday', { delay: 60 });
    await sleep(500);
    await d.click({ text: 'Save correction' }, { after: 1500 });
    await d.see(text('SUPERSEDED'), 'the superseded record');
    await sleep(2800);
    await d.click({ css: 'a.nav-item', text: 'Recall' }, { after: 900 });
    await d.click({ css: '#q' });
    await d.type('dentist', { delay: 60 });
    await d.choose('#pred', 'booked');
    await sleep(500);
    await d.enter();
    rec.mark('result');
    await d.see(`!!document.querySelector('.evidence')`, 'the evidence');
    await sleep(3200);
    await d.click({ css: '#rebuild' }, { after: 1200 });
    await d.see(`!document.querySelector('#rebuild')`, 'the fresh index');
    await sleep(2800);
    rec.mark('asof');
    await d.click({ css: '#asof' }, { after: 200 });
    await d.choose('#asof', '2026-10-22');
    await d.see(`!!document.querySelector('.evidence') && ${text('FUTURE')}`, 'the earlier reading');
    await sleep(4200);
    await rec.stop();
  },

  async privacy(d, rec) {
    await d.open('/#/privacy');
    await rec.start('privacy');
    await sleep(1500);
    await d.click({ css: 'button.pick', text: 'flowerpot' }, { after: 600 });
    await d.click({ text: 'Scan the store files' }, { after: 1200 });
    await d.see(`!!document.querySelector('table.scan')`, 'the first scan');
    await sleep(3200);
    await d.click({ css: '#deny' }, { after: 1200 });
    await d.see(`document.querySelector('#purge') && !document.querySelector('#purge').disabled`, 'the denial');
    await sleep(1800);
    await d.click({ css: '#purge' }, { after: 1800 });
    await d.see(`!!document.querySelector('#scan2') && !document.querySelector('#scan2').disabled`, 'the erase');
    await sleep(2400);
    await d.click({ css: '#scan2' }, { after: 1500 });
    await d.see(text('no longer holds the text'), 'the second scan');
    await sleep(900);
    await d.scroll('#view', 420, 1500);
    await sleep(3600);
    await rec.stop();
  },

  async research(d, rec) {
    await d.open('/#/research');
    await rec.start('research');
    await sleep(2200);
    await d.scroll('#view', 700, 3200);
    await sleep(900);
    await d.scroll('#view', 900, 3600);
    await sleep(1500);
    await rec.stop();
  },
};

async function main() {
  const wanted = process.argv.slice(2);
  const names = wanted.length ? wanted : Object.keys(SEGMENTS);
  for (const name of names) if (!SEGMENTS[name]) throw new Error(`unknown segment ${name}; known: ${Object.keys(SEGMENTS).join(', ')}`);
  if (!wanted.length) {
    const reset = await post('/api/reset', { recreate: false });
    if (reset.error) throw new Error(`could not start from an empty store: ${reset.error}`);
  }
  const { page, close } = await launch(VIEW);
  const rec = new Recorder(page);
  const driver = new Driver(page, rec);
  try {
    for (const name of names) {
      try { await SEGMENTS[name](driver, rec); } catch (error) {
        console.error(`${name}: FAILED ${error.message}`);
        if (rec.active) await rec.stop();
        process.exitCode = 1;
      }
    }
  } finally { await close(); }
}

await main();
