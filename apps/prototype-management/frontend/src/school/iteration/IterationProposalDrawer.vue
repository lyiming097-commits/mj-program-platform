<script setup lang="ts">
import type { Attachment, Proposal, Workspace, Service } from "./contracts";
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { Eye, GitBranch, MapPin, RefreshCw } from "@lucide/vue";
import IterationModal from "./IterationModal.vue";
import BuildCandidatePreview from '../../components/BuildCandidatePreview.vue';
import type { ProposalSnapshotSummary } from "./contracts";

import { kinds, statuses, time, operationLabels, operationStates } from "./contracts";
const props = defineProps<{
  proposal: Proposal;
  workspace: Workspace;
  service: Service;
  suspended?: boolean;
}>();
const emit = defineEmits<{
  close: [];
  changed: [];
  edit: [Proposal];
  copy: [Proposal];
  "busy-change": [boolean];
  "dirty-change": [boolean];
}>();
const busy = ref(false),
  error = ref(""),
  conflict = ref(false),
  comment = ref(""),
  bump = ref("patch"),
  archiving = ref(false),
  annotationsConfirmed = ref(false),
  mergeConfirmation = ref<null | { proposal: Proposal; extra: Record<string, unknown>; version: string }>(null);
const dirty = computed(() => !!comment.value.trim() || annotationsConfirmed.value);
const canAdopt = computed(() => ["direct-merge", "review-and-merge", "merge"].some(action => allowed(action)));
const previewReady = computed(() => props.proposal.latestPreview?.status === "ready" && props.proposal.latestPreview.snapshotCommit === props.proposal.currentCommit);
const summary = ref<ProposalSnapshotSummary | null>(null);
const summaryLoading = ref(false), summaryError = ref(""), summaryRead = ref(0);
const annotationPreview = ref<InstanceType<typeof BuildCandidatePreview> | null>(null);
const openedPreview = ref<Attachment | null>(null), locating = ref(false), locateError = ref("");
let locateRequest: AbortController | undefined;
let annotationTrigger: HTMLElement | null = null;
const changeLabels = { added: "新增", modified: "修改", deleted: "删除" };
const annotationLabels: Record<string, string> = {
  verified: "已核验", not_met: "未达到要求", review_required: "待人工核对",
  reselect_required: "需要重选", source_unmapped: "源码映射不明确", deferred: "待处理",
};

watch(() => [props.proposal.id, props.proposal.revision, props.proposal.currentCommit,
  props.proposal.latestPreview?.id, props.proposal.latestPreview?.status, summaryRead.value] as const,
async ([id, revision], _, onCleanup) => {
  const controller = new AbortController();
  onCleanup(() => controller.abort());
  closeAnnotation();
  summary.value = null;
  summaryLoading.value = true;
  summaryError.value = "";
  try {
    const detail = await props.service.proposal(id, controller.signal);
    if (controller.signal.aborted) return;
    if (detail.id !== id || detail.revision !== revision || detail.currentCommit !== props.proposal.currentCommit
        || detail.latestPreview?.id !== props.proposal.latestPreview?.id
        || detail.latestPreview?.status !== props.proposal.latestPreview?.status) {
      summaryError.value = "方案已更新，请重新读取详情。";
      return;
    }
    if (detail.snapshotSummary && detail.snapshotSummary.preview.attachment?.ownerId === id) summary.value = detail.snapshotSummary;
  } catch (reason) {
    if (!controller.signal.aborted) summaryError.value = (reason as Error).message || "读取方案详情失败。";
  } finally {
    if (!controller.signal.aborted) summaryLoading.value = false;
  }
}, { immediate: true });

