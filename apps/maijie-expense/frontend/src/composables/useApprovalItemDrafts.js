import { classificationSaveField } from "@/utils/expenseClassification";
import { effectiveExpenseCategories, expenseCategoryCompatibilityError, expenseAmountCompatibilityError, expenseCategoryEditCompatibilityError } from "@/utils/expenseCategories";
import { categorySubjectLinkNeedsBackend } from "@/utils/informationCatalogs";
import { accountingDepartmentCompatibilityError, expenseBearerAllocationError, expenseOwnershipError } from "@/utils/accountingDepartment";
import { computed, onBeforeUnmount, provide, ref, shallowRef, watch } from "vue";
import { apiGet, apiUpload } from "@/api";
import { createExpenseMatterGroup } from "@/utils/expenseMatterGroups";
import { createExpenseClaimFormData } from "@/utils/expenseClaimPayload";
import { invoiceDeductionState } from "@/utils/invoiceTax";
import { RAIL_PAPER, RAIL_ELECTRONIC, normalizeTaxMeta, reconcileInvoiceTax, travelTaxRulesCompatibilityError } from "@/utils/railInvoiceTax";
import { initializeAirConfirmations } from "@/utils/otherInvoiceTax";
import { canEditApprovalContent } from "@/utils/approvalEditAccess";
import { approvalAmountFor } from "@/utils/expenseItemTable";
import { isIndependentApprovalField, isNewScopedApprovalField, isScopedApprovalField, approvalFieldPayload, independentApprovalFieldError, bearerDepartmentsChanged } from "@/utils/approvalItemFields";

// Preserve local File identities when moving between the table and the detail drawer.
function copy(value) {
  if (value instanceof File || value == null || typeof value !== "object") return value;
  return Array.isArray(value) ? value.map(copy) : Object.fromEntries(Object.entries(value).map(([key, entry]) => [key, copy(entry)]));
}

