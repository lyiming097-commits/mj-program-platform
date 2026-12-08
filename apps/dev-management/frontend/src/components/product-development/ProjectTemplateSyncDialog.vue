<script setup>
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { Info, RefreshCw } from "@lucide/vue";
import { getTemplate, listProjectCards, previewProjectTemplateSync, syncProjectTemplate, toErrorMessage } from "@/api/dev-management";
import CustomProductFormDialog from "./CustomProductFormDialog.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import { syncTemplateProjects, templateSyncBatchCompletion, templateSyncCandidates, templateSyncPreviewForDisplay, templateSyncReady } from "./project-template-sync";

const props = defineProps({
  open: { type: Boolean, default: false },
  templateId: { type: [Number, String], default: null },
  canManage: { type: Boolean, default: false },
  targetProject: { type: Object, default: null },
});
const emit = defineEmits(["close", "synced", "saving-change", "batch-complete"]);
const previewId = useId();
const source = ref(null);
const projects = ref([]);
const selectedIds = ref(new Set());
const records = ref({});
const search = ref("");
const loading = ref(false);
const listFailed = ref(false);
const saving = ref(false);
const refreshing = ref(false);
const batchPreviewing = ref(false);
const error = ref("");
const sourceVersion = ref("");
const sourceStale = ref(false);
const exitOpen = ref(false);
const completed = ref(0);
const batchTotal = ref(0);
const batchSummary = ref("");
const summaryRef = ref(null);
const searchRef = ref(null);

let generation = 0;
let pendingLeave = null;
const previewRevisions = new Map();

const filteredProjects = computed(() => {
  const query = search.value.trim().toLocaleLowerCase();
  return projects.value.filter((project) => !query || [project.projectNo, project.name, project.status]
    .some((value) => String(value || "").toLocaleLowerCase().includes(query)));
});
const selectedProjects = computed(() => projects.value.filter((p) => selectedIds.value.has(String(p.id))));
const displayedProjects = computed(() => projects.value.filter((p) => selectedIds.value.has(String(p.id)) || records.value[p.id]?.status === "success"));
const previewLoading = computed(() => Object.values(records.value).some((entry) => entry.loading));
const readyProjects = computed(() => selectedProjects.value.filter((p) => templateSyncReady(records.value[p.id])));
const busy = computed(() => saving.value || refreshing.value);
const valid = computed(() => props.canManage && !loading.value && !busy.value && !batchPreviewing.value && !previewLoading.value && !sourceStale.value && readyProjects.value.length > 0);
const dirty = computed(() => props.open && selectedIds.value.size > 0);
const canManageProject = (project) => project.access?.canManageLifecycle === true;
const eligibleProjects = computed(() => projects.value.filter(canManageProject));
const unselectedProjects = computed(() => eligibleProjects.value.filter((project) => !selectedIds.value.has(String(project.id))));
const allProjectsSelected = computed(() => eligibleProjects.value.length > 0 && unselectedProjects.value.length === 0);
const selectAllDisabled = computed(() => !props.canManage || loading.value || listFailed.value
  || busy.value || batchPreviewing.value || previewLoading.value || !eligibleProjects.value.length);
function projectStatus(project) {
  const entry = entryFor(project.id);
  if (entry.status === "success") return "已同步";
  if (entry.status === "partial") return "部分同步";
  if (entry.status === "saving") return "同步中";
  if (entry.status === "failed") return "同步失败";
  if (entry.preview?.conflicts.length) return entry.preview.canSync ? "可部分同步" : "无可同步内容";
  if (entry.preview?.noChanges) return "无需同步";
  return entry.preview?.contentUnchanged ? "内容一致" : "待同步";
}
const actionLabel = { skip: "跳过已完成", update: "修改", add: "新增", remove: "移除" };
const kindLabel = { stage: "节点", task: "任务", output: "成果" };
const skipActionLabel = { match: "对应", add: "新增", remove: "移除", update: "修改", reorder: "排序", structure: "调整结构" };
const fieldLabel = { name: "名称", lifecycle_period: "周期", estimated_days: "预计天数", sequence_no: "顺序", sort_order: "顺序", is_fixed: "固定标记", is_required: "必填标记" };
const entryFor = (id) => records.value[id] || {};
function patchEntry(id, values) { records.value = { ...records.value, [id]: { ...entryFor(id), ...values } }; }
const displayPreview = (id) => entryFor(id).result || entryFor(id).preview;

