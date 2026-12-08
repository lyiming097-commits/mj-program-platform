<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { ref, useId } from "vue";
import { X } from "@lucide/vue";

import { useDialogFocus } from "@/composables/useDialogFocus";

const props = defineProps({
  title: { type: String, required: true },
  wide: Boolean,
  drawer: Boolean,
  elevated: Boolean,
  busy: Boolean,
  suspended: Boolean,
  role: { type: String, default: 'dialog' },
  fallbackFocusSelector: { type: String, default: '' },
});
const emit = defineEmits(["close", "confirm"]);

const titleId = `production-order-modal-title-${useId()}`;
const dialogRef = ref(null);

function requestClose() {
  if (props.busy || props.suspended) return;
  emit("close");
}

const { handleKeydown } = useDialogFocus(dialogRef, {
  initialSelector: "[autofocus]",
  onEscape: requestClose,
  fallbackFocusSelector: () => props.fallbackFocusSelector,
  lockScroll: true,
});
</script>

<template>
  <Teleport to="body">
    <div class="modal-backdrop fixed" :class="{ 'has-drawer': drawer, 'is-elevated': elevated }" v-backdrop-dismiss="requestClose">
      <section
        ref="dialogRef"
        class="modal-dialog"
        :class="{ 'is-wide': wide, 'is-drawer': drawer }"
        :inert="suspended || undefined"
        :role="role"
        aria-modal="true"
        :aria-labelledby="titleId"
        :aria-busy="busy || undefined"
        tabindex="-1"
        @keydown="handleKeydown"
      >
        <header class="modal-header">
          <h2 :id="titleId">{{ title }}</h2>
          <button
            class="icon-button"
            type="button"
            :title="busy ? '处理中，请稍候' : '关闭'"
            :aria-label="busy ? '处理中，请稍候' : '关闭'"
            :disabled="busy"
            @click="requestClose"
          ><X /></button>
        </header>
        <div class="modal-body"><slot /></div>
        <footer v-if="$slots.footer" class="modal-footer"><slot name="footer" /></footer>
      </section>
    </div>
  </Teleport>
</template>