export function useApprovalItemDrafts(claim, enabled, onSaved, subjectDefaults = ref({}), informationDirectory = ref(null), editField = ref(null)) {
  const items = ref([]), baseline = shallowRef(null), clean = shallowRef(new Map());
  const serverCategories = ref([]);
  const serverCategoryCatalogVersion = ref(0);
  const categories = ref([]), loading = shallowRef(false), configError = shallowRef("");
  provide('expense-category-definitions', categories);
  const saving = shallowRef(false), error = shallowRef(""), message = shallowRef(""), required = shallowRef(false);
  const progress = shallowRef(null), stale = shallowRef(false);
  const newGroups = ref([]);
  const attempts = new Map(), fileIds = new WeakMap();
  let nextFileId = 0, disposed = false;
  let acknowledgedClaim = null;
  function signature(value) {
    return JSON.stringify(value, (_key, entry) => {
      if (!(entry instanceof File)) return entry;
      if (!fileIds.has(entry)) fileIds.set(entry, ++nextFileId);
      return { fileId: fileIds.get(entry), name: entry.name, size: entry.size, lastModified: entry.lastModified };
    });
  }
  function recalculate(item) {
    const source = item.invoiceTaxMeta || ![RAIL_PAPER, RAIL_ELECTRONIC].includes(item.invoiceType)
      ? item : { ...item, invoiceTaxMeta: normalizeTaxMeta() };
    Object.assign(item, reconcileInvoiceTax(initializeAirConfirmations(source)));
    return item;
  }
  const changed = computed(() => items.value.filter(item => signature(item) !== clean.value.get(String(item.id))));
  const dirty = computed(() => changed.value.length > 0);
  const configRequired = computed(() => !isScopedApprovalField(editField.value) || ["category", "accountingSubject"].includes(editField.value));
  const financeSaveError = computed(() => {
    if (editField.value === "remark" && !(claim.value?.expenseItemRemarkVersion >= 1)) return "备注需发布配套后端后保存，当前修改已保留。";
    if (editField.value === "accountingBearers" && !(claim.value?.expenseOwnershipEditVersion >= 5)
        && changed.value.some(item => bearerDepartmentsChanged(item, baseline.value?.items.find(row => String(row.id) === String(item.id))))) {
      return "承担部门及人员一起保存需发布配套后端，当前修改已保留。";
    }
    if (editField.value === "accountingDepartment" && !(claim.value?.expenseOwnershipEditVersion >= 4)
        && changed.value.some(item => Array.isArray(item.accountingDepartment?.departments))) {
      return "归属部门及承担人一起保存需发布配套后端，当前选择已保留。";
    }
    if (isNewScopedApprovalField(editField.value)) return claim.value?.expenseItemFieldEditVersion >= 2
      ? "" : "单项修改需发布配套后端后保存，当前修改已保留。";
    if (isIndependentApprovalField(editField.value)) return claim.value?.expenseItemFieldEditVersion >= 1
      ? "" : "单项修改需发布配套后端后保存，当前修改已保留。";
    if (isScopedApprovalField(editField.value)) return "";
    const ownershipError = accountingDepartmentCompatibilityError(changed.value, baseline.value?.items, claim.value?.expenseAccountingDepartmentVersion);
    if (ownershipError) return ownershipError;
    const changedFinance = !(claim.value?.approvalFinanceEditVersion >= 1) && changed.value.some(item => {
      const original = baseline.value?.items.find(row => String(row.id) === String(item.id));
      return signature(item.approvalAmounts || {}) !== signature(original?.approvalAmounts || {})
        || (item.accountingSubject || "") !== (original?.accountingSubject || "");
    });
    return changedFinance ? "核算信息需发布配套后端后保存。" : "";
  });
  const financeSaveBlocked = computed(() => Boolean(financeSaveError.value));
  const supported = computed(() => claim.value?.approvalItemEditSupported === true);
  const pendingGroups = computed(() => newGroups.value.filter(group => items.value.some(item => item.matterGroupId === group.id)
    && !(baseline.value?.matterGroups || []).some(saved => saved.id === group.id)));
  const groups = computed(() => [...(baseline.value?.matterGroups || []), ...pendingGroups.value]);
  const groupSaveBlocked = computed(() => Boolean(pendingGroups.value.length) && claim.value?.approvalItemMatterGroupCreateSupported !== true);
  function addMatterGroup(name, itemId) {
    if (!enabled.value || saving.value || stale.value) return false;
    const item = items.value.find(row => String(row.id) === itemId);
    const group = item && createExpenseMatterGroup(name, groups.value);
    if (!group) return false;
    newGroups.value = [...pendingGroups.value, group];
    item.matterGroupId = group.id;
    return true;
  }
  const categoryOptions = computed(() => categories.value.filter(row => row.enabled !== false && !row.legacyOnly).map(row => row.name));
  function reset() {
    if (saving.value) return;
    baseline.value = copy(claim.value);
    newGroups.value = [];
    items.value = (claim.value?.items || []).map(item => ({ ...copy(item), calculationCategory: item.calculationCategory ?? item.category }));
    clean.value = new Map(items.value.map(item => [String(item.id), signature(item)]));
    attempts.clear(); error.value = ""; message.value = ""; stale.value = false; required.value = false;
  }
  watch(() => claim.value, (next, previous) => {
    if (next && next === acknowledgedClaim) return;
    if (!next || next.recordId !== previous?.recordId || !dirty.value) reset();
    else if (next.revision !== baseline.value?.revision || next.currentNodeId !== baseline.value?.currentNodeId
      || next.submissionRound !== baseline.value?.submissionRound) {
      // External refreshes must never silently rebase unsaved reviewer edits.
      stale.value = true;
      error.value = "单据或审批节点已变化，修改内容已保留。请重新打开单据核对后再修改。";
    }
  }, { immediate: true });
  async function loadCategories() {
    if (loading.value) return;
    loading.value = true; configError.value = "";
    try {
      const response = await apiGet("/api/maijie-expense/settings/config/expense-categories");
      if (!Array.isArray(response.data)) throw new Error("费用类型配置读取失败");
      if (!disposed) { serverCategories.value = response.data; serverCategoryCatalogVersion.value = Number(response.expenseCategoryCatalogVersion || 0); categories.value = effectiveExpenseCategories(response.data, response); informationDirectory.value = response.expenseAccountingSubjects ? response : null; }
    } catch (reason) { if (!disposed) configError.value = reason.message || "费用类型加载失败"; }
    finally { if (!disposed) loading.value = false; }
  }
  watch(enabled, value => { if (value && !categories.value.length) void loadCategories(); }, { immediate: true });
  function taxItem(item) {
    if (signature(item) === clean.value.get(String(item.id))) return item;
    const deduction = invoiceDeductionState(item, { company: claim.value?.company });
    return { ...item, deductibleTax: deduction.deductibleTax, deductionReason: deduction.reason,
      deductionStatusCode: deduction.statusCode, deductionStatus: deduction.status };
  }
  async function save(itemId = null, field = null) {
    if (field === "remark" && !(claim.value?.expenseItemRemarkVersion >= 1)) {
      error.value = "备注需发布配套后端后保存，当前修改已保留。"; return;
    }
    if (isNewScopedApprovalField(field) && !(claim.value?.expenseItemFieldEditVersion >= 2)) {
      error.value = "单项修改需发布配套后端后保存，当前修改已保留。"; return;
    }
    const saveFieldFor = item => classificationSaveField(field, item, baseline.value?.items.find(row => String(row.id) === String(item.id)));
    const categoryOnly = field === "category" || changed.value.some(item => saveFieldFor(item) === "category");
    if (categoryOnly && categorySubjectLinkNeedsBackend(changed.value, baseline.value?.items || [], subjectDefaults.value, informationDirectory.value)) {
      error.value = "费用类型关联科目需发布配套后端后保存，当前修改已保留。"; return;
    }
    const ownershipOnly = field === "accountingDepartment";
    const independentOnly = !categoryOnly && isIndependentApprovalField(field);
    const scopedOnly = isScopedApprovalField(field);
    if (changed.value.some(item => isIndependentApprovalField(saveFieldFor(item))) && !(claim.value?.expenseItemFieldEditVersion >= 1)) {
      error.value = "单项修改需发布配套后端后保存，当前修改已保留。"; return;
    }
    if (ownershipOnly && !(claim.value?.expenseOwnershipEditVersion >= 1)) {
      error.value = "费用归属独立保存需发布配套后端后使用，当前选择已保留。"; return;
    }
    if (ownershipOnly && !(claim.value?.expenseOwnershipEditVersion >= 2)
        && changed.value.some(item => item.expenseAttribution === "department" && item.accountingDepartment?.bearers?.length
          && !baseline.value?.items.find(row => String(row.id) === String(item.id))?.accountingDepartment?.bearers?.length)) {
      error.value = "审核自动填写主管及承担金额需发布配套后端后保存，当前选择已保留。"; return;
    }
    if (itemId !== null && changed.value.some(item => String(item.id) !== String(itemId))) {
      error.value = "请先保存或放弃当前字段的修改，再编辑其他费用。"; return;
    }
    const categoryError = scopedOnly && !categoryOnly ? "" : expenseCategoryCompatibilityError(changed.value, serverCategories.value, serverCategoryCatalogVersion.value);
    if (categoryError) { error.value = categoryError; return; }
    const categoryEditError = scopedOnly && !categoryOnly ? "" : expenseCategoryEditCompatibilityError(changed.value, claim.value?.expenseCategoryEditVersion);
    if (categoryEditError) { error.value = categoryEditError; return; }
    const amountError = scopedOnly ? "" : expenseAmountCompatibilityError(changed.value, claim.value?.expenseCategoryAmountVersion);
    if (amountError) { error.value = amountError; return; }
    const travelTaxError = scopedOnly ? "" : travelTaxRulesCompatibilityError(changed.value, claim.value?.invoiceTaxRulesVersion);
    if (travelTaxError) { error.value = travelTaxError; return; }
    if (!enabled.value || saving.value || configRequired.value && (loading.value || configError.value) || !supported.value || groupSaveBlocked.value || financeSaveBlocked.value || !dirty.value || stale.value) return;
    required.value = true; error.value = ""; message.value = "";
    const pending = [...changed.value];
    // Validate all simple inputs before making any writes.
    for (const item of pending) {
      const line = items.value.indexOf(item) + 1;
      if (independentOnly) {
        error.value = independentApprovalFieldError(item, field, line);
      } else if (ownershipOnly) {
        error.value = ["department", "project"].includes(item.expenseAttribution) ? "" : `请选择第 ${line} 条费用的费用归属。`;
      } else if (field === "accountingBearers") {
        error.value = expenseBearerAllocationError(item);
      } else if (isNewScopedApprovalField(field)) {
        error.value = ["amount", "originalInvoiceAmount", "tax", "deductibleTax"].includes(field)
          && approvalAmountFor(item, "amountWithoutTax") < 0 ? "抵扣税额不能超过报销金额。" : "";
      } else if (!item.category || !categoryOnly && (!item.description?.trim() || !item.date || !(Number(item.amount) > 0))) {
        error.value = `第 ${line} 条费用信息未填写完整，请补充类型、说明、日期和报销金额。`;
      } else if (!categoryOnly) {
        error.value = expenseOwnershipError(item, line);
      }
      if (error.value) return;
    }
    saving.value = true;
    let saved = 0;
    try {
      for (const draft of pending) {
        const current = baseline.value;
        if (!canEditApprovalContent(current) || stale.value) throw new Error("审批节点或编辑权限已变化，请保留修改内容并重新打开单据核对");
        const old = current.items.find(item => String(item.id) === String(draft.id));
        const itemField = saveFieldFor(draft);
        const payload = { revision: current.revision, nodeId: current.currentNodeId, submissionRound: current.submissionRound,
          itemVersion: old?.reviewItemVersion, items: [approvalFieldPayload(draft, itemField, old)],
          ...(scopedOnly ? { editField: itemField } : {}) };
        const newGroup = (!scopedOnly || field === "matterGroup") && pendingGroups.value.find(group => group.id === draft.matterGroupId);
        if (newGroup) payload.newMatterGroup = newGroup;
        const digest = signature(payload), id = String(draft.id);
        let attempt = attempts.get(id);
        if (!attempt || attempt.signature !== digest) {
          attempt = { signature: digest, key: crypto.randomUUID() }; attempts.set(id, attempt);
        }
        progress.value = { done: saved, total: pending.length };
        const result = await apiUpload(`/api/maijie-expense/approvals/${current.recordId}/items/${draft.id}/amend`,
          createExpenseClaimFormData({ ...payload, operationKey: attempt.key }), { timeoutMs: 120000 });
        if (!result?.ok || result.item?.recordId !== current.recordId || !Array.isArray(result.item.items)
          || !(result.item.revision > current.revision)) throw new Error("保存结果未确认，请保留当前内容后重试");
        const next = result.item;
        // Only our own acknowledged revision can advance the remaining row versions.
        // An idempotent retry may return a later claim changed by somebody else.
        if (next.revision !== current.revision + 1 || next.currentNodeId !== current.currentNodeId
          || next.submissionRound !== current.submissionRound
          || next.items.length !== current.items.length
          || current.items.some(item => String(item.id) !== id
            && next.items.find(row => String(row.id) === String(item.id))?.reviewItemVersion !== item.reviewItemVersion)) {
          stale.value = true;
          throw new Error("服务器已处理请求，但单据又有变化。修改内容已保留，请重新打开单据核对，勿重复修改。");
        }
        if (newGroup && !(next.matterGroups || []).some(group => group.id === newGroup.id)) {
          throw new Error("保存结果缺少新事项分组，请重新打开单据核对");
        }
        const updated = next.items.find(item => String(item.id) === id);
        if (!updated) throw new Error("保存结果缺少费用明细，请保留当前内容后重试");
        const index = items.value.findIndex(item => String(item.id) === id);
        items.value[index] = copy(updated);
        clean.value = new Map(clean.value).set(id, signature(items.value[index]));
        baseline.value = copy(next); attempts.delete(id); saved++;
        acknowledgedClaim = next;
        onSaved(next);
      }
      message.value = `已保存 ${saved} 条费用修改，请重新核对已修改的费用。`;
    } catch (reason) {
      error.value = `已保存 ${saved} 条，仍有 ${changed.value.length} 条未保存。${reason.message || "保存失败，请重试"}`;
    } finally { saving.value = false; progress.value = null; }
  }
  onBeforeUnmount(() => { disposed = true; });
  return { items, dirty, changed, saving, error, message, required, progress, supported, stale,
    categories: categoryOptions, loading, configError, configRequired, loadCategories, recalculate, taxItem, reset, save, groups, addMatterGroup, groupSaveBlocked, financeSaveBlocked, financeSaveError };
}
