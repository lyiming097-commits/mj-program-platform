<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { ChevronDown, ChevronUp, RefreshCw, X } from "@lucide/vue";
import { listMaterialUploadRecords } from "@/api/dev-management";
import ProductAttachmentLink from "./ProductAttachmentLink.vue";
import "./development-materials.css";
import { formatAttachmentSize } from "./attachment-preview";
import { MATERIAL_PENDING_UPLOADS, materialUploaderName, materialUploadPreferenceKey, temporaryMaterialUploads } from "./material-upload-history";

const props = defineProps({
  scope: { type: Object, required: true },
  sessionIdentity: { type: String, default: "" },
  active: { type: Boolean, default: true },
  tasks: { type: Array, default: () => [] },
});
const emit = defineEmits(["cancel", "retry", "clear"]);
const view = ref("collapsed"), history = ref([]), total = ref(0), page = ref(1), pages = ref(1);
// Remember receipts across pages so acknowledged tasks cannot reappear on an
// older history page. Keep identifiers only, never cached protected content.
const acknowledged = ref(new Map());
const loading = ref(false), error = ref(""), panel = ref(null), hideButton = ref(null);
let serial = 0, disposed = false, poll = null;
const preferenceKey = computed(() => materialUploadPreferenceKey(props.sessionIdentity, props.scope));
const key = computed(() => JSON.stringify([props.sessionIdentity, preferenceKey.value]));
const pendingCount = computed(() => props.tasks.filter(task => MATERIAL_PENDING_UPLOADS.has(task.status)).length);
const temporaryTasks = computed(() => temporaryMaterialUploads(props.tasks, [...acknowledged.value.values()]));
const completedCount = computed(() => props.tasks.filter(task => !MATERIAL_PENDING_UPLOADS.has(task.status)).length);
const valid = computed(() => Boolean(props.scope.productArchiveId || props.scope.customProductId));
const historySummary = computed(() => error.value ? "记录暂不可读取"
  : loading.value && !history.value.length ? "正在读取…" : `${total.value} 条成功记录`);

function saveView(value) {
  view.value = value;
  try { window.localStorage.setItem(preferenceKey.value, value); } catch { /* Display remains usable without local preferences. */ }
}
function show() {
  saveView("expanded");
  void load();
  nextTick(() => hideButton.value?.focus());
}
function hide() {
  const ownsFocus = panel.value?.contains(document.activeElement);
  saveView("hidden");
  if (ownsFocus) nextTick(() => document.querySelector("[data-material-upload-records-trigger]")?.focus());
}
async function load() {
  if (!valid.value || !props.active) return;
  const started = ++serial, identity = key.value;
  loading.value = true;
  error.value = "";
  try {
    const result = await listMaterialUploadRecords({ ...props.scope, page: page.value, pageSize: 20 });
    if (disposed || started !== serial || identity !== key.value) return;
    history.value = result.items || [];
    for (const record of history.value) acknowledged.value.set(String(record.id), { id: record.id, operationId: record.operationId });
    total.value = result.total || 0;
    pages.value = result.totalPages || 1;
  } catch (cause) {
    if (disposed || started !== serial || identity !== key.value) return;
    error.value = cause.status === 404 || cause.status === 405
      ? "成功上传记录需要配套后端发布，当前暂不可读取。"
      : cause.message || "上传记录读取失败，请重试";
    history.value = [];
    total.value = 0;
  } finally {
    if (started === serial && identity === key.value) loading.value = false;
  }
}
function changePage(value) { page.value = value; void load(); }
function taskStatus(task) {
  if (task.status === "succeeded") return task.result?.skipped ? "已跳过" : "上传成功";
  return ({ queued: "等待上传", processing: "服务器处理中", failed: "上传失败", cancelled: "已取消" })[task.status]
    || `上传中 ${task.progress || 0}%`;
}
function displayTime(value) {
  return value ? new Date(value).toLocaleString("zh-CN", { timeZone: "Asia/Shanghai", hour12: false }) : "—";
}
watch(key, () => {
  serial++;
  history.value = []; acknowledged.value = new Map(); total.value = 0; page.value = 1; pages.value = 1; error.value = "";
  let saved;
  try { saved = window.localStorage.getItem(preferenceKey.value); } catch { /* Optional preference. */ }
  view.value = ["expanded", "collapsed", "hidden"].includes(saved) ? saved : "collapsed";
  void load();
}, { immediate: true });
watch(() => props.active, active => { if (active) void load(); });
// A fresh batch opens once; progress/retries within it respect manual hiding.
watch([key, () => props.tasks.map(task => task.batchId || task.id).join("|")], ([identity, batches], previous) => {
  if (!previous || identity !== previous[0]) return;
  const known = new Set(previous[1].split("|"));
  if (batches.split("|").some(batch => batch && !known.has(batch))) saveView("expanded");
});
watch(() => props.tasks.filter(task => task.status === "succeeded" && !task.result?.skipped).map(task => task.id).join("|"), () => {
  if (!valid.value) return;
  page.value = 1;
  void load();
});
watch([() => props.active, view, key], () => {
  window.clearInterval(poll);
  if (props.active && view.value === "expanded") poll = window.setInterval(() => { if (document.visibilityState === "visible") void load(); }, 60000);
}, { immediate: true });
onBeforeUnmount(() => { disposed = true; serial++; window.clearInterval(poll); });
defineExpose({ show, pendingCount, total, view, refresh: load });
</script>

