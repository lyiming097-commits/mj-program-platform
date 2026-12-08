<script setup lang="ts">
import { computed } from 'vue';
const props = defineProps<{ total: number; page: number; pages: number; busy?: boolean; label?: string }>();
const emit = defineEmits<{ change: [page: number] }>();
const entries = computed(() => {
  const candidates = new Set([1, props.pages]);
  for (let value = Math.max(1, props.page - 2); value <= Math.min(props.pages, props.page + 2); value++) candidates.add(value);
  const result: (number | string)[] = [];
  for (const value of [...candidates].sort((a, b) => a - b)) {
    const previous = result.at(-1);
    if (typeof previous === 'number' && value - previous > 1) result.push(`gap-${value}`);
    result.push(value);
  }
  return result;
});
</script>
<template>
  <footer class="proposal-pager">
    <span class="proposal-pager-total">共 <strong>{{ total }}</strong> 条 · 每页 20 条</span>
    <nav :aria-label="(label || '提议') + '分页'" :aria-busy="busy">
      <button type="button" :disabled="busy || page <= 1" @click="emit('change', page - 1)">上一页</button>
      <template v-for="entry in entries" :key="entry">
        <span v-if="typeof entry === 'string'" aria-hidden="true">…</span>
        <button v-else type="button" :class="{ active: entry === page }" :aria-label="`第 ${entry} 页`" :aria-current="entry === page ? 'page' : undefined" :disabled="busy" @click="emit('change', entry)">{{ entry }}</button>
      </template>
      <button type="button" :disabled="busy || page >= pages" @click="emit('change', page + 1)">下一页</button>
    </nav>
    <span class="sr-only">第 {{ page }} / {{ pages }} 页</span>
  </footer>
</template>
