// A minimal Chrome DevTools Protocol client with no dependencies (Node 22+ has WebSocket built in).
// Used by capture.mjs (records the real UI) and render.mjs (renders the composition frame by frame).
import { spawn, spawnSync } from 'node:child_process';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const CHROME = process.env.CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export class Page {
  constructor(socket) {
    this.socket = socket;
    this.nextId = 1;
    this.pending = new Map();
    this.listeners = new Map();
    this.loadWaiter = null;
    socket.addEventListener('message', (event) => this.receive(JSON.parse(event.data)));
    this.on('Page.loadEventFired', () => { const waiter = this.loadWaiter; this.loadWaiter = null; waiter?.(); });
  }

  receive(message) {
    if (message.id && this.pending.has(message.id)) {
      const { resolve, reject, method } = this.pending.get(message.id);
      this.pending.delete(message.id);
      if (message.error) reject(new Error(`${method}: ${message.error.message}`));
      else resolve(message.result);
    } else if (message.method) {
      for (const listener of this.listeners.get(message.method) || []) listener(message.params);
    }
  }

  send(method, params = {}) {
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject, method });
      this.socket.send(JSON.stringify({ id, method, params }));
    });
  }

  on(method, listener) {
    if (!this.listeners.has(method)) this.listeners.set(method, []);
    this.listeners.get(method).push(listener);
  }

  // Evaluates an expression in the page and returns its value; a thrown page error fails the call.
  async eval(expression) {
    const result = await this.send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
    if (result.exceptionDetails) throw new Error(`page error: ${result.exceptionDetails.exception?.description || result.exceptionDetails.text}`);
    return result.result.value;
  }

  async waitFor(expression, timeoutMs = 30000, label = expression) {
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
      if (await this.eval(expression).catch(() => false)) return;
      await sleep(150);
    }
    throw new Error(`timed out waiting for ${label}`);
  }

  // A URL that differs only by its hash is a same-document navigation and fires no load event, so every
  // visit goes through about:blank and always loads the page afresh.
  async goto(url, timeoutMs = 30000) {
    for (const target of ['about:blank', url]) {
      const loaded = new Promise((resolve, reject) => {
        const timer = setTimeout(() => reject(new Error(`page did not load in ${timeoutMs / 1000} s: ${target}`)), timeoutMs);
        this.loadWaiter = () => { clearTimeout(timer); resolve(); };
      });
      await this.send('Page.navigate', { url: target });
      await loaded;
    }
  }
}

// Ends Chrome and its child processes (on Windows a plain kill leaves the renderers running).
function stopChrome(chrome) {
  if (process.platform === 'win32') spawnSync('taskkill', ['/PID', String(chrome.pid), '/T', '/F'], { stdio: 'ignore' });
  else chrome.kill();
}

// Starts a headless Chrome on its own temporary profile and returns { page, close }.
export async function launch({ width, height, scale = 1, port = 9333, flags = [] }) {
  // A Chrome left over from an interrupted run would otherwise be driven instead of the new one.
  const taken = await fetch(`http://127.0.0.1:${port}/json/version`).then(() => true, () => false);
  if (taken) throw new Error(`port ${port} already answers; stop the Chrome that holds it first`);
  const profile = mkdtempSync(join(tmpdir(), 'norn-demo-chrome-'));
  const chrome = spawn(CHROME, ['--headless=new', `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`,
    '--hide-scrollbars', '--mute-audio', '--no-first-run', '--no-default-browser-check', `--window-size=${width},${height}`,
    ...flags, 'about:blank'], { stdio: 'ignore' });
  const failedToSpawn = new Promise((_, reject) => chrome.once('error', (error) => reject(new Error(`Chrome could not start (${CHROME}): ${error.message}`))));
  let socket = null;
  const close = async () => {
    socket?.close();
    stopChrome(chrome);
    await sleep(800);
    try { rmSync(profile, { recursive: true, force: true }); } catch (error) { console.warn(`left the Chrome profile ${profile}: ${error.message}`); }
  };
  try {
    const target = await Promise.race([failedToSpawn, findPage(port)]);
    socket = new WebSocket(target.webSocketDebuggerUrl);
    await new Promise((resolve, reject) => { socket.onopen = resolve; socket.onerror = () => reject(new Error('could not connect to Chrome')); });
    const page = new Page(socket);
    await page.send('Page.enable');
    await page.send('Runtime.enable');
    await page.send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: scale, mobile: false });
    return { page, close };
  } catch (error) {
    await close();
    throw error;
  }
}

async function findPage(port) {
  for (let attempt = 0; attempt < 60; attempt++) {
    await sleep(250);
    try {
      const targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
      const page = targets.find((t) => t.type === 'page');
      if (page) return page;
    } catch { /* Chrome is still starting */ }
  }
  throw new Error('Chrome did not start');
}