<template>
  <section v-if="view !== 'hidden' && valid" ref="panel" class="material-upload-records" aria-label="上传记录" :aria-busy="loading">
    <header>
      <button type="button" class="materials-text-button records-heading" :aria-expanded="view === 'expanded'" aria-controls="material-upload-record-list" @click="saveView(view === 'expanded' ? 'collapsed' : 'expanded'); view === 'expanded' && load()">
        <ChevronUp v-if="view === 'expanded'" :size="15" /><ChevronDown v-else :size="15" />
        <strong>上传记录</strong><span>{{ pendingCount ? `${pendingCount} 个进行中 · ` : '' }}{{ historySummary }}</span>
      </button>
      <div class="records-actions">
        <button v-if="completedCount" type="button" class="materials-text-button" @click="emit('clear')">清理本次任务</button>
        <button type="button" class="materials-text-button" :disabled="loading" aria-label="刷新上传记录" @click="load"><RefreshCw :size="14" /></button>
        <button ref="hideButton" type="button" class="materials-text-button" aria-label="隐藏上传记录" @click="hide"><X :size="15" /></button>
      </div>
    </header>
    <div v-show="view === 'expanded'" id="material-upload-record-list" class="records-body" tabindex="0" aria-label="上传记录列表">
      <p v-if="error" role="alert" class="records-notice">{{ error }}<button type="button" class="materials-text-button" :disabled="loading" @click="load">重试</button></p>
      <p v-if="loading && !history.length" role="status" class="records-notice">正在读取上传记录…</p>
      <table v-if="temporaryTasks.length || history.length" aria-label="资料上传历史">
        <thead><tr><th scope="col">文件及位置</th><th scope="col">大小</th><th scope="col">上传人</th><th scope="col">上传时间</th><th scope="col">状态／操作</th></tr></thead>
        <tbody>
          <tr v-for="task in temporaryTasks" :key="`task:${task.id}`">
            <td><strong>{{ task.fileName || task.name }}</strong><small>{{ task.targetLabel || task.targetPath }}</small><small v-if="task.error" role="alert" class="records-error">{{ task.error }}</small></td>
            <td>{{ formatAttachmentSize(task.totalBytes || task.size || 0) }}</td><td :title="task.uploadedBy">{{ materialUploaderName(task) }}</td><td>{{ displayTime(task.createdAt) }}</td>
            <td><span role="status">{{ taskStatus(task) }}</span><progress v-if="MATERIAL_PENDING_UPLOADS.has(task.status)" :value="task.progress || 0" max="100" :aria-label="`${task.fileName}上传进度`" />
              <button v-if="['queued','uploading'].includes(task.status)" type="button" class="materials-text-button" :aria-label="`取消上传：${task.fileName}`" @click="emit('cancel', task)">取消上传</button>
              <button v-if="task.status === 'failed' && task.file && task.canRetry !== false" type="button" class="materials-text-button" :aria-label="`重试上传：${task.fileName}`" @click="emit('retry', task)">重试上传</button>
            </td>
          </tr>
          <tr v-for="record in history" :key="`record:${record.id}`">
            <td><ProductAttachmentLink v-if="record.available" :attachment="{ ...record, id: record.attachmentId, name: record.fileName }" /><strong v-else>{{ record.fileName }}</strong><small>{{ record.targetPath }}</small></td>
            <td>{{ formatAttachmentSize(record.size) }}</td><td :title="record.uploadedBy">{{ materialUploaderName(record) }}</td><td>{{ displayTime(record.uploadedAt) }}</td><td>上传成功<small v-if="!record.available">文件已删除、替换或过期</small></td>
          </tr>
        </tbody>
      </table>
      <p v-else-if="!loading && !error" class="records-notice" role="status">暂无成功上传记录</p>
      <footer v-if="pages > 1"><button type="button" class="materials-text-button" :disabled="page <= 1 || loading" @click="changePage(page - 1)">上一页</button><span>第 {{ page }} / {{ pages }} 页</span><button type="button" class="materials-text-button" :disabled="page >= pages || loading" @click="changePage(page + 1)">下一页</button></footer>
    </div>
  </section>
</template>

<style scoped>
.material-upload-records { flex: 0 1 auto; min-height: 42px; max-height: 36%; display: flex; flex-direction: column; border-top: 1px solid var(--materials-border, #e2e8f0); color: #475569; background: #fff; font-size: 12px; }
.material-upload-records > header { display: flex; flex: 0 0 auto; align-items: center; justify-content: space-between; min-height: 40px; gap: 8px; padding: 4px 12px; }
.records-heading, .records-actions { display: flex; align-items: center; gap: 8px; }
.records-heading span, small { color: var(--materials-muted, #64748b); font-weight: 400; }
.records-body { overflow: auto; min-height: 0; }
table { width: 100%; min-width: var(--materials-record-table-min-width, 680px); border-collapse: collapse; table-layout: fixed; }
th { position: sticky; top: 0; z-index: 1; background: #f8fafc; text-align: left; font-weight: 600; }
th, td { padding: 6px 12px; border-bottom: 1px solid var(--materials-border, #e2e8f0); overflow-wrap: anywhere; vertical-align: middle; }
th:first-child { width: 38%; } th:nth-child(2) { width: 10%; } th:nth-child(3) { width: 12%; } th:nth-child(4) { width: 20%; }
td strong { font-weight: 500; } small { display: block; font-size: 12px; } progress { display: block; width: 100%; height: 6px; accent-color: #2563eb; }
.records-notice { margin: 0; padding: 10px 12px; } .records-error { color: #b42318; } footer { display: flex; justify-content: center; align-items: center; gap: 12px; padding: 6px; }
</style>
