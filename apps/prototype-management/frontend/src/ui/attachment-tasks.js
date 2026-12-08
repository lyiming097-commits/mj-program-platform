import { reactive } from 'vue';

export const activeStatuses = new Set(['preparing', 'uploading', 'reading', 'processing', 'parsing', 'rendering', 'queued']);
export const phaseLabels = { preparing: '准备附件', queued: '等待上传', uploading: '上传中', reading: '读取附件', processing: '服务器保存中', parsing: '解析文件', rendering: '渲染预览', succeeded: '完成', failed: '失败', cancelled: '已取消', uncertain: '保存结果待核对' };
export const abortError = () => new DOMException('附件操作已停止', 'AbortError');

// Only presentation data is reactive. Callbacks, files and controllers never enter
// browser storage, URLs or the task rows, and are released with the owner.
export function createAttachmentTasks({ dismissMs = 5000 } = {}) {
  const tasks = reactive([]), actions = new Map(), timers = new Map();
  let sequence = 0, epoch = 0;
  const clearListeners = new Set(), operations = new Set();
  // Uploads and automatic media reads need cancellation, but no visible task.
  function registerOperation({ owner, cancel } = {}) {
    const operation = { owner, cancel }, started = epoch;
    operations.add(operation);
    return { current: () => started === epoch && operations.has(operation), release: () => operations.delete(operation) };
  }
  function dismiss(id) {
    const index = tasks.findIndex(task => task.id === id);
    if (index < 0 || activeStatuses.has(tasks[index].status)) return false;
    const controls = actions.get(id);
    tasks.splice(index, 1); actions.delete(id); controls?.dispose?.(); clearTimeout(timers.get(id)); timers.delete(id);
    return true;
  }
  function clearDismissTimer(id) {
    clearTimeout(timers.get(id)); timers.delete(id);
  }
  function scheduleDismiss(task) {
    clearDismissTimer(task.id);
    // Definite outcomes stop keeping the panel open. Uncertain writes still
    // require explicit verification rather than silently losing that warning.
    if (!tasks.includes(task) || activeStatuses.has(task.status) || task.status === 'uncertain') return;
    timers.set(task.id, setTimeout(() => dismiss(task.id), dismissMs));
  }
  /** @param {{kind?: string, name?: string, count?: number, owner?: object, cancel?: () => void, retry?: () => unknown, verify?: () => unknown, verifyHref?: string, dispose?: () => void}} options */
  function begin({ kind = 'preview', name = '附件', count = 1, owner, cancel, retry, verify, verifyHref = '', dispose } = {}) {
    const task = reactive({ id: `attachment-${++sequence}`, kind, name, count, status: 'preparing', verifyHref, loaded: 0, total: 0, error: '', canCancel: !!cancel, canRetry: false, canVerify: false });
    const started = epoch;
    tasks.push(task); actions.set(task.id, { owner, cancel, retry, verify, dispose });
    const current = () => started === epoch && tasks.includes(task);
    function update(progress = {}) {
      if (!current() || !activeStatuses.has(task.status)) return;
      const phase = progress.phase || task.status;
      task.status = phase;
      if (progress.loaded != null) task.loaded = Math.max(0, Number(progress.loaded) || 0);
      if (progress.total != null) task.total = Math.max(0, Number(progress.total) || 0);
      task.canCancel = !!actions.get(task.id)?.cancel && !(kind === 'upload' && phase === 'processing');
    }
    function finish(status, error = '') {
      if (!current() || !activeStatuses.has(task.status)) return;
      task.status = status; task.error = error; task.canCancel = false;
      const controls = actions.get(task.id);
      task.canRetry = ['failed', 'cancelled'].includes(status) && !!controls?.retry;
      task.canVerify = status === 'uncertain' && (!!controls?.verify || !!task.verifyHref);
      if (status === 'succeeded') {
        const dispose = controls?.dispose; actions.set(task.id, { owner, dispose });
      }
      scheduleDismiss(task);
    }
    return { task, current, update, succeed: () => finish('succeeded'), cancel: () => finish('cancelled'),
      fail(error, { uncertain = false, retryable = true } = {}) {
        finish(uncertain ? 'uncertain' : 'failed', String(error?.message || error || '附件操作失败'));
        if (!retryable) task.canRetry = false;
      } };
  }
  async function invoke(id, action) {
    const task = tasks.find(item => item.id === id), controls = actions.get(id);
    if (!task || !controls) return;
    if (action === 'cancel' && task.canCancel) { task.canCancel = false; controls.cancel?.(); }
    if (action === 'retry' && task.canRetry || action === 'verify' && task.canVerify) {
      const callback = controls[action]; task.canRetry = task.canVerify = false;
      // A retry can outlive the remaining notification time. Keep its controls
      // alive until it settles, and restart the timeout if it fails again.
      clearDismissTimer(id);
      const current = () => tasks.includes(task) && actions.get(id) === controls;
      try {
        const result = await callback?.();
        if (!current()) return;
        if (result === false) { task.canRetry = action === 'retry'; task.canVerify = action === 'verify'; return; }
        dismiss(id);
      } catch (error) {
        if (!current()) return;
        task.error = error.message || '请返回原页面核对'; task.canRetry = action === 'retry'; task.canVerify = action === 'verify';
      } finally { if (current()) scheduleDismiss(task); }
    }
  }
  function releaseOwner(owner) {
    for (const operation of operations) if (operation.owner === owner) {
      operations.delete(operation); operation.cancel?.();
    }
    for (const task of tasks) if (actions.get(task.id)?.owner === owner) {
      const controls = actions.get(task.id);
      if (activeStatuses.has(task.status)) controls.cancel?.(); controls.dispose?.(); actions.delete(task.id);
      task.canCancel = task.canRetry = task.canVerify = false;
      if (activeStatuses.has(task.status)) task.status = 'cancelled';
      scheduleDismiss(task);
    }
  }
  function clear() {
    epoch++;
    const pending = [...operations]; operations.clear();
    pending.forEach(operation => operation.cancel?.());
    const controls = [...actions.values()]; actions.clear();
    timers.forEach(clearTimeout); timers.clear(); tasks.splice(0);
    controls.forEach(control => { control.cancel?.(); control.dispose?.(); });
    clearListeners.forEach(listener => listener());
  }
  return { tasks, begin, registerOperation, invoke, dismiss, releaseOwner, clear, onClear: listener => { clearListeners.add(listener); return () => clearListeners.delete(listener); } };
}
export const attachmentTasks = createAttachmentTasks();

