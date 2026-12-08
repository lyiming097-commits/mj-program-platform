import { computed, onBeforeUnmount, reactive, ref, watch } from "vue";

const delay = 600;
const raw = value => value == null ? "" : String(value);
export function useBomPriceSelection(context, enabled) {
  const rows = reactive(new Map());
  const selecting = ref(false);
  const writing = ref(false);
  let timer;
  let pending;
  let disposed = false;
  const changed = row => row.value !== row.saved || row.invalid;
  const dirty = computed(() => enabled.value && ([...rows.values()].some(changed) || writing.value));
  const selected = product => Boolean(context.priceModificationState(product)?.reviewReady);
  const editable = product => context.priceModificationProductCanEdit(product)
    && context.priceWorkflowSettings.value.canOperate?.modification === true
    && context.productFieldEditable("priceInfo.bomPrice", product.productDomain);
  const snapshot = product => ({ ...context.priceModificationState(product), productId: product.id, productRevision: product.revision });
  const persisted = product => raw(context.priceModificationProduct(product).priceInfo?.bomPrice);
  function rowFor(product) {
    const key = String(product.id);
    if (!rows.has(key)) rows.set(key, { product, item: snapshot(product), value: persisted(product), saved: persisted(product), invalid: false, error: "", status: "" });
    const row = rows.get(key);
    // A clean row follows refreshed catalog prices; failed or unsaved input keeps its original revision.
    if (!changed(row) && !row.error) Object.assign(row, { product, item: snapshot(product), value: persisted(product), saved: persisted(product) });
    return row;
  }
  const rowState = product => rows.get(String(product.id));
  const error = product => rowState(product)?.error || (selected(product) && context.priceModificationState(product)?.sourceChanged ? "正式价格已变化，请核对最新价格后保存。" : "");
  const value = product => {
    const row = rowState(product);
    return row && (changed(row) || row.error) ? row.value : persisted(product);
  };
  const stopTimer = () => { clearTimeout(timer); timer = null; };
  function schedule() {
    stopTimer();
    if (!enabled.value || disposed || pending || selecting.value || context.priceRemarkDirty.value || context.priceModificationInlineSaving.value || context.confirmDialog.open) return;
    if ([...rows.values()].some(row => changed(row) && !row.error)) timer = setTimeout(() => flush(), delay);
  }
  function input(product, event) {
    if (!selected(product) || !editable(product) || selecting.value) return;
    const row = rowFor(product);
    row.value = event.target.value;
    row.invalid = event.target.validity.badInput;
    row.error = ""; row.status = "";
    schedule();
  }
  function valid(row) {
    if (row.invalid || (row.value !== "" && (!Number.isFinite(Number(row.value)) || Math.abs(Number(row.value)) > 999999999999.99 || Number(row.value) !== Number(Number(row.value).toFixed(2))))) {
      row.error = "请输入有效的BOM价格，最多保留两位小数。";
      return false;
    }
    return true;
  }
  async function saveRow(row, confirmSourceChange = false) {
    if (!valid(row)) return false;
    if (row.item.sourceChanged && !confirmSourceChange) {
      row.error = "正式价格已变化，请核对最新价格后保存。";
      return false;
    }
    const sent = row.value;
    row.status = "正在保存…";
    writing.value = true;
    try {
      const result = await context.saveBomConfirmationPrice(row.item, sent, { confirmSourceChange });
      row.item = { ...row.item, ...result };
      row.saved = sent === "" ? "" : raw(Number(sent));
      if (row.value === sent) row.value = row.saved;
      row.error = "";
      row.status = context.priceModificationPreviewEnabled ? "预览：已自动保存" : "已自动保存";
      return true;
    } catch (cause) {
      row.error = context.formatApiError(cause);
      row.status = "";
      return false;
    } finally { writing.value = false; }
  }
  async function flush() {
    stopTimer();
    if (pending) return pending;
    if (context.confirmDialog.open || context.priceRemarkDirty.value || context.priceModificationInlineSaving.value) return false;
    pending = (async () => {
      let success = true;
      while (!disposed) {
        const next = [...rows.values()].find(row => changed(row) && !row.error);
        if (!next) break;
        if (!await saveRow(next)) success = false;
      }
      return success && ![...rows.values()].some(changed);
    })();
    try { return await pending; }
    finally { pending = null; }
  }
  async function toggle(product, event) {
    const checked = event.target.checked;
    event.target.checked = selected(product);
    if (selecting.value || context.priceModificationInlineSaving.value || !editable(product)) return;
    if (context.priceRemarkDirty.value) return context.requestNavigationWithDiscard(() => toggle(product, { target: { checked } }));
    selecting.value = true;
    try {
      if (!await flush()) return;
      const row = rowFor(product);
      row.error = "";
      await context.selectPriceReviewRow(snapshot(product), "modification", checked ? "include" : "exclude", { silent: true });
      rows.delete(String(product.id));
      if (!checked && context.priceWorkflowSubmittedStage.value === "modification") await context.loadProductListData(true);
    } catch (cause) { rowFor(product).error = context.formatApiError(cause); }
    finally { selecting.value = false; schedule(); }
  }
  async function reload(product) {
    if (context.priceModificationInlineSaving.value || selecting.value) return;
    selecting.value = true;
    const row = rowFor(product);
    try {
      if (!await context.loadProductListData(true)) throw new Error("重新加载失败，输入已保留。");
      const latest = context.pagedProducts.value.find(item => String(item.id) === String(product.id));
      if (!latest) throw new Error("产品已不在当前列表，请刷新核对。");
      row.product = latest; row.item = snapshot(latest); row.saved = persisted(latest);
      row.error = `最新已保存BOM价格：${row.saved || '空'}。请核对后重试保存。`;
    } catch (cause) { row.error = context.formatApiError(cause); }
    finally { selecting.value = false; }
  }
  async function retry(product) {
    if (context.priceModificationInlineSaving.value || selecting.value || !editable(product)) return;
    const row = rowFor(product);
    if (!selected(product)) { row.error = "请重新加载后再勾选。"; return; }
    if (row.item.sourceChanged) {
      const prices = { ...row.item.priceInfo, bomPrice: row.value };
      const details = Object.entries(prices).map(([key, proposed]) => `${context.productFieldLabel(`priceInfo.${key}`)}：正式 ${row.product.priceInfo?.[key] ?? '空'}，修改后 ${proposed === '' ? '空' : proposed}`).join('；');
      context.askConfirm({ title: "确认已核对最新价格", message: `${details}。确认后保存BOM价格并保留其他已保存草稿。`, confirmText: "确认核对并保存", cancelText: "继续核对", tone: "primary", manageFocus: true,
        action: async () => { row.error = ""; await saveRow(row, true); schedule(); } });
      return;
    }
    row.error = "";
    await flush();
  }
  function discard() { stopTimer(); rows.clear(); }
  function remarksSaved(item, previousRevision) {
    const row = rows.get(String(item.productId));
    // A local remark save changes the same draft revision without changing its BOM price.
    if (row && row.item.revision === previousRevision) row.item = { ...row.item, ...item };
    schedule();
  }
  function restore(product) {
    if (context.priceModificationInlineSaving.value || selecting.value) return;
    context.askConfirm({ title: "是否放弃修改", message: "放弃本行尚未保存的BOM价格修改，保留已保存价格和提交勾选。", confirmText: "确认放弃", cancelText: "继续编辑", tone: "danger", manageFocus: true,
      action: () => rows.delete(String(product.id)) });
  }
  watch(dirty, state => context.setBomPriceGuard(state, discard, flush), { immediate: true, flush: "sync" });
  watch(() => context.priceModificationInlineSaving.value, saving => { if (!saving) schedule(); });
  watch(() => context.priceRemarkDirty.value, dirty => { if (!dirty) schedule(); });
  watch(enabled, active => { if (!active) discard(); });
  watch(() => context.confirmDialog.open, open => { if (open) stopTimer(); else schedule(); });
  onBeforeUnmount(() => { disposed = true; stopTimer(); context.setBomPriceGuard(false); });
  return { dirty, selecting, writing, selected, editable, rowState, error, value, input, flush, toggle, reload, retry, restore, remarksSaved };
}
