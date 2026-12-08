<script setup>
import { ref, useId } from 'vue';
import { ChevronDown } from '@lucide/vue';

const props = defineProps({
  title: { type: String, required: true },
  showHeading: { type: Boolean, default: true },
  description: { type: String, default: '' },
  collapsible: { type: Boolean, default: false },
  initialExpanded: { type: Boolean, default: true },
  itemCount: { type: [Number, String], default: null },
  itemUnit: { type: String, default: '项' },
});

const expanded = ref(props.initialExpanded);
const emit = defineEmits(['expanded-change']);
const contentId = `worklog-detail-section-${useId()}`;
function setExpanded(value) {
  if (expanded.value === value) return;
  expanded.value = value;
  emit('expanded-change', value);
}
function toggle() { setExpanded(!expanded.value); }
defineExpose({ expand: () => setExpanded(true) });
</script>

<template>
  <section class="worklog-detail-section" :class="{ 'is-collapsed': collapsible && !expanded }" :aria-label="title">
    <header v-if="showHeading || collapsible || $slots.actions || description" class="worklog-detail-section-head">
      <button v-if="collapsible" type="button" class="worklog-detail-section-toggle" :aria-label="`${expanded ? '收起' : '展开'}${title}`" :aria-expanded="expanded" :aria-controls="contentId" @click="toggle">
        <span class="worklog-detail-section-marker" aria-hidden="true" />
        <span class="worklog-detail-section-heading" role="heading" aria-level="4">{{ title }}</span>
        <span v-if="!expanded && itemCount !== null" class="worklog-detail-section-count">{{ itemCount }}{{ itemUnit }}</span>
        <ChevronDown class="worklog-detail-section-chevron" :class="{ 'is-expanded': expanded }" aria-hidden="true" />
      </button>
      <div v-else-if="showHeading" class="worklog-detail-section-title">
        <span class="worklog-detail-section-marker" aria-hidden="true" />
        <h4>{{ title }}</h4>
      </div>
      <div v-if="$slots.actions" class="worklog-detail-section-actions"><slot name="actions" /></div>
      <p v-if="description" class="worklog-detail-section-description">{{ description }}</p>
    </header>
    <div v-show="!collapsible || expanded" :id="contentId" class="worklog-detail-section-content"><slot /></div>
    <footer v-if="$slots.footer && (!collapsible || expanded)" class="worklog-detail-section-foot"><slot name="footer" /></footer>
  </section>
</template>

