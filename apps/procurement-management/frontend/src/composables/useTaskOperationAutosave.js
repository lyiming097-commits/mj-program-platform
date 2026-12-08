import { computed, onScopeDispose, ref, watch } from 'vue';

const values = operation => ({ status: operation.status, note: operation.note || '' });
const changed = operation => operation.status !== operation.saved.status || (operation.note || '') !== operation.saved.note;

// Keep editable values separate from server projections and serialize writes:
// operation versions belong to individual rows, while commands share one lock.
export function useTaskOperationAutosave(props, { saved = () => {}, delay = 800 } = {}) {
  const operations = ref([]);
  const saving = ref('');
  const dirty = computed(() => operations.value.some(operation => changed(operation) || operation.saving));
  const editable = computed(() => Boolean(props.node.capabilities?.canEdit && (props.writable || saving.value)));
  let timer;
  let pending;
  let active = true;

  watch(() => props.node.operations, rows => {
    const previous = new Map(operations.value.map(operation => [operation.operationKey, operation]));
    operations.value = (rows || []).map(row => {
      const draft = previous.get(row.operationKey);
      if (draft && (changed(draft) || draft.saving || Number(draft.version) > Number(row.version || 1))) return draft;
      return { ...row, saved: values(row), saving: false, error: '', conflict: false, savedOnce: (draft?.savedOnce) };
    });
  }, { immediate: true });

  function cancelTimer() { clearTimeout(timer); timer = undefined; }

  function schedule(immediate = false) {
    cancelTimer();
    if (!props.autoSave || props.suspended || !props.writable || !editable.value || pending) return;
    if (immediate) void flush();
    else timer = setTimeout(() => { timer = undefined; void flush(); }, delay);
  }

  function update(operation, immediate = false) {
    if (!editable.value) return;
    // A failed write needs an explicit retry. In particular, never silently
    // rebase a 409 onto a newer version when the user continues typing.
    if (!operation.error) schedule(immediate);
  }

  function flush(operationKey) {
    cancelTimer();
    if (pending) return pending;
    if (!props.command || !props.writable || !editable.value || props.suspended) return Promise.resolve();
    const automatic = props.autoSave;
    pending = (async () => {
      let wrote = false;
      while (active && props.writable && editable.value && !props.suspended) {
        const operation = operations.value.find(row => changed(row) && !row.error && (automatic || row.operationKey === operationKey));
        if (!operation) break;
        const submitted = values(operation);
        operation.saving = true;
        saving.value = operation.operationKey;
        try {
          const response = await props.command('saveExecutionOperation', {
            taskId: props.task.id,
            operationId: operation.operationKey,
            expectedVersion: operation.version || 1,
            ownerUserId: operation.owner?.id || '',
            resultObject: operation.result || null,
            ...submitted,
          }, automatic ? { autoSave: true } : undefined);
          if (!active) return;
          operation.saved = submitted;
          operation.version = response?.version || operation.version;
          operation.savedOnce = true;
          wrote = true;
        } catch (cause) {
          if (!active) return;
          operation.conflict = cause.status === 409;
          operation.error = operation.conflict
            ? '数据已发生变化，修改已保留。请重新加载并核对后再保存。'
            : cause.message || '节点操作保存失败，请重试。';
        } finally {
          operation.saving = false;
          saving.value = '';
        }
      }
      // A successful write stays successful even if the following read fails.
      if (active && wrote) saved();
    })().finally(() => {
      pending = undefined;
      if (active && operations.value.some(operation => changed(operation) && !operation.error)) schedule();
    });
    return pending;
  }

  function retry(operation) {
    if (operation.conflict || !props.writable || saving.value) return;
    operation.error = '';
    return flush(operation.operationKey);
  }

  function discard() {
    cancelTimer();
    for (const operation of operations.value) {
      Object.assign(operation, operation.saved, { error: '', conflict: false });
    }
  }

  function status(operation) {
    if (operation.error) return '保存失败';
    if (operation.saving) return '保存中…';
    if (changed(operation)) return '待保存…';
    return operation.savedOnce ? '已保存' : '';
  }

  watch(() => [props.autoSave, props.suspended, props.writable], () => {
    if (!props.autoSave || props.suspended) cancelTimer();
    else if (dirty.value) schedule();
  });
  onScopeDispose(() => { active = false; cancelTimer(); });
  return { operations, saving, dirty, editable, update, flush, retry, discard, status };
}
