// One queue per mounted workspace, shared by both panes. Only task business
// fields and quick creation use optimistic writes. Creation commands share
// this ordering so children never race their parent's server identity.
import { projectTaskPlanningChange } from "./taskPlanningHorizon.js";

export const taskSaveQueueKey = Symbol("task-save-queue");

const clone = (value) => JSON.parse(JSON.stringify(value));
function comparable(key, value) {
  if (key === "recipients") return (value || []).map((row) => `${row.type}:${row.id}`).sort();
  if (["assigneeUserIds", "participantUserIds"].includes(key)) return (value || []).map(String).sort();
  if (["startDate", "estimatedCompletionDate", "assigneeUserId"].includes(key)) return value || null;
  return value ?? null;
}
const same = (key, a, b) => JSON.stringify(comparable(key, a)) === JSON.stringify(comparable(key, b));
const editConflict = () => new Error("同一字段已被其他人修改，未覆盖对方内容；请保留所需内容后放弃本轮修改，再重新编辑");

export function createTaskSaveQueue({ save, read, recover, normalize = (item) => item, now = () => new Date().toISOString(),
  retryDelay = (attempt) => new Promise((resolve) => setTimeout(resolve, 1000 * 2 ** (attempt - 1))) }) {
  const pending = [];
  const confirmed = new Map();
  const unavailable = new Set();
  const listeners = new Set();
  let context = {};
  let running = false;
  let error = "";
  let retryAttempt = 0;
  let generation = 0;
  let accessGeneration = 0;
  let idleWaiters = [];
  const externalWriters = new Set();
  let writerWaiters = [];

  function observeContext(next = {}) {
    for (const key of ["revision", "orgRevision"]) {
      if (next[key] != null && (!context[key] || Number(next[key]) >= Number(context[key]))) {
        context[key] = String(next[key]);
      }
    }
    if (next.mapVersions) {
      context.mapVersions = { ...context.mapVersions };
      for (const [mapId, version] of Object.entries(next.mapVersions)) {
        context.mapVersions[mapId] = Math.max(Number(context.mapVersions[mapId] || 0), Number(version));
      }
    }
  }
  function state() {
    return { pendingCount: pending.length, saving: running, error, retryAttempt,
      quietSaving: pending.length > 0 && pending.every(op => op.quiet),
      structurePendingCount: pending.filter((op) => op.kind === "structure").length };
  }
  function project(task) {
    if (task && unavailable.has(String(task.id))) return { id: String(task.id), canViewDetails: false, detailsRedacted: true };
    if (!task || task.detailsRedacted || task.canViewDetails === false) return task;
    const saved = confirmed.get(String(task.id));
    const base = saved && Number(saved.version) > Number(task.version) ? { ...task, ...saved } : task;
    const edits = pending.filter((op) => op.taskId === String(task.id));
    const projected = edits.reduce((value, op) => projectTaskPlanningChange(value, op.optimistic, op.changedAt), { ...base });
    if (edits.some((op) => "startDate" in op.optimistic || "estimatedCompletionDate" in op.optimistic)) {
      if (projected.startDate && projected.estimatedCompletionDate
        && projected.startDate > projected.estimatedCompletionDate) projected.estimatedCompletionDate = "";
      // The calendar and cards must use the same pending plan, including
      // after a failed save. Earlier execution rounds remain untouched.
      if (projected.timelinePeriods?.length) projected.timelinePeriods = projected.timelinePeriods.map((period, index) =>
        index === projected.timelinePeriods.length - 1 ? { ...period, startDate: projected.startDate,
          estimatedCompletionDate: projected.estimatedCompletionDate } : period);
    }
    return projected;
  }
  function publish(taskId = "", phase = "state") {
    const item = taskId && confirmed.get(taskId);
    const event = { ...state(), taskId, item: item ? project(item) : null, context: { ...context }, phase };
    listeners.forEach((listener) => listener(event));
    if (!running && (error || !pending.length)) {
      idleWaiters.splice(0).forEach((resolve) => resolve(!pending.length));
    }
  }
  function accept(response, taskId) {
    observeContext(response);
    if ((response?.unavailableTaskIds || []).map(String).includes(taskId)) {
      observeUnavailable([taskId]);
      return;
    }
    const raw = response?.item ?? response?.task ?? response;
    const item = normalize(raw);
    if (String(item?.id || "") !== taskId || raw?.version == null || !Number.isFinite(Number(item.version))) {
      throw new Error("任务保存结果格式错误，请重试核对保存结果");
    }
    confirmed.set(taskId, clone(item));
  }
  function observeUnavailable(taskIds = []) {
    for (const value of taskIds) {
      const taskId = String(value);
      if (unavailable.has(taskId)) continue;
      unavailable.add(taskId);
      accessGeneration += 1;
      confirmed.delete(taskId);
      publish(taskId, "unavailable");
    }
  }
  async function drain({ retry = false } = {}) {
    if (running || !pending.length || (error && !retry)) return;
    const epoch = generation;
    running = true;
    error = "";
    publish();
    try {
      if (retry && !pending[0].run) {
        const op = pending[0];
        let recovered = null;
        if (recover && op.submitted) {
          try {
            recovered = await recover(op.taskId, op.operationId, () => epoch === generation, op.getContext());
          } catch (reason) {
            // Only this explicit receipt absence allows normal reconciliation.
            // A task-detail 404 is never evidence that a write committed.
            if (reason?.code !== "TASK_MUTATION_NOT_FOUND") throw reason;
          }
          if (epoch !== generation) return;
        }
        if (recovered?.taskMutationReceipt) {
          const receipt = recovered.taskMutationReceipt;
          if (receipt?.operationId !== op.operationId || String(receipt?.taskId) !== op.taskId) {
            throw new Error("任务保存记录不匹配，请重试核对保存结果");
          }
          accept(recovered, op.taskId);
          pending.shift();
          publish(op.taskId, "saved");
        } else {
          // A preview may still use an older API which ignores operationId.
          // Its ordinary detail response is not a receipt; reconcile normally.
          const response = await read(op.taskId);
          if (epoch !== generation) return;
          const previous = op.baseline || confirmed.get(op.taskId);
          accept(response, op.taskId);
          const latest = confirmed.get(op.taskId);
          if (latest.canEditTask === false || latest.detailsRedacted) throw new Error("当前任务已无编辑权限，修改尚未保存");
          // An interrupted response may already have committed. Do not repeat
          // its audit entry. Rebase only fields nobody else changed meanwhile.
          const keys = Object.keys(op.payload);
          const expected = projectTaskPlanningChange(previous, op.payload, op.changedAt);
          if (keys.every((key) => same(key, latest[key], expected[key]))) {
            pending.shift();
            publish(op.taskId, "saved");
          } else if (Number(latest.version) !== Number(previous.version)
            && keys.some((key) => !same(key, latest[key], previous[key]) && !same(key, latest[key], expected[key]))) {
            publish(op.taskId);
            throw editConflict();
          }
        }
      }
      while (pending.length && epoch === generation) {
        // Another workflow/attachment write can start before this microtask
        // resumes. Recheck the gate instead of racing it with a stale version.
        while (externalWriters.size && epoch === generation) {
          await new Promise((resolve) => writerWaiters.push(resolve));
        }
        if (epoch !== generation) return;
        const op = pending[0];
        if (op.taskId && unavailable.has(op.taskId)) {
          pending.shift();
          publish(op.taskId, "unavailable");
          continue;
        }
        if (op.run) {
          let response;
          for (let attempt = 0; ; attempt += 1) {
            try {
              response = await op.run({ context: { ...context }, retry: op.failed === true || attempt > 0,
                isCurrent: () => epoch === generation });
              break;
            } catch (reason) {
              if (epoch !== generation) return;
              if (attempt >= op.maxRetries || !op.shouldRetry?.(reason)) throw reason;
              retryAttempt = attempt + 1;
              publish();
              await retryDelay(retryAttempt);
              if (epoch !== generation) return;
            }
          }
          if (epoch !== generation) return;
          retryAttempt = 0;
          observeContext(response);
          pending.shift();
          publish("", "saved");
          continue;
        }
        const latest = confirmed.get(op.taskId);
        if (!op.baseline && op.submittedBaseline && Number(latest.version) !== Number(op.submittedBaseline.version)) {
          const expected = projectTaskPlanningChange(op.submittedBaseline, op.payload, op.changedAt);
          if (Object.keys(op.payload).some(key => !same(key, latest[key], op.submittedBaseline[key])
            && !same(key, latest[key], expected[key]))) {
            // Keep the editor's original baseline across retries. A newer
            // mutation from the other pane cannot authorize an old draft.
            op.baseline = clone(op.submittedBaseline);
            throw editConflict();
          }
        }
        op.baseline ||= clone(latest);
        const operationContext = op.getContext();
        observeContext(operationContext);
        op.submitted = true;
        const response = await save(op.taskId, clone(op.payload), {
          ...operationContext, ...context,
          ...(operationContext.mapVersions ? { mapVersions: { ...operationContext.mapVersions, ...context.mapVersions } } : {}),
          version: confirmed.get(op.taskId).version,
          operationId: op.operationId,
        }, () => epoch === generation);
        if (epoch !== generation) return;
        accept(response, op.taskId);
        pending.shift();
        publish(op.taskId, "saved");
      }
    } catch (reason) {
      if (epoch === generation) {
        error = reason?.message || "保存失败，修改仍保留在当前页面";
        const op = pending[0];
        if (op?.run) { op.failed = true; op.onError?.(error); }
      }
    } finally {
      if (epoch === generation) {
        running = false;
        retryAttempt = 0;
        publish();
      }
    }
  }
  return {
    state, project, observeContext, observeUnavailable,
    isUnavailable: taskId => unavailable.has(String(taskId)),
    beginRead: () => accessGeneration,
    observeSnapshot(tasks, readGeneration) {
      // Only reads begun after the revocation may restore access. A later
      // reassignment or permission grant can make the task readable again.
      if (readGeneration !== accessGeneration) return;
      for (const task of tasks || []) if (task.canViewDetails === true && !task.detailsRedacted) unavailable.delete(String(task.id));
    },
    isExternalBusy: () => externalWriters.size > 0,
    // A workflow/attachment write may have started before this edit was
    // queued. Only confirmed mutations (never GETs) can advance its base.
    observeMutation(task) {
      const taskId = String(task?.id || "");
      if (unavailable.has(taskId)) return;
      const first = pending.find((op) => op.taskId === taskId);
      const saved = confirmed.get(taskId);
      if (taskId && (!first || !first.baseline) && (!saved || Number(task.version) >= Number(saved.version))) {
        confirmed.set(taskId, clone(task));
        // Confirmed writes outside the edit queue (workflow, attachments,
        // transfer) also belong to every mounted occurrence of this task.
        publish(taskId, "confirmed");
      }
    },
    setExternalBusy(owner, busy) {
      if (busy) externalWriters.add(owner);
      else externalWriters.delete(owner);
      if (!externalWriters.size) writerWaiters.splice(0).forEach((resolve) => resolve());
    },
    subscribe(listener) { listeners.add(listener); return () => listeners.delete(listener); },
    enqueue({ task, payload, optimistic, baseline, getContext = () => ({}) }) {
      const taskId = String(task.id);
      if (unavailable.has(taskId)) throw new Error("当前任务已无访问权限");
      if (!pending.some((op) => op.taskId === taskId)) {
        const saved = confirmed.get(taskId);
        confirmed.set(taskId, clone(saved && Number(saved.version) > Number(task.version) ? saved : task));
      }
      pending.push({ taskId, payload: clone(payload), optimistic: clone(optimistic),
        operationId: crypto.randomUUID(),
        submittedBaseline: baseline ? clone(baseline) : null, changedAt: now(), getContext });
      publish(taskId, "optimistic");
      void drain();
    },
    enqueueOperation({ run, onError, onDiscard, kind = "", maxRetries = 0, shouldRetry, quiet = false }) {
      pending.push({ run, onError, onDiscard, kind, maxRetries, shouldRetry, quiet });
      publish();
      void drain();
    },
    isLastOperation(run) { return pending.at(-1)?.run === run; },
    retry() { return drain({ retry: true }); },
    whenIdle() {
      if (!running && (error || !pending.length)) return Promise.resolve(!pending.length);
      return new Promise((resolve) => idleWaiters.push(resolve));
    },
    discard() {
      if (running) return false;
      const ids = [...new Set(pending.map((op) => op.taskId).filter(Boolean))];
      const discarded = pending.splice(0);
      discarded.forEach((op) => op.onDiscard?.());
      error = "";
      retryAttempt = 0;
      ids.forEach((id) => publish(id, "discarded"));
      publish("", discarded.some((op) => op.kind === "structure") ? "structure-discarded" : "state");
      return true;
    },
    reset() {
      generation += 1;
      accessGeneration += 1;
      const discarded = pending.splice(0);
      discarded.forEach((op) => op.onDiscard?.());
      confirmed.clear();
      unavailable.clear();
      context = {};
      running = false;
      error = "";
      retryAttempt = 0;
      externalWriters.clear();
      writerWaiters.splice(0).forEach((resolve) => resolve());
      publish();
    },
  };
}
