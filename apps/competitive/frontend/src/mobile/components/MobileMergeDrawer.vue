<script setup>
import { shallowRef } from "vue";
import { Check, Download, ExternalLink, Search } from "lucide-vue-next";

import { useMergeWorkspace, mergeFields } from "@/composables/useMergeWorkspace";
import { useProtectedAttachments } from "@/composables/useProtectedAttachments";
import AppDrawer from "@/shared/AppDrawer.vue";
import MediaPreviewDialog from "@/shared/MediaPreviewDialog.vue";
import CompetitorVersionSelect from "@/shared/CompetitorVersionSelect.vue";
import MergeResolutionPicker from "@/shared/MergeResolutionPicker.vue";
import ParameterMergeComparison from "@/shared/ParameterMergeComparison.vue";
import UnsavedChangesDialog from "@/shared/UnsavedChangesDialog.vue";

const props = defineProps({ submission: { type: Object, default: null } });
const emit = defineEmits(["close", "merged", "notify"]);
const workspace = useMergeWorkspace(props, emit);
const discardOpen = shallowRef(false);
const { mediaPreview, downloadingId, previewAttachment, downloadAttachment } = useProtectedAttachments(
  (message) => emit("notify", message),
);
function requestClose() {
  if (workspace.submitting.value) return;
  if (workspace.dirty.value) discardOpen.value = true;
  else emit("close");
}
function discardAndClose() {
  discardOpen.value = false;
  emit("close");
}
</script>