<style scoped>
/* Match the information groups in starter-app's ExampleDetailDrawer. */
.worklog-detail-section { 
  --worklog-section-padding: 20px;
  --worklog-section-gap: 12px;
  --worklog-section-heading-gap: 20px;
  --worklog-section-radius: 8px;
  --worklog-field-label-size: 12px;
  --worklog-field-text-size: 13px;
  --worklog-field-line-height: 20px;
  --worklog-field-max-height: 116px;
  min-width: 0;
  padding: var(--worklog-section-padding);
  border: 1px solid var(--mj-border, #e2e8f0);
  border-radius: var(--worklog-section-radius);
  background: var(--mj-surface, #fff);
  box-shadow: 0 1px 2px rgb(0 0 0 / .05);
  color: var(--mj-body, #475569);
  font-size: 12px;
}
.worklog-detail-section-head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--worklog-section-gap); margin-bottom: var(--worklog-section-heading-gap); }
.worklog-detail-section.is-collapsed .worklog-detail-section-head { margin-bottom:0; }
.worklog-detail-section-title { display: flex; flex: 0 0 auto; align-items: center; gap: 8px; min-width: max-content; }
.worklog-detail-section-marker { flex: 0 0 4px; height: 14px; border-radius: 2px; background: var(--mj-primary, #2563eb); }
.worklog-detail-section-title h4 { flex: none; margin: 0; color: var(--mj-text, #0f172a); font-size: 13px; font-weight: 600; line-height: 20px; white-space: nowrap; overflow-wrap: normal; }
.worklog-detail-section-toggle { display:flex; min-width:0; flex:1 1 auto; align-items:center; gap:8px; padding:0; border:0; background:transparent; color:inherit; text-align:left; cursor:pointer; }
.worklog-detail-section-toggle:focus-visible { border-radius:4px; outline:2px solid var(--mj-primary, #2563eb); outline-offset:3px; }
.worklog-detail-section-heading { min-width:0; color:var(--mj-text, #0f172a); font-size:13px; font-weight:600; line-height:20px; white-space:nowrap; }
.worklog-detail-section-count { margin-left:auto; flex:0 0 auto; color:var(--mj-muted, #64748b); font-size:12px; font-weight:500; line-height:20px; white-space:nowrap; }
.worklog-detail-section-chevron { flex:0 0 auto; width:16px; height:16px; color:var(--mj-muted, #64748b); transition:transform 140ms ease; }
.worklog-detail-section-chevron.is-expanded { transform:rotate(180deg); }
.worklog-detail-section-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.worklog-detail-section-description { flex: 1 0 100%; margin: 0; color: var(--mj-muted, #64748b); font-size: 12px; line-height: 20px; }
.worklog-detail-section-content { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--worklog-section-gap); min-width: 0; }
.worklog-detail-section-foot { margin-top: var(--worklog-section-gap); padding-top: var(--worklog-section-gap); border-top: 1px solid var(--mj-border, #e2e8f0); }
/* Registration and company rating share the same desktop form metrics. */
.worklog-detail-section :deep(.worklog-subheading),
.worklog-detail-section :deep(.worklog-portrait-heading h5),
.worklog-detail-section :deep(.worklog-profile-group-heading) { color:var(--mj-text, #0f172a); font-size:13px; font-weight:600; line-height:20px; }
.worklog-detail-section :deep(.worklog-field) { gap:6px; }
.worklog-detail-section :deep(.worklog-field > span),
.worklog-detail-section :deep(.worklog-field-label),
.worklog-detail-section :deep(.worklog-contact-heading h5) {
  color:var(--mj-text, #0f172a); font-size:var(--worklog-field-label-size); font-weight:500; line-height:var(--worklog-field-line-height);
}
.worklog-detail-section :deep(:is(input, select, textarea).worklog-input),
.worklog-detail-section :deep(input:not(:where([type=checkbox], [type=radio], [type=file]))),
.worklog-detail-section :deep(select),
.worklog-detail-section :deep(textarea:not(.worklog-compact-text-input)) {
  box-sizing:border-box; width:100%; min-width:0; min-height:var(--mj-control-height, 36px);
  border:1px solid var(--mj-border, #e2e8f0); border-radius:var(--mj-control-radius, 8px);
  padding:7px 10px; background:var(--mj-surface, #fff); color:var(--mj-text, #0f172a);
  font-family:inherit; font-size:var(--worklog-field-text-size); font-weight:400; line-height:var(--worklog-field-line-height);
}
.worklog-detail-section :deep(input:not(:where([type=checkbox], [type=radio], [type=file]))),
.worklog-detail-section :deep(select) { height:var(--mj-control-height, 36px); padding-top:0; padding-bottom:0; }
.worklog-detail-section :deep(textarea:not(.worklog-compact-text-input)) { display:block; max-height:var(--worklog-field-max-height); field-sizing:content; resize:vertical; overflow:auto; white-space:pre-wrap; }
.worklog-detail-section :deep(input:disabled),
.worklog-detail-section :deep(input[readonly]),
.worklog-detail-section :deep(select:disabled),
.worklog-detail-section :deep(textarea:not(.worklog-compact-text-input):disabled) { background:var(--mj-surface-soft, #f8fafc); color:var(--mj-body, #475569); }
.worklog-detail-section :deep(input:focus-visible),
.worklog-detail-section :deep(select:focus-visible),
.worklog-detail-section :deep(textarea:not(.worklog-compact-text-input):focus-visible) { border-color:#60a5fa; outline:2px solid var(--mj-primary-soft, #eff6ff); outline-offset:1px; }
.worklog-detail-section :deep(thead th) {
  height:36px; padding:6px 8px; background:var(--mj-surface-soft, #f8fafc); color:var(--mj-text, #0f172a);
  font-size:12px; font-weight:600; line-height:18px; text-align:center; vertical-align:middle;
}
.worklog-detail-section :deep(tbody td),
.worklog-detail-section :deep(tbody th) { font-size:12px; line-height:20px; vertical-align:middle; }
.worklog-detail-section :deep(table:not(.worklog-compact-table) > tbody > tr:not(.is-visited):nth-child(even) > td) { background:var(--mj-surface-soft, #f8fafc); }
.worklog-detail-section :deep(table:not(.worklog-compact-table) > tbody > tr:not(.is-visited):hover > td) { background:var(--mj-primary-soft, #eff6ff); }
@media (prefers-reduced-motion: reduce) { .worklog-detail-section-chevron { transition:none; } }
</style>