function closeAnnotation() {
  locateRequest?.abort();
  locateRequest = undefined;
  openedPreview.value = null;
  locating.value = false;
  const trigger = annotationTrigger;
  annotationTrigger = null;
  if (trigger) void nextTick(() => {
    if (trigger.isConnected && !trigger.closest("[inert]")) trigger.focus({ preventScroll: true });
  });
}
function openPreview(file: Attachment, event: MouseEvent) {
  if (props.suspended || busy.value) return;
  annotationTrigger = event.currentTarget as HTMLElement;
  locateError.value = "";
  openedPreview.value = file;
}
async function locateAnnotation(item: ProposalSnapshotSummary["annotations"][number], event: MouseEvent) {
  const file = summary.value?.preview.attachment;
  if (!file || !item.anchor || item.anchor.attachmentId !== file.id || props.suspended || busy.value) return;
  openPreview(file, event);
  locating.value = true;
  const controller = new AbortController();
  locateRequest = controller;
  try {
    await nextTick();
    // FolderPreviewFrame checks the loaded document and each nested locator.
    if (!annotationPreview.value) throw new Error("方案预览尚未就绪。");
    await annotationPreview.value.locate(item.anchor, { signal: controller.signal, exact: true });
  } catch (reason) {
    if (!controller.signal.aborted) locateError.value = (reason as Error).message || "当前预览中无法定位该标注。";
  }
}
watch(() => [props.proposal.id, props.proposal.revision, props.proposal.annotationReview?.previewId], () => { annotationsConfirmed.value = false; });
watch(dirty, (v) => emit("dirty-change", v), { flush: "sync" });
onBeforeUnmount(() => {
  locateRequest?.abort();
  emit("dirty-change", false);
  emit("busy-change", false);
});
const remotePending = computed(() => props.proposal.repositoryOperations?.some(op => ['queued','running','reconcile'].includes(op.status)));
const allowed = (action: string) =>
  props.proposal.allowedActions.includes(action);
