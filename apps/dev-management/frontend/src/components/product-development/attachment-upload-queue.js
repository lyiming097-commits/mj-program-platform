import { computed, reactive, readonly, ref } from "vue";

export const PENDING_ATTACHMENT_UPLOAD_STATUSES = new Set(["queued", "uploading", "processing"]);

function targetKey(entityType, entityId) {
  return `${String(entityType || "")}:${String(entityId || "")}`;
}

function taskError(error) {
  return error instanceof Error ? error.message : "附件上传失败";
}

export function appendAttachment(items, attachment) {
  const next = Array.isArray(items) ? [...items] : [];
  const index = next.findIndex((item) => String(item?.id) === String(attachment?.id));
  if (index >= 0) next[index] = attachment;
  else next.push(attachment);
  return next;
}

export function createAttachmentUploadQueue({
  upload,
  successDismissMs = 3200,
  scheduleRemoval = (callback, delay) => globalThis.setTimeout(callback, delay),
} = {}) {
  const tasks = ref([]);
  const completionListeners = new Set();
  let sequence = 0;
  let drainPromise = null;

  const pendingTasks = computed(() => tasks.value.filter((task) => (
    PENDING_ATTACHMENT_UPLOAD_STATUSES.has(task.status)
  )));
  const hasPendingUploads = computed(() => pendingTasks.value.length > 0);

  function remove(taskId) {
    tasks.value = tasks.value.filter((task) => task.id !== taskId);
  }

  function updateProgress(task, progress = {}) {
    if (!PENDING_ATTACHMENT_UPLOAD_STATUSES.has(task.status)) return;
    const total = Math.max(Number(progress.total || 0), 0);
    const loaded = Math.max(Number(progress.loaded || 0), 0);
    const ratio = total > 0 ? Math.min(loaded / total, 1) : 0;
    task.progress = Math.round(ratio * 100);
    task.uploadedBytes = Math.round(task.totalBytes * ratio);
    task.status = progress.phase === "processing" || task.progress >= 100 ? "processing" : "uploading";
  }

  function scheduleSuccessDismissal(task) {
    scheduleRemoval(() => {
      const current = tasks.value.find((item) => item.id === task.id);
      if (current?.status !== "succeeded") return;
      if (hasPendingUploads.value) {
        scheduleSuccessDismissal(task);
        return;
      }
      remove(task.id);
    }, successDismissMs);
  }

  async function runTask(task) {
    const controller = new AbortController();
    task.controller = controller;
    task.status = "uploading";
    task.error = "";
    task.errorCode = "";
    task.requestId = "";
    task.progress = 0;
    task.uploadedBytes = 0;

    try {
      const attachment = await upload(task.entityType, task.entityId, task.file, task.category, {
        ...task.uploadOptions,
        onProgress: (progress) => updateProgress(task, progress),
        signal: controller.signal,
      });
      if (task.status === "cancelled") return;
      task.result = attachment;
      task.status = "succeeded";
      task.progress = 100;
      task.uploadedBytes = task.totalBytes;
      try {
        await task.onSuccess?.(attachment, task);
      } catch (error) {
        globalThis.console?.error?.("Attachment upload state update failed", error);
      }
      completionListeners.forEach((listener) => {
        try {
          listener({
            attachment,
            entityType: task.entityType,
            entityId: task.entityId,
            task,
          });
        } catch (error) {
          globalThis.console?.error?.("Attachment upload subscriber failed", error);
        }
      });
      if (!task.materialScope) scheduleSuccessDismissal(task);
    } catch (error) {
      if (task.status === "cancelled" || error?.name === "AbortError" || error?.code === "UPLOAD_CANCELLED") {
        if (task.materialScope) task.status = "cancelled";
        else remove(task.id);
        return;
      }
      task.status = "failed";
      task.error = taskError(error);
      task.errorCode = String(error?.code || "");
      task.requestId = String(error?.requestId || "");
    } finally {
      task.controller = null;
    }
  }

  async function drain() {
    while (true) {
      const task = tasks.value.find((item) => item.status === "queued");
      if (!task) return;
      await runTask(task);
    }
  }

  function scheduleDrain() {
    if (drainPromise) return drainPromise;
    drainPromise = Promise.resolve()
      .then(drain)
      .finally(() => {
        drainPromise = null;
        if (tasks.value.some((task) => task.status === "queued")) scheduleDrain();
      });
    return drainPromise;
  }

  function enqueue({
    entityType,
    entityId,
    file,
    category = "general",
    targetLabel = "",
    onSuccess = null,
    uploadOptions = {},
    materialScope = null,
    uploadedBy = "",
    uploadedByName = "",
    batchId = "",
  } = {}) {
    if (!entityType || !entityId || !file) return null;
    const task = reactive({
      id: `attachment-upload-${Date.now()}-${sequence += 1}`,
      entityType: String(entityType),
      entityId: String(entityId),
      category,
      targetLabel: String(targetLabel || ""),
      file,
      fileName: String(file.name || "未命名附件"),
      totalBytes: Number(file.size || 0),
      uploadedBytes: 0,
      progress: 0,
      status: "queued",
      error: "",
      errorCode: "",
      requestId: "",
      controller: null,
      onSuccess,
      uploadOptions,
      materialScope,
      uploadedBy,
      uploadedByName,
      createdAt: new Date().toISOString(),
      batchId,
    });
    tasks.value = [...tasks.value, task];
    scheduleDrain();
    return task.id;
  }

  function enqueueMany(files, options = {}) {
    const batchId = `upload-batch-${Date.now()}-${sequence + 1}`;
    return Array.from(files || []).map((file) => enqueue({ batchId, ...(typeof options === "function" ? options(file) : options), file })).filter(Boolean);
  }

  function cancel(taskId) {
    const task = tasks.value.find((item) => item.id === taskId);
    if (!task || !["queued", "uploading"].includes(task.status)) return false;
    if (task.status === "queued") {
      if (task.materialScope) task.status = "cancelled";
      else remove(taskId);
      return true;
    }
    task.status = "cancelled";
    task.controller?.abort();
    return true;
  }

  function retry(taskId) {
    const task = tasks.value.find((item) => item.id === taskId);
    if (!task || task.status !== "failed") return false;
    task.status = "queued";
    task.error = "";
    task.errorCode = "";
    task.requestId = "";
    task.progress = 0;
    task.uploadedBytes = 0;
    scheduleDrain();
    return true;
  }

  function dismiss(taskId) {
    const task = tasks.value.find((item) => item.id === taskId);
    if (!task || PENDING_ATTACHMENT_UPLOAD_STATUSES.has(task.status)) return false;
    remove(taskId);
    return true;
  }

  function hasPendingForTarget(entityType, entityId) {
    const key = targetKey(entityType, entityId);
    return pendingTasks.value.some((task) => targetKey(task.entityType, task.entityId) === key);
  }

  function pendingTargetIds(entityType) {
    return [...new Set(pendingTasks.value
      .filter((task) => task.entityType === String(entityType))
      .map((task) => task.entityId))];
  }

  function cancelAll() {
    tasks.value.forEach((task) => {
      if (PENDING_ATTACHMENT_UPLOAD_STATUSES.has(task.status)) {
        task.status = "cancelled";
        task.controller?.abort();
      }
    });
    tasks.value = [];
  }

  function subscribe(listener) {
    if (typeof listener !== "function") return () => {};
    completionListeners.add(listener);
    return () => completionListeners.delete(listener);
  }

  function whenIdle() {
    return drainPromise || Promise.resolve();
  }

  return {
    tasks: readonly(tasks),
    pendingTasks: readonly(pendingTasks),
    hasPendingUploads: readonly(hasPendingUploads),
    enqueue,
    enqueueMany,
    cancel,
    cancelAll,
    dismiss,
    hasPendingForTarget,
    pendingTargetIds,
    retry,
    subscribe,
    whenIdle,
  };
}
