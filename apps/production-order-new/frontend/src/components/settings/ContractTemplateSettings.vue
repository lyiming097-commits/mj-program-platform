<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";
import {
  Check,
  FileText,
  LoaderCircle,
  RefreshCcw,
  RotateCcw,
  Save,
} from "@lucide/vue";

import { productionOrderApi } from "@/api/productionOrderApi";
import CrmContractSectionEditor from "@/components/crm-parity/CrmContractSectionEditor_web.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import { useBusinessSettings } from "@/composables/useBusinessSettings";
import { useUnsavedChangesGuard } from "@/composables/useUnsavedChangesGuard";

const props = defineProps({
  canManage: { type: Boolean, default: false },
});
const emit = defineEmits(["dirty-change", "busy-change", "confirm-open-change", "saved"]);

const TEMPLATE_KEY = "contract_template";
const CONTRACT_SETTING_CATEGORY_KEY = "contract-template";
const CONTRACT_SETTING_CATEGORY_URL_KEY = "contract-settings-category";
const SECTION_DEFINITIONS = [
  { key: "section2", number: "02", label: "第二条", title: "质量与技术标准" },
  { key: "section3", number: "03", label: "第三条", title: "付款及结算期限、方式" },
  { key: "section4", number: "04", label: "第四条", title: "交货时间、地点、验收及物权交付" },
  { key: "section5", number: "05", label: "第五条", title: "违约责任" },
  { key: "section6", number: "06", label: "第六条", title: "争议解决" },
  { key: "section7", number: "07", label: "第七条", title: "其他约定" },
];
const CONTRACT_FIELDS = [
  { key: "projectName", label: "项目名称" },
  { key: "customerName", label: "客户名称" },
  { key: "buyerName", label: "甲方名称" },
  { key: "sellerName", label: "乙方公司" },
  { key: "contractAmount", label: "合同金额" },
  { key: "contractAmountUppercase", label: "合同金额大写" },
  { key: "contractNo", label: "合同编号" },
  { key: "signingDate", label: "签订日期" },
  { key: "deliveryDays", label: "交货时间" },
  { key: "deliveryAddress", label: "交货地点" },
  { key: "warrantyYears", label: "质保年限" },
  { key: "warrantyClause", label: "质保约定" },
  { key: "advancePercent", label: "预付款比例" },
  { key: "advanceAmount", label: "当前货款" },
  { key: "balancePercent", label: "剩余货款比例" },
  { key: "balanceAmount", label: "剩余货款" },
  { key: "sellerBankName", label: "乙方开户行" },
  { key: "sellerBankAccount", label: "乙方账号" },
  { key: "paymentTerm", label: "付款约定" },
  { key: "deliveryDate", label: "交货日期" },
  { key: "deliveryTimeText", label: "交货时间说明" },
  { key: "packageRequirement", label: "包装要求" },
  { key: "transportRequirement", label: "运输要求" },
  { key: "deliverySummary", label: "交货时间汇总" },
  { key: "feeTerms", label: "费用承担约定" },
];

const { items, loadBusinessSettings } = useBusinessSettings();
const componentId = useId();
const loading = ref(true);
const ready = ref(false);
const saving = ref(false);
const errorMessage = ref("");
const saveSucceeded = ref(false);
const activeCategory = ref(CONTRACT_SETTING_CATEGORY_KEY);
const activePanel = ref(SECTION_DEFINITIONS[0].key);
const sourceTemplate = ref({});
const resetSections = ref(emptySections());
const draft = ref(emptyDraft());
const baseline = ref("");
const confirmState = ref(null);
let loadSequence = 0;
let savedTimer = null;

