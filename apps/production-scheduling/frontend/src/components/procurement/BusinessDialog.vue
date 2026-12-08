<script setup>
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';

import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, inject, nextTick, ref, useId, watch } from "vue";
import { X } from "@lucide/vue";
import { useModalFocus } from "../../composables/useModalFocus.js";
import { procurementTaskPresentationKey } from "../../composables/procurement-presentation.js";
const taskPresentation = inject(procurementTaskPresentationKey, false);
const props = defineProps({
  open: Boolean,
  title: String,
  subtitle: String,
  suspended: Boolean,
  wide: Boolean,
  panelClass: String,
  busy: Boolean,
  validation: Object,
});
const emit = defineEmits(["close"]);
const backdrop = ref(null),
  panel = ref(null),
  id = useId();
const active = computed(() => props.open && !props.suspended);
function raiseAboveOpenOverlays() {
  const current = backdrop.value;
  if (!props.open || !current) return;
  const ownLayer = Number.parseInt(getComputedStyle(current).zIndex, 10) || 0;
  // Desktop execution drawers can share the dialog layer above preparation forms.
  const overlaySelector = window.matchMedia('(min-width: 768px)').matches
    ? '.pm-dialog-backdrop, .platform-detail-drawer-root'
    : '.pm-dialog-backdrop';
  const highestLayer = [...document.querySelectorAll(overlaySelector)]
    .filter(element => element !== current && element.getClientRects().length)
    .reduce((highest, element) => Math.max(highest, Number.parseInt(getComputedStyle(element).zIndex, 10) || 0), 0);
  if (highestLayer >= ownLayer) current.style.zIndex = String(highestLayer + 1);
  else current.style.removeProperty('z-index');
}
watch(() => props.open, async open => {
  if (!open) {
    backdrop.value?.style.removeProperty('z-index');
    return;
  }
  await nextTick();
  raiseAboveOpenOverlays();
}, { flush: 'post', immediate: true });
function close() {
  if (active.value && !props.busy) emit("close");
}
useModalFocus(active, panel, { onEscape: close });
</script>
<template>
  <Teleport to="body"
    ><div
      v-if="open"
      ref="backdrop"
      class="pm-dialog-backdrop"
      v-backdrop-dismiss="close"
      :inert="suspended ? true : undefined"
      :aria-hidden="suspended ? 'true' : undefined"
    >
      <section
        v-form-validation="{ identity: title, ...validation }"
        ref="panel"
        class="pm-dialog"
        :class="[panelClass, { 'pm-dialog-wide': wide, 'pm-task-dialog': taskPresentation }]"
        role="dialog"
        aria-modal="true"
        :aria-labelledby="`${id}-title`"
        tabindex="-1"
      >
        <header class="pm-dialog-header">
          <div>
            <div v-if="$slots['title-extra']" class="pm-dialog-title-row">
              <h2 :id="`${id}-title`">{{ title }}</h2>
              <slot name="title-extra" />
            </div>
            <h2 v-else :id="`${id}-title`">{{ title }}</h2>
            <p v-if="subtitle">{{ subtitle }}</p>
          </div>
          <ProcurementDisabledHint :disabled="busy" reason="正在办理操作，请稍候再试。"><button
            type="button"
            class="pm-icon-button"
            aria-label="关闭窗口"
            :disabled="busy"
            @click="close"
          >
            <X :size="18" />
          </button></ProcurementDisabledHint>
        </header>
        <slot />
      </section></div
  ></Teleport>
</template>
