<script setup>
// An inline region inside the preview's existing modal, without another trap.
defineProps({ open: { type: Boolean, default: true }, suspended: Boolean, labelledBy: String, closeOnEscape: Boolean, closeOnBackdrop: Boolean, centered: Boolean });
</script>
<template>
  <section v-if="open" class="preview-embedded-panel" role="region" :aria-labelledby="labelledBy" :inert="suspended || undefined"><slot/></section>
</template>
<style>
.preview-embedded-panel { display:flex; flex-direction:column; height:100%; min-width:0; min-height:0; overflow:hidden; background:var(--mj-surface,#fff); }
.preview-embedded-panel > :is(header,footer,.record-header,.record-footer,.error-strip) { flex-shrink:0; }
.preview-embedded-panel :is(.record-header,.prototype-drawer-header) { padding:12px; gap:8px; }
.preview-embedded-panel :is(.record-heading,.proposal-detail-heading) { min-width:0; }
.preview-embedded-panel :is(.record-icon,.proposal-detail-icon) { display:none; }
.preview-embedded-panel h2 { font-size:15px; overflow-wrap:anywhere; }
.preview-embedded-panel :is(.record-body,.proposal-detail-body,.school-drawer-body) { flex:1; min-height:0; overflow:auto; padding:12px; }
.preview-embedded-panel :is(.field-grid,.proposal-fields,.prototype-fields) { grid-template-columns:minmax(0,1fr); }
.preview-embedded-panel :is(.field,.prototype-field,.proposal-fields > div) { min-width:0; grid-column:1 / -1; }
.preview-embedded-panel :is(.proposal-card,.info-section) { min-width:0; padding:12px; }
.preview-embedded-panel :is(.proposal-content,.long-text,dd) { overflow-wrap:anywhere; min-width:0; }
.preview-embedded-panel :is(.record-footer,.prototype-drawer-footer) { padding:10px 12px; flex-wrap:wrap; gap:8px; justify-content:flex-end; }
.preview-embedded-panel .proposal-records :is(table,tbody,tr,td) { display:block; width:auto; max-width:100%; white-space:normal; }
.preview-embedded-panel .proposal-records td { padding:6px 0; border:0; overflow-wrap:anywhere; }
.preview-embedded-panel .proposal-phase-head { flex-wrap:wrap; gap:8px; }
.preview-embedded-panel :is(.proposal-phase-actions,.prototype-inline-actions) { flex-wrap:wrap; }
.preview-embedded-panel .platform-rich-editor-toolbar { flex-wrap:wrap; }
.preview-embedded-panel :is(input,textarea,select) { max-width:100%; }
.preview-embedded-panel :is(video,img) { max-width:100%; }
</style>
