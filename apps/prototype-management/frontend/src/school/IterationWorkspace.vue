<script setup lang="ts">
import { canRetryRepositoryOperation, operationLabels, repositoryOperationState } from "./iteration/contracts";
import type { Version, Proposal } from "./iteration/contracts";
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { Plus, RefreshCw } from "@lucide/vue";
import IterationModal from "./iteration/IterationModal.vue";
import IterationStats from "./iteration/IterationStats.vue";
import IterationVersionInfo from "./iteration/IterationVersionInfo.vue";
import IterationGraph from "./iteration/IterationGraph.vue";
import { graphSession, clearGraphSessions } from "./iteration/graph-session";
import { canPreviewProposal } from "./iteration/graph-layout";
import IterationProposalTable from "./iteration/IterationProposalTable.vue";
import IterationProposalForm from "./iteration/IterationProposalForm.vue";
import IterationProposalDrawer from "./iteration/IterationProposalDrawer.vue";
import { iterationService } from "./iteration/service";
import type { Workspace, Attachment } from "./iteration/contracts";
const props = defineProps<{
  projectId: string;
  projectType?: string;
  recycled?: boolean;
  suspended?: boolean;
  identityKey?: string;
  active?: boolean;
}>();
const emit = defineEmits<{
  preview: [Attachment];
  changed: [];
  invalidated: [];
  "dirty-change": [boolean];
  "busy-change": [boolean];
  "overlay-change": [boolean];
  legacy: [];
}>();
const graphView = ref<InstanceType<typeof IterationGraph> | null>(null);
const proposalTable = ref<InstanceType<typeof IterationProposalTable> | null>(
  null,
);
function filterProposals(value: string) {
  proposalTable.value?.setFilter(value);
  document.querySelector(".iw-proposals")?.scrollIntoView({ block: "nearest" });
}
const service = computed(() =>
  iterationService(props.projectId, !!props.recycled, props.projectType),
);
const data = ref<Workspace | null>(null),
  loading = ref(false),
  error = ref(""),
  selectedVersionId = ref(""),
  selectedId = ref(""),
  form = ref<{ proposal?: Proposal; copy?: boolean } | null>(null),
  dirty = ref(false),
  busy = ref(false),
  chooser = ref<Attachment[] | null>(null);
const graphState = computed(() => graphSession(props.identityKey || "", props.projectId, !!props.recycled));
watch(() => graphState.value.selectedVersionId, id => { selectedVersionId.value = id; }, { flush: "sync" });
const selectedVersion = computed(
  () =>
    selectedVersionId.value ? data.value?.versions.find((v) => v.id === selectedVersionId.value) : currentVersion.value,
);
const currentVersion = computed(() => {
  const workspace = data.value;
  if (!workspace) return;
  if (workspace.collaborationBaseVersionId !== undefined)
    return workspace.versions.find(version => version.id === workspace.collaborationBaseVersionId);
  if (workspace.repository?.enabled)
    return workspace.versions.filter(version => version.sourceType === 'gitea' && /^([0-9a-f]{40}|[0-9a-f]{64})$/.test(version.remoteCommit || ''))
      .sort((a, b) => a.number - b.number).at(-1);
  return workspace.versions.at(-1);
});
const selected = computed(() =>
  data.value?.proposals.find((p) => p.id === selectedId.value),
);
const repositoryOperation = computed(() => {
  const operations = data.value?.repository?.operations.filter(op => op.result.initializationStatus !== "superseded");
  return operations?.find(op => ["queued", "running", "reconcile"].includes(op.status))
    ?? operations?.find(op => op.status === "failed" || (op.kind === "initialize" && op.result.initializationStatus === "failed"));
});
const canRetryOperation = computed(() => {
  const workspace = data.value, operation = repositoryOperation.value;
  if (!workspace || !operation || props.recycled || workspace.project.recycled || !canRetryRepositoryOperation(operation)) return false;
  if (["check", "import", "initialize"].includes(operation.kind)) return !!workspace.repository?.canConfigure;
  return operation.kind === "merge" ? workspace.capabilities.merge : workspace.capabilities.create;
});
const overlay = computed(
  () =>
    !!form.value || !!selected.value || !!chooser.value,
);
let generation = 0,
  controller: AbortController | null = null,
  poll: ReturnType<typeof setTimeout> | undefined;
