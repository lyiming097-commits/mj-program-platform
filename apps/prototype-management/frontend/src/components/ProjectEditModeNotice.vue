<script setup>
import { nextTick, onBeforeUnmount, ref, watch } from 'vue';
import ProjectActionDialog from '../school/ProjectActionDialog.vue';
const props = defineProps({ scopeKey: String, suspended: Boolean });
const emit = defineEmits(['open-change']);
const open = ref(false);
let resolveRequest, returnTarget, requestScope, disposed = false;
function request(trigger = document.activeElement) {
  if (disposed || props.suspended || resolveRequest) return Promise.resolve(false);
  returnTarget = trigger;
  requestScope = props.scopeKey;
  open.value = true;
  return new Promise(resolve => { resolveRequest = resolve; });
}
async function settle(accepted = false) {
  if (!resolveRequest) return;
  const resolve = resolveRequest, target = returnTarget, scope = requestScope;
  resolveRequest = null; returnTarget = null;
  open.value = false;
  // The underlay becomes inert before the dialog mounts; remember its trigger ourselves.
  // Finish the dialog's own focus return before focusing the trigger or editing input.
  await nextTick(); await nextTick();
  if (!accepted && !disposed && !props.suspended && scope === props.scopeKey && target?.isConnected && !target.closest('[inert]')) target.focus({ preventScroll: true });
  resolve(accepted);
}
watch(open, value => emit('open-change', value), { flush: 'sync' });
watch(() => props.scopeKey, () => { void settle(false); });
watch(() => props.suspended, value => { if (value) void settle(false); });
onBeforeUnmount(() => { disposed = true; resolveRequest?.(false); resolveRequest = null; emit('open-change', false); });
defineExpose({ request, cancel: () => settle(false) });
</script>
<template>
  <ProjectActionDialog :open="open" title="进入编辑模式" confirm-text="进入编辑模式" confirm-tone="primary" :suspended="suspended"
    message="选择正式版本、空白原型或已有修改方案。Codex 会在独立工作目录中修改原型，校验通过后自动保存到修改方案。"
    @cancel="settle(false)" @confirm="settle(true)"/>
</template>