async function act(action: string, extra: Record<string, unknown> = {}, candidate = props.proposal) {
  if (busy.value || conflict.value || props.suspended || remotePending.value) return false;
  busy.value = true;
  emit("busy-change", true);
  error.value = "";
  try {
    await props.service.action(candidate, action, extra);
    comment.value = "";
    annotationsConfirmed.value = false;
    emit("changed");
    return true;
  } catch (e) {
    error.value = (e as Error).message;
    const status = Number((e as any).code || (e as any).status);
    conflict.value = status === 409 || !status || status >= 500;
    if (!status || status >= 500) error.value = '操作结果待核对，请重新加载核对原操作，勿重复提交。';
    return false;
  } finally {
    busy.value = false;
    emit("busy-change", false);
  }
}
function annotationPayload() {
  const review = props.proposal.annotationReview;
  if (!review) return {};
  return {
    preview_id: review.previewId, snapshot_commit: review.snapshotCommit,
    acknowledged_annotation_ids: review.items.map(item => item.id),
  };
}
function confirmAdoption() {
  if (busy.value || remotePending.value || conflict.value || !previewReady.value) return;
  const base = props.workspace.versions.find(version => version.id === props.proposal.baseVersionId);
  if (!base && props.proposal.baseVersionId) { error.value = '基准版本不可用，请重新加载核对。'; return; }
  const semver = base && (props.proposal.sourceType === 'gitea' ? props.workspace.gitVersionNumberingSemver : base.semver);
  const numberingBase = semver || (base ? base.semver || `1.${base.number - 1}.0` : props.workspace.versionNumberingSemver);
  let version = 'V1.0.0';
  if (numberingBase) {
    const parts = numberingBase.split('.').map(Number);
    if (parts.length !== 3 || parts.some(value => !Number.isInteger(value))) { error.value = '基准版本编号不可用，请重新加载核对。'; return; }
    const index = bump.value === 'major' ? 0 : bump.value === 'minor' ? 1 : 2;
    parts[index]++;
    parts.fill(0, index + 1);
    version = `V${parts.join('.')}`;
  }
  const mode = allowed('direct-merge') ? 'direct' : allowed('review-and-merge') ? 'review_and_merge' : undefined;
  error.value = '';
  mergeConfirmation.value = { proposal: { ...props.proposal }, version,
    extra: { bump: bump.value, project_revision: props.workspace.project.revision, target_revision: base?.revision ?? null,
      ...(mode ? { mode } : {}), ...(mode === 'review_and_merge' ? { comment: comment.value } : {}), ...annotationPayload() } };
}
async function adopt() {
  const confirmation = mergeConfirmation.value;
  if (!confirmation) return;
  if (await act('merge', confirmation.extra, confirmation.proposal)) mergeConfirmation.value = null;
}
function reloadAdoption() { mergeConfirmation.value = null; conflict.value = false; error.value = ''; emit('changed'); }
</script>
<template>
  <IterationModal
    :title="proposal.name"
    drawer
    :busy="busy"
    :dirty="!!comment.trim()"
    :suspended="suspended || !!mergeConfirmation || !!openedPreview"
    @close="emit('close')"
    ><div class="iw-detail">
      <div class="iw-row">
        <span :class="['iw-status', proposal.status]">{{
          statuses[proposal.status]
        }}</span
        ><span :class="['iw-type', proposal.kind]">{{
          kinds[proposal.kind]
        }}</span>
      </div>
      <section v-if="proposal.sourceType === 'gitea'" class="iw-detail-section">
        <h3>Gitea 分支</h3><p><code>{{ proposal.branch }}</code></p>
        <p>远程 Commit：<code>{{ proposal.remoteCommit || '等待分支创建' }}</code></p>
        <p v-if="proposal.pullRequest">PR #{{ proposal.pullRequest }}</p>
        <a v-if="proposal.remoteUrl" :href="proposal.remoteUrl" target="_blank" rel="noopener noreferrer" class="iw-link">在 Gitea 查看分支</a>
        <p v-for="op in (proposal.repositoryOperations || []).slice(0, 1)" :key="op.id" role="status">{{ operationLabels[op.kind] }} · {{ operationStates[op.status] }} {{ op.error }}<template v-if="op.result.codeCommit"> · 代码提交：<code>{{ op.result.codeCommit }}</code></template></p>
      </section>
      <dl>
        <div>
          <dt>基准版本</dt>
          <dd>{{ proposal.baseVersionLabel || '空白原型' }}</dd>
        </div>
        <div>
          <dt>负责人</dt>
          <dd>{{ proposal.ownerName }}</dd>
        </div>
        <div v-if="proposal.createdByName">
          <dt>创建人</dt>
          <dd>{{ proposal.createdByName }}</dd>
        </div>
        <div>
          <dt>修改目标</dt>
          <dd>{{ proposal.target || "未填写" }}</dd>
        </div>
        <div>
          <dt>修改范围</dt>
          <dd>{{ proposal.scope || "未填写" }}</dd>
        </div>
        <div>
          <dt>备注</dt>
          <dd>{{ proposal.notes || "未填写" }}</dd>
        </div>
        <div>
          <dt><GitBranch :size="14" />本地快照</dt>
          <dd>
            <code>{{ proposal.currentCommit.slice(0, 12) }}</code>
          </dd>
        </div>
      </dl>
      <section class="iw-detail-section">
        <h3>预览部署</h3>
        <p v-if="!proposal.latestPreview">尚未生成预览。</p>
        <template v-else
          ><p>
            {{
              {
                queued: "排队中",
                building: "静态处理中",
                ready: "预览已就绪",
                failed: "预览失败",
                cancelled: "已取消",
              }[proposal.latestPreview.status]
            }}
            · {{ proposal.latestPreview.snapshotCommit.slice(0, 12) }}
          </p>
          <p v-if="proposal.latestPreview.error" role="alert">
            {{ proposal.latestPreview.error }}
          </p>
          <button
            v-if="proposal.latestPreview.status === 'ready' && proposal.latestPreview.attachment"
            type="button"
            class="iw-button"
            :disabled="busy || remotePending"
            @click="openPreview(proposal.latestPreview.attachment, $event)"
          >
            <Eye :size="15" />查看方案预览</button
          ><button
            v-if="
              ['queued', 'building'].includes(proposal.latestPreview.status) &&
              allowed('generate-preview')
            "
            type="button"
            class="iw-link"
            :disabled="busy || remotePending"
            @click="act('cancel-preview')"
          >
            取消生成
          </button></template
        >
      </section>
      <button v-if="summary?.preview.attachment && summary.preview.snapshotCommit !== proposal.currentCommit"
        type="button" class="iw-button" :disabled="busy || !!suspended"
        @click="openPreview(summary.preview.attachment, $event)"><Eye :size="15" />查看最近可用预览</button>
      <section class="iw-detail-section">
        <h3>累计文件变更</h3>
        <p v-if="summaryLoading" role="status">正在读取方案快照…</p>
        <div v-else-if="summaryError" role="alert"><p>{{ summaryError }}</p>
          <button type="button" class="iw-link" @click="summaryRead++; emit('changed')">重新读取详情</button>
        </div>
        <template v-else-if="summary?.available">
          <p v-if="summary.preview.snapshotCommit !== proposal.currentCommit">显示最近可用预览对应的变更。</p>
          <p v-if="summary.basis === 'source'">对比方案基准源码与当前源码。</p>
          <p v-if="!summary.changeCount">当前快照与方案基准一致。</p>
          <ul v-else class="iw-snapshot-changes">
            <li v-for="row in summary.changes" :key="row.path">
              <details v-if="row.diff">
                <summary>{{ changeLabels[row.change] }} · {{ row.path }}</summary>
                <pre>{{ row.diff }}</pre><p v-if="row.truncated">文本差异已截断。</p>
              </details>
              <span v-else>{{ changeLabels[row.change] }} · {{ row.path }}</span>
            </li>
          </ul>
          <p v-if="summary.changeCount > summary.changes.length">共 {{ summary.changeCount }} 项，显示前 {{ summary.changes.length }} 项。</p>
        </template>
        <p v-else-if="summary">无法核实此快照的原始基准。</p>
        <p v-else>方案预览就绪后显示累计变更。</p>
      </section>
      <section v-if="summary?.annotations.length" class="iw-detail-section">
        <h3>标注核验</h3>
        <ul class="iw-snapshot-changes" aria-label="标注核验结果">
          <li v-for="(item, index) in summary.annotations" :key="item.id">
            <strong>{{ annotationLabels[item.status] || '待人工核对' }}</strong>
            <p>{{ item.description }}</p><p>{{ item.reason }}</p>
            <button v-if="item.anchor" type="button" class="iw-link" :disabled="busy || !!suspended"
              :aria-label="`定位方案标注 ${index + 1}`" @click="locateAnnotation(item, $event)">
              <MapPin :size="14" aria-hidden="true" />定位标注
            </button>
          </li>
        </ul>
      </section>
      <section class="iw-detail-section">
        <h3>审核记录</h3>
        <p v-if="!proposal.reviews.length">暂无审核记录。</p>
        <article v-for="review in proposal.reviews" :key="review.id">
          <strong>{{
            review.result === "approved" ? "审核通过" : "退回修改"
          }}</strong>
          <p>{{ review.comment || "未填写意见" }}</p>
          <small
            >{{ review.reviewerName }} · {{ time(review.createdAt) }} ·
            {{ review.targetVersionLabel }} ·
            {{ review.snapshotCommit.slice(0, 12) }}</small
          >
        </article>
      </section>
      <label v-if="allowed('review') && !allowed('direct-merge')"
        >审核意见<textarea
          v-model="comment"
          rows="3"
          maxlength="20000"
          :disabled="busy || remotePending || conflict"
        /></label
      ><section v-if="proposal.annotationReview" class="iw-detail-section">
        <h3>待核对标注</h3>
        <ul>
          <li v-for="item in proposal.annotationReview.items" :key="item.id">
            {{ item.description ? item.description + ' · ' : '' }}{{ item.reason }}
          </li>
        </ul>
        <label><input v-model="annotationsConfirmed" type="checkbox" :disabled="busy || remotePending || conflict" />已核对当前方案预览和这些标注</label>
      </section><label v-if="canAdopt && (proposal.baseVersionId || workspace.versionNumberingSemver)"
        >正式版本递增<select v-model="bump" :disabled="busy || remotePending || conflict">
          <option value="patch">补丁版本（patch）</option>
          <option value="minor">功能版本（minor）</option>
          <option value="major">主版本（major）</option>
        </select></label
      >
      <p v-if="proposal.mergedVersionId">
        该方案已采纳为正式版本，可在路线图中查看合并关系。
      </p>
      <section
        v-if="archiving"
        class="iw-detail-section"
        role="alertdialog"
        aria-label="确认归档方案"
      >
        <h3>确认不采用此方案？</h3>
        <p>归档后方案只供查看，正在生成的预览将取消。</p>
        <button
          type="button"
          class="iw-button"
          :disabled="busy || remotePending"
          @click="archiving = false"
        >
          继续保留
        </button>
        <button
          type="button"
          class="iw-button danger"
          :disabled="busy || remotePending || conflict"
          @click="act('archive').then(() => (archiving = false))"
        >
          确认归档
        </button>
      </section>
      <p v-if="error" role="alert" class="iw-error">{{ error }}</p>
      <button
        v-if="conflict"
        type="button"
        class="iw-button"
        @click="
          emit('changed');
          conflict = false;
        "
      >
        重新加载核对
      </button>
    </div>
    <template #footer
      ><button
        v-if="allowed('edit')"
        type="button"
        class="iw-button"
        :disabled="busy || remotePending || conflict"
        @click="emit('edit', proposal)"
      >
        继续修改</button
      ><button
        v-if="allowed('copy')"
        type="button"
        class="iw-button"
        :disabled="busy || remotePending"
        @click="emit('copy', proposal)"
      >
        复制</button
      ><button
        v-if="allowed('generate-preview')"
        type="button"
        class="iw-button"
        :disabled="
          busy ||
          conflict ||
          ['queued', 'building'].includes(proposal.latestPreview?.status || '')
        "
        @click="act('generate-preview')"
      >
        <RefreshCw :size="15" />{{ proposal.sourceType === "gitea" ? "同步并生成预览" : "生成预览" }}</button
      ><button
        v-if="allowed('submit-review') && !allowed('direct-merge')"
        type="button"
        class="iw-button primary"
        :disabled="
          busy || remotePending || conflict || !previewReady || (!!proposal.annotationReview && !annotationsConfirmed)
        "
        @click="act('submit-review', annotationPayload())"
      >
        提交审核</button
      ><template v-if="allowed('review') && !allowed('direct-merge')"
        ><button
          type="button"
          class="iw-button"
          :disabled="busy || remotePending || conflict || !comment.trim()"
          @click="act('review', { result: 'changes', comment })"
        >
          退回修改</button
        ><button
          type="button"
          class="iw-button primary"
          :disabled="busy || remotePending || conflict"
          v-if="!allowed('review-and-merge')"
          @click="act('review', { result: 'approved', comment })"
        >
          审核通过
        </button></template
      ><button
        v-if="canAdopt"
        type="button"
        class="iw-button primary"
        :disabled="busy || remotePending || conflict || !previewReady || (!!proposal.annotationReview && !annotationsConfirmed)"
        @click="confirmAdoption"
      >
        {{ allowed('review-and-merge') ? '审核并采纳' : '采纳并发布' }}</button
      ><button
        v-if="allowed('archive')"
        type="button"
        class="iw-button danger"
        :disabled="busy || remotePending || conflict"
        @click="archiving = true"
      >
        不采用并归档
      </button></template
    ></IterationModal
  >
  <IterationModal v-if="openedPreview" :title="locating ? '方案标注定位' : '方案预览'" wide :suspended="suspended" @close="closeAnnotation">
    <BuildCandidatePreview ref="annotationPreview" :source-attachment="openedPreview"
      class="iw-annotation-preview" hide-header active :suspended="suspended" @escape="closeAnnotation" />
    <p v-if="locateError" class="iw-error" role="alert">{{ locateError }}</p>
  </IterationModal>
  <IterationModal v-if="mergeConfirmation" :title="mergeConfirmation.extra.mode === 'review_and_merge' ? '确认审核并采纳' : '确认采纳并发布'" :busy="busy" :suspended="suspended" @close="mergeConfirmation = null">
    <dl class="iw-detail">
      <div><dt>修改方案</dt><dd>{{ mergeConfirmation.proposal.name }}</dd></div>
      <div><dt>基准版本</dt><dd>{{ mergeConfirmation.proposal.baseVersionLabel || '空白原型' }}</dd></div>
      <div><dt>生成正式版本</dt><dd>{{ mergeConfirmation.version }}</dd></div>
      <div><dt>预览快照</dt><dd><code>{{ mergeConfirmation.proposal.latestPreview?.snapshotCommit }}</code></dd></div>
      <template v-if="mergeConfirmation.proposal.sourceType === 'gitea'">
        <div><dt>远程 Commit</dt><dd><code>{{ mergeConfirmation.proposal.remoteCommit }}</code></dd></div>
        <div><dt>Gitea PR</dt><dd>{{ mergeConfirmation.proposal.pullRequest ? '#' + mergeConfirmation.proposal.pullRequest : '确认后创建或关联方案 PR' }}</dd></div>
      </template>
    </dl>
    <p>发布后仅供内部查看，向学校开放需单独确认。</p>
    <p v-if="error" role="alert" class="iw-error">{{ error }}</p>
    <template #footer>
      <button type="button" class="iw-button" :disabled="busy" @click="mergeConfirmation = null">取消</button>
      <button v-if="conflict" type="button" class="iw-button" :disabled="busy" @click="reloadAdoption">重新加载核对</button>
      <button v-else type="button" class="iw-button primary" :disabled="busy || remotePending" @click="adopt">{{ busy ? '正在登记…' : mergeConfirmation.extra.mode === 'review_and_merge' ? '确认审核并采纳' : '确认采纳并发布' }}</button>
    </template>
  </IterationModal>
