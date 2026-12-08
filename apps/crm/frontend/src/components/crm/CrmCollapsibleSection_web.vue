<script setup>
import { ref, useId } from 'vue';
import { ChevronDown } from '@lucide/vue';

const props = defineProps({
  title: { type: String, required: true },
  itemCount: { type: [Number, String], default: null },
  itemUnit: { type: String, default: '项' },
  inlineCount: { type: Boolean, default: false },
  headingLevel: { type: Number, default: 5 },
  collapsible: { type: Boolean, default: true },
  marker: { type: Boolean, default: false },
  icon: { type: Object, default: null },
  defaultExpanded: { type: Boolean, default: true },
  framed: { type: Boolean, default: false },
});

const expanded = ref(props.defaultExpanded);
const contentId = `crm-collapsible-section-${useId()}`;

function toggle() {
  if (props.collapsible) expanded.value = !expanded.value;
}

function expand() {
  expanded.value = true;
}

function collapse() {
  expanded.value = false;
}

defineExpose({ expand, collapse, toggle });
</script>

<template>
  <section class="crm-collapsible-section" :class="{ 'is-collapsed': collapsible && !expanded, 'is-framed': framed }" :aria-label="title">
    <header class="crm-collapsible-section__header">
      <button
        v-if="collapsible"
        type="button"
        class="crm-collapsible-section__toggle"
        :class="{ 'has-inline-count': inlineCount }"
        :aria-label="`${expanded ? '收起' : '展开'}${title}`"
        :aria-expanded="expanded"
        :aria-controls="contentId"
        @click="toggle"
      >
        <span v-if="marker" class="crm-collapsible-section__marker" aria-hidden="true" />
        <component :is="icon" v-if="icon" class="crm-collapsible-section__leading-icon" aria-hidden="true" />
        <span class="crm-collapsible-section__title" role="heading" :aria-level="headingLevel">{{ title }}</span>
        <span v-if="!expanded && itemCount !== null" class="crm-collapsible-section__count" :class="{ 'is-inline': inlineCount }">{{ inlineCount ? `（${itemCount}${itemUnit}）` : `${itemCount}${itemUnit}` }}</span>
        <ChevronDown class="crm-collapsible-section__icon" :class="{ 'is-expanded': expanded }" aria-hidden="true" />
      </button>
      <div v-else class="crm-collapsible-section__static-title">
        <span v-if="marker" class="crm-collapsible-section__marker" aria-hidden="true" />
        <component :is="icon" v-if="icon" class="crm-collapsible-section__leading-icon" aria-hidden="true" />
        <span class="crm-collapsible-section__title" role="heading" :aria-level="headingLevel">{{ title }}</span>
      </div>
      <div v-if="$slots.actions" class="crm-collapsible-section__actions"><slot name="actions" /></div>
    </header>
    <div :id="contentId" v-show="!collapsible || expanded" class="crm-collapsible-section__content">
      <slot />
    </div>
  </section>
</template>

<style scoped>
.crm-collapsible-section { min-width: 0; }
.crm-collapsible-section.is-framed { border:1px solid var(--mj-border, #e2e8f0); border-radius:8px; background:var(--mj-surface, #fff); padding:10px 12px; }
.crm-collapsible-section__header { display:flex; min-width:0; align-items:center; gap:12px; margin-bottom:10px; }
.crm-collapsible-section.is-collapsed .crm-collapsible-section__header { margin-bottom:0; }
.crm-collapsible-section__toggle,
.crm-collapsible-section__static-title { display:flex; min-width:0; flex:1 1 auto; align-items:center; gap:8px; }
.crm-collapsible-section__toggle { width:100%; margin:-3px -6px; padding:3px 6px; border:0; border-radius:5px; background:transparent; color:inherit; text-align:left; cursor:pointer; transition:background-color 120ms ease; }
.crm-collapsible-section__toggle:hover { background:var(--mj-primary-soft, #eff6ff); }
.crm-collapsible-section__toggle:focus-visible { border-radius:4px; outline:2px solid var(--mj-primary, #2563eb); outline-offset:3px; }
.crm-collapsible-section__marker { flex:0 0 4px; height:14px; border-radius:2px; background:var(--mj-primary, #2563eb); }
.crm-collapsible-section__leading-icon { flex:0 0 auto; width:15px; height:15px; color:var(--mj-muted, #64748b); }
.crm-collapsible-section__title { min-width:0; color:var(--mj-text, #0f172a); font-size:13px; font-weight:600; line-height:20px; }
.crm-collapsible-section__count { margin-left:auto; flex:0 0 auto; color:var(--mj-muted, #64748b); font-size:12px; font-weight:500; line-height:20px; white-space:nowrap; }
.crm-collapsible-section__count.is-inline { margin-left:0; }
.crm-collapsible-section__toggle.has-inline-count .crm-collapsible-section__icon { margin-left:auto; }
.crm-collapsible-section__icon { flex:0 0 auto; width:16px; height:16px; color:var(--mj-muted, #64748b); transition:transform 140ms ease; }
.crm-collapsible-section__icon.is-expanded { transform:rotate(180deg); }
.crm-collapsible-section__actions { display:flex; flex:0 0 auto; align-items:center; gap:8px; }
.crm-collapsible-section__content { min-width:0; }
@media (prefers-reduced-motion: reduce) { .crm-collapsible-section__icon, .crm-collapsible-section__toggle { transition:none; } }
</style>
