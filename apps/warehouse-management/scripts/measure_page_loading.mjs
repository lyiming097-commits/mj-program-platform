// Read-only page measurements through the local Gateway. Login stays in memory.
import { mkdir, writeFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { dirname, resolve } from 'node:path';

const app = resolve(import.meta.dirname, '..');
const require = createRequire(resolve(app, 'frontend/package.json'));
const { chromium } = require('@playwright/test');
const origin = process.env.WAREHOUSE_E2E_BASE_URL || 'http://127.0.0.1:18081';
if (!['localhost', '127.0.0.1'].includes(new URL(origin).hostname)) throw new Error('Only a local Gateway may be measured');
const args = process.argv.slice(2);
const output = args.includes('--output') ? resolve(args[args.indexOf('--output') + 1]) : resolve(app, '.runtime/loading-pages.json');
const browser = await chromium.launch({ executablePath: process.env.WAREHOUSE_CHROMIUM_PATH || '/usr/bin/chromium', args: ['--no-sandbox'] });
const results = [];
try {
  const auth = await browser.newContext({ baseURL: origin });
  const login = await auth.request.post('/api/auth/dev/login', { headers: { Origin: origin }, data: {} });
  if (!login.ok()) throw new Error(`Local login failed: ${login.status()}`);
  const storageState = await auth.storageState();
  await auth.close();
  for (const viewport of [{ width: 1440, height: 960 }, { width: 1024, height: 768 }]) {
    for (const path of ['', 'inbound/', 'outbound/', 'inventory/', 'operations/', 'settings/']) {
      const context = await browser.newContext({ baseURL: origin, storageState, viewport });
      try {
        const page = await context.newPage();
        const writes = [], errors = [];
        page.on('request', request => {
          if (new URL(request.url()).pathname.startsWith('/api/warehouse-management/') && !['GET', 'HEAD'].includes(request.method())) writes.push(request.method());
        });
        page.on('pageerror', error => errors.push(error.message));
        await page.goto(`/warehouse-management/${path}?companyId=all`, { waitUntil: 'domcontentloaded' });
        await page.locator('.wm-page, .wm-movement-page').first().waitFor({ timeout: 30000 });
        if(path) {
          await page.locator('[data-list-loading]').first().waitFor();
          await page.waitForFunction(()=>[...document.querySelectorAll('[data-list-loading]')].every(el=>el.getAttribute('data-list-loading')==='false'));
          const failure=await page.locator('.wm-pagination [role="alert"]').allTextContents();
          if(failure.length)throw new Error(failure.join('; '));
        }
        const visibleMs = await page.evaluate(() => Math.round(performance.now()));
        await page.waitForLoadState('networkidle');
        if (writes.length || errors.length) throw new Error(`Page ${path || 'overview'} failed: ${JSON.stringify({ writes, errors })}`);
        const measurement = await page.evaluate(() => {
          const resources = performance.getEntriesByType('resource');
          const api = resources.filter(row => new URL(row.name).pathname.startsWith('/api/warehouse-management/'));
          const scripts = resources.filter(row => row.initiatorType === 'script');
          const sum = (rows, key) => rows.reduce((total, row) => total + row[key], 0);
          return {
            apiRequests: api.length, apiBodyBytes: sum(api, 'encodedBodySize'), apiTransferBytes: sum(api, 'transferSize'),
            api: api.map(row => ({ path: new URL(row.name).pathname + new URL(row.name).search, startMs: Math.round(row.startTime), durationMs: Math.round(row.duration), bodyBytes: row.encodedBodySize })),
            scriptRequests: scripts.length, scriptBodyBytes: sum(scripts, 'encodedBodySize'),
            overflow: document.documentElement.scrollWidth > innerWidth,
          };
        });
        if (measurement.overflow) throw new Error(`Page ${path || 'overview'} overflows at ${viewport.width}`);
        const row = { page: path || 'overview', viewport, visibleMs, ...measurement };
        results.push(row);
        console.log(JSON.stringify({ page: row.page, width: viewport.width, visibleMs, apiRequests: row.apiRequests, apiBodyBytes: row.apiBodyBytes }));
      } finally { await context.close(); }
    }
  }
  await mkdir(dirname(output), { recursive: true });
  await writeFile(output, JSON.stringify({ measuredAt: new Date().toISOString(), mode: 'local Gateway, all companies, fresh browser context per page', results }, null, 2) + '\n');
  console.log(`Saved ${results.length} page measurements to ${output}`);
} finally { await browser.close(); }