const dirty = computed(() => ready.value && !loading.value && baseline.value !== serializeDraft(draft.value));
const busy = computed(() => loading.value || saving.value);
const valid = computed(() => (
  SECTION_DEFINITIONS.every(({ key }) => Boolean(String(draft.value.sectionTemplates?.[key] || "").trim()))
));
const canSave = computed(() => props.canManage && dirty.value && valid.value && !busy.value && !confirmState.value);
const activeSection = computed(() => (
  SECTION_DEFINITIONS.find(({ key }) => key === activePanel.value) || null
));
const saveButtonText = computed(() => {
  if (saving.value) return "保存中";
  if (saveSucceeded.value && !dirty.value) return "已保存";
  return "保存";
});
const validationMessage = computed(() => {
  if (!dirty.value || valid.value) return "";
  const emptySection = SECTION_DEFINITIONS.find(({ key }) => !String(draft.value.sectionTemplates?.[key] || "").trim());
  return emptySection ? `请填写${emptySection.label}${emptySection.title}` : "请补全合同模板";
});
const confirmOpen = computed(() => Boolean(confirmState.value));
const confirmTitle = computed(() => (
  confirmState.value?.type === "reset-all" ? "恢复已保存内容" : "是否放弃修改"
));
const confirmMessage = computed(() => (
  confirmState.value?.type === "reset-all"
    ? "确认后将把第二条至第七条恢复为最近保存的内容，本次修改不会保留。"
    : "当前合同模板尚未保存，刷新后本次修改不会保留。"
));
const confirmText = computed(() => (
  confirmState.value?.type === "reset-all" ? "确认恢复" : "确认放弃"
));
const fieldLabels = new Map(CONTRACT_FIELDS.map((field) => [field.key, field.label]));

useUnsavedChangesGuard(
  () => dirty.value || saving.value,
  { message: "当前合同模板尚未保存，离开后本次修改不会保留。" },
);

function asObject(value) {
  return value && typeof value === "object" && !Array.isArray(value) ? value : {};
}

function normalizeCategoryUrl() {
  if (typeof window === "undefined") return;
  activeCategory.value = CONTRACT_SETTING_CATEGORY_KEY;
  const url = new URL(window.location.href);
  if (!url.searchParams.has(CONTRACT_SETTING_CATEGORY_URL_KEY)) return;
  url.searchParams.delete(CONTRACT_SETTING_CATEGORY_URL_KEY);
  const next = `${url.pathname}${url.search}${url.hash}`;
  const current = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  if (next !== current) window.history.replaceState(window.history.state, "", next);
}

function selectCategory() {
  activeCategory.value = CONTRACT_SETTING_CATEGORY_KEY;
  normalizeCategoryUrl();
}

function handleCategoryKeydown(event) {
  if (!["ArrowUp", "ArrowDown", "Home", "End"].includes(event.key)) return;
  event.preventDefault();
  event.currentTarget.focus({ preventScroll: true });
}

function clone(value) {
  return JSON.parse(JSON.stringify(value ?? {}));
}

function emptySections() {
  return Object.fromEntries(SECTION_DEFINITIONS.map(({ key }) => [key, ""]));
}

function emptyDraft() {
  return {
    templateName: "",
    version: "",
    sectionTemplates: emptySections(),
  };
}

function normalizedText(value) {
  return String(value ?? "").replace(/\r\n?/g, "\n").trim();
}

function legacySectionDefaults(template) {
  const clauses = asObject(template?.clauses);
  const section3 = [
    "3.1 付款方式：根据双方约定，合同签订后3个工作日内，甲方支付合同总额的〔advancePercent〕货款，即〔advanceAmount〕，剩余〔balancePercent〕的货款〔balanceAmount〕在发货前一次性付清。\n乙方收款账户信息如下：\n账户名：〔sellerName〕\n开户行：〔sellerBankName〕\n账  号：〔sellerBankAccount〕",
    clauses.invoice ? `3.2 ${normalizedText(clauses.invoice)}` : "",
  ].filter(Boolean).join("\n");
  const section4 = [
    "4.1 交货时间：〔deliveryDays〕。",
    "4.2 交货地点：〔deliveryAddress〕",
    "4.3 费用承担：〔feeTerms〕。",
    clauses.custodySignoff ? `4.4 货物保管权交接及货物的签收：\n${normalizedText(clauses.custodySignoff)}` : "",
    clauses.ownershipTransfer ? `4.5 货物物权交接约定：\n${normalizedText(clauses.ownershipTransfer)}` : "",
  ].filter(Boolean).join("\n");
  return {
    section2: normalizedText(clauses.quality),
    section3,
    section4,
    section5: normalizedText(clauses.breach),
    section6: normalizedText(clauses.dispute),
    section7: normalizedText(clauses.other),
  };
}

