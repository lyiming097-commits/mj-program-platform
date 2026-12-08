<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { Bell, Loader2, Users, X } from "@lucide/vue";
import { PlatformDetailDrawer } from "@platform-ui";
import PeopleEditor from "./ProductArchivePricePeopleEditor_web.vue";
import { emptyPriceScopes, pricePeopleScopes, priceScopeSignature } from "./priceWorkflowScopes.js";
import { useProductArchiveWorkspaceContext } from "./ProductArchiveWorkspaceContext_web";
import PriceTable from "./ProductArchivePriceModificationPage_web.vue";
import { priceWorkflowEntry } from "./priceWorkflowEntry.js";

const context = useProductArchiveWorkspaceContext();
const bomDomain = computed(() => context.productFilters.productDomain === "自制设备");
const stages = computed(() => [{ id: "modification", label: bomDomain.value ? "BOM价格确认" : "价格修改" }, { id: "validation", label: "价格校验" }, { id: "approval", label: "价格审核" }]);
const PRICE_KEYS = ["bomPrice", "a0Factor", "a1Factor", "a1Approved", "salespersonFactor", "dealerFactor", "budgetFactor", "marketFactor"];
const VALIDATION_PRICE_KEYS = new Set(["bomPrice", "a0Factor", "a1Factor", "a1Approved"]);
const stage = ref(priceWorkflowEntry() || "modification");
const confirmation = ref(false);
const onlySubmitted = ref(false);
const pending = ref([]);
const loading = ref(false);
const failed = ref(false);
const error = ref("");
const editingId = ref(null);
const editDraft = ref({});
const settings = context.priceWorkflowSettings;
const selectingReview = ref(false);
const selectionRefreshIds = ref([]);
const busy = computed(() => context.priceModificationInlineSaving.value || selectingReview.value);
const mainEditing = context.priceModificationEditingProductId;
const bomConfirmationStage = computed(() => bomDomain.value && stage.value === "modification");
const label = computed(() => stages.value.find(item => item.id === stage.value).label);
const actionLabel = computed(() => bomConfirmationStage.value ? "提交BOM修改" : "提交汇总");
const confirmLabel = computed(() => stage.value === "modification" ? "确定提交核验" : stage.value === "validation" ? "确定提交审核" : "确定发版");
const canOperate = computed(() => settings.value.canOperate?.[stage.value] === true);
const canSubmit = computed(() => canOperate.value && (stage.value !== "modification" || PRICE_KEYS.some(key => context.productFieldEditable(`priceInfo.${key}`, context.productFilters.productDomain))));
const snapshotMode = computed(() => stage.value !== "modification" || confirmation.value);
const catalogMode = computed(() => stage.value !== "modification" && !confirmation.value);
const allDomains = computed(() => stage.value !== "modification" && confirmation.value);
const sourceSummary = computed(() => {
  if (stage.value === "modification") return "";
  const upstream = pending.value.filter(item => item.source === "upstream").length;
  return `下级提交 ${upstream} 个，本阶段加入 ${pending.value.length - upstream} 个；可移出产品或修改内容后统一提交。`;
});
const products = computed(() => {
  const items = pending.value.map(item => ({ ...item, after: { ...item.after, ...(editingId.value === item.productId ? editDraft.value : {}) } }));
  return stage.value === "validation" && confirmation.value
    ? items.sort((a, b) => Number(b.source === "upstream") - Number(a.source === "upstream")) : items;
});
const canConfirm = computed(() => !busy.value && !loading.value && !failed.value && !editingId.value && !mainEditing.value && canSubmit.value
  && pending.value.length > 0 && !pending.value.some(item => item.selectionNeedsRefresh || item.sourceChanged || (stage.value !== "modification" && !item.canEdit)));
const ownerText = computed(() => (settings.value.owners?.[stage.value] || []).map(row => row.name).join("、") || "未设置");
const releaseRecipientText = computed(() => (settings.value.releaseRecipients || []).map(row => row.name).join("、") || "未设置");
const equal = (a, b) => a == null || a === "" || b == null || b === "" ? (a == null || a === "") && (b == null || b === "") : Number(a) === Number(b);
const rowDirty = computed(() => {
  const item = pending.value.find(row => row.productId === editingId.value);
  return Boolean(item && Object.entries(editDraft.value).some(([key, value]) => !equal(value, item.after[key])));
});
let sequence = 0;
let refreshingSelectionPage = false;