async function load(quiet = false) {
  const token = ++generation;
  controller?.abort();
  controller = new AbortController();
  if (!quiet) loading.value = true;
  error.value = "";
  try {
    const result = await service.value.workspace(controller.signal);
    if (token !== generation) return;
    data.value = result;
    if (!selectedVersionId.value)
      selectedVersionId.value = graphState.value.selectedVersionId || currentVersion.value?.id || "";
    if (!graphState.value.selectedVersionId) graphState.value.selectedVersionId = selectedVersionId.value;
    if (
      result.repository?.operations.some(op => ['queued', 'running'].includes(op.status)) || result.proposals.some((p) =>
        ["queued", "building"].includes(p.latestPreview?.status || ""),
      )
    ) {
      clearTimeout(poll);
      poll = setTimeout(() => {
        if (props.active !== false) void load(true);
      }, 2000);
    }
  } catch (e) {
    if (token === generation && (e as Error).name !== "AbortError") {
      error.value =
        Number((e as any).code || (e as any).status) === 404
          ? "协作接口尚不可用，请在后端升级后重试；现有版本记录仍可使用。"
          : (e as Error).message;
      if ([401, 403, 404].includes(Number((e as any).code || (e as any).status))) {
        data.value = null;
        clearGraphSessions();
        emit("invalidated");
      }
    }
  } finally {
    if (token === generation) loading.value = false;
  }
}
async function retryOperation() {
  const operation = repositoryOperation.value;
  if (!operation || !canRetryOperation.value || busy.value || props.suspended || props.active === false) return;
  busy.value = true;
  try { await service.value.retryOperation(operation.id); await load(true); }
  catch(e) { error.value = (e as Error).message; }
  finally { busy.value = false; }
}
function previewVersion(v?: Version) {
  if (!v || busy.value || props.suspended || props.active === false) return;
  if (v.attachments.length === 1) emit("preview", v.attachments[0]!);
  else if (v.attachments.length) {
    chooserTrigger = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    chooser.value = v.attachments;
  }
  else error.value = "该版本暂无可预览的原型附件。";
}
async function openProposal(id: string) {
  const scope = graphState.value;
  const unavailable = () => busy.value || overlay.value || props.suspended || props.active === false || graphState.value !== scope;
  const canFind = () => data.value?.proposals.some(proposal => proposal.id === id);
  if (unavailable()) return false;
  if (!canFind()) await load(true);
  if (unavailable()) return false;
  if (!canFind()) {
    if (!error.value) error.value = "当前修改方案已不可用。";
    return false;
  }
  selectedId.value = id;
  return true;
}
function previewProposal(proposal: Proposal) {
  const current = data.value?.proposals.find(p => p.id === proposal.id);
  if (busy.value || props.suspended || props.active === false) return;
  if (!current || !canPreviewProposal(current)) { error.value = "当前方案预览已失效，请刷新后重试。"; return; }
  emit("preview", current.latestPreview!.attachment!);
}
watch(selectedId, id => { if (id) graphState.value.selectedProposalId = id; });
let chooserTrigger: HTMLElement | null = null;
async function chooseFile(file: Attachment) {
  const token = generation;
  chooser.value = null;
  await nextTick();
  if (token !== generation || props.suspended || props.active === false) return;
  chooserTrigger?.focus({ preventScroll: true });
  chooserTrigger = null;
  emit("preview", file);
}
async function openForm(proposal?: Proposal, copy = false) {
  try { await graphView.value?.exitFullscreen(); } catch { error.value = "请先按 Esc 退出全屏后重试。"; return; }
  form.value = { proposal, copy };
  selectedId.value = "";
}
function closeForm() {
  if (busy.value) return;
  form.value = null;
  dirty.value = false;
}
async function saved() {
  form.value = null;
  dirty.value = false;
  await load(true);
  emit("changed");
}
function discard() {
  form.value = null;
  selectedId.value = "";
  chooser.value = null;
  chooserTrigger = null;
  dirty.value = false;
}
watch(dirty, (v) => emit("dirty-change", v), { flush: "sync" });
watch(busy, (v) => emit("busy-change", v), { flush: "sync" });
let overlayTrigger: HTMLElement | null = null;
watch(overlay, async value => {
  if (value) overlayTrigger = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  emit("overlay-change", value);
  if (!value) {
    const trigger = overlayTrigger; overlayTrigger = null;
    await nextTick(); await nextTick();
    if (!props.suspended && props.active !== false && trigger?.isConnected && !trigger.closest('[inert]')) trigger.focus({ preventScroll: true });
  }
}, { flush: "sync" });
watch(
  [() => props.projectId, () => props.identityKey, () => props.recycled],
  () => {
    discard();
    graphSession(props.identityKey || "", props.projectId, !!props.recycled);
    selectedVersionId.value = "";
    data.value = null;
    void load();
  },
  { immediate: true },
);
watch(
  () => props.active,
  (v) => {
    if (
      v &&
      (data.value?.repository?.operations.some(op => ['queued', 'running'].includes(op.status)) || data.value?.proposals.some((p) =>
        ["queued", "building"].includes(p.latestPreview?.status || ""),
      ))
    )
      void load(true);
  },
);
onBeforeUnmount(() => {
  generation++;
  controller?.abort();
  clearTimeout(poll);
  emit("dirty-change", false);
  emit("busy-change", false);
  emit("overlay-change", false);
});
defineExpose({ refresh: () => load(true), discard, openProposal });
</script>
<template>
  <section class="iteration-workspace" aria-label="协作与版本管理">
    <div class="iw-content" :inert="suspended || overlay || undefined">
      <div v-if="loading && !data" class="iw-empty" role="status">
        <RefreshCw :size="18" />正在加载协作工作区…
      </div>
      <div v-if="error" class="iw-error" role="alert">
        <span>{{ error }}</span
        ><button
          type="button"
          class="iw-button"
          :disabled="loading"
          @click="load()"
        >
          重试
        </button>
      </div>
      <template v-if="data"
        ><p v-if="data.project.recycled" class="iw-readonly">
          项目回收站 · 仅供查看
        </p>
        <div v-if="repositoryOperation" class="iw-repository-progress" role="status">
          <p>
            {{ operationLabels[repositoryOperation.kind] }} · {{ repositoryOperationState(repositoryOperation) }} {{ repositoryOperation.error || repositoryOperation.result.importError }}
            <button v-if="canRetryOperation" type="button" class="iw-button" :disabled="busy || suspended" @click="retryOperation">
              {{ repositoryOperation.status === 'reconcile' || ['commit', 'initialize'].includes(repositoryOperation.kind) ? '核对原操作结果' : '重试' }}
            </button>
          </p>
        </div>
        <IterationStats
          :stats="data.stats"
          @current="previewVersion(currentVersion)"
          @filter="filterProposals"
          @history="emit('legacy')" />
        <div class="iw-columns">
          <div class="iw-main">
            <IterationGraph
              ref="graphView"
              :key="`${identityKey}:${projectId}:${!!recycled}`"
              :versions="data.versions"
              :proposals="data.proposals"
              :session="graphState"
              :suspended="suspended || busy || overlay || loading"
              :active="active"
              @preview-version="previewVersion"
              @preview-proposal="previewProposal"
              @version="selectedVersionId = $event.id"
              @proposal="selectedId = $event.id"
            >
              <template #first-version-actions>
                <slot name="first-version-actions" :disabled="suspended || busy || overlay || loading" />
              </template>
              <template #actions>
                <button
                  v-if="data.capabilities.create"
                  type="button"
                  class="iw-button primary"
                  :disabled="loading || busy || !currentVersion"
                  @click="openForm()"
                >
                  <Plus :size="16" />新建修改方案
                </button>
              </template>
            </IterationGraph>
            <IterationProposalTable
              ref="proposalTable"
              :proposals="data.proposals"
              :suspended="suspended || busy"
              @open="selectedId = $event.id"
            />
          </div>
          <aside class="iw-sidebar">
            <IterationVersionInfo
              :current-version="currentVersion"
              :selected-version="selectedVersion"
              :identity-key="identityKey"
              :suspended="!active || suspended || overlay"
              :recycled="recycled"
              @preview="previewVersion"
              @invalidated="emit('invalidated')"
            />
          </aside></div
      ></template>
    </div>
    <IterationProposalForm
      v-if="form && data"
      :key="form.proposal?.id || 'new'"
      :service="service"
      :versions="data.versions"
      :base-version-id="currentVersion?.id || ''"
      :repository-enabled="data.repository?.enabled"
      :proposal="form.proposal"
      :proposal-slot="data.proposalSlot"
      :project-proposals="data.proposals"
      :copy="form.copy"
      :suspended="suspended"
      @close="closeForm"
      @saved="saved"
      @dirty-change="dirty = $event"
      @busy-change="busy = $event"
    /><IterationProposalDrawer
      v-if="selected && data && !form"
      :proposal="selected"
      :workspace="data"
      :service="service"
      :suspended="suspended"
      @close="selectedId = ''"
      @changed="
        load(true);
        emit('changed');
      "
      @edit="openForm($event)"
      @copy="openForm($event, true)"
      @busy-change="busy = $event"
      @dirty-change="dirty = $event"
    /><IterationModal
      v-if="chooser"
      title="选择原型附件"
      :suspended="suspended"
      @close="chooser = null"
      ><div class="iw-file-choices">
        <button
          v-for="file in chooser"
          :key="file.id"
          type="button"
          class="iw-button"
          @click="chooseFile(file)"
        >
          {{ file.name }}
        </button>
      </div></IterationModal
    >
  </section>