function normalizeTemplate(value) {
  const template = clone(asObject(value));
  const defaults = legacySectionDefaults(template);
  const storedSections = asObject(template.sectionTemplates);
  const sectionTemplates = Object.fromEntries(SECTION_DEFINITIONS.map(({ key }) => [
    key,
    normalizedText(Object.prototype.hasOwnProperty.call(storedSections, key) ? storedSections[key] : defaults[key]),
  ]));
  return {
    source: template,
    defaults,
    draft: {
      templateName: template.templateName ?? "",
      version: template.version ?? "",
      sectionTemplates,
    },
  };
}

function serializeDraft(value) {
  return JSON.stringify({
    sectionTemplates: Object.fromEntries(SECTION_DEFINITIONS.map(({ key }) => [
      key,
      normalizedText(value?.sectionTemplates?.[key]),
    ])),
  });
}

function applyTemplate(value) {
  const normalized = normalizeTemplate(value);
  sourceTemplate.value = normalized.source;
  resetSections.value = clone(normalized.draft.sectionTemplates);
  draft.value = normalized.draft;
  baseline.value = serializeDraft(normalized.draft);
  saveSucceeded.value = false;
}

function currentPayload() {
  return {
    ...clone(sourceTemplate.value),
    sectionTemplates: Object.fromEntries(SECTION_DEFINITIONS.map(({ key }) => [
      key,
      normalizedText(draft.value.sectionTemplates[key]),
    ])),
  };
}

function replaceCachedItem(item) {
  if (!item?.key) return;
  const index = items.value.findIndex((entry) => entry.key === item.key);
  if (index >= 0) items.value.splice(index, 1, item);
  else items.value.push(item);
}

async function loadData({ force = true } = {}) {
  if (saving.value) return false;
  const sequence = ++loadSequence;
  loading.value = true;
  errorMessage.value = "";
  saveSucceeded.value = false;
  try {
    const settings = await loadBusinessSettings({ force });
    if (sequence !== loadSequence) return false;
    const item = settings.find((entry) => entry?.key === TEMPLATE_KEY);
    if (!item) throw new Error("未读取到合同模板设置");
    applyTemplate(item.value);
    ready.value = true;
    return true;
  } catch (error) {
    if (sequence === loadSequence) {
      errorMessage.value = error instanceof Error ? error.message : "合同模板加载失败";
    }
    return false;
  } finally {
    if (sequence === loadSequence) loading.value = false;
  }
}

async function saveTemplate() {
  if (!props.canManage || !canSave.value) return false;
  if (typeof document !== "undefined" && document.activeElement instanceof HTMLElement) {
    document.activeElement.blur();
  }
  saving.value = true;
  errorMessage.value = "";
  saveSucceeded.value = false;
  if (savedTimer) clearTimeout(savedTimer);
  try {
    const payload = currentPayload();
    const response = await productionOrderApi.updateSetting(TEMPLATE_KEY, payload);
    const responseItem = response?.item;
    if (responseItem) replaceCachedItem(responseItem);
    applyTemplate(responseItem?.value || payload);
    saveSucceeded.value = true;
    emit("saved", responseItem || { key: TEMPLATE_KEY, value: payload });
    savedTimer = window.setTimeout(() => {
      saveSucceeded.value = false;
    }, 1800);
    return true;
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : "合同模板保存失败";
    return false;
  } finally {
    saving.value = false;
  }
}

function openConfirm(type) {
  confirmState.value = { type };
}

function closeConfirm() {
  confirmState.value = null;
}

function requestRefresh() {
  if (busy.value || confirmState.value) return;
  if (dirty.value) {
    openConfirm("refresh");
    return;
  }
  void loadData();
}

function discardAndRefresh() {
  closeConfirm();
  void loadData();
}

function requestResetAll() {
  if (!props.canManage || busy.value || confirmState.value) return;
  const hasChanges = SECTION_DEFINITIONS.some(({ key }) => (
    normalizedText(draft.value.sectionTemplates[key]) !== normalizedText(resetSections.value[key])
  ));
  if (hasChanges) openConfirm("reset-all");
}