function cancelEdit() { editingId.value = null; editDraft.value = {}; }
function startEdit(productId) {
  if (context.priceRemarkDirty.value || context.bomPriceDirty.value) return context.requestNavigationWithDiscard(() => startEdit(productId));
  if (busy.value || loading.value || failed.value || editingId.value !== null || !canOperate.value) return;
  const item = pending.value.find(row => row.productId === productId);
  if (!item || item.canEdit === false) return;
  editDraft.value = Object.fromEntries(PRICE_KEYS.filter(key => context.productFieldEditable(`priceInfo.${key}`, item.productDomain)).map(key => [key, item.after[key] ?? ""]));
  if (Object.keys(editDraft.value).length) editingId.value = productId;
}
function changePrice({ productId, key, value }) {
  if (!busy.value && editingId.value === productId && Object.hasOwn(editDraft.value, key)) editDraft.value = { ...editDraft.value, [key]: value };
}
function resetEdit() {
  if (busy.value) return;
  const item = pending.value.find(row => row.productId === editingId.value);
  if (item) editDraft.value = Object.fromEntries(Object.keys(editDraft.value).map(key => [key,
    stage.value === "validation" && !VALIDATION_PRICE_KEYS.has(key) ? editDraft.value[key] : item.before[key] ?? "",
  ]));
}
async function saveEdit({ confirmSourceChange = false } = {}) {
  if (busy.value || loading.value || failed.value) return;
  const item = pending.value.find(row => row.productId === editingId.value);
  if (!item) return;
  if (Object.values(editDraft.value).some(value => value !== "" && value != null && (!Number.isFinite(Number(value)) || Math.abs(Number(value)) > 999999999999.99 || Number(value) !== Number(Number(value).toFixed(2))))) {
    error.value = "价格及系数须为有效数字，最多保留两位小数"; return;
  }
  if (item.sourceChanged && !confirmSourceChange) {
    context.askConfirm({ title: "确认已核对最新正式价格", message: "请对照表中的正式价格核对修改值，确认后保存本阶段的修改。", confirmText: "确认核对并保存", cancelText: "继续核对", tone: "primary", action: () => saveEdit({ confirmSourceChange: true }) });
    return;
  }
  try {
    if (stage.value === "modification") await context.savePriceSubmissionDraft(item, { ...editDraft.value }, { confirmSourceChange });
    else await context.savePriceWorkflowQueue(item, { ...editDraft.value }, { confirmSourceChange });
    cancelEdit();
    await load();
  } catch (cause) { error.value = context.formatApiError(cause); failed.value = true; }
}
async function load(forceCatalog = false) {
  const requestId = ++sequence;
  loading.value = true; failed.value = false; error.value = "";
  try {
    const selectedStage = stage.value;
    const catalog = catalogMode.value;
    if (!confirmation.value && !await context.loadProductListData(forceCatalog)) throw new Error("产品列表加载失败，请重新加载核对");
    if (requestId !== sequence) return;
    const ids = catalog ? context.pagedProducts.value.map(product => product.id) : null;
    const response = selectedStage === "modification"
      ? confirmation.value ? await context.loadPriceReleaseSubmission(context.productFilters.productDomain) : { items: [] }
      : await context.loadPriceWorkflowQueue(selectedStage, ids);
    if (requestId === sequence) {
      const items = response.items || [];
      const byId = new Map(items.map(item => [String(item.productId), item]));
      pending.value = ids ? ids.map(id => byId.get(String(id))).filter(Boolean) : items;
      selectionRefreshIds.value = [];
    }
  } catch (cause) {
    if (requestId === sequence) { error.value = context.formatApiError(cause); failed.value = true; }
  } finally { if (requestId === sequence) loading.value = false; }
}
function guarded(action) {
  if ((!busy.value || context.priceRemarkDirty.value || context.bomPriceDirty.value) && !loading.value) context.requestNavigationWithDiscard(action);
}
function remarksSaved(item) {
  pending.value = pending.value.map(row => String(row.productId) === String(item.productId) ? { ...row, ...item } : row);
}
function toggleOnlySubmitted(event) {
  const checked = event.target.checked;
  event.target.checked = onlySubmitted.value;
  guarded(() => {
    cancelEdit();
    onlySubmitted.value = checked;
    context.priceWorkflowSubmittedStage.value = checked ? stage.value : "";
    context.productListPage.value = 1;
    load(true);
  });
}
watch(stage, value => {
  context.priceWorkflowSubmittedStage.value = onlySubmitted.value ? value : "";
  context.productListPage.value = 1;
}, { flush: "sync" });
watch([stage, confirmation], ([value, confirming]) => {
  context.priceWorkflowPriorityStage.value = value === "validation" && !confirming ? "validation" : "";
}, { immediate: true, flush: "sync" });
function selectStage(value) {
  if (value === stage.value) return;
  guarded(() => { cancelEdit(); confirmation.value = false; stage.value = value; load(); });
}
function selectDomain(domain) {
  guarded(() => { cancelEdit(); confirmation.value = false; context.selectProductDomain(domain); });
}
async function refreshValidationSelectionPage(requestId) {
  refreshingSelectionPage = true;
  try {
    const previousPage = context.productListPage.value;
    context.invalidatePriceWorkflowCatalog();
    if (!await context.loadProductListData()) throw new Error("筛选列表读取失败，请重试核对");
    await nextTick();
    if (context.productListPage.value !== previousPage && !await context.loadProductListData()) throw new Error("筛选列表读取失败，请重试核对");
    if (requestId !== sequence || stage.value !== "validation") return;
    const ids = context.pagedProducts.value.map(product => product.id);
    const response = await context.loadPriceWorkflowQueue("validation", ids);
    if (requestId !== sequence || stage.value !== "validation") return;
    const byId = new Map((response.items || []).map(item => [String(item.productId), item]));
    pending.value = ids.map(id => byId.get(String(id))).filter(Boolean);
  } finally {
    await nextTick();
    refreshingSelectionPage = false;
  }
}
async function refreshValidationSelection(productId, requestId) {
  const response = await context.loadPriceWorkflowQueue("validation", [productId]);
  if (requestId !== sequence || stage.value !== "validation") return;
  const fresh = (response.items || []).find(row => String(row.productId) === String(productId));
  if (!fresh) throw new Error("未能读取该产品的最新提交状态，请重试核对");
  const remove = !fresh.reviewReady && (confirmation.value || onlySubmitted.value);
  if (remove && catalogMode.value) await refreshValidationSelectionPage(requestId);
  else pending.value = remove ? pending.value.filter(row => String(row.productId) !== String(productId))
      : pending.value.map(row => String(row.productId) === String(productId) ? fresh : row);
  selectionRefreshIds.value = selectionRefreshIds.value.filter(id => String(id) !== String(productId));
}
async function retryReviewRefresh() {
  if (busy.value || loading.value || stage.value !== "validation") return;
  const requestId = sequence;
  selectingReview.value = true;
  error.value = "";
  try {
    for (const id of [...selectionRefreshIds.value]) await refreshValidationSelection(id, requestId);
  } catch (cause) { if (requestId === sequence) error.value = context.formatApiError(cause); }
  finally { selectingReview.value = false; }
}
async function selectReview(product, action, control = null) {
  if (context.priceRemarkDirty.value || context.bomPriceDirty.value) return context.requestNavigationWithDiscard(() => selectReview(product, action, control));
  if (busy.value || loading.value || editingId.value !== null || mainEditing.value || !canOperate.value) return;
  const item = snapshotMode.value ? pending.value.find(row => row.productId === product.id)
    : { ...context.priceModificationState(product), productId: product.id, productRevision: product.revision };
  if (!item || item.selectionNeedsRefresh) return;
  if (stage.value === "validation") {
    const requestId = sequence;
    const table = control?.closest("table");
    const controls = [...(table?.querySelectorAll('tbody input[type="checkbox"]') || [])];
    const controlIndex = controls.indexOf(control);
    let saved = false;
    selectingReview.value = true;
    error.value = "";
    try {
      await context.selectPriceReviewRow(item, "validation", action, { silent: true });
      saved = true;
      await refreshValidationSelection(item.productId, requestId);
    } catch (cause) {
      if (requestId === sequence) {
        error.value = `${saved ? "提交标记已保存，最新内容读取失败，请重试核对。" : ""}${context.formatApiError(cause)}`;
        if (saved) {
          selectionRefreshIds.value = [...new Set([...selectionRefreshIds.value, item.productId])];
          pending.value = pending.value.map(row => row.productId === item.productId ? { ...row, selectionNeedsRefresh: true } : row);
        }
      }
    } finally {
      selectingReview.value = false;
      if (!error.value && selectionRefreshIds.value.length) error.value = "部分提交标记的最新内容尚未读取，请重试核对。";
      await nextTick();
      if (requestId === sequence && control && [document.body, document.documentElement, control].includes(document.activeElement)) {
        const remaining = [...(table?.querySelectorAll('tbody input[type="checkbox"]:not(:disabled)') || [])];
        const target = control.isConnected && !control.disabled ? control : remaining[Math.min(controlIndex, remaining.length - 1)];
        target?.focus({ preventScroll: true });
      }
    }
    return;
  }
  try {
    await context.selectPriceReviewRow(item, stage.value, action);
    await load(onlySubmitted.value);
  } catch (cause) { error.value = context.formatApiError(cause); failed.value = true; }
}
function beginSubmit() {
  if (context.priceRemarkDirty.value || context.bomPriceDirty.value) return context.requestNavigationWithDiscard(beginSubmit);
  if (busy.value || loading.value || editingId.value !== null || mainEditing.value) return;
  if (bomConfirmationStage.value) {
    if (canSubmit.value) beginBomSubmit();
    return;
  }
  confirmation.value = true;
  load();
}
function beginBomSubmit() {
  onlySubmitted.value = true;
  context.priceWorkflowSubmittedStage.value = "modification";
  context.productListPage.value = 1;
  context.askConfirm({
    title: "确认提交BOM价格修改",
    message: "是否确认提交BOM价格修改？确认后将当前产品域已勾选的产品提交至价格校验。",
    confirmText: "确认提交",
    cancelText: "取消",
    tone: "warning",
    manageFocus: true,
    action: submitBomConfirmed,
  });
  // Keep the checked filter accurate without delaying the dialog or submission.
  void context.loadProductListData();
}
async function submitBomConfirmed() {
  if (context.priceRemarkDirty.value || context.bomPriceDirty.value) return context.requestNavigationWithDiscard(submitBomConfirmed);
  if (!bomConfirmationStage.value || busy.value || loading.value || !canSubmit.value) return;
  const requestId = ++sequence;
  const productDomain = context.productFilters.productDomain;
  loading.value = true; failed.value = false; error.value = "";
  let ready = false;
  try {
    const response = await context.loadPriceReleaseSubmission(productDomain);
    if (requestId !== sequence) return;
    pending.value = response.items || [];
    if (!pending.value.length) {
      error.value = "暂无已标记提交的产品，请取消“只看提交”后勾选需要提交的产品。";
    } else if (pending.value.some(item => item.sourceChanged)) {
      error.value = "部分正式价格已变化，请点击行内“核对价格”，核对并保存后重新确认提交。";
    } else ready = true;
  } catch (cause) {
    if (requestId === sequence) { error.value = context.formatApiError(cause); failed.value = true; }
  } finally { if (requestId === sequence) loading.value = false; }
  if (requestId !== sequence || !bomConfirmationStage.value || context.productFilters.productDomain !== productDomain) return;
  if (ready) await confirmSubmit();
  if (requestId !== sequence || stage.value !== "modification") return;
  context.priceWorkflowSubmittedStage.value = "modification";
  context.productListPage.value = 1;
  await context.loadProductListData(true);
}
function cancelSubmit() { guarded(() => { cancelEdit(); confirmation.value = false; load(onlySubmitted.value); }); }
function reload() {
  guarded(async () => {
    cancelEdit();
    try {
      await context.loadPriceWorkflowSettings();
      if (!confirmation.value) await context.loadProductListData(true);
      await load();
    }
    catch (cause) { error.value = context.formatApiError(cause); failed.value = true; }
  });
}
async function confirmSubmit() {
  if (context.priceRemarkDirty.value || context.bomPriceDirty.value) return context.requestNavigationWithDiscard(confirmSubmit);
  if (!canConfirm.value) return;
  try {
    if (stage.value === "modification") {
      await context.submitPriceRelease({ productDomain: context.productFilters.productDomain,
        items: pending.value.map(({ productId, revision, productRevision, submissionRevision }) => ({ productId, revision, productRevision, submissionRevision })) }, { reloadCatalog: false });
      stage.value = "validation";
    } else if (stage.value === "validation") {
      await context.advancePriceWorkflow({ items: pending.value.map(({ productId, revision, productRevision }) => ({ productId, revision, productRevision })) });
      stage.value = "approval";
    } else {
      await context.publishPriceRelease({ items: pending.value.map(({ productId, revision, productRevision }) => ({ productId, revision, productRevision, priceInfo: {} })) });
    }
    confirmation.value = false;
    await load(true);
  } catch (cause) { error.value = context.formatApiError(cause); failed.value = true; }
}

