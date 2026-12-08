import {spawn} from 'node:child_process';
import {mkdirSync, openSync, closeSync, writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {createSnapshot, serveSnapshot, fingerprint} from './browser_snapshot.mjs';

const app = resolve(import.meta.dirname, '..');
const runtime = resolve(app, '.runtime');

if (process.argv.includes('--help')) {
  console.log('Run the local browser suite against a fixed frontend snapshot and the real Gateway/API. Each run has separate logs, reports and evidence in warehouse .runtime/. Optional Playwright arguments follow --.');
} else if (process.argv[2] === '--worker') {
  const statusPath = process.argv[3];
  if (!statusPath?.startsWith(runtime + '/')) throw new Error('Status must stay in warehouse .runtime/');
  const startedAt = new Date().toISOString();
  const status = values => writeFileSync(statusPath, JSON.stringify({pid:process.pid, startedAt, ...values}, null, 2) + '\n');
  const testArgs = process.argv.slice(4);
  const invocation = {testArgs, fullSuite:testArgs.length === 0};
  status({state:'preparing', ...invocation});
  process.on('uncaughtException', error => {
    status({state:'failed', ...invocation, error:error.message, finishedAt:new Date().toISOString()});
    console.error(error);
    process.exit(1);
  });
  const evidence = statusPath.replace(/\.json$/, '');
  const snapshot = await createSnapshot(app, evidence);
  const {server, origin} = await serveSnapshot(app, snapshot.frontend);
  status({state:'running', ...invocation, ...snapshot, evidence});
  const child = spawn(process.execPath, [resolve(app, 'frontend/node_modules/@playwright/test/cli.js'), 'test', ...testArgs, '--output', resolve(evidence, 'results')], {
    cwd:snapshot.frontend, stdio:'inherit',
    env:{...process.env, WAREHOUSE_E2E_SNAPSHOT_ORIGIN:origin, PLAYWRIGHT_HTML_OUTPUT_DIR:resolve(evidence, 'report')},
  });
  child.on('error', async error => {
    await server.close();
    status({state:'failed', ...invocation, error:error.message, finishedAt:new Date().toISOString()});
    process.exitCode = 1;
  });
  child.on('exit', async (code, signal) => {
    await server.close();
    status({state:code === 0 ? (testArgs.includes('--list') ? 'listed' : 'passed') : 'failed', exitCode:code, signal, ...invocation, ...snapshot, evidence, currentFrontendHash:await fingerprint(app), finishedAt:new Date().toISOString()});
    process.exitCode = code ?? 1;
  });
  for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => child.kill(signal));
} else {
  mkdirSync(runtime, {recursive:true});
  const stamp = new Date().toISOString().replaceAll(/[:.]/g, '-');
  const logPath = resolve(runtime, `browser-full-${stamp}.log`);
  const statusPath = resolve(runtime, `browser-full-${stamp}.json`);
  const log = openSync(logPath, 'wx');
  const args = process.argv.slice(2).filter(arg => arg !== '--');
  const worker = spawn(process.execPath, [import.meta.filename, '--worker', statusPath, ...args], {
    detached:true, stdio:['ignore', log, log],
  });
  worker.on('error', error => {console.error(error.message); process.exitCode = 1;});
  worker.unref();
  closeSync(log);
  console.log(JSON.stringify({pid:worker.pid, logPath, statusPath}, null, 2));
}