function confirmAction() {
  const action = confirmState.value?.type;
  closeConfirm();
  if (action === "refresh") {
    void loadData();
    return;
  }
  if (action === "reset-all") {
    draft.value.sectionTemplates = clone(resetSections.value);
  }
}

function resetSection(key) {
  if (!props.canManage || busy.value) return;
  draft.value.sectionTemplates[key] = resetSections.value[key] || "";
}

function sectionModified(key) {
  return normalizedText(draft.value.sectionTemplates[key]) !== normalizedText(resetSections.value[key]);
}

function selectPanel(key, { focus = false } = {}) {
  if (busy.value || !SECTION_DEFINITIONS.some((section) => section.key === key)) return;
  activePanel.value = key;
  if (focus) nextTick(() => document.getElementById(`${componentId}-${key}-tab`)?.focus());
}

function handlePanelKeydown(event, index) {
  const keys = SECTION_DEFINITIONS.map((section) => section.key);
  if (!["ArrowUp", "ArrowDown", "Home", "End"].includes(event.key)) return;
  event.preventDefault();
  let target = index;
  if (event.key === "ArrowUp") target = (index - 1 + keys.length) % keys.length;
  if (event.key === "ArrowDown") target = (index + 1) % keys.length;
  if (event.key === "Home") target = 0;
  if (event.key === "End") target = keys.length - 1;
  selectPanel(keys[target], { focus: true });
}

function previewSegments(value) {
  const text = String(value || "");
  const matches = text.split(/(〔[^〕]+〕|\{\{[^{}]+\}\})/g).filter(Boolean);
  return matches.map((part, index) => {
    const key = part.startsWith("〔") ? part.slice(1, -1) : (part.startsWith("{{") ? part.slice(2, -2) : "");
    return key && fieldLabels.has(key)
      ? { id: `${index}:${key}`, type: "field", text: fieldLabels.get(key) }
      : { id: `${index}:${part}`, type: "text", text: part };
  });
}

watch(dirty, (value) => emit("dirty-change", value), { immediate: true });
watch(busy, (value) => emit("busy-change", value), { immediate: true });
watch(confirmOpen, (value) => emit("confirm-open-change", value), { immediate: true });

onMounted(() => {
  normalizeCategoryUrl();
  void loadData();
  window.addEventListener("popstate", normalizeCategoryUrl);
});

onBeforeUnmount(() => {
  loadSequence += 1;
  if (savedTimer) clearTimeout(savedTimer);
  window.removeEventListener("popstate", normalizeCategoryUrl);
  emit("dirty-change", false);
  emit("busy-change", false);
  emit("confirm-open-change", false);
});

defineExpose({
  hasPendingChanges: () => dirty.value || saving.value,
  refresh: requestRefresh,
  discardAndRefresh,
  save: saveTemplate,
});
</script>

