<script setup>
import { Folder, Package } from "@lucide/vue";

defineProps({ node: { type: Object, required: true }, openKey: String, disabled: Boolean });
const emit = defineEmits(["open-list"]);
</script>

<template>
  <button type="button" class="partition-entry-card"
    :class="node.kind === 'directory' ? 'directory-entry' : 'partition-product-card'"
    :style="{ '--partition-accent': node.accentColor }"
    :disabled="disabled" aria-haspopup="dialog" aria-controls="software-defect-partition-dialog"
    :aria-expanded="openKey === node.key" :data-partition-entry="node.key"
    :aria-label="node.kind === 'directory' ? `${node.name}，目录关联需求 ${node.items.length} 条` : node.hasArchiveLinks || node.archiveRequirementCount ? `${node.name}，${node.softwareRequirementCount} 条软件需求，${node.archiveRequirementCount} 条关联产品档案需求` : `${node.name}，${node.items.length} 条软件需求`"
    @click="emit('open-list', node, $event)">
    <span class="partition-product-header">
      <span class="partition-product-icon" :data-partition-icon="node.kind === 'directory' ? 'folder' : 'package'">
        <component :is="node.kind === 'directory' ? Folder : Package" :size="17" :stroke-width="1.7" aria-hidden="true" />
      </span>
      <span class="partition-product-info">
        <span class="partition-product-title">{{ node.name }}</span>
        <span class="partition-product-model">{{ node.kind === 'directory' ? '目录关联需求' : (node.model || '未设置型号或内部编码') }}</span>
      </span>
    </span>
    <span class="partition-product-count" :class="{ 'is-empty': !node.items.length }">{{ node.hasArchiveLinks || node.archiveRequirementCount ? `${node.softwareRequirementCount} 条软件需求 · ${node.archiveRequirementCount} 条关联产品档案需求` : node.items.length ? `${node.items.length} 条软件需求` : '暂无软件需求' }}</span>
  </button>
</template>

<style scoped>
.partition-entry-card { display: flex; min-width: 0; width: 100%; padding: 0; flex-direction: column; justify-content: space-between; border: var(--partition-border-width) solid var(--partition-border); border-radius: var(--partition-radius); color: var(--partition-text); background: var(--partition-surface); text-align: left; cursor: pointer; transition: border-color 140ms, background 140ms; }
.partition-entry-card:hover:not(:disabled), .partition-entry-card[aria-expanded="true"] { border-color: var(--partition-accent); background: color-mix(in srgb, var(--partition-accent) var(--partition-hover-tint), var(--partition-surface)); }
.partition-product-header { display: flex; align-items: flex-start; gap: 8px; min-width: 0; padding: 13px 12px 12px; }
.partition-product-icon { display: grid; place-items: center; flex-shrink: 0; width: 28px; height: 28px; margin-top: 1px; border: 1px solid color-mix(in srgb, var(--partition-accent) var(--partition-icon-border-tint), var(--partition-surface)); border-radius: 6px; background: color-mix(in srgb, var(--partition-accent) var(--partition-icon-tint), var(--partition-surface)); color: var(--partition-accent); }
.partition-product-info { display: flex; flex-direction: column; gap: 5px; min-width: 0; }
.partition-product-title { font-size: 13px; font-weight: 550; line-height: 20px; overflow-wrap: anywhere; }
.partition-product-model { font-size: 12px; line-height: 18px; color: var(--partition-muted); overflow-wrap: anywhere; }
.partition-product-count { padding: 0 12px 12px; font-size: 12px; line-height: 18px; color: var(--partition-primary); overflow-wrap: anywhere; }
.partition-product-count.is-empty { color: var(--partition-muted); }
button:focus-visible { outline: 2px solid var(--partition-primary); outline-offset: 2px; }
button:disabled { cursor: not-allowed; opacity: .55; }
@media (prefers-reduced-motion: reduce) {
  .partition-entry-card { transition: none; }
}
@media (forced-colors: active) {
  .partition-entry-card, .partition-product-icon { border-color: ButtonText; background: ButtonFace; color: ButtonText; }
  .partition-entry-card:hover:not(:disabled), .partition-entry-card[aria-expanded="true"] { border-color: Highlight; background: ButtonFace; }
}
</style>
