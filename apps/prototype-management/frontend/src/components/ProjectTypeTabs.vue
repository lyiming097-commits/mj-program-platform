<script setup>
import { ref, watch } from 'vue';
const props = defineProps({ items: { type: Array, required: true }, active: String, disabled: Boolean });
const emit = defineEmits(['select']);
const navigation = ref(null), focused = ref(props.active);
watch(() => props.active, value => { focused.value = value; });
function focus(type) {
  focused.value = type;
  // A restored project/version drawer owns focus while it is open.
  if (document.querySelector('[role="dialog"][aria-modal="true"], [role="alertdialog"][aria-modal="true"]')) return;
  navigation.value?.querySelector(`[data-project-type="${type}"]`)?.focus({ preventScroll: true });
}
function keydown(event, index) {
  let next;
  if (event.key === 'ArrowRight') next = (index + 1) % props.items.length;
  else if (event.key === 'ArrowLeft') next = (index + props.items.length - 1) % props.items.length;
  else if (event.key === 'Home') next = 0;
  else if (event.key === 'End') next = props.items.length - 1;
  else return;
  event.preventDefault();
  focus(props.items[next].id);
}
defineExpose({ focus });
</script>

<template>
  <nav ref="navigation" class="project-type-tabs" aria-label="原型管理分类">
    <div role="tablist" aria-label="原型管理分类">
      <button v-for="(item, index) in items" :id="`prototype-project-type-${item.id}`" :key="item.id"
        type="button" role="tab" :data-project-type="item.id" :aria-selected="active === item.id"
        aria-controls="prototype-projects-panel" :tabindex="focused === item.id ? 0 : -1" :disabled="disabled"
        @focus="focused = item.id" @keydown="keydown($event, index)" @click="emit('select', item.id)">{{ item.label }}</button>
    </div>
  </nav>
</template>

<style scoped>
  .project-type-tabs { display: flex; flex: 0 0 auto; min-width: 0; overflow-x: auto; border-bottom: 1px solid var(--mj-border, #e2e8f0); background: var(--mj-surface, #fff); padding: 8px 12px; }
.project-type-tabs > div { display: flex; gap: 8px; }
.project-type-tabs button { display: inline-flex; height: 32px; flex: 0 0 auto; align-items: center; border: 0; border-radius: 6px; padding: 0 12px; background: var(--mj-text, #0f172a); color: #fff; font-size: 14px; font-weight: 600; line-height: 20px; cursor: pointer; white-space: nowrap; }
.project-type-tabs button[aria-selected="false"] { background: var(--color-slate-100, #f1f5f9); color: var(--mj-body, #475569); }
.project-type-tabs button[aria-selected="false"]:hover { background: var(--mj-border, #e2e8f0); }
.project-type-tabs button:focus-visible { outline: 2px solid var(--mj-primary, #2563eb); outline-offset: 2px; }
.project-type-tabs button:disabled { cursor: default; opacity: .55; }
</style>
