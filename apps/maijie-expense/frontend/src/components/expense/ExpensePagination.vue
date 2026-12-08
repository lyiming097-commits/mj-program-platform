<script setup>
import { computed } from "vue";

const props = defineProps({
  page: { type: Number, required: true },
  pageSize: { type: Number, default: 20 },
  pages: { type: Number, default: 1 },
  total: { type: Number, default: 0 },
  ariaLabel: { type: String, default: "表格分页" },
});
const emit = defineEmits(["change"]);
const current = computed(() => Math.min(Math.max(1, props.page), Math.max(1, props.pages)));
const items = computed(() => {
  const total = Math.max(1, props.pages);
  if (total <= 7) return Array.from({ length: total }, (_, index) => index + 1);
  if (current.value <= 4) return [1, 2, 3, 4, 5, "right", total];
  if (current.value >= total - 3) return [1, "left", total - 4, total - 3, total - 2, total - 1, total];
  return [1, "left", current.value - 1, current.value, current.value + 1, "right", total];
});
</script>

<template>
  <footer class="expense-pagination">
    <span class="expense-pagination-count"><slot name="count">共 {{ total }} 条 · 每页 {{ pageSize }} 条</slot></span>
    <nav :aria-label="ariaLabel">
      <button type="button" :disabled="current <= 1" @click="emit('change', current - 1)">上一页</button>
      <template v-for="item in items" :key="item">
        <button v-if="typeof item === 'number'" type="button" :class="{ active: item === current }" :aria-current="item === current ? 'page' : undefined" :aria-label="`第 ${item} 页`" @click="emit('change', item)">{{ item }}</button>
        <span v-else class="expense-pagination-ellipsis" aria-hidden="true">...</span>
      </template>
      <button type="button" :disabled="current >= Math.max(1, pages)" @click="emit('change', current + 1)">下一页</button>
    </nav>
  </footer>
</template>

<style scoped>
/* Reuse the competitive module's centered pagination layout and active-page styling. */
.expense-pagination { position: relative; display: flex; min-height: 54px; flex: 0 0 auto; flex-wrap: wrap; align-items: center; gap: 8px; border-top: 1px solid #d9e4f0; background: #fff; padding: 11px 16px; color: #64748b; font-size: 11px; container-type: inline-size; }
.expense-pagination nav { position: absolute; left: 50%; display: flex; align-items: center; transform: translateX(-50%); }
.expense-pagination button { min-width: 36px; height: 32px; border: 0; background: transparent; padding: 0 8px; color: #334b70; font-size: 12px; }
.expense-pagination button:first-child, .expense-pagination button:last-child { min-width: 64px; color: #7f8fa7; }
.expense-pagination button:hover:not(:disabled) { background: #f8fafc; }
.expense-pagination button.active { background: #fff; color: #175cff; font-weight: 700; box-shadow: 0 2px 8px rgb(32 61 103 / 12%); }
.expense-pagination button:disabled { opacity: .45; }
.expense-pagination button:focus-visible { outline: 2px solid #60a5fa; outline-offset: -2px; }
.expense-pagination-ellipsis { display: grid; width: 28px; height: 32px; place-items: center; color: #7f8fa7; }
@container (max-width: 760px) {
  .expense-pagination-count { width: 100%; text-align: center; }
  .expense-pagination nav { position: static; width: 100%; flex-wrap: wrap; justify-content: center; transform: none; }
}
</style>
