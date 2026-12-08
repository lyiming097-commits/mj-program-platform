import { computed, onScopeDispose, ref, watch } from "vue";
import { ARCHIVE_TRASH_ID, archiveLabels, archiveLabelOptions, buildManualArchiveTree, previewArchiveChange } from "./taskManualArchive.js";
import { retryableTreeError } from "./taskTreeOperations.js";

const empty = () => ({ version: 0, labels: [], records: [] });
const clone = value => JSON.parse(JSON.stringify(value));
const asError = (reason, fallback) => reason instanceof Error ? reason
  : new Error(typeof reason === "string" && reason ? reason : reason?.message || fallback);
// Only live panes participate; no archive data survives their disposal or login
// change. A peer snapshot cannot authorize a pane's first archive read.
const archivePeers = new Map();
export function useTaskManualArchive({ api, owner, identity, readOnly, canRead = () => true, queue }) {
  const saved = ref(empty()), pending = ref([]), loading = ref(false), loaded = ref(false), error = ref("");
  const cancellations = new Map();
  let readSequence = 0, responseOrder = 0, acceptedOrder = 0, peerVersion = 0;
  let disposed = false, unsubscribe = () => {};
  const key = computed(() => JSON.stringify([identity(), owner()]));
  const data = computed(() => {
    const result = { ...saved.value, labels: saved.value.labels.map(row => ({ ...row })), records: saved.value.records.map(row => ({ ...row })) };
    for (const change of pending.value) {
      const p = change.payload;
      if (p.action === "create-label" && !result.labels.some(row => row.id === p.clientId)) result.labels.push({ id: p.clientId, parentId: p.parentId || "",
        title: p.title, sortOrder: result.labels.length });
      if (p.action === "rename-label") result.labels = result.labels.map(row => row.id === p.labelId ? { ...row, title: p.title } : row);
      previewArchiveChange(result, p);
    }
    return result;
  });
  const editable = computed(() => !disposed && canRead() && !readOnly() && loaded.value && data.value.archiveWorkflow === 2 && data.value.immutableSnapshots === true);
  const tree = computed(() => buildManualArchiveTree(data.value, { readOnly: !editable.value }));
  const options = computed(() => {
    const labels = archiveLabels(data.value.labels), excluded = new Set([ARCHIVE_TRASH_ID]);
    for (const row of archiveLabelOptions(labels)) if (excluded.has(row.parentId)) excluded.add(row.id);
    return archiveLabelOptions(labels).filter(row => !excluded.has(row.id));
  });
  function accept(archive, order) {
    if (!archive?.immutableSnapshots) throw new Error("归档快照服务待发布，请稍后刷新");
    // Content is immutable. A slower older response must not resurrect purged
    // entries or overwrite a newly frozen legacy record.
    const previous = saved.value;
    const newer = Number(archive.version) > Number(previous.version)
      || (Number(archive.version) === Number(previous.version) && order >= acceptedOrder);
    if (newer) {
      saved.value = clone(archive);
      acceptedOrder = order;
    }
    loaded.value = true;
    return newer;
  }
  function receive(archive) {
    if (disposed || !canRead()) return;
    if (!loaded.value) {
      // If our own authorized GET started before the peer write, read again
      // afterwards instead of hydrating this pane with another pane's data.
      if (loading.value) peerVersion = Math.max(peerVersion, Number(archive.version) || 0);
      return;
    }
    if (Number(archive.version) > Number(saved.value.version)) accept(archive, ++responseOrder);
  }
  function publish() {
    if (disposed || !canRead() || !identity() || !owner()) return;
    for (const peer of archivePeers.get(key.value) || []) if (peer !== receive) peer(saved.value);
  }
  async function load({ force = false } = {}) {
    if (disposed || !canRead() || !owner() || (!force && (loaded.value || loading.value))) return;
    const context = key.value, sequence = ++readSequence, order = ++responseOrder;
    loading.value = true; error.value = "";
    try {
      const response = await api.getPersonalArchive(owner());
      if (disposed || !canRead() || context !== key.value || sequence !== readSequence) return;
      if (accept(response.archive, order)) publish();
      if (response.archive.archiveWorkflow !== 2) error.value = "任务归档新流程尚未发布，当前仅可查看";
    } catch (reason) {
      if (context !== key.value || sequence !== readSequence) return;
      if ([401, 403].includes(reason?.status)) {
        saved.value = empty(); loaded.value = false; peerVersion = 0;
        [...cancellations.values()].forEach(cancel => cancel("归档访问权限已变化，操作已取消"));
      }
      error.value = reason?.status === 404 ? "手动归档服务尚未启用" : asError(reason, "归档加载失败").message;
    } finally {
      if (context === key.value && sequence === readSequence) {
        loading.value = false;
        const refresh = loaded.value && peerVersion > Number(saved.value.version);
        peerVersion = 0;
        if (refresh) void load({ force: true });
      }
    }
  }
  function mutate(value) {
    if (disposed || !editable.value) return Promise.reject(new Error("当前归档不可编辑，请确认归档服务已更新"));
    const context = key.value, requestId = crypto.randomUUID();
    const payload = clone(value), ownerId = owner();
    const change = { requestId, payload };
    pending.value.push(change);
    const remove = () => { pending.value = pending.value.filter(row => row.requestId !== requestId); };
    let request;
    return new Promise((resolve, reject) => {
      let settled = false, cancelled = false;
      const settle = (response, reason) => {
        if (settled) return;
        settled = true;
        if (reason) reject(reason); else resolve(response);
      };
      const cancel = (message = "登录或查看人员已变化，归档操作已取消") => {
        cancelled = true; cancellations.delete(requestId); remove();
        settle(null, new Error(message));
      };
      cancellations.set(requestId, cancel);
      queue.enqueueOperation({ kind: "structure", maxRetries: 3, shouldRetry: retryableTreeError,
        onDiscard: () => {
          cancelled = true; cancellations.delete(requestId); remove();
          settle(null, new Error("归档操作已取消"));
          if (context === key.value) void load({ force: true });
        },
        onError: reason => {
          if (cancelled || context !== key.value) { cancel(); return; }
          const failure = asError(reason, "归档保存失败，请重试");
          error.value = failure.message; settle(null, failure);
        },
        run: async ({ isCurrent }) => {
          const current = () => !disposed && !cancelled && context === key.value && isCurrent();
          if (!current()) { cancel(); return; }
          if (!canRead() || readOnly()) throw new Error("当前归档不可编辑");
          request ||= { ...payload, requestId, version: saved.value.version, userId: ownerId };
          const order = ++responseOrder;
          let response;
          try { response = await api.changePersonalArchive(clone(request)); }
          catch (reason) { if (!current()) { cancel(); return; } throw reason; }
          if (!current()) { cancel(); return; }
          if (accept(response.archive, order)) publish();
          cancellations.delete(requestId); remove(); error.value = ""; settle(response);
          return response;
        },
      });
    });
  }
  watch(key, () => {
    unsubscribe();
    readSequence++;
    [...cancellations.values()].forEach(cancel => cancel());
    saved.value = empty(); pending.value = [];
    acceptedOrder = 0; peerVersion = 0;
    loaded.value = false; loading.value = false; error.value = "";
    const context = key.value;
    if (identity() && owner()) {
      if (!archivePeers.has(context)) archivePeers.set(context, new Set());
      const peers = archivePeers.get(context);
      peers.add(receive);
      unsubscribe = () => { peers.delete(receive); if (!peers.size) archivePeers.delete(context); };
    }
  }, { flush: "sync", immediate: true });
  onScopeDispose(() => {
    disposed = true; readSequence++; unsubscribe();
    [...cancellations.values()].forEach(cancel => cancel());
  });
  return { data, tree, options, loaded, editable, loading, error, load, mutate };
}