<template>
  <div class="contract-template-settings flex h-full min-h-0 w-full flex-col overflow-hidden rounded-md border border-slate-200 bg-white shadow-sm">
    <header class="flex min-h-14 shrink-0 items-center justify-between gap-3 border-b border-slate-100 bg-white px-5 py-3">
      <div class="flex min-w-0 items-center gap-3">
        <span class="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-blue-50 text-blue-700">
          <FileText class="h-4 w-4" aria-hidden="true" />
        </span>
        <div class="min-w-0">
          <h2 class="truncate text-base font-bold text-slate-900">合同模板设置</h2>
          <p class="mt-0.5 truncate text-xs font-medium text-slate-400">第二条至第七条</p>
        </div>
      </div>
      <div class="flex shrink-0 items-center gap-2">
        <span v-if="validationMessage" class="max-w-64 truncate text-xs font-medium text-rose-600" role="status">
          {{ validationMessage }}
        </span>
        <button
          type="button"
          class="inline-flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 bg-white text-slate-500 transition-colors hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
          title="刷新合同模板"
          aria-label="刷新合同模板"
          :disabled="busy || Boolean(confirmState)"
          @click="requestRefresh"
        >
          <RefreshCcw class="h-3.5 w-3.5" :class="{ 'animate-spin': loading }" aria-hidden="true" />
        </button>
        <button
          type="button"
          class="inline-flex h-8 min-w-[82px] items-center justify-center gap-1.5 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-blue-300"
          data-ai-action="production-order.settings.contract-template.save"
          :disabled="!canSave"
          :aria-busy="saving"
          @click="saveTemplate"
        >
          <LoaderCircle v-if="saving" class="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
          <Check v-else-if="saveSucceeded && !dirty" class="h-3.5 w-3.5" aria-hidden="true" />
          <Save v-else class="h-3.5 w-3.5" aria-hidden="true" />
          {{ saveButtonText }}
        </button>
        <span v-if="saveSucceeded && !dirty" class="sr-only" role="status">合同模板已保存</span>
      </div>
    </header>

    <div v-if="errorMessage && ready" class="shrink-0 border-b border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700" role="alert">
      {{ errorMessage }}
    </div>

    <div v-if="loading" class="flex min-h-0 flex-1 items-center justify-center gap-2 bg-slate-50 p-6 text-sm text-slate-500" role="status">
      <LoaderCircle class="h-4 w-4 animate-spin text-blue-600" aria-hidden="true" />
      正在加载合同模板...
    </div>

    <div v-else-if="!ready" class="flex min-h-0 flex-1 flex-col items-center justify-center gap-3 bg-slate-50 p-6 text-sm text-slate-500" role="alert">
      <span>{{ errorMessage || "合同模板暂不可用" }}</span>
      <button
        type="button"
        class="inline-flex h-8 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-600 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700"
        @click="loadData()"
      >
        <RefreshCcw class="h-3.5 w-3.5" aria-hidden="true" />
        重试
      </button>
    </div>

    <div v-else class="min-h-0 flex-1 overflow-hidden bg-slate-50">
      <div class="contract-settings-workspace-grid grid h-full min-h-0 w-full grid-cols-[220px_minmax(0,1fr)] overflow-hidden">
        <aside class="contract-settings-category-rail flex min-h-0 flex-col border-r border-slate-200 bg-white">
          <header class="shrink-0 border-b border-slate-100 px-4 py-3">
            <h3 class="text-sm font-bold text-slate-900">设置分类</h3>
          </header>
          <nav class="min-h-0 flex-1 overflow-auto p-3" aria-label="合同设置分类">
            <div role="tablist" aria-label="合同设置分类" aria-orientation="vertical">
              <button
                :id="`${componentId}-contract-template-category-tab`"
                type="button"
                role="tab"
                class="contract-setting-category-tab active"
                :aria-selected="activeCategory === CONTRACT_SETTING_CATEGORY_KEY"
                :aria-controls="`${componentId}-contract-template-category-panel`"
                :tabindex="activeCategory === CONTRACT_SETTING_CATEGORY_KEY ? 0 : -1"
                data-setting-category="contract-template"
                @click="selectCategory"
                @keydown="handleCategoryKeydown"
              >
                <span class="contract-setting-category-icon">
                  <FileText class="h-4 w-4" aria-hidden="true" />
                </span>
                <span class="min-w-0 flex-1 truncate">合同模板设置</span>
              </button>
            </div>
          </nav>
        </aside>

        <div class="contract-template-workspace-scroll min-h-0 min-w-0 overflow-auto">
          <section
            :id="`${componentId}-contract-template-category-panel`"
            v-show="activeCategory === CONTRACT_SETTING_CATEGORY_KEY"
            class="template-workspace-grid grid h-full min-h-[620px] min-w-[1180px] grid-cols-[232px_minmax(500px,1fr)_430px] overflow-hidden"
            role="tabpanel"
            :aria-labelledby="`${componentId}-contract-template-category-tab`"
          >
            <aside class="flex min-h-0 flex-col border-r border-slate-200 bg-white">
              <header class="shrink-0 border-b border-slate-100 px-4 py-3">
                <h3 class="text-sm font-bold text-slate-900">合同结构</h3>
              </header>
              <nav class="min-h-0 flex-1 overflow-auto p-3" aria-label="合同模板结构">
                <div role="tablist" aria-label="合同模板编辑区" aria-orientation="vertical">
                  <button
                    v-for="(section, index) in SECTION_DEFINITIONS"
                    :id="`${componentId}-${section.key}-tab`"
                    :key="section.key"
                    type="button"
                    role="tab"
                    class="template-structure-tab"
                    :class="{ active: activePanel === section.key }"
                    :aria-selected="activePanel === section.key"
                    :aria-controls="`${componentId}-${section.key}-panel`"
                    :tabindex="activePanel === section.key ? 0 : -1"
                    @click="selectPanel(section.key)"
                    @keydown="handlePanelKeydown($event, index)"
                  >
                    <span class="template-structure-number">{{ section.number }}</span>
                    <span class="min-w-0 flex-1">
                      <strong>{{ section.label }}</strong>
                      <small>{{ section.title }}</small>
                    </span>
                    <span v-if="sectionModified(section.key)" class="template-modified-dot" title="已修改">
                      <span class="sr-only">已修改</span>
                    </span>
                  </button>
                </div>
              </nav>
              <div class="shrink-0 border-t border-slate-100 p-3">
                <button
                  type="button"
                  class="inline-flex h-8 w-full items-center justify-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-600 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
                  :disabled="!canManage || busy || !SECTION_DEFINITIONS.some(({ key }) => sectionModified(key))"
                  @click="requestResetAll"
                >
                  <RotateCcw class="h-3.5 w-3.5" aria-hidden="true" />
                  全部恢复已保存内容
                </button>
              </div>
            </aside>

            <main
              class="min-h-0 min-w-0 overflow-auto border-r border-slate-200 bg-white p-5"
              :inert="!canManage || saving"
              :aria-disabled="!canManage || saving || undefined"
            >
              <section
                v-if="activeSection"
                :id="`${componentId}-${activeSection.key}-panel`"
                role="tabpanel"
                :aria-labelledby="`${componentId}-${activeSection.key}-tab`"
              >
                <header class="mb-4 flex items-start justify-between gap-3 border-b border-slate-100 pb-4">
                  <div class="min-w-0">
                    <span class="text-xs font-bold text-blue-600">{{ activeSection.number }}</span>
                    <h3 class="mt-1 text-base font-bold text-slate-900">{{ activeSection.label }} {{ activeSection.title }}</h3>
                  </div>
                  <span
                    class="shrink-0 rounded-md px-2 py-1 text-[11px] font-semibold"
                    :class="sectionModified(activeSection.key) ? 'bg-amber-50 text-amber-700' : 'bg-slate-100 text-slate-500'"
                  >
                    {{ sectionModified(activeSection.key) ? "已修改" : "已保存" }}
                  </span>
                </header>
                <CrmContractSectionEditor
                  v-model="draft.sectionTemplates[activeSection.key]"
                  :default-value="resetSections[activeSection.key]"
                  :fields="CONTRACT_FIELDS"
                  :placeholder="`请输入${activeSection.label}${activeSection.title}`"
                  :aria-label="`${activeSection.label}${activeSection.title}内容`"
                  @reset="resetSection(activeSection.key)"
                />
              </section>
            </main>

            <aside class="flex min-h-0 min-w-0 flex-col bg-slate-50">
              <header class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-200 bg-white px-4 py-3">
                <div>
                  <h3 class="text-sm font-bold text-slate-900">实时预览</h3>
                  <p class="mt-0.5 text-xs font-medium text-slate-400">字段在生成合同时自动替换</p>
                </div>
                <span class="rounded-md border border-slate-200 bg-slate-50 px-2 py-1 text-[11px] font-semibold text-slate-500">A4</span>
              </header>
              <div class="min-h-0 flex-1 overflow-auto p-4">
                <article class="template-document mx-auto min-h-full border border-slate-200 bg-white px-7 py-8 shadow-sm" aria-label="合同模板预览">
                  <section v-for="section in SECTION_DEFINITIONS" :key="`preview-${section.key}`" class="mb-5 last:mb-0">
                    <h5 class="border-l-2 border-blue-600 pl-2 text-xs font-bold text-slate-800">{{ section.label }} {{ section.title }}</h5>
                    <p class="template-preview-text mt-2 text-[11px] leading-5 text-slate-600">
                      <template v-for="segment in previewSegments(draft.sectionTemplates[section.key])" :key="segment.id">
                        <span v-if="segment.type === 'field'" class="template-preview-field">{{ segment.text }}</span>
                        <template v-else>{{ segment.text }}</template>
                      </template>
                    </p>
                  </section>
                </article>
              </div>
            </aside>
          </section>
        </div>
      </div>
    </div>

    <UnsavedChangesDialog
      :open="confirmOpen"
      :title="confirmTitle"
      :message="confirmMessage"
      :confirm-text="confirmText"
      fallback-focus-selector="[data-ai-action='production-order.settings.contract-template.save']"
      @cancel="closeConfirm"
      @confirm="confirmAction"
    />
  </div>