async function load() {
  const revision = ++generation;
  loading.value = true;
  listFailed.value = false;
  error.value = "";
  try {
    const template = await getTemplate(props.templateId, props.targetProject ? { projectId: props.targetProject.id } : {});
    if (revision !== generation || !props.open) return;
    const items = props.targetProject ? [props.targetProject] : await listProjectCards({ projectType: template.type });
    if (revision !== generation || !props.open) return;
    source.value = template;
    projects.value = templateSyncCandidates(items, template.type);
    if (props.targetProject && projects.value.length) {
      selectedIds.value = new Set([String(props.targetProject.id)]);
      await preview(props.targetProject.id);
    }
    await nextTick();
    if (props.open) searchRef.value?.focus();
  } catch (cause) {
    if (revision !== generation || !props.open) return;
    listFailed.value = true;
    error.value = toErrorMessage(cause, "同类项目加载失败，请重试。");
  } finally {
    if (revision === generation) loading.value = false;
  }
}

async function preview(id) {
  const revision = (previewRevisions.get(String(id)) || 0) + 1;
  previewRevisions.set(String(id), revision);
  const session = generation;
  patchEntry(id, { loading: true, stale: true, error: "", status: "pending" });
  try {
    const result = await previewProjectTemplateSync(id, props.templateId, sourceVersion.value);
    if (session !== generation || !props.open || !selectedIds.value.has(String(id)) || previewRevisions.get(String(id)) !== revision) return;
    if (sourceVersion.value && result.templateVersion !== sourceVersion.value) {
      sourceStale.value = true;
      throw new Error("来源模板已变化，请刷新全部预览后重试。");
    }
    sourceVersion.value = result.templateVersion;
    patchEntry(id, { preview: templateSyncPreviewForDisplay(result), result: null, stale: false, status: result.noChanges ? "noop" : "pending" });
  } catch (cause) {
    if (session !== generation || !props.open || previewRevisions.get(String(id)) !== revision) return;
    if (cause?.code === "TEMPLATE_SYNC_SOURCE_CHANGED") sourceStale.value = true;
    patchEntry(id, { error: toErrorMessage(cause, "预览加载失败，请重试。"), stale: true });
  } finally {
    if (session === generation && previewRevisions.get(String(id)) === revision) patchEntry(id, { loading: false });
  }
}

function invalidatePreview(id) {
  previewRevisions.set(String(id), (previewRevisions.get(String(id)) || 0) + 1);
  patchEntry(id, { loading: false });
}

function toggleProject(project, checked) {
  if (busy.value || batchPreviewing.value || !canManageProject(project)) return;
  const next = new Set(selectedIds.value);
  if (checked) next.add(String(project.id));
  else {
    next.delete(String(project.id));
    invalidatePreview(project.id);
  }
  selectedIds.value = next;
  if (checked) void preview(project.id);
}

async function toggleAllProjects() {
  if (selectAllDisabled.value) return;
  if (allProjectsSelected.value) {
    for (const id of selectedIds.value) invalidatePreview(id);
    selectedIds.value = new Set();
    return;
  }
  const session = generation;
  const additions = [...unselectedProjects.value];
  selectedIds.value = new Set([...selectedIds.value, ...additions.map((project) => String(project.id))]);
  batchPreviewing.value = true;
  try {
    for (const project of additions) {
      if (session !== generation || !props.open || sourceStale.value) break;
      await preview(project.id);
    }
  } finally {
    if (session === generation) batchPreviewing.value = false;
  }
}

