import { computed, nextTick, onScopeDispose, ref, watch } from 'vue';
import { formDraft } from '../domain/form-drafts.js';

const copy = value => value === undefined ? undefined : JSON.parse(JSON.stringify(value));
const signature = value => JSON.stringify(value);

/** One draft, one serial writer. Server responses never replace newer edits. */
export function useContractAutosave({ props, draft, snapshot, saving, enabled, reportError, allowSchedule = () => true, delay = 800 }) {
  const failure = ref(null);
  const savedOnce = ref(false);
  const dirty = computed(() => signature(draft.value) !== snapshot.value);
  let timer, pending;
  let revision = 0, active = true;

  function cancel() { clearTimeout(timer); timer = undefined; }
  function schedule() {
    cancel();
    if (!active || !enabled() || !allowSchedule() || props.suspended || !dirty.value || pending || failure.value) return;
    timer = setTimeout(() => { void flush().catch(() => {}); }, delay);
  }

  function acceptSaved(purchaseId, submitted = copy(draft.value)) {
    const saved = formDraft({ kind: 'purchase', purchaseId }, props.state);
    if (!saved?.id) throw new Error('合同已保存，请重新加载并核对保存结果。');
    const current = draft.value, merged = copy(saved);
    for (const key of Object.keys(current)) {
      if (!['id', 'server', 'expectedVersion', 'generated'].includes(key)
        && signature(current[key]) !== signature(submitted[key])) merged[key] = copy(current[key]);
    }
    snapshot.value = signature(saved);
    draft.value = merged;
    savedOnce.value = true;
  }

  function flush({ retry = false } = {}) {
    cancel();
    if (pending) return pending.then(() => flush({ retry }));
    if (!dirty.value) return Promise.resolve();
    if (failure.value?.status === 409 || failure.value && !retry) return Promise.reject(failure.value);
    if (!enabled() || props.suspended) return Promise.reject(new Error('当前无法保存合同，修改已保留，请稍后重试。'));
    failure.value = null;
    saving.value = true;
    const request = revision;
    pending = (async () => {
      while (active && request === revision && dirty.value && enabled() && !props.suspended) {
        const submitted = copy(draft.value);
        try {
          const command = submitted.server ? 'savePurchaseContract' : 'savePurchase';
          const result = await props.command(command, submitted, { autoSave: true });
          if (!active || request !== revision) return;
          acceptSaved(result.purchaseId, submitted);
          await nextTick();
        } catch (cause) {
          if (!active || request !== revision) return;
          failure.value = cause.status === 409
            ? Object.assign(new Error('合同已被其他人修改，输入已保留。请重新加载并核对后再编辑。'), { status: 409, fields: cause.fields })
            : cause;
          reportError(failure.value);
          throw failure.value;
        }
      }
    })().finally(() => {
      pending = undefined;
      saving.value = false;
      schedule();
    });
    return pending;
  }

  watch(() => props.form, () => { revision++; cancel(); failure.value = null; savedOnce.value = false; }, { flush: 'sync' });
  watch(draft, () => {
    if (!pending && failure.value?.status !== 409) failure.value = null;
    schedule();
  }, { deep: true });
  watch(() => [enabled(), props.suspended, allowSchedule()], schedule);
  onScopeDispose(() => { active = false; revision++; cancel(); });

  const status = computed(() => saving.value ? '自动保存中…' : failure.value?.status === 409 ? '版本冲突，请重新加载核对' : failure.value ? '自动保存失败'
    : dirty.value ? '待自动保存…' : savedOnce.value || draft.value?.id ? '所有修改已保存' : '修改后自动保存');
  return { saving, failure, dirty, status, flush, acceptSaved };
}
