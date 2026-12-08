import { computed, nextTick, ref, watch } from 'vue';

/** A contract is a child of the current task, including any open preparation. */
export function usePurchaseOverlay({ purchase, execution, form, formDirty, covered, requestLeave, route, sourceTask, detailDirty, discardDetail }) {
  const isDirty=()=>Boolean(formDirty.value||detailDirty?.value);
  const contractForm = ref(null);
  // Keep the original list/task trigger across order ↔ contract replacements.
  let opener, openerEntry;
  function rememberOpener(element) {
    opener = element || document.activeElement;
    openerEntry = opener?.getAttribute('data-purchase-entry');
  }
  watch(() => purchase.value?.id, async (id, previousId) => {
    if (id && !previousId && !opener) rememberOpener();
    else if (!id) {
      const previous = opener, entry = openerEntry;
      opener = null; openerEntry = null;
      await nextTick();
      // A refreshed list may have replaced the original button's DOM node.
      const target = previous?.isConnected ? previous : entry
        ? document.querySelector(`[data-purchase-entry="${CSS.escape(entry)}"]`) : null;
      if (target?.isConnected && document.activeElement === document.body) target.focus({ preventScroll: true });
    }
  });
  watch([() => purchase.value?.id, execution], ([id, isExecution]) => {
    if (!id || isExecution) contractForm.value = null;
    else if (contractForm.value?.purchaseId !== id) contractForm.value = { kind: 'purchase', purchaseId: id };
  }, { immediate: true });
  const activeForm = computed(() => form.value || contractForm.value);
  const backgroundSuspended = computed(() => covered.value || Boolean(purchase.value));
  function clearForm() {
    discardDetail?.();
    if(detailDirty)detailDirty.value=false;
    form.value = null;
    formDirty.value = false;
    if (contractForm.value) contractForm.value = { ...contractForm.value };
  }
  function formLeaveOptions(preservePreparation = false) {
    return (purchase.value || preservePreparation || form.value?.preservePreparation)
      ? { dirty: formDirty.value, discard: clearForm } : undefined;
  }
  function openPurchase(id, mode = null) {
    // Task panels forward a single event payload through their existing parents.
    let trigger;
    if (id && typeof id === 'object') { trigger = id.opener; mode = id.view || mode; id = id.id; }
    
    requestLeave(() => {
      if (!purchase.value) rememberOpener(trigger);
      route({ purchase: id, purchaseView: mode }, undefined, false, false);
    }, {
      dirty: Boolean(purchase.value) && isDirty(), discard: clearForm,
    });
  }
  function closePurchase() {
    
    requestLeave(() => route({ purchase: null, purchaseView: null }, undefined, false, false), { dirty: isDirty(), discard: clearForm });
  }
  function navigationGuardOptions(from, to) {
    
    const previous = new URL(from, window.location.origin), next = new URL(to, window.location.origin);
    if (previous.pathname !== next.pathname || previous.hash !== next.hash
      || (previous.searchParams.get('purchase') === next.searchParams.get('purchase')
        && previous.searchParams.get('purchaseView') === next.searchParams.get('purchaseView'))) return;
    for (const key of ['purchase', 'purchaseView', 'purchaseTask']) { previous.searchParams.delete(key); next.searchParams.delete(key); }
    previous.searchParams.sort(); next.searchParams.sort();
    if (previous.search !== next.search) return;
    return { dirty: isDirty(), discard: clearForm, onNavigate: clearForm };
  }
  return { activeForm, contractForm, backgroundSuspended, formLeaveOptions, openPurchase, closePurchase, navigationGuardOptions };
}
