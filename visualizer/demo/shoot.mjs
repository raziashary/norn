// Screenshots of the running visualizer at a given size, for design review.
//   node visualizer/demo/shoot.mjs [width] [height] view,view ...   (views: memory recall privacy research)
import { mkdirSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { launch } from './cdp.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const UI = process.env.NORN_UI || 'http://127.0.0.1:8766';
const [width = 1440, height = 900, views = 'memory,recall,privacy,research'] = process.argv.slice(2);
const out = join(HERE, 'out', 'shots');
mkdirSync(out, { recursive: true });
const { page, close } = await launch({ width: Number(width), height: Number(height), scale: 1 });
try {
  for (const view of views.split(',')) {
    await page.goto(`${UI}/#/${view}`);
    await page.waitFor(`document.querySelector('#view').children.length > 0`, 20000, 'the view');
    await new Promise((r) => setTimeout(r, 900));
    const shot = await page.send('Page.captureScreenshot', { format: 'png' });
    const file = join(out, `${view}-${width}x${height}.png`);
    writeFileSync(file, Buffer.from(shot.data, 'base64'));
    console.log(file);
  }
} finally { await close(); }
