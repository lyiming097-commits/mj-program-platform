<script setup>
// Desktop CRM's salesperson filter is the visual contract: the search input
// occupies the trigger's position and only the options extend below it.
// Keep this shell shared; business filtering and selection stay with the caller.
defineProps({
  menuId: { type: String, required: true },
  label: { type: String, required: true },
  searchLabel: { type: String, required: true },
  placeholder: { type: String, default: '搜索' },
  query: { type: String, default: '' },
  options: { type: Array, default: () => [] },
  activeIndex: { type: Number, default: 0 },
  selectedValue: { type: [String, Number], default: '' },
  emptyText: { type: String, default: '无匹配选项' },
  alignLeft: Boolean,
  highlightOnHover: Boolean,
});
const emit = defineEmits(['update:query', 'keydown', 'select', 'highlight']);
</script>

<template>
  <div data-keyboard-menu class="crm-filter-menu crm-inline-filter-menu" @wheel.stop>
    <div class="crm-filter-search-wrap">
      <input type="text" role="searchbox" class="crm-filter-search" :value="query"
        :placeholder="placeholder" :aria-label="searchLabel" :aria-controls="menuId"
        :aria-activedescendant="options.length ? `${menuId}-option-${activeIndex}` : undefined"
        @input="emit('update:query', $event.target.value.trim())"
        @click.stop @mousedown.stop @keydown="emit('keydown', $event)" />
    </div>
    <div :id="menuId" role="listbox" :aria-label="label" class="crm-inline-filter-options">
      <button v-for="(option, index) in options" :id="`${menuId}-option-${index}`" :key="option.value"
        type="button" role="option" tabindex="-1" :aria-selected="selectedValue === option.value"
        :title="option.label" :aria-label="option.label" class="crm-filter-option"
        :class="{ 'is-selected': activeIndex === index, 'is-left-aligned': alignLeft, 'has-trailing-text': option.trailingText != null }"
        @mouseenter="highlightOnHover && emit('highlight', index)" @mousedown.prevent @click="emit('select', option)">
        <span class="crm-filter-option-label min-w-0 truncate">{{ option.displayLabel ?? option.label }}</span>
        <slot name="option-trailing" :option="option">
          <span v-if="option.trailingText != null" class="crm-filter-option-trailing">{{ option.trailingText }}</span>
        </slot>
      </button>
      <div v-if="!options.length" role="status" class="crm-filter-empty">{{ emptyText }}</div>
    </div>
    <slot name="footer" />
  </div>
</template>

<style scoped>
/* Match the existing salesperson menu, without relying on :not(data-keyboard-menu).
   Explicit geometry lets accessible listbox markup use the same visual shell. */
.crm-inline-filter-menu {
  top: 0;
  left: 0;
  right: 0;
  width: 100%;
  min-width: 100%;
  border: 0;
  background: transparent;
  padding: 0;
  box-shadow: none;
  backdrop-filter: none;
  filter: drop-shadow(0 10px 16px rgba(15, 23, 42, 0.14));
}
.crm-inline-filter-menu > .crm-filter-search-wrap {
  margin: 0;
  background: #ffffff;
  padding: 0 0 5px;
}
.crm-inline-filter-menu .crm-filter-search {
  height: 30px;
  border-color: #60a5fa;
  background: #ffffff;
  box-shadow: 0 0 0 2px rgba(96, 165, 250, 0.16);
}
.crm-inline-filter-options {
  overflow: hidden;
  border: 1px solid rgba(226, 232, 240, 0.95);
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.98);
}
.crm-inline-filter-options > .crm-filter-option { border-radius: 0; white-space: nowrap; }
.crm-inline-filter-options > .is-left-aligned { justify-content: flex-start; text-align: left; }
.crm-inline-filter-options > .has-trailing-text { gap: 8px; text-align: left; }
.has-trailing-text > .crm-filter-option-label { flex: 1; }
.crm-filter-option-trailing { flex-shrink: 0; margin-left: auto; text-align: right; font-variant-numeric: tabular-nums; }
</style>
