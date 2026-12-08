// Adapt the actual released assets, not the unshipped source archive.
import { chmodSync, cpSync, readFileSync, writeFileSync, readdirSync, mkdirSync } from 'node:fs';
import { resolve, join } from 'node:path';
const outIndex = process.argv.indexOf('--outDir');
const output = resolve(outIndex < 0 ? 'dist' : process.argv[outIndex + 1]);
const base = '/__preview/after-sales-history/';
const corp = String(process.env.VITE_DING_CORP_ID || '').trim();
if (!corp) throw new Error('Explicit production VITE_DING_CORP_ID is required');
const files = [];
function walk(root) { for (const entry of readdirSync(root, {withFileTypes: true})) {
  const file = join(root, entry.name); if (entry.isDirectory()) walk(file); else files.push(file);
}}
walk('released');
if (!files.filter(f => f.endsWith('.js')).some(f => readFileSync(f, 'utf8').includes(corp))) {
  throw new Error('Historical artifact DingTalk configuration differs from explicit production configuration');
}
mkdirSync(output, {recursive: true});
cpSync('released', output, {recursive: true});
for (const file of files.filter(f => /\.(js|mjs|html|css|json)$/.test(f))) {
  let text = readFileSync(file, 'utf8');
  // The frozen app treats every 403 as an expired login. Business denial and
  // internal-service failures must stay on the error page, not clear platform identity.
  text = text.replace(/(\b\w+)===401\|\|\1===403\|\|(\w+)\.includes\("Missing auth token"\)/g,
    '$1===401||$2.includes("Missing auth token")');
  text = text.replace(/\/api\/after-sales(?=[/\"'`?]|$)/g, `${base}api`).replace(/\/after-sales(?=[/\"'`?]|$)/g, base.slice(0,-1));
  // Prevent history/new UI preference storage collisions, without changing platform identity storage.
  text = text.replaceAll('after-sales:', 'after-sales-history:').replaceAll('内容已自动保存', '历史快照 · 不可编辑');
  if (file.endsWith('/index.html')) text = text.replace('<head>', `<head>\n<script src="${base}history-readonly.js"></script>\n<link rel="stylesheet" href="${base}history-readonly.css">`);
  writeFileSync(join(output, file.slice('released/'.length)), text);
}
for (const file of ['history-readonly.js', 'history-readonly.css']) cpSync(file, join(output, file));

function publicModes(root) { chmodSync(root,0o755); for (const entry of readdirSync(root,{withFileTypes:true})) { const file=join(root,entry.name); if(entry.isDirectory()) publicModes(file); else chmodSync(file,0o644); } }
publicModes(output);