</template>
<style scoped>
.iw-detail {
  display: grid;
  gap: 16px;
}
.iw-detail dl {
  margin: 0;
}
.iw-detail dl > div,
dl.iw-detail > div {
  display: grid;
  grid-template-columns: 100px 1fr;
  padding: 10px 0;
  border-bottom: 1px solid var(--mj-border, #e2e8f0);
  gap: 12px;
}
.iw-detail dt {
  display: flex;
  align-items: center;
  gap: 5px;
  color: var(--mj-muted, #64748b);
}
.iw-detail dd {
  margin: 0;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.iw-detail small {
  display: block;
  color: #94a3b8;
  margin-top: 5px;
}
.iw-detail-section {
  border: 1px solid var(--mj-border, #e2e8f0);
  padding: 14px;
  border-radius: 8px;
}
.iw-detail-section h3 {
  margin: 0;
  font-size: 14px;
}
.iw-detail-section article {
  border-top: 1px solid var(--mj-border, #e2e8f0);
  padding: 12px 0;
}
.iw-detail-section p {
  margin: 8px 0;
}
.iw-snapshot-changes {
  padding-inline-start: 1.25em;
  overflow-wrap: anywhere;
}
.iw-snapshot-changes li + li {
  margin-top: 8px;
}
.iw-snapshot-changes summary {
  cursor: pointer;
}
.iw-snapshot-changes pre {
  overflow: auto;
  max-height: 240px;
  padding: 8px;
  background: var(--mj-surface-weak, #f8fafc);
}
.iw-annotation-preview {
  height: min(480px, calc(100dvh - 170px));
}
.iw-row {
  display: flex;
  gap: 8px;
}
</style>