async function refreshAll() {
  if (busy.value || batchPreviewing.value || previewLoading.value) return;
  const session = generation;
  refreshing.value = true;
  error.value = "";
  try {
    const template = await getTemplate(props.templateId, props.targetProject ? { projectId: props.targetProject.id } : {});
    if (session !== generation || !props.open) return;
    if (template.type !== source.value?.type) {
      sourceStale.value = true;
      throw new Error("模板类型已变化，请关闭弹窗后重新选择同类项目。");
    }
    source.value = template;
    sourceVersion.value = "";
    sourceStale.value = false;
    for (const project of selectedProjects.value) {
      if (session !== generation || !props.open) break;
      await preview(project.id);
      if (sourceStale.value || !props.open) break;
    }
  } catch (cause) {
    if (session !== generation || !props.open) return;
    error.value = toErrorMessage(cause, "刷新预览失败，请重试。");
    sourceStale.value = true;
  } finally { if (session === generation) refreshing.value = false; }
}

async function save() {
  if (!valid.value) return;
  const session = generation;
  const templateId = props.templateId;
  const templateType = source.value.type;
  const templateVersion = sourceVersion.value;
  const selection = selectedProjects.value.map((p) => ({ ...entryFor(p.id), id: p.id }));
  const entries = readyProjects.value.map((p) => ({ id: p.id, preview: entryFor(p.id).preview }));
  let completion = null;
  saving.value = true;
  completed.value = 0;
  batchTotal.value = entries.length;
  batchSummary.value = "";
  error.value = "";
  emit("saving-change", { templateType, saving: true });
  try {
    const result = await syncTemplateProjects(entries, {
      submit: (entry) => {
        if (session !== generation || !props.open) throw new Error("同步窗口已切换，请重新预览。");
        return syncProjectTemplate(entry.id, templateId, entry.preview.previewToken, templateVersion);
      },
      onUpdate(id, values) {
        if (session !== generation || !props.open) return;
        patchEntry(id, { ...values, error: values.error ? toErrorMessage(values.error, "同步失败，请刷新预览核对状态后重试。") : "" });
        if (["success", "partial", "noop", "failed"].includes(values.status)) completed.value += 1;
        if (values.status === "success") {
          const next = new Set(selectedIds.value); next.delete(String(id)); selectedIds.value = next;
        }
      },
      onSaved: (project, outcome) => { if (session === generation && props.open) emit("synced", project, outcome); },
    });
    if (session !== generation || !props.open) return;
    sourceStale.value = result.sourceChanged;
    const full = result.results.filter((item) => item.success && item.outcome === "complete").length;
    const partial = result.results.filter((item) => item.success && item.outcome === "partial").length;
    const failed = result.results.filter((item) => !item.success).length;
    const noop = result.results.filter((item) => item.outcome === "no_changes").length;
    batchSummary.value = `同步完成：完整同步 ${full} 个、部分同步 ${partial} 个、失败 ${failed} 个${noop ? `；无可同步内容 ${noop} 个` : ""}${result.sourceChanged ? "；来源模板已变化，剩余项目未提交，请刷新全部预览" : ""}。`;
    completion = templateSyncBatchCompletion(selection, result);
  } finally {
    emit("saving-change", { templateType, saving: false });
    if (session === generation) {
      saving.value = false;
      await nextTick();
      if (props.open && session === generation) {
        if (completion) {
          emit("batch-complete", completion);
          emit("close");
        } else summaryRef.value?.focus();
      }
    }
  }
}

function requestLeave(action) {
  if (busy.value) return true;
  if (!dirty.value) return false;
  pendingLeave = action;
  exitOpen.value = true;
  return true;
}
function close() { if (!requestLeave()) emit("close"); }
function discard() {
  const action = pendingLeave;
  pendingLeave = null;
  exitOpen.value = false;
  emit("close");
  action?.();
}
function beforeUnload(event) {
  if (!dirty.value && !busy.value) return;
  event.preventDefault(); event.returnValue = "";
}
watch([() => props.open, () => props.templateId, () => props.targetProject?.id], ([open]) => {
  ++generation;
  previewRevisions.clear();
  batchPreviewing.value = false; refreshing.value = false; saving.value = false;
  if (open) {
    source.value = null; projects.value = []; selectedIds.value = new Set(); records.value = {};
    search.value = ""; sourceVersion.value = ""; sourceStale.value = false;
    batchSummary.value = ""; exitOpen.value = false; pendingLeave = null;
    window.addEventListener("beforeunload", beforeUnload);
    void load();
  } else window.removeEventListener("beforeunload", beforeUnload);
}, { immediate: true });

