/** Build a no-dependency static deployment from the shared frontend. */
import { mkdir, copyFile, writeFile, readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const root = fileURLToPath(new URL('../', import.meta.url));
const out = path.join(root, 'vercel-output');
await mkdir(path.join(out, 'assets'), { recursive: true });
for (const name of ['styles.css', 'tokens.css', 'app.js']) await copyFile(path.join(root, 'frontend', name), path.join(out, 'assets', name));
await copyFile(path.join(root, 'frontend', 'browser-demo.js'), path.join(out, 'assets', 'api.js'));
await copyFile(path.join(root, 'datasets', 'historical_incidents.json'), path.join(out, 'assets', 'demo-data.json'));
const html = await readFile(path.join(root, 'frontend', 'index.html'), 'utf8');
await writeFile(path.join(out, 'index.html'), html.replace('<main id="main"', '<div class="hosted-notice" role="note">Interactive browser demo · synthetic data only · no live Hindsight or AI model connected. Data stays in this browser; use Settings to reset.</div><main id="main"'));
console.log('Built browser demo in vercel-output/');
