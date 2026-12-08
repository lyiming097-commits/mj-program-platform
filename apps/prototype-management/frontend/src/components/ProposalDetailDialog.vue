<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import { backdropDismiss as vBackdropDismiss } from '@platform-ui/backdrop-dismiss.js';
import { useModalFocus } from '@/composables/useModalFocus.js';
import '../proposal-detail-dialog.css';

const props = defineProps({
  open: Boolean,
  centered: Boolean,
  labelledBy: String,
  suspended: Boolean,
  closeOnEscape: { type: Boolean, default: true },
  closeOnBackdrop: { type: Boolean, default: true },
});
const emit = defineEmits(['close']);
const panel = ref(null);
const active = computed(() => props.open);
function close() { if (props.open && !props.suspended) emit('close'); }
useModalFocus(active, panel, { onEscape: () => { if (props.closeOnEscape) close(); } });
function syncScrollLock() {
  document.body.classList.toggle('proposal-detail-dialog-open', Boolean(document.querySelector('[data-proposal-detail-dialog]')));
}
watch(active, () => nextTick(syncScrollLock), { immediate: true, flush: 'post' });
onBeforeUnmount(() => nextTick(syncScrollLock));
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="proposal-detail-backdrop" data-proposal-detail-dialog v-backdrop-dismiss="() => { if (closeOnBackdrop) close(); }" :inert="suspended || undefined" :aria-hidden="suspended ? 'true' : undefined">
      <section ref="panel" class="proposal-detail-dialog" role="dialog" aria-modal="true" :aria-labelledby="labelledBy" tabindex="-1"><slot/></section>
    </div>
  </Teleport>
</template>
