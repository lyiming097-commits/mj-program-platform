import { attachmentTasks, linkedController } from './attachment-tasks.js';
import { folderPrepare, folderStatus, folderUpload } from './folder-api.js';

// A single HTML uses the same immutable snapshot and staging flow as a folder.
export function selectPrototypeFile(list) {
  const files = [...list];
  if (files.length !== 1) throw new Error('请选择一个 HTML 或 HTM 原型文件');
  const file = files[0], path = file.name.normalize('NFC');
  if (!/\.html?$/i.test(path)) throw new Error('仅支持 HTML 或 HTM 原型文件；包含配套资源时请上传文件夹');
  if (path.length > 255 || /[\\/:?#\x00]/.test(path)) throw new Error('原型文件名无效，请重命名后重新选择');
  if (file.size > 500 * 1048576) throw new Error('原型文件大小不能超过 500 MB');
  return { sourceType: /** @type {'file'} */ ('file'), name: path, files: [{ path, file }], size: file.size,
    candidates: [path], entryPath: path, confirmed: true, stagingId: null };
}

export function selectFolder(list) {
  const files = [...list];
  if (!files.length || files.length > 5000) throw new Error('请选择包含 1–5,000 个文件的文件夹');
  const first = files[0].webkitRelativePath?.split('/')[0];
  if (!first) throw new Error('浏览器未提供目录层级，请使用“上传文件夹”重新选择');
  const seen = new Set(); let size = 0;
  const entries = files.map(file => {
    const parts = file.webkitRelativePath.replaceAll('\\','/').split('/');
    if (parts.shift() !== first) throw new Error('每次请选择一个文件夹');
    const path = parts.join('/').normalize('NFC');
    if (!path || path.length > 1024 || parts.some(p => ['', '.', '..'].includes(p)) || /[:?#\x00]/.test(path) || seen.has(path)) throw new Error('文件夹中存在无效或重复路径：' + path);
    seen.add(path); size += file.size;
    return { path, file };
  });
  if (size > 500 * 1048576) throw new Error('文件夹总大小不能超过 500 MB');
  const candidates = entries.filter(f => /\.html?$/i.test(f.path)).map(f => f.path).sort((a,b) => a.split('/').length - b.split('/').length || a.localeCompare(b));
  if (!candidates.length) throw new Error('文件夹中没有 HTML 入口文件');
  const preferred = ['index.html','index.htm','打开最新试用.html','开始试用.html','开始使用.html','home.html'];
  const recommended = preferred.find(name => candidates.includes(name));
  return { name: first, files: entries, size, candidates, entryPath: recommended || candidates[0], confirmed: false, stagingId: null };
}

export async function saveVersionFolders(projectId, folders, save, options = {}) {
  if (!folders?.length) return save([], options);
  const { controller, cleanup } = linkedController(options.signal);
  const operation = attachmentTasks.registerOperation({ owner: options.taskContext?.owner, cancel: () => controller.abort() });
  const total = folders.reduce((n,f) => n + f.size, 0);
  let loaded = 0, saving = false;
  try {
    controller.signal.throwIfAborted();
    const refs = [];
    for (const folder of folders) {
      if (!folder.confirmed || !folder.candidates.includes(folder.entryPath)) throw new Error('请确认原型文件夹的 HTML 入口');
      folder.project = projectId; let status;
      if (folder.stagingId) {
        try { status = await folderStatus(folder.stagingId, controller.signal, projectId); }
        catch (error) { if (Number(error.status || error.code) !== 404) throw error; folder.stagingId = null; }
      }
      if (!status) { status = await folderPrepare(projectId, { purpose: options.purpose || "version", name: folder.name, files: folder.files.map(f => ({ path: f.path, size: f.file.size })) }, controller.signal); folder.stagingId = status.id; }
      const existing = new Map(status.files.map(f => [f.path, f]));
      const missing = folder.files.filter(f => !existing.get(f.path)?.uploaded);
      loaded += folder.files.filter(f => existing.get(f.path)?.uploaded).reduce((n,f) => n + f.file.size, 0);
      for (let start = 0; start < missing.length; start += 20) {
        const batch = missing.slice(start,start + 20), bytes = batch.reduce((n,f) => n + f.file.size, 0), before = loaded;
        const form = new FormData(); form.append('file_ids', JSON.stringify(batch.map(f => existing.get(f.path).id)));
        batch.forEach(f => form.append('files', f.file, f.file.name));
        await folderUpload(folder.stagingId, form, { project: projectId, signal: controller.signal, onProgress: p => options.onProgress?.({ phase: 'uploading', loaded: before + (p.total ? Math.min(bytes, Math.round(bytes * p.loaded / p.total)) : 0), total }) });
        loaded += bytes; options.onProgress?.({ phase: 'uploading', loaded, total });
      }
      refs.push({ staging_id: folder.stagingId, entry_path: folder.entryPath });
    }
    controller.signal.throwIfAborted(); saving = true; options.onProgress?.({ phase: 'processing', loaded: total, total });
    const result = await save(refs, { ...options, signal: controller.signal, attachmentTask: false });
    controller.signal.throwIfAborted();
    return result;
  } catch (error) {
    if (error.name !== 'AbortError' || saving) {
      const code = Number(error.status ?? error.code);
      const status = code >= 400 && code <= 599 ? code : 0;
      if (saving && (!status || status >= 500)) error = Object.assign(new Error('保存结果待核对，请返回原版本核对后再操作。'), { uploadUncertain: true });
    }
    throw error;
  } finally { operation.release(); cleanup(); }
}
