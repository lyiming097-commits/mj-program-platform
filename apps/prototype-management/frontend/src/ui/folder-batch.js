import { unzipSync } from 'fflate';
import { sha256 } from '@noble/hashes/sha256';

export const BATCH_FILES = 32, BATCH_BYTES = 8 * 1048576;
const invalid = message => Object.assign(new Error(message), { name: 'IntegrityError' });
export async function decodeFolderBatch(blob, files) {
  if (blob?.localEntries) return verifyEntries(new Map(blob.localEntries.map(([id, bytes]) => [id, new Uint8Array(bytes)])), files);
  const expected = new Map(files.map(file => [String(file.id), file]));
  if (!files.length || files.length > BATCH_FILES || expected.size !== files.length || files.reduce((n, f) => n + f.size, 0) > BATCH_BYTES || blob.size > BATCH_BYTES + 65536) throw invalid('原型资源批次超出限制');
  const seen = new Set(); let result;
  try {
    result = unzipSync(new Uint8Array(await blob.arrayBuffer()), { filter(entry) {
      const file = expected.get(entry.name);
      if (!file || seen.has(entry.name) || entry.originalSize !== file.size) throw invalid('原型资源批次清单不一致');
      seen.add(entry.name); return true;
    } });
  } catch (error) { throw invalid('原型资源批次损坏：' + error.message); }
  if (seen.size !== expected.size) throw invalid('原型资源批次不完整');
  return verifyEntries(new Map(Object.entries(result)), files);
}
async function verifyEntries(result, files) {
  if (result.size !== files.length) throw invalid('原型资源批次不完整');
  const verified = await Promise.all(files.map(async file => {
    const bytes = result.get(String(file.id));
    if (!bytes || bytes.byteLength !== file.size) throw invalid('原型资源大小不一致：' + file.path);
    if (file.sha256) {
      // LAN development over HTTP has no SubtleCrypto; retain full integrity
      // checks there too instead of requiring a new HTTPS endpoint.
      const hash = globalThis.crypto?.subtle ? new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)) : sha256(bytes);
      const digest = Array.from(hash, b => b.toString(16).padStart(2, '0')).join('');
      if (digest !== file.sha256) throw invalid('原型资源校验失败：' + file.path);
    }
    return [String(file.id), new Blob([bytes], { type: file.type })];
  }));
  return verified;
}