</template>

<style scoped>
.contract-settings-category-rail {
  width: 220px;
}

.contract-setting-category-tab {
  display: flex;
  width: 100%;
  height: 36px;
  align-items: center;
  gap: 9px;
  border: 1px solid transparent;
  border-radius: 6px;
  background: #ffffff;
  padding: 3px 8px;
  color: #475569;
  text-align: left;
  transition: border-color 140ms ease, background-color 140ms ease, color 140ms ease;
}

.contract-setting-category-tab:hover {
  border-color: #e2e8f0;
  background: #f8fafc;
}

.contract-setting-category-tab:focus-visible {
  outline: 2px solid #2563eb;
  outline-offset: 1px;
}

.contract-setting-category-tab.active {
  border-color: #bfdbfe;
  background: #eff6ff;
  color: #1d4ed8;
  font-size: 12px;
  font-weight: 700;
}

.contract-setting-category-icon {
  display: inline-flex;
  width: 24px;
  height: 24px;
  flex: 0 0 24px;
  align-items: center;
  justify-content: center;
  border-radius: 6px;
  background: #2563eb;
  color: #ffffff;
}

.template-structure-tab {
  display: flex;
  width: 100%;
  min-height: 54px;
  align-items: center;
  gap: 10px;
  border: 1px solid transparent;
  border-radius: 6px;
  background: #ffffff;
  padding: 8px 9px;
  color: #475569;
  text-align: left;
  transition: border-color 140ms ease, background-color 140ms ease, color 140ms ease;
}

