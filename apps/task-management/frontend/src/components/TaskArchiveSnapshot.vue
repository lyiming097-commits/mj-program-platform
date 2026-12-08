<script setup>
import { computed, onBeforeUnmount, ref, useId, watch } from "vue";
import { PlatformDetailDrawer, sanitizeRichHtml } from "@platform-ui";
import { Archive, Download, X } from "@lucide/vue";
import { taskApi } from "@/taskApi";

const props = defineProps({
  open: Boolean,
  record: { type: Object, default: null },
  ownerUserId: { type: String, default: "" },
  identityKey: { type: String, default: "" },
  readOnly: Boolean,
  freezing: Boolean,
});
const emit = defineEmits(["close", "freeze"]);
const titleId = `archive-snapshot-${useId().replace(/:/g, "")}`;
const saved = ref(null), loading = ref(false), error = ref(""), downloadError = ref(""), downloading = ref("");
let sequence = 0;
let disposed = false;
const snapshot = computed(() => saved.value?.snapshot || null);
const context = () => JSON.stringify([props.identityKey, props.ownerUserId, props.record?.id || ""]);
const current = (serial, key) => !disposed && props.open && serial === sequence && key === context();
const person = rows => (rows || []).map(row => row.userName || row.userId).join("、") || "未设置";
const displayTime = value => value ? new Date(value).toLocaleString("zh-CN", { timeZone: "Asia/Shanghai", hour12: false }) : "未记录";
async function load() {
  const serial = ++sequence;
  const key = context();
  saved.value = null; error.value = ""; downloadError.value = ""; downloading.value = "";
  if (disposed || !props.open || !props.record?.id) { loading.value = false; return; }
  loading.value = true;
  try {
    const response = await taskApi.getPersonalArchiveRecord(props.record.id, props.ownerUserId);
    if (current(serial, key)) saved.value = response.record;
  } catch (reason) {
    if (current(serial, key)) error.value = reason?.message || "归档快照加载失败";
  } finally { if (current(serial, key)) loading.value = false; }
}
async function download(attachment) {
  if (disposed || !props.open || !props.record?.id || downloading.value) return;
  const serial = sequence;
  const key = context();
  downloading.value = attachment.assetId; downloadError.value = "";
  try {
    const blob = await taskApi.downloadArchiveAttachment(props.record.id, attachment.assetId, props.ownerUserId);
    if (!current(serial, key)) return;
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url; link.download = attachment.name || "归档附件";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (reason) {
    if (current(serial, key)) downloadError.value = reason?.message || "归档附件下载失败";
  } finally { if (current(serial, key)) downloading.value = ""; }
}
function activateSnapshotLink(event) {
  const href = event.target.closest?.("a")?.getAttribute("href") || "";
  if (!href.startsWith("#archive-attachment:")) return;
  event.preventDefault();
  const assetId = href.slice("#archive-attachment:".length);
  const attachment = snapshot.value?.attachments?.find(row => row.assetId === assetId);
  if (attachment) void download(attachment);
}
watch(() => [props.open, props.record, props.ownerUserId, props.identityKey], load, { immediate: true, flush: "sync" });
onBeforeUnmount(() => { disposed = true; sequence++; });
</script>

<template>
  <PlatformDetailDrawer :open="open" :labelled-by="titleId" @update:open="!$event && emit('close')">
    <header class="mvp-drawer-header">
      <div class="mvp-drawer-heading">
        <span class="mvp-eyebrow">归档快照</span>
        <h2 :id="titleId">{{ snapshot?.content || record?.task?.content || '历史归档' }}</h2>
      </div>
      <button class="mvp-icon-button" type="button" aria-label="关闭归档快照" @click="emit('close')"><X :size="17" /></button>
    </header>
    <div class="archive-snapshot-body" data-ai-surface="archive.snapshot">
      <p v-if="loading" role="status">正在读取归档快照…</p>
      <div v-else-if="error" role="alert"><p>{{ error }}</p><button class="mvp-button" type="button" @click="load">重新加载</button></div>
      <section v-else-if="saved?.status === 'legacy-unfrozen'" class="archive-snapshot-section">
        <h3>历史归档尚未保存快照</h3>
        <p>这条记录没有保存完成当时的内容。可按当前有权查看的任务内容保存一次快照，保存后不再跟随原任务变化。</p>
        <button v-if="!readOnly" type="button" class="mvp-button is-primary" :disabled="freezing" @click="emit('freeze', record)">{{ freezing ? '正在保存…' : '按当前内容保存快照' }}</button>
      </section>
      <template v-else-if="snapshot">
        <section class="archive-snapshot-section">
          <h3><Archive :size="16" aria-hidden="true" />保存信息</h3>
          <p>保存于 {{ displayTime(snapshot.capturedAt) }}，原任务的修改或删除不会改变此记录。</p>
          <p v-if="saved.snapshotKind === 'legacy-current'">此历史记录按保存时的当前内容冻结，不代表完成当时的内容。</p>
          <dl class="archive-snapshot-fields">
            <div><dt>负责人</dt><dd>{{ snapshot.assigneeDepartmentName || person(snapshot.assignees) }}</dd></div>
            <div><dt>创建人</dt><dd>{{ snapshot.createdByName || snapshot.createdByUserId || '未记录' }}</dd></div>
            <div><dt>计划日期</dt><dd>{{ snapshot.startDate || '未设置' }} ～ {{ snapshot.estimatedCompletionDate || '未设置' }}</dd></div>
            <div><dt>状态</dt><dd>{{ snapshot.workflowStateLabel || snapshot.workflowState }}</dd></div>
            <div><dt>实际结束日期</dt><dd>{{ snapshot.timelineEndDate || '未记录' }}</dd></div>
            <div><dt>参与人</dt><dd>{{ person(snapshot.participants) }}</dd></div>
            <div><dt>任务标签</dt><dd>{{ snapshot.taskLabels?.join('、') || '未设置' }}</dd></div>
          </dl>
        </section>
        <section class="archive-snapshot-section"><h3>任务描述</h3>
          <div v-if="snapshot.detailHtml" class="archive-snapshot-rich" @click="activateSnapshotLink" v-html="sanitizeRichHtml(snapshot.detailHtml)" />
          <p v-else class="archive-snapshot-text">{{ snapshot.detailText || '无描述' }}</p>
        </section>
        <section class="archive-snapshot-section">
          <h3>处理过程</h3>
          <p v-if="!snapshot.processRecords?.length">未保存处理记录</p>
          <ol v-else class="archive-snapshot-records">
            <li v-for="item in snapshot.processRecords" :key="item.id">
              <div>{{ item.actionLabel }} · {{ item.userName }} · {{ displayTime(item.createdAt) }}</div>
              <div v-if="item.contentHtml" class="archive-snapshot-rich" @click="activateSnapshotLink" v-html="sanitizeRichHtml(item.contentHtml)" />
              <p v-else class="archive-snapshot-text">{{ item.contentText || '未填写内容' }}</p>
            </li>
          </ol>
        </section>
        <section class="archive-snapshot-section">
          <h3>成果附件</h3>
          <p v-if="!snapshot.attachments?.length">未保存附件</p>
          <ul v-else class="archive-snapshot-records">
            <li v-for="file in snapshot.attachments" :key="file.assetId || file.name">
              <button v-if="file.assetId" type="button" class="mvp-button" :disabled="Boolean(downloading)" @click="download(file)"><Download :size="14" aria-hidden="true" />{{ downloading === file.assetId ? '正在下载…' : file.name }}</button>
              <span v-else>{{ file.name }}（历史记录未保存附件副本）</span>
            </li>
          </ul>
          <p v-if="downloadError" role="alert">{{ downloadError }}</p>
        </section>
      </template>
    </div>
  </PlatformDetailDrawer>
</template>

<style scoped>
.archive-snapshot-body { --snapshot-space: 16px; --snapshot-gap: 12px; flex: 1; min-height: 0; overflow: auto; padding: var(--snapshot-space); color: var(--mj-text-body, #475569); }
.archive-snapshot-section { padding: var(--snapshot-space); margin-bottom: var(--snapshot-gap); border: 1px solid var(--mj-border, #e2e8f0); border-radius: var(--mj-radius-panel, 8px); background: var(--mj-surface, #fff); }
.archive-snapshot-section h3 { display: flex; align-items: center; gap: 8px; margin: 0 0 var(--snapshot-gap); font-size: 14px; color: var(--mj-text-primary, #0f172a); }
.archive-snapshot-section p { line-height: 1.65; overflow-wrap: anywhere; }
.archive-snapshot-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--snapshot-gap); }
.archive-snapshot-fields dt { font-size: 12px; color: var(--mj-text-muted, #64748b); }
.archive-snapshot-fields dd { margin: 4px 0 0; color: var(--mj-text-primary, #0f172a); overflow-wrap: anywhere; }
.archive-snapshot-text { white-space: pre-wrap; }
.archive-snapshot-rich { overflow-wrap: anywhere; }
.archive-snapshot-rich :deep(img) { max-width: 100%; height: auto; }
.archive-snapshot-records { padding-left: var(--snapshot-space); }
.archive-snapshot-records li + li { margin-top: var(--snapshot-gap); }
</style>
