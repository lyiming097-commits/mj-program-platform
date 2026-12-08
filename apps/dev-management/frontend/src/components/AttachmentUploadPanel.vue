<script setup>
import { computed, ref, watch } from "vue";
import { ChevronDown, ChevronUp, RotateCcw, X } from "@lucide/vue";

import { useAttachmentUploadQueue } from "@/components/product-development/useAttachmentUploadQueue";

const uploadQueue = useAttachmentUploadQueue();
const collapsed = ref(false);

const visibleTasks = computed(() => uploadQueue.tasks.value.filter(task => !task.materialScope));
const pendingCount = computed(() => visibleTasks.value.filter(task => ["queued", "uploading", "processing"].includes(task.status)).length);
const activeTask = computed(() => visibleTasks.value.find((task) => (
  ["uploading", "processing"].includes(task.status)
)) || visibleTasks.value.find((task) => task.status === "queued") || null);
const summaryProgress = computed(() => {
  const aggregateTasks = visibleTasks.value.filter((task) => (
    ["queued", "uploading", "processing", "succeeded"].includes(task.status)
  ));
  const total = aggregateTasks.reduce((sum, task) => sum + task.totalBytes, 0);
  if (!total) return activeTask.value?.progress || 0;
  const loaded = aggregateTasks.reduce((sum, task) => (
    sum + (task.status === "succeeded" ? task.totalBytes : task.uploadedBytes)
  ), 0);
  return Math.round((loaded / total) * 100);
});
const summaryText = computed(() => {
  if (pendingCount.value) return `${pendingCount.value} 个任务待完成`;
  const failed = visibleTasks.value.filter((task) => task.status === "failed").length;
  return failed ? `${failed} 个任务上传失败` : "上传已完成";
});

const entityLabels = {
  requirement: "硬件需求",
  softwareDefect: "软件需求",
  task: "任务",
  stageOutput: "阶段成果",
  version: "版本",
};

watch(
  () => visibleTasks.value.length,
  (length, previousLength) => {
    if (length > previousLength) collapsed.value = false;
  },
);

function formatBytes(value) {
  const bytes = Math.max(Number(value || 0), 0);
  if (bytes >= 1024 ** 3) return `${(bytes / 1024 ** 3).toFixed(1)} GiB`;
  if (bytes >= 1024 ** 2) return `${(bytes / 1024 ** 2).toFixed(1)} MiB`;
  if (bytes >= 1024) return `${(bytes / 1024).toFixed(1)} KiB`;
  return `${bytes} B`;
}

function taskStatus(task) {
  if (task.status === "queued") return "等待上传";
  if (task.status === "processing") return "服务器处理中";
  if (task.status === "succeeded") return "上传成功";
  if (task.status === "failed") return "上传失败";
  if (task.status === "cancelled") return "已取消";
  return `上传中 ${task.progress}%`;
}

function taskTarget(task) {
  const type = entityLabels[task.entityType] || "附件";
  return task.targetLabel ? `${type} · ${task.targetLabel}` : type;
}
</script>

