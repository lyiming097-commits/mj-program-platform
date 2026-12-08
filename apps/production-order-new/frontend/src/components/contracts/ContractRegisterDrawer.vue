<script setup>
import { computed, nextTick, ref, watch } from "vue";
import { FileText, Link, Paperclip, Pencil, Save, Trash2, X } from "@lucide/vue";
import { PlatformAttachmentField, PlatformDetailDrawer, PlatformSearchSelect } from "@platform-ui";
import ContractRegisterField from "./ContractRegisterField.vue";
import { contractGroups, contractTabForField, statusClass, statusLabel } from "./contractRegisterFields";

const props = defineProps({
  row: { type: Object, default: null }, draft: { type: Object, required: true },
  editing: Boolean, busy: Boolean, suspended: Boolean,
  errors: { type: Object, default: () => ({}) }, error: { type: String, default: "" },
  opportunities: { type: Array, default: () => [] }, opportunitiesLoading: Boolean,
  opportunitiesError: { type: String, default: "" },
  fixedOpportunity: { type: Object, default: null }, pendingFiles: { type: Array, default: () => [] }, uploadStatus: { type: String, default: "" },
});
const emit = defineEmits(["close", "edit", "save", "delete", "cancel", "set-field", "search-opportunities", "retry-opportunities", "add-files", "attachment-error", "download-attachment", "delete-attachment"]);
const tabs = [{ id: "basic", label: "基础信息" }, { id: "attachments", label: "合同附件" }];
const activeTab = ref("basic");
const formRef = ref(null);
const record = computed(() => props.editing ? props.draft : props.row || {});
const title = computed(() => record.value.name || (!props.row?.id ? "新增合同" : "合同详情"));
const modeLabel = computed(() => !props.row?.id ? "新增合同" : props.editing ? "编辑合同" : "合同详情");
const tabErrors = computed(() => Object.keys(props.errors).reduce((counts, field) => {
  const tab = contractTabForField(field);
  counts[tab] = (counts[tab] || 0) + 1;
  return counts;
}, {}));

