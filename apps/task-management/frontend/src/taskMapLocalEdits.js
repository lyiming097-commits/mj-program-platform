import { retryableTreeError } from "./taskTreeOperations.js";

export const taskMapLocalEditsKey = Symbol("task-map-local-edits");
const clone = value => JSON.parse(JSON.stringify(value));

// This is a projection of explicit commands, never a replacement document PUT.
export function projectMapEdits(map, edits) {
  let nodes = map.document.nodes.map(row => ({ ...row }));
  const capabilities = { ...map.nodeCapabilities };
  for (const edit of edits) {
    const byId = new Map(nodes.map(row => [row.id, row]));
    if (edit.action === "rename-text") {
      const row = byId.get(edit.id);
      if (!row || row.type !== "text" || row.id === map.document.rootId) throw new Error("文本节点已变化，请核对后重试");
      row.text = edit.text;
      continue;
    }
    const target = byId.get(edit.targetId);
    if (!target || (edit.placement !== "inside" && !target.parentId)) throw new Error("新增或移动位置已变化，请核对后重试");
    let moving;
    if (edit.action === "create-text") {
      if (byId.has(edit.id)) throw new Error("新增节点编号重复，请核对后重试");
      moving = [{ id: edit.id, parentId: "", type: "text", text: edit.text, version: 1 }];
      capabilities[edit.id] = { canEditText: true, canMoveNode: true, canCreateNode: true, canRemoveNode: true };
    } else if (edit.action === "move") {
      const selected = new Set(edit.nodeIds);
      if (!selected.size || [...selected].some(id => !byId.has(id) || id === map.document.rootId)) throw new Error("不能移动此节点");
      const ids = new Set(selected);
      let changed = true;
      while (changed) {
        changed = false;
        for (const row of nodes) if (ids.has(row.parentId) && !ids.has(row.id)) { ids.add(row.id); changed = true; }
      }
      if (ids.has(edit.targetId)) throw new Error("不能移动到自身或自己的下级");
      moving = nodes.filter(row => ids.has(row.id));
      nodes = nodes.filter(row => !ids.has(row.id));
    } else throw new Error("不支持此脑图编辑");
    const movedIds = new Set(moving.map(row => row.id));
    for (const row of moving) if (!movedIds.has(row.parentId)) row.parentId = edit.placement === "inside" ? target.id : target.parentId;
    const at = edit.placement === "inside" ? nodes.length
      : nodes.findIndex(row => row.id === target.id) + (edit.placement === "after" ? 1 : 0);
    nodes.splice(at, 0, ...moving);
  }
  return { ...map, document: { ...map.document, nodes }, nodeCapabilities: capabilities };
}

export function createTaskMapLocalEdits({ queue, send, identity, debounceMs = 350,
  delay = ms => new Promise(resolve => setTimeout(resolve, ms)), uuid = () => crypto.randomUUID() }) {
  const bases = new Map(), batches = [], listeners = new Set();
  let owner = identity();
  function scoped() {
    if (owner !== identity()) { bases.clear(); batches.splice(0); owner = identity(); }
  }
  const pendingFor = id => batches.filter(batch => batch.mapId === id);
  function projected(id) {
    return projectMapEdits(bases.get(id), pendingFor(id).flatMap(batch => batch.edits));
  }
  function publish(id, response) {
    if (!bases.has(id)) return;
    const map = projected(id);
    listeners.forEach(listener => listener(map, response));
  }
  return {
    subscribe(listener) { listeners.add(listener); return () => listeners.delete(listener); },
    observe(maps, { confirmed = false } = {}) {
      scoped();
      for (const map of maps || []) {
        const previous = bases.get(map.id);
        // Reads from another window cannot authorize rebasing an unsaved edit.
        if (pendingFor(map.id).length && !confirmed) continue;
        if (previous && Number(map.revision) >= Number(previous.revision)) bases.set(map.id, clone(map));
      }
    },
    hasPending(id) { return pendingFor(id).length > 0; },
    project(map) {
      scoped();
      return map.canManage && pendingFor(map.id).length && bases.has(map.id) ? projected(map.id) : map;
    },
    accept(response) {
      scoped();
      for (const map of response.taskMapDocuments || []) {
        const previous = bases.get(map.id);
        if (!previous || Number(map.revision) >= Number(previous.revision)) bases.set(map.id, clone(map));
        publish(map.id, response);
      }
    },
    enqueue(map, edit, context = {}) {
      scoped();
      if (!map.canManage) throw new Error("当前脑图只读");
      if (!pendingFor(map.id).length) bases.set(map.id, clone(map));
      projectMapEdits(projected(map.id), [edit]); // Validate before changing state.
      const previous = batches.at(-1);
      if (previous?.mapId === map.id && !previous.request && previous.edits.length < 200
        && queue.isLastOperation(previous.run)) {
        previous.edits.push(clone(edit));
        publish(map.id);
        return;
      }
      const batch = { mapId: map.id, edits: [clone(edit)], request: null, response: null, owner };
      const remove = () => {
        const index = batches.indexOf(batch);
        if (index !== -1) batches.splice(index, 1);
      };
      batch.run = async ({ isCurrent }) => {
        if (!batch.request) await delay(debounceMs);
        if (!isCurrent() || batch.owner !== identity()) return;
        const base = bases.get(map.id);
        batch.request ||= { operationId: uuid(), action: "edit-structure", mapId: map.id,
          mapContext: { scope: base.scope, kind: base.kind, ownerUserId: base.ownerUserId,
            departmentId: base.departmentId, viewId: base.viewId, effectiveDate: base.effectiveDate },
          mapVersions: { [map.id]: Number(base.revision) }, orgRevision: context.orgRevision,
          edits: clone(batch.edits) };
        batch.response ||= await send(clone(batch.request));
        if (!isCurrent() || batch.owner !== identity()) return;
        const saved = batch.response.taskMapDocuments?.find(item => item.id === map.id);
        if (!saved) throw new Error("保存结果缺少脑图，输入已保留，请重试或刷新核对");
        if (Number(saved.revision) !== Number(batch.response.mapVersions?.[map.id])) {
          throw new Error("保存后脑图又被修改，输入已保留，请刷新核对");
        }
        remove();
        bases.set(map.id, clone(saved));
        publish(map.id, batch.response);
        return batch.response;
      };
      batches.push(batch);
      publish(map.id);
      queue.enqueueOperation({ kind: "structure", quiet: true, run: batch.run, maxRetries: 3, shouldRetry: retryableTreeError,
        onDiscard: () => {
          // The shared queue discards the whole unsaved tail. Clear dependent
          // batches together: a child cannot be projected after its new parent
          // has already been discarded by an earlier callback.
          const affected = [...new Set(batches.map(item => item.mapId))];
          batches.splice(0);
          if (batch.owner === identity()) affected.forEach(id => publish(id));
        } });
    },
    clear() { bases.clear(); batches.splice(0); owner = identity(); },
  };
}