defineExpose({ hasPendingChanges: () => dirty.value || busy.value, requestLeave });
onBeforeUnmount(() => {
  ++generation;
  window.removeEventListener("beforeunload", beforeUnload);

});
</script>

<template>
  <CustomProductFormDialog :open="open" title="同步模板" context-label="来源模板" :context="source?.type || ''"
    :saving="busy" :suspended="exitOpen" :error="error" :submit-disabled="!valid"
    submit-label="确认同步到项目" busy-label="同步中" action-id="template.sync.submit" width="860px"
    @close="close" @submit="save">
    <div data-custom-product-form class="pd-template-sync">
      <div class="pd-template-sync-notice">
        <Info :size="17" aria-hidden="true" />
        <div><strong>当前模板 → 所选项目</strong><p>已完成节点保持不变。逐项跳过冲突的新增、删除或移动，继续保存其余安全变更，保留已有执行数据。因删除冲突保留的节点，排序号可随安全增删顺延。每个项目独立保存。</p></div>
      </div>

      <section class="custom-product-form-section" aria-label="选择目标项目" :aria-busy="loading">
        <div class="pd-template-sync-section-head"><div class="pd-template-sync-heading"><h3>选择目标项目</h3><button  type="button" class="custom-product-form-button custom-product-form-button--quiet" :disabled="selectAllDisabled" data-ai-action="template.sync.project.select-all" @click="toggleAllProjects">{{ allProjectsSelected ? '取消全选' : '全选' }}</button></div><span>已选 {{ selectedIds.size }} 个 / {{ projects.length }} 个同类项目</span></div>
        <p v-if="loading" role="status">正在加载同类项目…</p>
        <div v-else-if="listFailed"><p>同类项目加载失败，请重试。</p><button type="button" class="custom-product-form-button custom-product-form-button--quiet" @click="load">重新加载项目</button></div>
        <template v-else>
          <label class="custom-product-form-field"><span>搜索同类项目</span><input ref="searchRef" v-model="search" type="search" placeholder="项目编号、名称或状态" :disabled="busy" @keydown.enter.prevent /></label>
          <div class="pd-template-sync-projects" role="group" aria-label="同类项目">
            <label v-for="project in filteredProjects" :key="project.id" class="pd-template-sync-project" :class="{ 'is-selected': selectedIds.has(String(project.id)) }">
              <input type="checkbox" :checked="selectedIds.has(String(project.id))" :disabled="busy || batchPreviewing || !canManageProject(project)"
                :aria-describedby="!canManageProject(project) ? `${previewId}-permission-${project.id}` : undefined"
                data-ai-action="template.sync.project.select" @change="toggleProject(project, $event.target.checked)" />
              <span><strong>{{ project.name }}</strong><small>{{ project.projectNo || '未记录编号' }} · {{ project.status || '未记录状态' }}</small><small v-if="!canManageProject(project)" :id="`${previewId}-permission-${project.id}`">没有该项目的管理权限</small></span>
              <span v-if="entryFor(project.id).status === 'success'">已同步</span>
              <span v-else-if="entryFor(project.id).status === 'partial'">部分同步</span>
            </label>
            <p v-if="!filteredProjects.length">{{ projects.length ? '没有匹配的同类项目' : '暂无可读取的同类项目' }}</p>
          </div>
        </template>
      </section>
      <section v-if="!loading && !listFailed" class="custom-product-form-section" aria-label="同步预览" :aria-busy="previewLoading || refreshing || batchPreviewing">
        <div class="pd-template-sync-section-head"><h3>逐项目同步预览</h3><button v-if="selectedIds.size" type="button" class="custom-product-form-button custom-product-form-button--quiet" :disabled="busy || previewLoading || batchPreviewing" data-ai-action="template.sync.preview.refresh" @click="refreshAll"><RefreshCw :size="14" aria-hidden="true" />刷新全部预览</button></div>
        <p v-if="batchPreviewing" role="status">正在逐项预览已选项目…</p>
        <p v-if="sourceStale" role="alert">来源模板已变化，请刷新全部预览后再同步。</p>
        <p v-if="!displayedProjects.length">勾选上方的同类型项目，分别核对同步内容。</p>
        <article v-for="project in displayedProjects" :key="project.id" class="pd-template-sync-preview" :aria-label="`目标项目：${project.name}`">
          <header class="pd-template-sync-section-head"><h4>{{ project.name }}</h4><span>{{ projectStatus(project) }}</span></header>
          <p v-if="entryFor(project.id).loading" role="status">正在预览节点、任务和成果…</p>
          <p v-if="entryFor(project.id).error" role="alert">{{ entryFor(project.id).error }}</p>
          <p v-if="entryFor(project.id).stale && !entryFor(project.id).loading">请刷新预览，重新核对项目状态和同步内容后重试。</p>
          <template v-if="displayPreview(project.id)">
            <p v-if="displayPreview(project.id).conflicts.length && !displayPreview(project.id).canSync">无可同步内容：全部变更均因冲突跳过。</p>
            <p v-else-if="displayPreview(project.id).noChanges">无需同步：节点均已完成，或定义已与当前模板一致。</p>
            <p v-else-if="displayPreview(project.id).contentUnchanged">内容已与模板一致</p>
            <p v-if="!displayPreview(project.id).contentUnchanged && !displayPreview(project.id).noChanges" class="pd-template-sync-counts">已完成跳过 {{ displayPreview(project.id).counts.completedSkip || 0 }} · 冲突跳过 {{ displayPreview(project.id).counts.conflictSkip || 0 }} · 修改 {{ displayPreview(project.id).counts.update || 0 }} · 新增 {{ displayPreview(project.id).counts.add || 0 }} · 移除 {{ displayPreview(project.id).counts.remove || 0 }}</p>
            <h5 v-if="displayPreview(project.id).changes.some((change) => change.action !== 'skip')">{{ entryFor(project.id).result ? '已同步' : '将同步' }}</h5>
            <ul v-if="displayPreview(project.id).changes.length" class="pd-template-sync-changes" :aria-label="entryFor(project.id).result ? '已同步变更' : '将同步变更'"><li v-for="(change, index) in displayPreview(project.id).changes" :key="index"><span>{{ actionLabel[change.action] }}{{ kindLabel[change.kind] }}</span><span>{{ change.kind === 'stage' ? change.name : `${change.stageName} / ${change.name}` }}<small v-if="change.fields?.length">（{{ change.fields.map((field) => fieldLabel[field] || field).join('、') }}）</small></span></li></ul>
            <template v-if="displayPreview(project.id).skippedChanges.length">
              <h5>因冲突跳过</h5>
              <ul class="pd-template-sync-conflicts" aria-label="因冲突跳过"><li v-for="(change, index) in displayPreview(project.id).skippedChanges" :key="index">{{ change.path }} · {{ skipActionLabel[change.action] || change.action }}：{{ change.reason }}</li></ul>
            </template>
            <ul v-else-if="displayPreview(project.id).conflicts.length" class="pd-template-sync-conflicts" aria-label="同步冲突"><li v-for="conflict in displayPreview(project.id).conflicts" :key="conflict">{{ conflict }}</li></ul>
          </template>
        </article>
      </section>
      <p v-if="saving" role="status" aria-live="polite">正在同步：{{ completed }} / {{ batchTotal }} 个项目</p>
      <p v-if="batchSummary" ref="summaryRef" tabindex="-1" role="status" aria-live="polite" data-ai-state="template.sync.result">{{ batchSummary }}</p>
    </div>
  </CustomProductFormDialog>
  <UnsavedChangesDialog :open="exitOpen" title="是否放弃修改" message="尚未同步的项目选择将被放弃；已成功同步的项目不会回退。" appearance="dev-management"
    @cancel="exitOpen = false; pendingLeave = null" @confirm="discard" />