<template>
  <Teleport to="body">
    <section
      v-if="visibleTasks.length"
      class="attachment-upload-panel"
      aria-label="附件上传任务"
      data-testid="attachment-upload-panel"
    >
      <header class="attachment-upload-panel__header">
        <div>
          <strong>上传任务</strong>
          <span aria-live="polite" aria-atomic="true">{{ summaryText }}</span>
        </div>
        <button
          type="button"
          :title="collapsed ? '展开上传任务' : '收起上传任务'"
          :aria-label="collapsed ? '展开上传任务' : '收起上传任务'"
          :aria-expanded="!collapsed"
          aria-controls="attachment-upload-task-list"
          @click="collapsed = !collapsed"
        >
          <ChevronUp v-if="collapsed" :size="16" />
          <ChevronDown v-else :size="16" />
        </button>
      </header>

      <progress
        v-if="collapsed && pendingCount"
        class="attachment-upload-panel__summary-progress"
        max="100"
        :value="summaryProgress"
        :aria-label="`总体上传进度 ${summaryProgress}%`"
      />

      <div v-else id="attachment-upload-task-list" class="attachment-upload-panel__list">
        <article v-for="task in visibleTasks" :key="task.id" class="attachment-upload-task">
          <div class="attachment-upload-task__heading">
            <div>
              <strong :title="task.fileName">{{ task.fileName }}</strong>
              <span>{{ taskTarget(task) }}</span>
            </div>
            <button
              v-if="['queued', 'uploading'].includes(task.status)"
              type="button"
              :title="`取消上传：${task.fileName}`"
              :aria-label="`取消上传：${task.fileName}`"
              @click="uploadQueue.cancel(task.id)"
            >
              <X :size="15" />
            </button>
            <button
              v-else-if="task.status === 'failed'"
              type="button"
              :title="`移除失败任务：${task.fileName}`"
              :aria-label="`移除失败任务：${task.fileName}`"
              @click="uploadQueue.dismiss(task.id)"
            >
              <X :size="15" />
            </button>
          </div>

          <progress
            max="100"
            :value="task.progress"
            :aria-label="`${task.fileName} 上传进度 ${task.progress}%`"
          />
          <div class="attachment-upload-task__status">
            <span :class="{ 'is-error': task.status === 'failed', 'is-success': task.status === 'succeeded' }">
              {{ taskStatus(task) }}
            </span>
            <span>{{ formatBytes(task.uploadedBytes) }} / {{ formatBytes(task.totalBytes) }}</span>
          </div>
          <p v-if="task.error" role="alert">
            {{ task.error }}<span v-if="task.requestId">（请求 ID：{{ task.requestId }}）</span>
          </p>
          <button
            v-if="task.status === 'failed'"
            type="button"
            class="attachment-upload-task__retry"
            :aria-label="`重试上传：${task.fileName}`"
            @click="uploadQueue.retry(task.id)"
          >
            <RotateCcw :size="14" />重试
          </button>
        </article>
      </div>
    </section>
  </Teleport>
</template>

<style scoped>
.attachment-upload-panel {
  position: fixed;
  right: 16px;
  bottom: 16px;
  z-index: 2250;
  width: min(380px, calc(100vw - 32px));
  overflow: hidden;
  border: 1px solid #cbd5e1;
  border-radius: 7px;
  background: #fff;
  box-shadow: 0 16px 38px rgb(15 23 42 / 18%);
  color: #1e293b;
}
.attachment-upload-panel__header {
  display: flex;
  min-height: 48px;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  border-bottom: 1px solid #e2e8f0;
  padding: 8px 10px 8px 13px;
}
.attachment-upload-panel__header > div { display: grid; min-width: 0; gap: 1px; }
.attachment-upload-panel__header strong { font-size: 13px; }
.attachment-upload-panel__header span { color: #64748b; font-size: 11px; }
.attachment-upload-panel__header button,
.attachment-upload-task__heading button {
  display: inline-flex;
  width: 30px;
  height: 30px;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 5px;
  background: transparent;
  color: #64748b;
  cursor: pointer;
}
.attachment-upload-panel__header button:hover,
.attachment-upload-task__heading button:hover { background: #f1f5f9; color: #1e40af; }
.attachment-upload-panel__summary-progress { display: block; width: calc(100% - 24px); height: 5px; margin: 8px 12px 10px; }
.attachment-upload-panel__list { max-height: min(56vh, 430px); overflow-y: auto; }
.attachment-upload-task { display: grid; gap: 7px; border-bottom: 1px solid #edf0f3; padding: 10px 12px; }
.attachment-upload-task:last-child { border-bottom: 0; }
.attachment-upload-task__heading { display: flex; min-width: 0; align-items: start; justify-content: space-between; gap: 8px; }
.attachment-upload-task__heading > div { display: grid; min-width: 0; gap: 2px; }
.attachment-upload-task__heading strong { overflow: hidden; font-size: 12px; text-overflow: ellipsis; white-space: nowrap; }
.attachment-upload-task__heading span { color: #64748b; font-size: 10px; overflow-wrap: anywhere; }
.attachment-upload-task progress { width: 100%; height: 7px; accent-color: #2563eb; }
.attachment-upload-task__status { display: flex; justify-content: space-between; gap: 8px; color: #64748b; font-size: 10px; }
.attachment-upload-task__status .is-error { color: #b42318; font-weight: 700; }
.attachment-upload-task__status .is-success { color: #18794e; font-weight: 700; }
.attachment-upload-task p { margin: 0; color: #b42318; font-size: 11px; line-height: 1.4; overflow-wrap: anywhere; }
.attachment-upload-task__retry {
  display: inline-flex;
  min-height: 30px;
  width: fit-content;
  align-items: center;
  gap: 5px;
  border: 1px solid #bfdbfe;
  border-radius: 5px;
  background: #eff6ff;
  padding: 0 9px;
  color: #1d4ed8;
  cursor: pointer;
  font-size: 11px;
  font-weight: 700;
}
</style>