const ownersOpen = ref(false);
const ownersStage = ref("modification");
const ownersDraft = ref(emptyPriceScopes());
const ownersSnapshot = ref(JSON.stringify(emptyPriceScopes()));
const ownersRevision = ref("");
const ownersLoading = ref(false);
const ownersError = ref("");
const ownersFailed = ref(false);
const directory = ref({ departments: [], employees: [], orgRevision: null });
const ownerDirty = computed(() => ownersOpen.value && priceScopeSignature(ownersDraft.value) !== priceScopeSignature(JSON.parse(ownersSnapshot.value)));
const configuringRelease = computed(() => ownersStage.value === "release");
const peopleLabel = computed(() => configuringRelease.value ? "发版通知人" : "负责人");
const drawerTitle = computed(() => configuringRelease.value ? "发版通知人" : `${stages.value.find(item => item.id === ownersStage.value)?.label}负责人`);
const configuredOwners = computed(() => configuringRelease.value ? settings.value.releaseRecipients || [] : settings.value.owners?.[ownersStage.value] || []);
const configuredMembers = computed(() => settings.value.members?.[ownersStage.value] || configuredOwners.value.map(row => ({ ...row, departments: [], sources: ["指定人员"] })));
async function loadOwners() {
  ownersLoading.value = true; ownersError.value = ""; ownersFailed.value = false;
  try {
    const response = await context.loadPriceWorkflowSettings();
    ownersRevision.value = response.revision;
    ownersDraft.value = JSON.parse(JSON.stringify((configuringRelease.value ? response.releaseRecipientScopes : response.ownerScopes?.[ownersStage.value]) || pricePeopleScopes(configuredOwners.value)));
    ownersSnapshot.value = JSON.stringify(ownersDraft.value);
    if (response.canConfigure) directory.value = await context.loadPriceWorkflowDirectory();
  } catch (cause) { ownersError.value = context.formatApiError(cause); ownersFailed.value = true; }
  finally { ownersLoading.value = false; }
}
function openOwners(target = stage.value) {
  guarded(() => { ownersStage.value = target; ownersOpen.value = true; loadOwners(); });
}
function closeOwners() { if (!busy.value && !ownersLoading.value) guarded(() => { ownersOpen.value = false; }); }
function reloadOwners() { guarded(loadOwners); }
async function saveOwners() {
  if (busy.value || ownersLoading.value || ownersFailed.value || !settings.value.canConfigure || !ownerDirty.value) return;
  try {
    await context.savePriceWorkflowSettings({ revision: ownersRevision.value, orgRevision: directory.value.orgRevision, stage: ownersStage.value, scopes: JSON.parse(JSON.stringify(ownersDraft.value)) }, directory.value);
    ownersSnapshot.value = JSON.stringify(ownersDraft.value);
    ownersOpen.value = false;
  } catch (cause) { ownersError.value = context.formatApiError(cause); ownersFailed.value = true; }
}
function discard() { cancelEdit(); ownersDraft.value = JSON.parse(ownersSnapshot.value); }
watch([rowDirty, ownerDirty], ([row, owner]) => context.setPriceReleaseReviewGuard(row || owner, discard), { flush: "sync" });
watch(() => context.productFilters.productDomain, () => {
  confirmation.value = false; cancelEdit(); load();
});
watch(context.productListRows, () => {
  if (catalogMode.value && !refreshingSelectionPage) { cancelEdit(); load(); }
});
onMounted(async () => {
  loading.value = true;
  try {
    await context.loadPriceWorkflowSettings();
    if (stage.value !== "modification") await load();
  }
  catch (cause) { error.value = context.formatApiError(cause); failed.value = true; }
  finally { loading.value = false; }
});
onBeforeUnmount(() => { ++sequence; context.priceWorkflowSubmittedStage.value = ""; context.priceWorkflowPriorityStage.value = ""; context.setPriceReleaseReviewGuard(false); });
</script>

