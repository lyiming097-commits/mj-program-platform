<script setup>
defineProps({ group: { type: Object, default: null } });
</script>

<template>
  <span class="expense-matter-label" :data-matter-color="group?.color"><i v-if="group" aria-hidden="true" /><span class="expense-matter-name">{{ group?.name || '未分组' }}</span></span>
</template>

<style>
/* Shared palette: the name remains readable when row colors are unavailable. */
[data-matter-color="blue"] { --matter-bg: var(--color-blue-50); --matter-accent: var(--color-blue-600); }
[data-matter-color="teal"] { --matter-bg: var(--color-teal-50); --matter-accent: var(--color-teal-700); }
[data-matter-color="violet"] { --matter-bg: var(--color-violet-50); --matter-accent: var(--color-violet-600); }
[data-matter-color="amber"] { --matter-bg: var(--color-amber-50); --matter-accent: var(--color-amber-700); }
[data-matter-color="rose"] { --matter-bg: var(--color-rose-50); --matter-accent: var(--color-rose-600); }
[data-matter-color="slate"] { --matter-bg: var(--color-slate-50); --matter-accent: var(--color-slate-600); }
.expense-matter-label { display: inline-flex; max-width: 100%; min-width: 0; align-items: baseline; gap: 6px; color: var(--color-slate-700); font-size: 12px; line-height: 1.5; overflow-wrap: anywhere; white-space: normal; }
.expense-matter-name { min-width: 0; overflow-wrap: anywhere; }
.expense-matter-label i { flex: 0 0 6px; height: 6px; border-radius: 50%; background: var(--matter-accent); }
@media (min-width: 768px) {
  /* Older DingTalk Chromium underestimates shrink-to-fit flex labels. */
  .expense-matter-label { display: flex; width: 100%; }
  .expense-table .expense-matter-row:not(.expense-return-row):not(.expense-detail-problem-row) > td { background: var(--matter-bg); }
  .expense-table .expense-matter-row:hover > td { box-shadow: inset 0 0 0 999px rgb(15 23 42 / 3%); }
}
</style>