.template-structure-tab + .template-structure-tab {
  margin-top: 4px;
}

.template-structure-tab:hover {
  border-color: #e2e8f0;
  background: #f8fafc;
}

.template-structure-tab:focus-visible {
  outline: 2px solid #2563eb;
  outline-offset: 1px;
}

.template-structure-tab.active {
  border-color: #bfdbfe;
  background: #eff6ff;
  color: #1d4ed8;
}

.template-structure-number {
  display: inline-flex;
  width: 30px;
  height: 30px;
  flex: 0 0 30px;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background: #f1f5f9;
  color: #64748b;
  font-size: 11px;
  font-weight: 800;
  font-variant-numeric: tabular-nums;
}

.template-structure-tab.active .template-structure-number {
  background: #2563eb;
  color: #ffffff;
}

.template-structure-tab strong,
.template-structure-tab small {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.template-structure-tab strong {
  font-size: 12px;
  font-weight: 700;
}

.template-structure-tab small {
  margin-top: 2px;
  color: #94a3b8;
  font-size: 10px;
  font-weight: 500;
}

.template-modified-dot {
  width: 7px;
  height: 7px;
  flex: 0 0 7px;
  border-radius: 50%;
  background: #f59e0b;
}

.template-document {
  width: 100%;
  max-width: 390px;
}

.template-preview-text {
  min-height: 20px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.template-preview-field {
  display: inline-flex;
  min-height: 18px;
  align-items: center;
  margin: 0 2px;
  border: 1px solid #bfdbfe;
  border-radius: 9999px;
  background: #eff6ff;
  color: #1d4ed8;
  padding: 0 5px;
  font-size: 10px;
  font-weight: 600;
  line-height: 16px;
  vertical-align: baseline;
}
</style>
