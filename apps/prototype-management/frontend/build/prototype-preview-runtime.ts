import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import { buildSync } from 'esbuild';

// Build code as text: it executes only inside the opaque preview frame. It must
// never install the prototype's storage or globals in the application window.
export function prototypePreviewRuntime(root: string) {
  const id = 'virtual:prototype-preview-runtime';
  return {
    name: 'prototype-preview-runtime',
    resolveId(source: string) { if (source === id) return '\0' + id; },
    load(source: string) {
      if (source !== '\0' + id) return;
      const require = createRequire(resolve(root, 'package.json'));
      const storage = buildSync({
        entryPoints: [resolve(root, 'src/ui/preview-storage-runtime.js')],
        bundle: true, write: false, format: 'iife', platform: 'browser',
        target: 'es2022', minify: true,
      }).outputFiles[0].text;
      const vendors = {
        lucide: readFileSync(require.resolve('lucide/dist/umd/lucide.min.js'), 'utf8'),
        xlsx: readFileSync(require.resolve('xlsx/dist/xlsx.full.min.js'), 'utf8'),
      };
      return `export const storageRuntime = ${JSON.stringify(storage)}; export const vendorScripts = ${JSON.stringify(vendors)};`;
    },
  };
}
