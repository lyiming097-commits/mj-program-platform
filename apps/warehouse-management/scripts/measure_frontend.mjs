// Measure production assets while API requests still use the local Gateway.
import {readFile, writeFile, mkdir} from 'node:fs/promises';
import {resolve, dirname, extname} from 'node:path';
import {createRequire} from 'node:module';
import {gzipSync} from 'node:zlib';
const require = createRequire(new URL('../frontend/package.json', import.meta.url));
const {chromium} = require('@playwright/test');
const app = resolve(import.meta.dirname, '..');
const args = process.argv.slice(2);
const option = (name, fallback) => args.includes(name) ? args[args.indexOf(name) + 1] : fallback;
const dist = resolve(option('--dist', resolve(app, 'frontend/dist')));
const output = resolve(option('--output', resolve(app, '.runtime/loading.json')));
const origin = process.env.WAREHOUSE_E2E_BASE_URL || 'http://127.0.0.1:18081';
if (!['localhost', '127.0.0.1'].includes(new URL(origin).hostname)) throw new Error('Only a local Gateway may be measured');
const html = await readFile(resolve(dist, 'index.html'));
const browser = await chromium.launch({executablePath:process.env.WAREHOUSE_CHROMIUM_PATH || '/usr/bin/chromium', args:['--no-sandbox']});
try {
  const context = await browser.newContext({baseURL:origin});
  const login = await context.request.post('/api/auth/dev/login', {headers:{Origin:origin}, data:{}});
  if (!login.ok()) throw new Error(`Local login failed: ${login.status()}`);
  const page = await context.newPage(), assets = new Map();
  await page.route('**/warehouse-management/**', async route => {
    const path = new URL(route.request().url()).pathname.replace('/warehouse-management/', '');
    if (!path.startsWith('assets/')) return route.fulfill({contentType:'text/html', body:html});
    const file = resolve(dist, path);
    if (!file.startsWith(dist + '/assets/')) return route.abort();
    const body = await readFile(file);
    if (extname(file) === '.js') assets.set(path, {file:path, bytes:body.length, gzipBytes:gzipSync(body).length});
    await route.fulfill({body, contentType:extname(file) === '.js' ? 'text/javascript' : 'text/css'});
  });
  await page.goto(origin + '/warehouse-management/');
  await page.locator('.wm-page').waitFor({timeout:30000});
  await page.waitForLoadState('networkidle');
  const entryPath = html.toString().match(/src="\/warehouse-management\/([^\"]+\.js)"/)?.[1];
  const result = {entry:assets.get(entryPath), firstScreen:{bytes:[...assets.values()].reduce((n,r)=>n+r.bytes,0), gzipBytes:[...assets.values()].reduce((n,r)=>n+r.gzipBytes,0), assets:[...assets.values()]}};
  await mkdir(dirname(output), {recursive:true});
  await writeFile(output, JSON.stringify(result, null, 2) + '\n');
  console.log(JSON.stringify(result, null, 2));
} finally { await browser.close(); }
