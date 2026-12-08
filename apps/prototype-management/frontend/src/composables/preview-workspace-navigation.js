import { computed, onBeforeUnmount, shallowRef } from 'vue';

export function usePreviewWorkspaceNavigation({ blocked, canEnterEdit, dismissComment, confirmEditing, beforeViewChange }) {
  const view = shallowRef({ tab: 'preview', editing: false });
  const tab = computed(() => view.value.tab);
  const editing = computed(() => view.value.editing);
  const editVisible = computed(() => editing.value && tab.value === 'preview');
  let transition;
  let disposed = false;

  async function navigate({ tab: nextTab = tab.value, editing: nextEditing = editing.value, trigger, signal }) {
    const entering = nextEditing && !editing.value;
    const unavailable = () => signal?.aborted || blocked() || (entering && !canEnterEdit());
    if (disposed || transition || unavailable()) return false;
    if (tab.value === nextTab && editing.value === nextEditing) return true;

    const target = { tab: nextTab, editing: nextEditing };
    transition = target;
    const valid = () => transition === target && !unavailable();
    try {
      if (!await dismissComment() || !valid()) return false;
      if (entering && (!await confirmEditing(trigger) || !valid())) return false;
      beforeViewChange(editing.value !== nextEditing);
      view.value = target;
      return true;
    } finally {
      if (transition === target) transition = undefined;
    }
  }

  function reset() {
    transition = undefined;
    view.value = { tab: 'preview', editing: false };
  }

  onBeforeUnmount(() => { disposed = true; transition = undefined; });
  return { tab, editing, editVisible, navigate, reset };
}
