import { reactive } from "vue";

export const taskProcessReadStateKey = Symbol("task-process-read-state");
export function normalizeProcessReadState(value) {
  if (!value || typeof value !== "object") return null;
  const cursor = (key) => /^\d+$/.test(String(value[key])) ? String(value[key]) : "0";
  return {
    eligible: value.eligible === true,
    unreadCount: value.eligible === true ? Math.max(0, Math.floor(Number(value.unreadCount) || 0)) : 0,
    readProcessId: cursor("readProcessId"), readHistoryId: cursor("readHistoryId"),
    latestProcessId: cursor("latestProcessId"), latestHistoryId: cursor("latestHistoryId"),
  };
}

const older = (incoming, current) => ["readProcessId", "readHistoryId", "latestProcessId", "latestHistoryId"]
  .some((key) => BigInt(incoming[key]) < BigInt(current[key]));

// Both panes share this store. Effective identity is part of every key; a
// pre-acknowledgement response must not restore a cleared badge.
export function createTaskProcessReadState(context, save) {
  const states = reactive(new Map());
  const pending = reactive(new Set());
  const key = (taskId) => JSON.stringify([context(), String(taskId)]);
  const taskId = (task) => String(task.taskId || task.id || "");
  const observe = (id, value, version = 0, force = false) => {
    const next = normalizeProcessReadState(value);
    if (!next) return;
    const entry = states.get(key(id));
    if (!force && entry) {
      if (version < entry.version && next.eligible !== entry.value.eligible) return;
      if (next.eligible === entry.value.eligible && older(next, entry.value)) return;
    }
    states.set(key(id), { value: next, version: Math.max(version, entry?.version || 0) });
  };
  const get = (task) => {
    const local = normalizeProcessReadState(task.processReadState);
    const entry = states.get(key(taskId(task)));
    if (!entry) return local;
    if (local && local.eligible !== entry.value.eligible) return Number(task.version || 0) > entry.version ? local : entry.value;
    return local && !older(local, entry.value) ? local : entry.value;
  };
  return {
    get, observe,
    pending: (task) => pending.has(key(taskId(task))),
    async mark(task, cutoff) {
      const id = taskId(task), identity = key(id), requestedContext = context();
      if (pending.has(identity)) return;
      pending.add(identity);
      try {
        const response = await save(id, cutoff);
        if (String(response.taskId) !== id || !normalizeProcessReadState(response.processReadState)) {
          throw new Error("已读状态保存结果异常，请重试");
        }
        if (context() === requestedContext) observe(id, response.processReadState, Number(task.version || 0));
        return response;
      } finally { pending.delete(identity); }
    },
  };
}
