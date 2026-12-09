// Renders the Norn demo video from the clips capture.mjs recorded: builds the timeline from the storyboard
// below, then seeks composition.html frame by frame in headless Chrome and pipes the frames to ffmpeg.
//
//   node visualizer/demo/render.mjs                    # docs/media/norn-demo.mp4 (1080p30 H.264, silent)
//   node visualizer/demo/render.mjs --stills 12,40,75  # PNG stills at those seconds, for review
//   node visualizer/demo/render.mjs --gif              # docs/media/norn-demo.gif (a short loop) from the rendered MP4
import { spawn, spawnSync } from 'node:child_process';
import { mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { launch } from './cdp.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const CLIPS = join(HERE, 'out', 'clips');
const MEDIA = join(HERE, '..', '..', 'docs', 'media');
const FPS = 30;

// Anchors into a clip: an event (the nth of its kind) plus an offset, or 'end'.
const ev = (kind, n = 1, offset = 0) => ({ kind, n, offset });
// Camera targets in the capture's CSS pixels (1440 x 900): x, y and the zoom.
const AT = {
  composer: { x: 656, y: 300, s: 1.6 },
  firstRecord: { x: 656, y: 540, s: 1.45 },
  source: { x: 656, y: 560, s: 1.5 },
  panel: { x: 1255, y: 270, s: 1.6 },
  ask: { x: 640, y: 215, s: 1.7 },
  result: { x: 656, y: 520, s: 1.3 },
  form: { x: 656, y: 450, s: 1.45 },
  banner: { x: 656, y: 440, s: 1.4 },
  scan: { x: 656, y: 520, s: 1.35 },
  steps: { x: 656, y: 470, s: 1.35 },
  after: { x: 656, y: 640, s: 1.3 },
};

const STORY = [
  { card: 'card-intro', seconds: 4.8 },
  { clip: 'memory', from: 0.5, title: 'Add records', beats: [
    { to: ev('click', 1, 0.9), speed: 1, sub: 'An empty synthetic store, created in a click' },
    { to: ev('type-end', 1, 0.3), speed: 1.7, cam: AT.composer, cap: 'One plain sentence per record' },
    { to: ev('click', 6, 1.3), speed: 1.9, cam: AT.composer, cap: 'Who, a relation and a value' },
    { to: ev('click', 10, 1.3), speed: 2.2, cam: AT.firstRecord, cap: 'Each record keeps the sentence it came from' },
    { to: ev('click', 11, 1.9), speed: 1, cam: AT.source, cap: 'Source bytes and digest, per record' },
    { to: 'end', speed: 1.2, cam: AT.panel, cap: 'The index is behind until you build it' },
  ] },
  { clip: 'recall', from: 0.3, title: 'Recall with evidence', beats: [
    { to: ev('type-end', 1, 0.3), speed: 1.2, cam: AT.ask, cap: 'Ask in plain words' },
    { to: ev('enter', 1, 0.2), speed: 1.3, cam: AT.ask, cap: 'Say which relation you mean' },
    { to: ev('result', 1, 2.2), speed: 1, cam: AT.result, cap: 'Supported by stored source text' },
    { to: 'end', speed: 1, cam: AT.panel, cap: 'Records left at each stage, after the permission check' },
  ] },
  { card: 'card-chapter', seconds: 3.8 },
  { clip: 'correct', from: 0.5, title: 'Correct a record', beats: [
    { to: ev('click', 1, 0.7), speed: 1, sub: 'A correction replaces a record without deleting it' },
    { to: ev('type-end', 1, 0.3), speed: 1.6, cam: AT.form, cap: 'Write the corrected sentence' },
    { to: ev('click', 4, 2.0), speed: 1.5, cam: AT.form, cap: 'The old record is superseded, not deleted' },
    { to: ev('type-end', 3, 0.3), speed: 2.4, sub: 'Ask the same question again' },
    { to: ev('click', 7, 1.4), speed: 1, cam: AT.banner, cap: 'The index is behind, and the answer says so' },
    { to: ev('asof', 1, -0.2), speed: 1.3, cam: AT.result, cap: 'Monday is current. Friday is superseded' },
    { to: 'end', speed: 1, cam: AT.result, cap: 'Read as of 22 Oct: the move to Monday has not happened yet' },
  ] },
  { clip: 'privacy', from: 0.5, title: 'Erase a record', beats: [
    { to: ev('click', 1, 0.9), speed: 1, sub: 'Pick a record, then look for its text in the store files' },
    { to: ev('click', 2, 2.8), speed: 1.1, cam: AT.scan, cap: 'The text sits in the live store' },
    { to: ev('click', 3, 1.5), speed: 1.1, cam: AT.steps, cap: 'Deny: hidden from every read at once' },
    { to: ev('click', 4, 2.3), speed: 1.2, cam: AT.steps, cap: 'Back up, then erase from the live store' },
    { to: 'end', speed: 1, cam: AT.after, cap: 'Gone from the live store. The backup still holds it' },
  ] },
  { clip: 'research', from: 0.2, title: 'What the project found', beats: [
    { to: 'end', speed: 1.1, sub: 'Ten questions, what each measured and what it kept. Null results stay results' },
  ] },
  { card: 'card-end', seconds: 5.6 },
];

function loadClip(name) {
  const m = JSON.parse(readFileSync(join(CLIPS, name, 'manifest.json'), 'utf8'));
  return {
    duration: m.end - m.begin,
    frames: m.frames.map((f) => ({ file: f.file, t: f.t - m.begin })),
    events: m.events.map((e) => ({ ...e, t: e.t - m.begin })),
    view: m.view,
  };
}

function resolve(clip, anchor) {
  if (anchor === 'end') return clip.duration;
  const hits = clip.events.filter((e) => e.kind === anchor.kind);
  const hit = hits[anchor.n - 1];
  if (!hit) throw new Error(`no ${anchor.kind} #${anchor.n} in the clip`);
  return Math.min(clip.duration, hit.t + anchor.offset);
}

export function buildTimeline() {
  const clips = {};
  const scenes = [], cards = [], titles = [{ t: 0, text: '' }], subs = [{ t: 0, text: '' }], captions = [{ t: 0, text: '' }];
  let t = 0;
  for (const part of STORY) {
    if (part.card) {
      cards.push({ id: part.card, start: t, end: t + part.seconds });
      scenes.push({ kind: 'card', start: t, end: t + part.seconds });
      titles.push({ t, text: '' }); subs.push({ t, text: '' }); captions.push({ t, text: '' });
      t += part.seconds;
      continue;
    }
    const clip = clips[part.clip] ||= loadClip(part.clip);
    const scene = { kind: 'window', clip: part.clip, start: t, segments: [] };
    titles.push({ t, text: part.title });
    let clipAt = part.from;
    for (const beat of part.beats) {
      const clipEnd = resolve(clip, beat.to);
      if (clipEnd <= clipAt) throw new Error(`${part.clip}: a beat ends before it starts (${clipEnd.toFixed(2)} <= ${clipAt.toFixed(2)})`);
      const outLength = (clipEnd - clipAt) / beat.speed;
      scene.segments.push({ clipStart: clipAt, clipEnd, outStart: t, outEnd: t + outLength, speed: beat.speed, cam: beat.cam || null });
      if (beat.sub) subs.push({ t, text: beat.sub });
      if (beat.cap && captions[captions.length - 1].text !== beat.cap) captions.push({ t, text: beat.cap });
      t += outLength;
      clipAt = clipEnd;
    }
    scene.end = t;
    scenes.push(scene);
  }
  return { duration: t, scenes, cards, titles, subs, captions, clips, clipRoot: pathToFileURL(CLIPS).href };
}

async function openComposition() {
  // Measured here: with the GPU path each screenshot took about 1 s, with --disable-gpu about 50 ms.
  const { page, close } = await launch({ width: 1920, height: 1080, scale: 1, port: 9334, flags: ['--disable-gpu'] });
  await page.goto(pathToFileURL(join(HERE, 'composition.html')).href);
  const timeline = buildTimeline();
  await page.eval(`window.__init(${JSON.stringify(timeline)})`);
  return { page, close, timeline };
}

async function frame(page, t, format = 'jpeg') {
  await page.eval(`window.__seek(${t})`);
  const shot = await page.send('Page.captureScreenshot', format === 'png' ? { format } : { format, quality: 95 });
  return Buffer.from(shot.data, 'base64');
}

async function stills(seconds) {
  const { page, close, timeline } = await openComposition();
  const dir = join(HERE, 'out', 'stills');
  mkdirSync(dir, { recursive: true });
  try {
    for (const s of seconds) {
      const file = join(dir, `t${String(s).replace('.', '_')}.png`);
      writeFileSync(file, await frame(page, Math.min(s, timeline.duration - 0.01), 'png'));
      console.log(file);
    }
  } finally { await close(); }
}

async function video() {
  const out = join(MEDIA, 'norn-demo.mp4');
  const partial = join(MEDIA, 'norn-demo.partial.mp4'); // renamed only when the whole render succeeds
  const { page, close, timeline } = await openComposition();
  const total = Math.round(timeline.duration * FPS);
  console.log(`rendering ${total} frames (${timeline.duration.toFixed(1)} s) to ${out}`);
  const started = Date.now();
  try {
    const ffmpeg = spawn('ffmpeg', ['-v', 'error', '-y', '-f', 'image2pipe', '-framerate', String(FPS), '-i', '-',
      '-c:v', 'libx264', '-preset', 'slow', '-crf', '17', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', partial], { stdio: ['pipe', 'inherit', 'inherit'] });
    const done = new Promise((resolveExit, reject) => {
      ffmpeg.once('error', (error) => reject(new Error(`ffmpeg could not start: ${error.message}`)));
      ffmpeg.once('close', (code) => (code === 0 ? resolveExit() : reject(new Error(`ffmpeg exited ${code}`))));
    });
    done.catch(() => {}); // awaited below; this keeps an early failure from going unhandled meanwhile
    for (let n = 0; n < total; n++) {
      const jpeg = await frame(page, n / FPS);
      if (!ffmpeg.stdin.write(jpeg)) await Promise.race([new Promise((r) => ffmpeg.stdin.once('drain', r)), done]);
      if (n % 300 === 0) console.log(`frame ${n}/${total} (${((Date.now() - started) / 1000).toFixed(0)} s)`);
    }
    ffmpeg.stdin.end();
    await done;
    renameSync(partial, out);
  } catch (error) {
    rmSync(partial, { force: true });
    throw error;
  } finally {
    await close();
  }
  console.log(`done: ${out}`);
}
// A short loop: the recall scene, smaller, with a palette per clip.
function gif() {
  const timeline = buildTimeline();
  const scene = timeline.scenes.find((s) => s.clip === 'recall');
  const input = join(MEDIA, 'norn-demo.mp4');
  const out = join(MEDIA, 'norn-demo.gif');
  const filter = 'fps=12,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=160:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle';
  const result = spawnSync('ffmpeg', ['-v', 'error', '-y', '-ss', scene.start.toFixed(2), '-t', (scene.end - scene.start).toFixed(2), '-i', input,
    '-filter_complex', filter, '-loop', '0', out], { stdio: 'inherit' });
  if (result.status !== 0) throw new Error(`ffmpeg exited ${result.status}`);
  console.log(`done: ${out}`);
}

if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  const args = process.argv.slice(2);
  if (args[0] === '--stills') await stills(args[1].split(',').map(Number));
  else if (args[0] === '--gif') gif();
  else if (args[0] === '--timeline') console.log(JSON.stringify(buildTimeline(), (k, v) => (k === 'frames' || k === 'events' ? undefined : v), 1));
  else await video();
}
