import { createHash } from 'node:crypto';
import { execFileSync } from 'node:child_process';
import { createRequire } from 'node:module';
import { mkdir, readFile, writeFile, copyFile, symlink } from 'node:fs/promises';
import { resolve, dirname, relative } from 'node:path';

export async function frontendFiles(app) {
  const repository = resolve(app, '../..');
  const prefix = relative(repository, resolve(app, 'frontend')) + '/';
  const names = execFileSync('git', ['ls-files', '-z', '--cached', '--others', '--exclude-standard', '--', prefix], { cwd: repository, encoding: 'utf8' });
  return [...new Set(names.split('\0').filter(Boolean))].sort().map(name => ({
    name: name.slice(prefix.length), path: resolve(repository, name),
  }));
}

export async function fingerprint(app) {
  const hash = createHash('sha256');
  for (const file of await frontendFiles(app)) {
    hash.update(file.name + '\0');
    hash.update(await readFile(file.path));
  }
  return hash.digest('hex');
}

export async function createSnapshot(app, destination) {
  const before = await fingerprint(app);
  const frontend = resolve(destination, 'frontend');
  for (const file of await frontendFiles(app)) {
    const target = resolve(frontend, file.name);
    await mkdir(dirname(target), { recursive: true });
    await copyFile(file.path, target);
  }
  const after = await fingerprint(app);
  if (before !== after) throw new Error('Frontend changed while taking snapshot; rerun after the write finishes.');
  await symlink(resolve(app, 'frontend/node_modules'), resolve(frontend, 'node_modules'), 'dir');
  // Assertions and steps are copied verbatim. Only their Playwright import is
  // routed through a context fixture so the source snapshot can stay immutable.
  for (const file of await frontendFiles(app)) {
    if (!file.name.startsWith('tests/browser/') || !file.name.endsWith('.js')) continue;
    const target = resolve(frontend, file.name);
    const source = await readFile(target, 'utf8');
    await writeFile(target, source.replace(/from (["'])@playwright\/test\1/g, "from './runtime-fixture.mjs'"));
  }
  await copyFile(resolve(app, 'scripts/browser_snapshot_fixture.mjs'), resolve(frontend, 'tests/browser/runtime-fixture.mjs'));
  await writeFile(resolve(destination, 'snapshot.json'), JSON.stringify({ frontendHash: before, capturedAt: new Date().toISOString() }, null, 2) + '\n');
  return { frontend, frontendHash: before };
}

export async function serveSnapshot(app, frontend) {
  const require = createRequire(resolve(app, 'frontend/package.json'));
  const { createServer } = await import(require.resolve('vite'));
  const server = await createServer({
    configFile: resolve(frontend, 'vite.config.ts'), root: frontend,
    cacheDir: resolve(frontend, '../vite-cache'),
    resolve: { alias: { '@platform-ui': resolve(app, '../../packages/platform-ui/src') } },
    server: { host: '127.0.0.1', port: 0, strictPort: false, hmr: false,
      fs: { allow: [resolve(app, '../..'), frontend] } },
  });
  await server.listen();
  return { server, origin: `http://127.0.0.1:${server.httpServer.address().port}` };
}
