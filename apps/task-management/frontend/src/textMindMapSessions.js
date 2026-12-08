import { computed, ref, shallowReactive, shallowRef } from "vue";
import { clone } from "./textMindMap.js";
import { createTextMindMapSaver } from "./textMindMapSaver.js";
import { readTextMapPreference, textDraftStorage, writeTextMapPreference } from "./textMindMapStorage.js";

export const textMindMapSessionsKey = Symbol("text-mind-map-sessions");
export const emptyTextSaveState = () => ({ dirty: false, saving: false, error: "", retryAttempt: 0, cacheError: "" });
export const textMapSnapshot = (row) => ({ id: row.id, title: row.title, sortOrder: row.sortOrder, document: clone(row.document), revision: row.revision });

// A document owns its save queue and undo history. Panes own only presentation
// state, so opening the same document twice never creates competing revisions.
export function createTextMindMapSessions({ identity, draftIdentity, get, put,
  storage = textDraftStorage, readPreference = readTextMapPreference, writePreference = writeTextMapPreference }) {
  const endpoint = "/api/task-management/text-mindmaps";
  const maps = ref([]), sessions = shallowReactive(new Map()), pendingLoads = new Map();
  const supportsBranchSides = ref(false), managing = ref(false), creating = ref(false);
  const editors = new Set();
  let disposed = false;
  const states = computed(() => [...sessions.values()].map((record) => record.state.value));
  const dirty = computed(() => states.value.some((state) => state.dirty));
  const busy = computed(() => managing.value || creating.value || states.value.some((state) => state.saving));
  const statusText = computed(() => states.value.some((state) => state.error) ? "保存失败，草稿已保留"
    : states.value.some((state) => state.retryAttempt) ? `正在重试保存（${Math.max(...states.value.map((state) => state.retryAttempt))}/3）`
      : busy.value || dirty.value ? "保存中…" : "已保存");
  function patchList(row) {
    const item = { id: row.id, title: row.title, sortOrder: row.sortOrder, revision: row.revision, updatedAt: row.updatedAt };
    const index = maps.value.findIndex((value) => value.id === row.id);
    if (index >= 0) maps.value[index] = item;
    else maps.value.push(item);
  }
  const draftIndex = () => readPreference(draftIdentity, "new-drafts", []);
  function indexDraft(row, remove = false) {
    const entries = draftIndex().filter((item) => item.id !== row.id);
    if (!remove) entries.push({ id: row.id, title: row.title, revision: 0, sortOrder: row.sortOrder });
    writePreference(draftIdentity, "new-drafts", entries);
  }
  function publish(record) {
    if (!record?.current.value || disposed) return;
    const row = record.current.value;
    patchList(row);
    if (!row.revision) indexDraft(row);
    record.saver.update(textMapSnapshot(row));
  }
  function install(row, recovered) {
    if (sessions.has(row.id)) return sessions.get(row.id);
    const record = { current: shallowRef({ ...clone(recovered?.latest || row), revision: recovered?.revision ?? row.revision }),
      displayPreferences: ref(readPreference(identity, `settings:${row.id}`, {})),
      state: ref(emptyTextSaveState()), undo: ref([]), redo: ref([]), saver: null };
    record.saver = createTextMindMapSaver({ initial: textMapSnapshot(row), recovered,
      send: async ({ id, ...payload }) => {
        if (disposed) throw Object.assign(new Error("脑图已关闭，保存已停止"), { status: 499 });
        if (payload.document.schemaVersion === 2 && !supportsBranchSides.value) {
          const response = await get(endpoint);
          if (disposed) throw Object.assign(new Error("脑图已关闭，保存已停止"), { status: 499 });
          supportsBranchSides.value = response.capabilities?.branchSides === true;
          if (!supportsBranchSides.value) throw Object.assign(new Error("左右布局暂未启用，调整已保留在本地草稿，服务更新后可重试保存"), { status: 409 });
        }
        return put(`${endpoint}/${id}`, payload.document.schemaVersion === 2 ? { ...payload, documentSchemaVersion: 2 } : payload);
      },
      persist: (value) => storage(draftIdentity, row.id, value),
      onState: (value) => { if (!disposed) record.state.value = value; },
      onSaved: (saved) => {
        if (disposed || !record.current.value) return;
        record.current.value = { ...record.current.value, revision: saved.revision, updatedAt: saved.updatedAt };
        patchList(record.current.value);
        indexDraft(row, true);
      },
    });
    sessions.set(row.id, record);
    patchList(record.current.value);
    if (recovered || !row.revision) publish(record);
    return record;
  }
  async function load(id) {
    if (sessions.has(id)) return sessions.get(id);
    if (pendingLoads.has(id)) return pendingLoads.get(id);
    const request = (async () => {
      const local = draftIndex().some((row) => row.id === id);
      const [response, recovered] = await Promise.all([
        local ? null : get(`${endpoint}/${encodeURIComponent(id)}`), storage(draftIdentity, id).catch(() => null),
      ]);
      if (disposed) return null;
      if (local && !recovered) throw new Error("本地草稿已不存在，请新建脑图");
      return install(response?.item || recovered.latest, recovered);
    })().finally(() => pendingLoads.delete(id));
    pendingLoads.set(id, request);
    return request;
  }
  function commitEditors(id) {
    for (const editor of editors) if (!id || editor.id() === id) editor.commit();
  }
  async function flush(id) {
    commitEditors(id);
    const targets = id ? [sessions.get(id)].filter(Boolean) : [...sessions.values()];
    return (await Promise.all(targets.map((record) => record.saver.flush()))).every(Boolean);
  }
  async function remove(id, nextId) {
    const record = sessions.get(id);
    record?.saver.dispose();
    sessions.delete(id);
    await Promise.all([...editors].filter((editor) => editor.id() === id).map((editor) => editor.replace(nextId)));
  }
  async function discard(id) {
    const targets = id ? [sessions.get(id)].filter(Boolean) : [...sessions.values()];
    if (targets.some((record) => record.state.value.saving)) return false;
    await Promise.all(targets.map(async (record) => {
      await record.saver.discard();
      if (!record.current.value.revision) indexDraft(record.current.value, true);
      record.state.value = emptyTextSaveState();
    }));
    return true;
  }
  function prune() {
    const openIds = new Set([...editors].map((editor) => editor.id()));
    for (const [id, record] of sessions) {
      if (!openIds.has(id) && !record.state.value.dirty && !record.state.value.saving) {
        record.saver.dispose(); sessions.delete(id);
      }
    }
  }
  return { identity, draftIdentity, maps, sessions, supportsBranchSides, managing, creating, editors,
    dirty, busy, statusText, patchList, draftIndex, indexDraft, publish, install, load, flush, commitEditors, remove, discard, prune,
    dispose() { disposed = true; for (const record of sessions.values()) record.saver.dispose(); editors.clear(); },
  };
}