export function linkedController(signal) {
  const controller = new AbortController();
  const abort = () => controller.abort();
  if (signal?.aborted) abort();
  else signal?.addEventListener('abort', abort, { once: true });
  return { controller, cleanup: () => signal?.removeEventListener('abort', abort) };
}

export async function readResponseBlob(response, { signal, onProgress } = {}) {
  signal?.throwIfAborted();
  const length = Number(response.headers.get('Content-Length'));
  // Fetch returns decoded bytes; an encoded Content-Length is not comparable.
  const total = !response.headers.get('Content-Encoding') && Number.isSafeInteger(length) && length > 0 ? length : 0;
  onProgress?.({ phase: 'reading', loaded: 0, total });
  if (!response.body?.getReader) {
    const blob = await response.blob(); signal?.throwIfAborted();
    onProgress?.({ phase: 'reading', loaded: blob.size, total }); return blob;
  }
  const reader = response.body.getReader(), chunks = [];
  let loaded = 0;
  const abort = () => { reader.cancel().catch(() => {}); };
  signal?.addEventListener('abort', abort, { once: true });
  try {
    while (true) {
      const part = await reader.read(); signal?.throwIfAborted();
      if (part.done) break;
      chunks.push(part.value); loaded += part.value.byteLength;
      onProgress?.({ phase: 'reading', loaded, total: total >= loaded ? total : 0 });
    }
    if (total && loaded !== total) throw new Error('附件传输未完成，请重试');
    return new Blob(chunks, { type: response.headers.get('Content-Type') || 'application/octet-stream' });
  } finally { signal?.removeEventListener('abort', abort); reader.releaseLock(); }
}

export async function trackUpload(execute, form, options = {}) {
  // Speech chunks use multipart too, but keep their feedback in the voice editor.
  if (options.attachmentTask === false) return execute(options);
  const files = [...form.values()].filter(value => value instanceof Blob);
  if (!files.length) return execute(options);
  const { controller, cleanup } = linkedController(options.signal);
  let sent = false;
  const operation = attachmentTasks.registerOperation({ owner: options.taskContext?.owner, cancel: () => controller.abort() });
  try {
    const result = await execute({ ...options, signal: controller.signal, onProgress(progress) {
      if (progress.phase === 'uploading' || progress.phase === 'processing') sent = true;
      options.onProgress?.(progress);
    } });
    controller.signal.throwIfAborted();
    if (!operation.current()) throw abortError();
    return result;
  } catch (error) {
    const code = Number(error.status ?? error.code);
    const status = code >= 400 && code <= 599 ? code : 0;
    const uncertain = sent && (!status || status >= 500);
    if (uncertain) {
      error = Object.assign(new Error('保存结果待核对：传输已停止或响应丢失，请先核对版本、提议或附件记录，勿直接重复提交。'), { status, uploadUncertain: true });
    }
    throw error;
  } finally { operation.release(); cleanup(); }
}

export async function trackDownload(file, read, save, options = {}) {

  const { controller, cleanup } = linkedController(options.signal);
  const task = attachmentTasks.begin({ kind: 'download', name: file.name || '附件', ...options.taskContext,
    cancel: () => controller.abort(), retry: () => trackDownload(file, read, save, options) });
  try {
    const blob = await read({ signal: controller.signal, onProgress: progress => { task.task.name = file.name || task.task.name; task.update(progress); } });
    controller.signal.throwIfAborted();
    if (!task.current()) throw abortError();
    await save(blob); task.succeed();
  } catch (error) { if (error.name === 'AbortError') task.cancel(); else task.fail(error); throw error; }
  finally { cleanup(); }
}

// A separate read-only record page leaves the interrupted form and its files intact.
export function attachmentRecordHref(projectId, tab, hashRoutes = false) {
  const outer = new URL(window.location.href);
  const route = hashRoutes ? new URL(outer.hash.slice(1) || '/projects', outer.origin) : outer;
  const isInternal = /internal-(?:projects|prototypes)/.test(route.pathname);
  const target = hashRoutes ? (isInternal ? '/internal-projects' : '/projects')
    : (isInternal ? '/prototype-management/internal-prototypes/' : '/prototype-management/');
  const query = route.pathname === target ? new URLSearchParams(route.search) : new URLSearchParams();
  for (const key of ['mode', 'edit', 'compose', 'versionMode', 'versionEdit', 'versionScope', 'version_edit', 'version_scope', 'proposalMode', 'proposalVersion', 'proposal_mode', 'proposal_project', 'proposal_version', 'proposal']) query.delete(key);
  query.set('project', projectId); query.set('tab', tab);
  if (hashRoutes) outer.hash = target + '?' + query;
  else { outer.pathname = target; outer.search = query.toString(); outer.hash = ''; }
  return outer.toString();
}
