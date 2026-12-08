<script setup>
import { ChevronDown } from '@lucide/vue';


defineProps({ label: { type: String, required: true } });

</script>

<template>
  <section class="pm-info-section" :aria-label="label">
    <details  class="pm-preparation-fold" open>
      <summary class="pm-preparation-summary">
        <slot name="heading" />
        <span class="pm-preparation-toggle" aria-hidden="true">
          <span class="pm-preparation-expand">展开</span>
          <span class="pm-preparation-collapse">收起</span>
          <ChevronDown :size="16" />
        </span>
      </summary>
      <slot />
    </details>
    
  </section>
</template>

<style scoped>
.pm-preparation-summary { display: flex; align-items: center; justify-content: space-between; gap: 12px; min-height: 32px; border-radius: 4px; cursor: pointer; list-style: none; }
.pm-preparation-summary::-webkit-details-marker { display: none; }
.pm-preparation-summary::marker { content: ''; }
.pm-preparation-summary:focus-visible { outline: 2px solid var(--mj-primary); outline-offset: 3px; }
.pm-preparation-summary > :first-child { flex: 1; min-width: 0; }
.pm-preparation-summary :deep(h3) { margin: 0; overflow-wrap: anywhere; }
.pm-preparation-summary:hover .pm-preparation-toggle { color: var(--mj-primary); }
.pm-preparation-toggle { display: flex; align-items: center; flex: none; gap: 4px; color: var(--mj-muted); font-size: 12px; white-space: nowrap; }
.pm-preparation-collapse { display: none; }
.pm-preparation-fold[open] > .pm-preparation-summary { margin-bottom: 8px; }
.pm-preparation-fold[open] > .pm-preparation-summary .pm-preparation-collapse { display: inline; }
.pm-preparation-fold[open] > .pm-preparation-summary .pm-preparation-expand { display: none; }
.pm-preparation-fold:not([open]) > .pm-preparation-summary svg { transform: rotate(-90deg); }
.pm-preparation-fold > :deep(p) { line-height: 1.7; }
</style>