watch(() => props.row?.id ?? Boolean(props.row), () => { activeTab.value = "basic"; });
async function selectTab(tab, focus = false) {
  activeTab.value = tab;
  await nextTick();
  formRef.value?.scrollTo({ top: 0 });
  if (focus) document.getElementById(`contract-register-tab-${tab}`)?.focus();
}
function tabKeydown(event, tab) {
  if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
  event.preventDefault();
  const index = tabs.findIndex(item => item.id === tab);
  const nextIndex = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1 : (index + (event.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
  selectTab(tabs[nextIndex].id, true);
}
async function focusField(key) {
  await selectTab(contractTabForField(key));
  const input = document.getElementById(`contract-${key}`);
  input?.focus();
  input?.scrollIntoView({ block: "center" });
}
defineExpose({ focusField, showAttachments: () => selectTab("attachments", true) });
</script>

<template>
  <PlatformDetailDrawer :open="Boolean(row)" :suspended="suspended" :close-on-backdrop="!busy" :close-on-escape="!busy" labelled-by="contract-register-title" @close="emit('close')">
    <div class="contract-register-shell flex h-full min-h-0 min-w-0 flex-col overflow-hidden bg-slate-50">
      <header class="flex shrink-0 items-start justify-between gap-4 border-b border-slate-100 bg-white px-6 py-5">
        <div class="flex min-w-0 items-center gap-3">
          <span class="flex h-10 w-10 shrink-0 items-center justify-center rounded-full border border-blue-100 bg-blue-50 text-blue-600"><FileText class="h-5 w-5" aria-hidden="true" /></span>
          <div class="min-w-0">
            <h2 id="contract-register-title" class="truncate text-base font-bold leading-tight text-slate-900" :title="title">{{ title }}</h2>
            <p class="mt-1 text-xs font-medium text-slate-500">{{ modeLabel }} · {{ record.contractNo || '待填写合同编号' }}</p>
          </div>
        </div>
        <button type="button" class="rounded-full p-2 text-slate-400 hover:bg-slate-100 hover:text-slate-700 disabled:opacity-40" aria-label="关闭合同详情" :disabled="busy" @click="emit('close')"><X class="h-5 w-5" /></button>
      </header>
      <div class="flex shrink-0 items-center justify-between border-b border-slate-200 bg-white px-6 py-3" aria-label="合同阶段">
        <span class="inline-flex h-8 items-center gap-2 rounded-lg bg-blue-600 px-3 text-xs font-semibold text-white"><FileText class="h-3.5 w-3.5" aria-hidden="true" />合同</span>
        <span class="rounded px-2 py-1 text-xs font-medium" :class="statusClass(record.status)">{{ statusLabel(record.status) }}</span>
      </div>
      <div class="shrink-0 border-b border-slate-200 bg-white px-6" role="tablist" aria-label="合同信息页签">
        <div class="flex items-end gap-6">
          <button v-for="tab in tabs" :id="`contract-register-tab-${tab.id}`" :key="tab.id" type="button" role="tab" :aria-label="tab.label" :aria-controls="`contract-register-panel-${tab.id}`" :aria-selected="activeTab === tab.id" :tabindex="activeTab === tab.id ? 0 : -1" class="contract-tab relative inline-flex h-12 items-center gap-2 px-1 text-sm font-semibold" :class="activeTab === tab.id ? 'contract-tab-active text-blue-600' : 'text-slate-500 hover:text-slate-800'" @click="selectTab(tab.id)" @keydown="tabKeydown($event, tab.id)">
            {{ tab.label }}<span v-if="tabErrors[tab.id]" class="rounded bg-red-50 px-1.5 text-xs text-red-600" :aria-label="`${tabErrors[tab.id]} 个字段待检查`">{{ tabErrors[tab.id] }}</span>
          </button>
        </div>
      </div>
      <form id="contract-register-form" ref="formRef" class="min-h-0 min-w-0 flex-1 overflow-y-auto overscroll-contain px-6 py-5" novalidate :aria-busy="busy" @submit.prevent="emit('save')">
        <div v-for="tab in tabs" v-show="activeTab === tab.id" :id="`contract-register-panel-${tab.id}`" :key="tab.id" role="tabpanel" :aria-labelledby="`contract-register-tab-${tab.id}`" class="space-y-5">
          <section v-if="tab.id === 'basic'" class="rounded-lg border border-slate-200 bg-white p-5 shadow-sm" aria-label="关联商机">
            <h3 class="mb-5 flex items-center gap-2 text-[13px] font-semibold text-slate-900"><span class="h-3.5 w-1 rounded-sm bg-blue-600" aria-hidden="true" />关联订单与商机</h3>
            <p class="mb-1 text-xs text-slate-500">关联订单</p><p class="mb-4 text-sm font-semibold text-slate-800">{{ row?.orderLabel || row?.orderNumber || '尚未关联，可从订单详情关联合同' }}</p>
            <label for="contract-opportunityId" class="mb-1.5 flex items-center gap-1.5 text-xs text-slate-500"><Link class="h-3.5 w-3.5" aria-hidden="true" />关联 CRM 商机</label>
            <template v-if="editing && !fixedOpportunity && !row?.orderId">
              <PlatformSearchSelect
                input-id="contract-opportunityId"
                :model-value="draft.opportunityId"
                :options="opportunities"
                :loading="opportunitiesLoading"
                :disabled="busy || suspended || activeTab !== 'basic'"
                :invalid="Boolean(errors.opportunityId)"
                :aria-describedby="errors.opportunityId ? 'contract-error-opportunityId' : 'contract-opportunity-hint'"
                :menu-z-index="90"
                aria-label="关联 CRM 商机"
                placeholder="请选择 CRM 商机（可选）"
                search-placeholder="输入商机名称或客户名称搜索"
                empty-text="没有匹配的 CRM 商机"
                loading-text="正在查询 CRM 商机…"
                @change="emit('set-field', 'opportunityId', $event)"
                @input="emit('search-opportunities', $event.target.value)"
              />
              <p v-if="opportunitiesLoading" role="status" class="mt-2 text-xs text-slate-500">正在查询 CRM 商机…</p>
              <p v-else-if="opportunitiesError" role="alert" class="mt-2 text-xs text-red-600">{{ opportunitiesError }}<button type="button" class="ml-2 text-blue-600" :disabled="busy" @click="emit('retry-opportunities')">重试</button></p>
              <p id="contract-opportunity-hint" class="mt-2 text-xs text-slate-500">按商机名称或客户名称搜索，也可先录入合同，之后关联商机。</p>
              <p v-if="errors.opportunityId" id="contract-error-opportunityId" class="mt-1 text-xs text-red-600">{{ errors.opportunityId }}</p>
            </template>
            <div v-else>
              <p class="break-words text-[15px] font-semibold text-slate-800">{{ fixedOpportunity?.name || row?.opportunityName || row?.opportunityId || '未关联商机' }}</p>
              <p v-if="row?.opportunityCustomerName" class="mt-1 text-xs text-slate-500">{{ fixedOpportunity?.customerName || row.opportunityCustomerName }}</p>
            </div>
          </section>
          <section v-for="group in contractGroups.filter(item => item.tab === tab.id)" :key="group.title" class="rounded-lg border border-slate-200 bg-white p-5 shadow-sm" :aria-label="group.title">
            <h3 class="mb-5 flex items-center gap-2 text-[13px] font-semibold text-slate-900">
              <Paperclip v-if="tab.id === 'attachments'" class="h-4 w-4 text-blue-600" aria-hidden="true" />
              <span v-else class="h-3.5 w-1 rounded-sm bg-blue-600" aria-hidden="true" />
              {{ group.title }}
            </h3>
            <div class="grid grid-cols-2 items-stretch gap-x-8 gap-y-4" :class="{ 'contract-attachment-fields': tab.id === 'attachments' }">
              <ContractRegisterField v-for="field in group.fields.filter(field => field.key !== 'adjustmentAmount' || record.orderEffect === 'adjustment')" :key="field.key" :field="field" :value="field.readonly ? row?.[field.key] || '保存时记录当前登录人' : record[field.key]" :editing="editing" :busy="busy" :suspended="suspended || activeTab !== tab.id" :error="errors[field.key]" :class="{ 'col-span-2': field.fullWidth || field.type === 'textarea' || tab.id === 'attachments' }" @update="emit('set-field', field.key, $event)" />
            </div>
            <div v-if="tab.id === 'attachments'" class="mt-5">
              <h4 class="mb-3 text-xs font-semibold text-slate-700">双方盖章版合同附件</h4>
              <ul v-if="row?.attachments?.length" class="divide-y divide-slate-100" aria-label="已保存合同附件">
                <li v-for="file in row.attachments" :key="file.id" class="flex items-center justify-between gap-3 py-3 text-sm">
                  <button type="button" class="min-w-0 break-all text-left text-blue-600 hover:underline" :disabled="busy" @click="emit('download-attachment', file)">{{ file.name }}</button>
                  <span class="shrink-0 text-xs text-slate-500">{{ Math.ceil(file.size / 1024) }} KB</span>
                  <button v-if="row.canEdit && !editing" type="button" class="shrink-0 text-xs text-red-600" :aria-label="`删除附件：${file.name}`" :disabled="busy" @click="emit('delete-attachment', file)">删除</button>
                </li>
              </ul>
              <p v-else class="rounded-lg border border-dashed border-slate-200 bg-slate-50 px-4 py-5 text-center text-xs text-slate-500">暂无合同附件</p>
              <template v-if="editing">
                <label for="contract-pending-files" class="mb-2 mt-4 block text-xs font-medium text-slate-700">上传合同附件</label>
                <PlatformAttachmentField id="contract-pending-files" :model-value="pendingFiles" :disabled="busy || suspended || activeTab !== 'attachments'" :max-file-size="10 * 1024 * 1024" :status-text="uploadStatus" @update:model-value="emit('add-files', $event)" @error="emit('attachment-error', $event)" />
                <p class="mt-2 text-xs text-slate-500">支持 PDF、Word、Excel、JPG/PNG/WebP，单份不超过 10MB；点击保存合同后上传。</p>
              </template>
            </div>
          </section>
        </div>
      </form>
      <p v-if="error" role="alert" class="shrink-0 border-t border-red-100 bg-red-50 px-6 py-3 text-sm text-red-600">{{ error }}</p>
      <footer class="flex shrink-0 items-center justify-center gap-3 border-t border-slate-200 bg-white p-4">
        <template v-if="editing">
          <button type="button" class="contract-button" :disabled="busy" @click="emit('cancel')">取消</button>
          <button type="submit" form="contract-register-form" class="contract-button contract-primary" :disabled="busy"><Save class="h-4 w-4" />{{ busy ? '保存中…' : '保存合同' }}</button>
        </template>
        <template v-else>
          <button type="button" class="contract-button" :disabled="busy" @click="emit('close')">关闭</button>
          <button v-if="row?.canEdit" type="button" class="contract-button text-red-600" :disabled="busy" @click="emit('delete')"><Trash2 class="h-4 w-4" />删除合同</button>
          <button v-if="row?.canEdit" type="button" class="contract-button contract-primary" :disabled="busy" @click="emit('edit')"><Pencil class="h-4 w-4" />编辑合同</button>
        </template>
      </footer>
    </div>
  </PlatformDetailDrawer>
</template>

<style scoped>
@reference "../../styles.css";
/* Match the order contract's desktop width without changing other shared drawers. */
:global(.platform-detail-drawer-panel:has(> .contract-register-shell)) { width: min(100vw, 1180px); }
.contract-tab::after { content: ""; position: absolute; inset: auto 0 -1px; height: 2px; border-radius: 2px; }
.contract-tab-active::after { @apply bg-blue-600; }
.contract-tab:focus-visible { @apply outline-2 outline-offset-[-3px] outline-blue-500; }
.contract-attachment-fields :deep(.contract-field) { @apply grid grid-cols-[100px_minmax(0,1fr)] items-center gap-x-5 pb-5; }
.contract-attachment-fields :deep(label) { @apply mb-0; }
.contract-attachment-fields :deep([id^="contract-error-"]) { grid-column: 2; }
.contract-control { @apply block h-9 w-full min-w-0 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900; }
.contract-control:focus-visible { @apply border-blue-400 outline-none ring-2 ring-blue-100; }
.contract-control[aria-invalid="true"] { @apply border-red-400; }
.contract-button { @apply inline-flex h-9 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-4 text-sm font-medium hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50; }
.contract-primary { @apply border-blue-600 bg-blue-600 text-white hover:bg-blue-700; }
</style>