</template>

<style scoped>
.pd-template-sync { --sync-gap: 12px; --sync-border: var(--pd-border, #e2e8f0); --sync-text: var(--pd-text, #334155); --sync-muted: var(--pd-text-muted, #64748b); --sync-accent: var(--custom-product-form-selected-text, #2563eb); --sync-selected: var(--custom-product-form-selected-surface, #eff6ff); --sync-selected-border: var(--custom-product-form-selected-border, #93c5fd); --sync-radius: 6px; color: var(--sync-text); font-size: 13px; line-height: 1.6; }
.pd-template-sync p, .pd-template-sync h3, .pd-template-sync h4 { margin: 0; overflow-wrap: anywhere; }
.pd-template-sync-notice { display: flex; align-items: flex-start; gap: 10px; padding: var(--sync-gap); border: 1px solid var(--sync-selected-border); border-radius: var(--sync-radius); background: var(--sync-selected); }
.pd-template-sync-notice svg { flex-shrink: 0; color: var(--sync-accent); margin-top: 2px; }
.pd-template-sync-notice p, .pd-template-sync small { color: var(--sync-muted); font-size: 12px; }
.pd-template-sync-section-head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--sync-gap); padding-bottom: 10px; border-bottom: 1px solid var(--sync-border); }
.pd-template-sync-heading { display: flex; flex-wrap: wrap; align-items: center; gap: var(--sync-gap); }
.pd-template-sync-section-head h3 { font-size: 14px; font-weight: 650; }
.pd-template-sync-section-head h4 { min-width: 0; font-size: 13px; font-weight: 650; }
.pd-template-sync-preview h5 { margin: 0; font-size: inherit; }
.pd-template-sync-section-head > span { font-size: 12px; color: var(--sync-muted); }
.pd-template-sync-projects { max-height: 220px; overflow-y: auto; padding: 3px; display: grid; gap: 6px; }
.pd-template-sync-project { display: flex; align-items: center; gap: 10px; padding: 9px 10px; border: 1px solid var(--sync-border); border-radius: var(--sync-radius); cursor: pointer; }
.pd-template-sync-project.is-selected { border-color: var(--sync-selected-border); background: var(--sync-selected); }
.pd-template-sync-project > span { display: grid; min-width: 0; overflow-wrap: anywhere; }
.pd-template-sync-project input { flex-shrink: 0; accent-color: var(--sync-accent); }
.pd-template-sync-project:focus-within { outline: 2px solid var(--sync-accent); outline-offset: -2px; }
.pd-template-sync-preview { display: grid; gap: 8px; padding: var(--sync-gap); border: 1px solid var(--sync-border); border-radius: var(--sync-radius); }
.pd-template-sync-preview [role="alert"], .pd-template-sync-conflicts { color: var(--custom-product-form-danger-text, #b91c1c); }
.pd-template-sync-preview ul { margin: 0; padding-left: 20px; overflow-wrap: anywhere; }
.pd-template-sync-changes { list-style: none; padding-left: 0 !important; }
.pd-template-sync-changes li { display: grid; grid-template-columns: 90px minmax(0, 1fr); gap: 8px; padding: 5px 0; border-bottom: 1px solid var(--sync-border); }
.pd-template-sync-changes li:last-child { border-bottom: 0; }
.pd-template-sync-changes li > span:first-child, .pd-template-sync-counts { color: var(--sync-muted); font-size: 12px; }
.pd-template-sync [data-ai-state]:focus-visible { outline: 2px solid var(--sync-accent); outline-offset: 2px; }
</style>
