<script setup>
import { nextTick, onBeforeUnmount, ref, watch } from 'vue';
import { backdropDismiss as vBackdropDismiss } from '@platform-ui/backdrop-dismiss.js';

const props = defineProps({ open: Boolean });
const emit = defineEmits(['cancel', 'confirm']);
const panel = ref(null);
const cancelButton = ref(null);
let previousFocus;
function handleKeydown(event) {
  if (event.key === 'Escape') {
    event.preventDefault(); event.stopImmediatePropagation(); emit('cancel');
  } else if (event.key === 'Tab') {
    const controls = [...panel.value.querySelectorAll('button')];
    const first = controls[0], last = controls.at(-1), active = document.activeElement;
    if (event.shiftKey && (active === first || !panel.value.contains(active))) {
      event.preventDefault(); last.focus();
    } else if (!event.shiftKey && (active === last || !panel.value.contains(active))) {
      event.preventDefault(); first.focus();
    }
  }
}
watch(() => props.open, async open => {
  if (open) {
    previousFocus = document.activeElement;
    window.addEventListener('keydown', handleKeydown, true);
    await nextTick(); cancelButton.value?.focus();
  } else {
    window.removeEventListener('keydown', handleKeydown, true);
    await nextTick(); if (previousFocus?.isConnected) previousFocus.focus();
  }
});
onBeforeUnmount(() => window.removeEventListener('keydown', handleKeydown, true));
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="fixed inset-0 z-[220] flex items-center justify-center bg-slate-950/40 p-4" v-backdrop-dismiss="() => emit('cancel')">
      <section ref="panel" role="alertdialog" aria-modal="true" aria-labelledby="qa-discard-title" aria-describedby="qa-discard-message" class="w-[360px] max-w-full rounded-md border border-slate-200 bg-white shadow-xl" @click.stop>
        <div class="border-b border-slate-100 px-4 py-4">
          <h2 id="qa-discard-title" class="text-base font-semibold text-slate-900">是否放弃修改</h2>
          <p id="qa-discard-message" class="mt-1 text-sm leading-6 text-slate-500">修改尚未保存，离开后本次修改不会保留。</p>
        </div>
        <div class="flex justify-end gap-2 px-4 py-3">
          <button ref="cancelButton" type="button" class="h-8 rounded-md bg-blue-600 px-3 text-sm font-medium text-white hover:bg-blue-700" @click="emit('cancel')">继续编辑</button>
          <button type="button" class="h-8 rounded-md bg-red-600 px-3 text-sm font-medium text-white hover:bg-red-700" @click="emit('confirm')">确认放弃</button>
        </div>
      </section>
    </div>
  </Teleport>
</template>