</template>
<style>
.iteration-workspace {
  --iw-gap: var(--mj-space, 12px);
  --iw-radius: 8px;
  --iw-border: var(--mj-border, #e2e8f0);
  --iw-bg: #f5f7fa;
  display: flex;
  flex: 1;
  min-width: 0;
  min-height: 0;
  overflow: auto;
  background: var(--iw-bg);
  color: var(--mj-body, #334155);
  font: 13px/1.55 var(--mj-font, sans-serif);
}
.iw-content {
  padding: var(--iw-gap);
  width: 100%;
  min-width: 0;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  gap: var(--iw-gap);
}
.iw-button,
.iw-icon,
.iw-link {
  display: inline-flex;
  justify-content: center;
  align-items: center;
  gap: 6px;
  border: 1px solid var(--iw-border, var(--mj-border, #e2e8f0));
  border-radius: 6px;
  min-height: 32px;
  padding: 5px 11px;
  background: #fff;
  color: var(--mj-body, #334155);
  font: inherit;
  cursor: pointer;
  white-space: nowrap;
}
.iw-button.primary {
  border-color: var(--mj-primary, #2563eb);
  background: var(--mj-primary, #2563eb);
  color: #fff;
}
.iw-button.danger {
  color: var(--mj-danger, #dc2626);
}
.iw-button:disabled,
.iw-icon:disabled,
.iw-link:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.iw-icon {
  border: 0;
  padding: 5px;
  width: 30px;
  height: 30px;
}
.iw-link {
  border: 0;
  background: transparent;
  color: var(--mj-primary, #2563eb);
  padding: 0;
  min-height: 24px;
}
.iw-button:focus-visible,
.iw-icon:focus-visible,
.iw-link:focus-visible,
.iteration-workspace button:focus-visible {
  outline: 2px solid var(--mj-primary, #2563eb);
  outline-offset: 2px;
}
.iw-stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: var(--iw-gap);
}
.iw-stats > button {
  display: flex;
  align-items: center;
  text-align: left;
  font: inherit;
  cursor: pointer;
  color: inherit;
  gap: 13px;
  background: #fff;
  border: 1px solid var(--iw-border);
  border-radius: var(--iw-radius);
  padding: 18px;
  min-width: 0;
}
.iw-stat-icon {
  display: grid;
  place-items: center;
  width: 42px;
  height: 42px;
  border-radius: 9px;
  flex-shrink: 0;
  background: #eaf8ef;
  color: #2c9a62;
}
.iw-stat-icon.feature {
  background: #eaf2ff;
  color: #3f7bc5;
}
.iw-stat-icon.review {
  background: #fff4e3;
  color: #d58a22;
}
.iw-stat-icon.design {
  background: #f4eefa;
  color: #9560c3;
}
.iw-stats > button > div > span {
  color: var(--mj-muted, #64748b);
  font-size: 12px;
}
.iw-stats strong {
  display: block;
  color: var(--mj-text, #0f172a);
  font-size: 24px;
  font-weight: 600;
  line-height: 1.45;
}
.iw-stats small {
  margin-left: 6px;
  font-size: 11px;
  color: #94a3b8;
  font-weight: 400;
}
.iw-columns {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 280px;
  gap: var(--iw-gap);
  align-items: start;
}
.iw-main,
.iw-sidebar {
  display: flex;
  flex-direction: column;
  gap: var(--iw-gap);
  min-width: 0;
}
.iw-card {
  background: #fff;
  border: 1px solid var(--iw-border);
  border-radius: var(--iw-radius);
  min-width: 0;
  overflow: hidden;
  box-shadow: 0 1px 2px #0f172a03;
}
.iw-card-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 15px 17px;
  border-bottom: 1px solid #edf1f5;
  flex-wrap: wrap;
}
.iw-card-heading h3 {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  color: var(--mj-text, #0f172a);
}
.iw-card-heading p {
  margin: 3px 0 0;
  color: #94a3b8;
  font-size: 11px;
}
.iw-card-body {
  padding: 16px;
}
.iw-current strong {
  font-size: 20px;
  color: var(--mj-text, #0f172a);
}
.iw-current p {
  color: #94a3b8;
  font-size: 11px;
}
.iw-current .iw-button {
  width: 100%;
  box-sizing: border-box;
}
.iw-stable-dot {
  width: 8px;
  height: 8px;
  background: #2c9a62;
  border-radius: 50%;
}
.iw-thumbnail {
  height: 100px;
  background: #f8fafc;
  border: 1px solid #edf1f5;
  border-radius: 6px;
  margin-bottom: 14px;
  padding: 12px;
  box-sizing: border-box;
}
.iw-thumbnail > div:first-child {
  height: 10px;
  width: 70%;
  background: #dbeafe;
  border-radius: 3px;
}
.iw-thumbnail-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 7px;
  margin-top: 10px;
}
.iw-thumbnail i {
  height: 21px;
  background: #edf2f8;
  border-radius: 3px;
}
.iw-version-info {
  padding: 4px 16px;
  margin: 0;
}
.iw-version-info > div {
  padding: 10px 0;
  border-bottom: 1px solid #edf1f5;
}
.iw-version-info > div:last-child {
  border-bottom: 0;
}
.iw-version-info dt {
  font-size: 11px;
  color: #94a3b8;
  margin-bottom: 3px;
}
.iw-version-info dd {
  margin: 0;
  font-size: 12px;
}
.iw-pre {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.iw-error {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  background: #fff1f2;
  border: 1px solid #fecdd3;
  border-radius: 6px;
  padding: 12px;
  color: var(--mj-danger, #dc2626);
}
.iw-empty {
  text-align: center;
  color: #94a3b8;
  padding: 30px;
}
.iw-readonly {
  margin: 0;
  border-radius: 6px;
  padding: 10px 14px;
  background: #fff8e5;
  color: #9b701c;
}
.iw-status,
.iw-type {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: 5px;
  font-size: 11px;
  white-space: nowrap;
  background: #eef3f9;
  color: #537191;
}
.iw-status.review {
  background: #fff4df;
  color: #ad741d;
}
.iw-status.changes {
  background: #fef2f2;
  color: #c25d52;
}
.iw-status.merge,
.iw-status.accepted {
  background: #edf8f0;
  color: #258653;
}
.iw-status.archived {
  background: #f1f5f9;
  color: #94a3b8;
}
.iw-type.feature {
  background: #edf5ff;
  color: #568ac1;
}
.iw-type.design {
  background: #f5efff;
  color: #8a5aba;
}
.iw-type.experiment {
  background: #fff5e7;
  color: #bc7b25;
}
.iw-chooser {
  position: absolute;
  inset: 60px auto auto 50%;
  transform: translateX(-50%);
  padding: 20px;
  background: white;
  border: 1px solid #e2e8f0;
  box-shadow: 0 10px 40px #0f172a30;
  border-radius: 8px;
  display: grid;
  gap: 10px;
}
.iw-sr {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip-path: inset(50%);
}
@media (max-width: 1150px) {
  .iw-columns {
    grid-template-columns: minmax(0, 1fr) 240px;
  }
  .iw-stats > button {
    padding: 13px;
    gap: 8px;
  }
  .iw-stat-icon {
    width: 34px;
    height: 34px;
  }
  .iw-stats strong {
    font-size: 21px;
  }
}
</style>

<style>
.iw-file-choices {
  display: grid;
  gap: 10px;
}
.iw-file-choices button {
  white-space: normal;
  overflow-wrap: anywhere;
}
</style>