<template>
  <AppDrawer :open="Boolean(submission)" title="归并竞品" mobile @close="requestClose">
    <div v-if="submission" class="mobile-merge">
      <MergeResolutionPicker :model-value="workspace.resolutionMode.value" mobile @update:model-value="workspace.selectResolutionMode" />
      <section class="target-section"><h3>{{ workspace.resolutionMode.value === 'newVersion' ? '所属竞品' : '目标竞品' }}</h3><p class="target-description">{{ workspace.resolutionMode.value === 'newVersion' ? '新版本与该竞品的其他版本并列保存' : '选择同一我司产品下的竞品档案' }}</p><label class="search"><Search :size="14" /><input v-model="workspace.query.value" class="control" :aria-label="workspace.resolutionMode.value === 'newVersion' ? '搜索所属竞品' : '搜索归并目标'" placeholder="搜索品牌、名称或型号" /></label><div class="target-list"><button v-for="item in workspace.visibleTargets.value" :key="item.id" type="button" class="target-card" :class="{ active: workspace.targetId.value === item.id }" :disabled="Boolean(submission.competitorId) && workspace.targetId.value !== item.id" @click="workspace.selectTarget(item.id)"><b>{{ item.brand }} · {{ item.name }}</b><span>{{ item.model || '型号待补充' }} · {{ item.sources }} 条来源</span></button></div><p v-if="submission.competitorId" class="target-notice">已关联资料只能处理原竞品。</p></section>
      <div v-if="workspace.loading.value" class="empty-state">正在加载...</div>
      <template v-else-if="workspace.detail.value">
        <section v-if="workspace.resolutionMode.value === 'mergeExisting'" class="version-target"><div><h3>选择归并版本</h3><p>审核结果将写入所选版本</p></div><CompetitorVersionSelect :model-value="workspace.targetVersionId.value" :versions="workspace.detail.value.versions" mobile @update:model-value="workspace.selectTargetVersion" /></section>
        <section v-else class="parallel-version-note"><h3>独立并列版本</h3><p>地区、价格、参数和来源资料独立保存，不继承已有版本。</p></section>
        <section class="status-summary"><div><b>{{ workspace.statusCounts.value.new }}</b><span>新增</span></div><div><b>{{ workspace.statusCounts.value.conflict }}</b><span>冲突</span></div><div><b>{{ workspace.statusCounts.value.same }}</b><span>无变化</span></div></section>
        <section v-for="field in mergeFields" :key="field.key" class="field-card"><h3>{{ field.label }} <em class="status-mark" :class="workspace.fieldStatuses.value[field.key]">{{ workspace.fieldStatuses.value[field.key] === 'new' ? '新增' : workspace.fieldStatuses.value[field.key] === 'conflict' ? '冲突' : '无变化' }}</em></h3><div class="source-values"><article><b>{{ workspace.resolutionMode.value === 'newVersion' ? '默认版本（参考）' : '所选版本' }}</b><span>{{ workspace.existing.value[field.key] || '-' }}</span></article><article><b>新采集</b><span>{{ submission[field.key] || '-' }}</span></article></div><div class="choice-buttons"><button type="button" :class="{ active: workspace.choices[field.key] === 'existing' }" @click="workspace.chooseField(field, 'existing')">{{ workspace.resolutionMode.value === 'newVersion' ? '采用参考值' : '保留已有' }}</button><button type="button" :class="{ active: workspace.choices[field.key] === 'source' }" @click="workspace.chooseField(field, 'source')">采用采集值</button><button v-if="field.multiline" type="button" :class="{ active: workspace.choices[field.key] === 'append' }" @click="workspace.chooseField(field, 'append')">追加</button></div><textarea v-if="field.multiline" :value="workspace.result[field.key]" class="control result-control" @input="workspace.updateResult(field.key, $event.target.value)" /><input v-else :value="workspace.result[field.key]" :type="field.key === 'expires' ? 'date' : 'text'" class="control result-control" @input="workspace.updateResult(field.key, $event.target.value)" /></section>
        <ParameterMergeComparison
          :rows="workspace.parameterComparisons.value"
          :counts="workspace.parameterDifferenceCounts.value"
          :selected-count="workspace.selectedParameterItems.value.length"
          @select-source="workspace.setParameterSelection"
          @toggle="workspace.toggleParameter"
        />
        <section class="source-section"><header><Check :size="15" /><div><h3>来源资料自动加入</h3><p>不覆盖主档，作为本次来源保留</p></div></header><dl><div><dt>客户</dt><dd>{{ submission.customer || '-' }}</dd></div><div><dt>地点</dt><dd>{{ submission.location || '-' }}</dd></div><div><dt>备注</dt><dd>{{ submission.note || '-' }}</dd></div></dl><article v-for="file in submission.attachments" :key="file.id" class="file"><div><b>{{ file.name }}</b><span>{{ file.category }}</span></div><button type="button" :aria-label="`查看原件：${file.name}`" aria-haspopup="dialog" @click="previewAttachment(submission.id, file)"><ExternalLink :size="14" /></button><button type="button" :aria-label="`下载：${file.name}`" :disabled="Boolean(downloadingId)" @click="downloadAttachment(submission.id, file)"><Download :size="14" /></button></article><p v-if="!submission.attachments.length" class="muted">本次采集没有附件</p></section>
      </template>
    </div>
    <template #footer><button type="button" class="btn" @click="requestClose">取消</button><button type="button" class="btn btn-primary" :disabled="workspace.loading.value || !workspace.targetReady.value || workspace.submitting.value" data-ai-action="competitive.submission.resolve" @click="workspace.submit">{{ workspace.submitting.value ? '处理中...' : workspace.resolutionMode.value === 'newVersion' ? '创建新版本' : '确认归并' }}</button></template>
  </AppDrawer>
  <MediaPreviewDialog :open="Boolean(mediaPreview)" :media="mediaPreview" mobile @close="mediaPreview = null" @notify="emit('notify', $event)" />
  <UnsavedChangesDialog :open="discardOpen" description="当前归并设置尚未提交，退出后将不会保留。" mobile @cancel="discardOpen = false" @confirm="discardAndClose" />
</template>

