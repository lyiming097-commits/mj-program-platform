<script setup>
import { ChevronRight } from "@lucide/vue";

defineProps({
  title: { type: String, required: true },
  bodyId: { type: String, required: true },
  description: { type: String, default: "" },
  open: Boolean,
});
const emit = defineEmits(["update:open"]);
</script>

<template>
  <section class="wm-panel wm-overview-section" :aria-label="title" :aria-describedby="description ? `${bodyId}-description` : undefined">
    <div class="wm-panel-header wm-overview-section-header">
      <h2>
        <button
          type="button"
          class="wm-overview-section-toggle"
          :aria-label="`${open ? '收起' : '展开'}${title}`"
          :aria-expanded="open"
          :aria-controls="bodyId"
          @click="emit('update:open', !open)"
        >
          <ChevronRight class="h-4 w-4" :class="{ expanded: open }" />
          <span>{{ title }}</span>
          <small aria-hidden="true">{{ open ? "收起" : "展开" }}</small>
        </button>
      </h2>
      <p v-if="description" :id="`${bodyId}-description`">{{ description }}</p>
      <slot name="actions" />
    </div>
    <div v-show="open" :id="bodyId" class="wm-overview-section-body">
      <slot />
    </div>
  </section>
</template>

<style scoped>
.wm-overview-section { min-width: 0; }
.wm-overview-section-header { min-height: 0; flex-wrap: wrap; justify-content: flex-start; gap: 7px; padding: 7px 12px; }
.wm-overview-section-header h2 { min-width: 0; }
.wm-overview-section-header p { flex: 1 1 260px; min-width: 0; margin: 0; overflow-wrap: anywhere; }
.wm-overview-section-toggle {
  display: flex;
  width: 100%;
  min-width: 0;
  align-items: center;
  gap: 7px;
  border: 0;
  background: transparent;
  color: inherit;
  padding: 3px 0;
  text-align: left;
  font: inherit;
  cursor: pointer;
}
.wm-overview-section-toggle svg { flex-shrink: 0; color: var(--mj-muted); }
.wm-overview-section-toggle svg.expanded { transform: rotate(90deg); }
.wm-overview-section-toggle small { color: var(--mj-muted); font-size: 12px; font-weight: 400; }
.wm-overview-section-toggle:focus-visible { outline-offset: -2px; }
.wm-overview-section-body { min-width: 0; }
</style>