<template>
  <div class="flex min-h-0 min-w-0 flex-1 flex-col" data-price-workflow>
    <nav role="tablist" aria-label="价格流程阶段" class="flex shrink-0 gap-5 border-b border-slate-200 px-4">
      <button v-for="item in stages" :id="`price-stage-${item.id}`" :key="item.id" type="button" role="tab" :aria-selected="stage === item.id" aria-controls="price-workflow-panel" :disabled="busy || loading" class="border-b-2 px-1 py-3 text-sm font-semibold disabled:opacity-50" :class="stage === item.id ? 'border-blue-600 text-blue-700' : 'border-transparent text-slate-500 hover:text-slate-800'" @click="selectStage(item.id)">{{ item.label }}</button>
    </nav>
    <div class="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-3 py-2">
      <div v-if="!allDomains" class="flex min-w-0 flex-wrap items-center gap-1.5" :aria-label="`${label}产品域`">
        <button v-for="domain in context.productDomainOptions.value" :key="domain" type="button" class="h-8 rounded-md border px-3 text-xs font-semibold disabled:opacity-50" :class="context.productFilters.productDomain === domain ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-200 text-slate-600 hover:bg-blue-50'" :disabled="busy || loading" @click="selectDomain(domain)">{{ domain }}</button>
      </div>
      <span v-else class="text-xs text-slate-500">全部可管理产品域 · {{ pending.length }} 个产品</span>
      <div class="ml-auto flex flex-wrap items-center justify-end gap-2">
        <button v-if="stage === 'approval'" type="button" class="workflow-button max-w-52" :aria-label="`${settings.canConfigure ? '设置' : '查看'}发版通知人`" :title="`发版通知人：${releaseRecipientText}`" :disabled="busy || loading" aria-haspopup="dialog" @click="openOwners('release')"><Bell class="h-3.5 w-3.5 shrink-0" /><span class="truncate">发版通知人：{{ releaseRecipientText }}</span></button>
        <button type="button" class="workflow-button max-w-52" :aria-label="`${settings.canConfigure ? '设置' : '查看'}${label}负责人`" :title="`负责人：${ownerText}`" :disabled="busy || loading" aria-haspopup="dialog" @click="openOwners()"><Users class="h-3.5 w-3.5 shrink-0" /><span class="truncate">负责人：{{ ownerText }}</span></button>
        <label v-if="!confirmation" class="inline-flex h-8 cursor-pointer items-center gap-1.5 whitespace-nowrap text-xs font-semibold text-slate-600">
          <input type="checkbox" :checked="onlySubmitted" :disabled="busy || loading || context.productListLoading.value" class="h-3.5 w-3.5 rounded border-slate-300 accent-blue-600 disabled:cursor-wait" @change="toggleOnlySubmitted" />
          只看提交
        </label>
        <template v-if="confirmation">
          <button type="button" class="workflow-button" :disabled="busy || loading" @click="cancelSubmit">{{ onlySubmitted ? '返回筛选列表' : '返回全部产品' }}</button>
          <button v-if="canSubmit" type="button" class="workflow-button workflow-primary" :disabled="!canConfirm" @click="confirmSubmit"><Loader2 v-if="busy" class="h-3.5 w-3.5 animate-spin" />{{ confirmLabel }}</button>
        </template>
        <button v-else-if="canSubmit || stage !== 'modification'" type="button" class="workflow-button" :class="bomConfirmationStage ? 'workflow-bom' : 'workflow-primary'" :disabled="busy || loading || editingId !== null || Boolean(mainEditing) || failed" @click="beginSubmit">{{ actionLabel }}</button>
      </div>
    </div>
    <div v-if="confirmation" role="status" class="shrink-0 border-b border-blue-100 bg-blue-50 px-3 py-2 text-xs text-blue-800">提交汇总 · {{ pending.length }} 个产品。{{ sourceSummary }}{{ stage === 'approval' ? '确认发版后正式价格生效。' : `确认后进入${stage === 'modification' ? '价格校验' : '价格审核'}，正式价格暂不生效。` }}</div>
    <div v-if="error" role="alert" class="shrink-0 border-b border-red-100 bg-red-50 px-3 py-2 text-xs text-red-700">{{ error }}<button type="button" class="ml-2 underline" :disabled="busy || loading" @click="selectionRefreshIds.length ? retryReviewRefresh() : reload()">{{ selectionRefreshIds.length ? '重试核对' : '重新加载核对' }}</button></div>
    <p v-if="snapshotMode && pending.some(item => item.sourceChanged)" role="alert" class="shrink-0 px-3 py-2 text-xs text-orange-700">部分正式价格已变化，请点击编辑，对照最新正式价格核对并保存后再提交。</p>
    <p v-if="confirmation && pending.some(item => !item.changedKeys.length && !Object.keys(item.remarks || {}).length)" class="shrink-0 px-3 py-2 text-xs text-slate-500">没有价格变动的产品也会随本次提交流转；最终发版不产生空价格版本。</p>
    <p v-if="stage !== 'modification' && !canOperate" class="shrink-0 px-3 py-2 text-xs text-slate-500">当前账号可查看，本阶段由负责人或系统管理员处理。</p>
    <p v-else-if="snapshotMode && pending.some(item => item.pending && item.canEdit === false)" class="shrink-0 px-3 py-2 text-xs text-orange-700">部分产品超出当前账号的价格字段编辑权限，请由具备相应权限的负责人处理。</p>
    <div id="price-workflow-panel" role="tabpanel" :aria-labelledby="`price-stage-${stage}`" :aria-busy="loading" class="flex min-h-0 min-w-0 flex-1 flex-col">
      <div v-if="loading" role="status" class="flex items-center justify-center gap-2 py-12 text-sm text-slate-500"><Loader2 class="h-4 w-4 animate-spin" />正在加载</div>
      <PriceTable v-else-if="!snapshotMode" :bom-only="bomConfirmationStage" review-selection="include" @review-select="selectReview" />
      <template v-else>
        <p v-if="context.priceModificationPreviewEnabled" class="shrink-0 border-b border-slate-100 px-3 py-1.5 text-xs text-slate-500">交互预览 · 本视图操作仅在当前页面生效，刷新后重置</p>
        <PriceTable v-if="products.length || catalogMode" :review-selection="confirmation ? 'exclude' : 'include'" @review-select="selectReview" :remark-stage="stage" @remarks-saved="remarksSaved" :release-items="products" :release-domain="context.productFilters.productDomain" :release-all-domains="allDomains" :catalog-mode="catalogMode" :release-editable="canOperate" release-edit-label="编辑" :table-label="`${label}${confirmation ? '提交汇总' : '全部产品'}`" :release-editing-product-id="editingId" :release-busy="busy || loading || failed" @release-edit="startEdit" @release-price-change="changePrice" @release-save="saveEdit" @release-cancel="cancelEdit" @release-reset="resetEdit" />
        <p v-else-if="!error" class="py-16 text-center text-sm text-slate-400">{{ stage === 'validation' ? '暂无待提交的产品，可返回全部产品，勾选左侧“选择”加入汇总。' : '暂无待提交的产品，可返回全部产品，点击行内“标记提交”加入汇总。' }}</p>
      </template>
    </div>
  </div>
  <PlatformDetailDrawer :open="ownersOpen" labelled-by="price-workflow-owners-title" :suspended="context.confirmDialog.open" :close-on-backdrop="!busy && !ownersLoading" :close-on-escape="!busy && !ownersLoading" @close="closeOwners">
    <div class="flex h-full min-h-0 flex-col bg-white">
      <header class="flex shrink-0 items-center justify-between border-b border-slate-200 px-5 py-4"><h2 id="price-workflow-owners-title" class="text-base font-semibold text-slate-900">{{ drawerTitle }}</h2><button type="button" :aria-label="`关闭${peopleLabel}设置`" class="rounded-full p-2 text-slate-500 hover:bg-slate-100 disabled:opacity-50" :disabled="busy || ownersLoading" @click="closeOwners"><X class="h-4 w-4" /></button></header>
      <div class="flex min-h-0 flex-1 flex-col gap-3 overflow-auto p-5">
        <template v-if="configuringRelease">
          <p class="text-xs leading-5 text-slate-500">所有产品域共用发版通知人。按部门、指定人员合并名单，剔除人员优先。确认发布成功后，每位生效人员收到一条整批通知。</p>
          <p class="text-xs leading-5 text-slate-500">通知人仅接收提醒，查看和操作仍按原有权限。未设置时不发送发版通知。</p>
        </template>
        <template v-else>
          <p class="text-xs leading-5 text-slate-500">所有产品域共用本阶段负责人。部门和指定人员合并去重，剔除人员优先；仍受原有产品域和字段权限限制，系统管理员可处理全部阶段。</p>
          <p class="text-xs leading-5 text-slate-500">未配置来源时，价格修改沿用原有编辑权限，价格校验和价格审核由系统管理员处理。已配置但没有生效人员时，仅系统管理员可处理。</p>
        </template>
        <p v-if="context.priceModificationPreviewEnabled" class="text-xs text-blue-700">预览中的{{ peopleLabel }}设置仅在当前页面生效，刷新后重置。</p>
        <p v-if="ownersLoading" role="status" class="text-sm text-slate-500">正在加载{{ peopleLabel }}</p>
        <p v-if="ownersError" role="alert" class="text-sm text-red-700">{{ ownersError }}<button type="button" class="ml-2 underline" :disabled="busy || ownersLoading" @click="reloadOwners">重新加载核对</button></p>
        <PeopleEditor v-if="!ownersLoading" v-model="ownersDraft" :directory="directory" :disabled="busy || ownersFailed" :readonly="!settings.canConfigure" :members="configuredMembers" :people-label="peopleLabel" />
      </div>
      <footer class="flex shrink-0 justify-center gap-3 border-t border-slate-200 px-5 py-4"><button type="button" class="workflow-button" :disabled="busy || ownersLoading" @click="closeOwners">取消</button><button v-if="settings.canConfigure" type="button" class="workflow-button workflow-primary" :disabled="busy || ownersLoading || ownersFailed || !ownerDirty" @click="saveOwners">{{ configuringRelease ? '保存通知人' : '保存负责人' }}</button></footer>
    </div>
  </PlatformDetailDrawer>
</template>

<style scoped>
.workflow-button { display: inline-flex; height: 2rem; flex-shrink: 0; align-items: center; justify-content: center; gap: 0.375rem; border: 1px solid #e2e8f0; border-radius: 0.375rem; background: white; padding: 0 0.75rem; font-size: 0.75rem; font-weight: 600; color: #475569; }
.workflow-button:hover { background: #f8fafc; }
.workflow-primary { border-color: #2563eb; background: #2563eb; color: white; }
.workflow-primary:hover { background: #1d4ed8; }
.workflow-bom { border-color: var(--color-orange-600); background: var(--color-orange-600); color: white; }
.workflow-bom:hover { border-color: var(--color-orange-700); background: var(--color-orange-700); }
.workflow-button:disabled { cursor: not-allowed; opacity: 0.45; }
</style>