<style scoped>
.status-summary{display:flex;width:fit-content;overflow:hidden;border:1px solid #dbe3ec;border-radius:6px}.status-summary div{display:grid;min-width:68px;justify-items:center;gap:2px;border-right:1px solid #dbe3ec;padding:6px 9px}.status-summary div:last-child{border-right:0}.status-summary b{font-size:14px}.status-summary span{color:#64748b;font-size:9px}.status-summary div:nth-child(1) b{color:#059669}.status-summary div:nth-child(2) b{color:#d97706}.status-summary div:nth-child(3) b{color:#64748b}.status-mark{display:inline-block;margin-left:3px;border:1px solid currentColor;border-radius:3px;padding:1px 3px;font-size:8px;font-style:normal}.status-mark.new{color:#059669}.status-mark.conflict{color:#d97706}.status-mark.same{color:#64748b}.target-list{display:grid;gap:6px}.target-card{display:grid;gap:3px;border:1px solid #dbe3ec;border-radius:5px;background:#fff;padding:8px;text-align:left}.target-card.active{border-color:#2563eb;background:#eff6ff}.target-card:disabled{opacity:.6}.target-card b{font-size:10px}.target-card span{color:#64748b;font-size:8px}
.mobile-merge { display: grid; gap: 12px; }.mobile-merge section { border: 1px solid #dfe6ee; border-radius: 6px; padding: 11px; }.mobile-merge h3 { margin: 0; font-size: 12px; }.target-section { display: grid; gap: 7px; }.target-section > p { margin: 0; font-size: 9px; }.target-description { color: #64748b; }.target-notice { color: #b45309; }.search { position: relative; }.search svg { position: absolute; top: 11px; left: 10px; color: #94a3b8; }.search input { padding-left: 30px; }.version-target{display:grid;gap:9px;background:#fff}.version-target>div>p{margin:3px 0 0;color:#64748b;font-size:9px}.version-target :deep(.version-select){width:100%}
.parallel-version-note{border-color:#bfdbfe!important;background:#f8fbff}.parallel-version-note h3{color:#1d4ed8}.parallel-version-note p{margin:4px 0 0;color:#52647a;font-size:9px}.result-control{min-height:44px;line-height:1.55}.field-card textarea.result-control{min-height:92px;resize:vertical}
.field-card { background: #fff; }.source-values { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; margin: 8px 0; }.source-values article { min-width: 0; border: 1px solid #edf1f5; border-radius: 5px; background: #f8fafc; padding: 8px; }.source-values b, .source-values span { display: block; font-size: 9px; }.source-values b { color: #64748b; }.source-values span { margin-top: 4px; line-height: 1.45; white-space: pre-wrap; }.choice-buttons { display: flex; gap: 5px; margin-bottom: 7px; }.choice-buttons button { min-height: 28px; flex: 1; border: 1px solid #dbe3ec; border-radius: 5px; background: #fff; color: #64748b; font-size: 9px; }.choice-buttons button.active { border-color: #2563eb; background: #eff6ff; color: #1d4ed8; font-weight: 700; }
.source-section > header { display: flex; align-items: flex-start; justify-content: space-between; gap: 8px; }.source-section header p { margin: 3px 0 0; color: #64748b; font-size: 8px; }
.source-section { border-color: #bfdbfe !important; background: #f8fbff; }.source-section > header { justify-content: flex-start; color: #1d4ed8; }.source-section dl { display: grid; gap: 7px; margin: 10px 0; }.source-section dt { color: #64748b; font-size: 8px; }.source-section dd { margin: 2px 0 0; font-size: 9px; white-space: pre-wrap; }.file { display: grid; grid-template-columns: minmax(0,1fr) 30px 30px; gap: 5px; align-items: center; border-top: 1px solid #dbeafe; padding: 7px 0; }.file b, .file span { display: block; overflow: hidden; font-size: 9px; text-overflow: ellipsis; white-space: nowrap; }.file span { margin-top: 2px; color: #64748b; }.file button { display: grid; width: 30px; height: 30px; place-items: center; border: 0; background: transparent; color: #475569; }.file button:disabled { opacity: .5; }.muted { color: #94a3b8; font-size: 9px; }
/* readability overrides */
.target-list { display: grid; max-height: none; grid-auto-columns: 180px; grid-auto-flow: column; gap: 6px; overflow-x: auto; overflow-y: hidden; padding-bottom: 8px; }
.target-card { min-width: 0; }
.target-card b { font-size: 10px; }
.target-card span { font-size: 8px; }
.field-card h3, .source-section h3 { font-size: 13px; }
.source-values span { font-size: 10px; }
.source-values b { font-size: 10px; }
.choice-buttons button { min-height: 31px; font-size: 10px; }
</style>
