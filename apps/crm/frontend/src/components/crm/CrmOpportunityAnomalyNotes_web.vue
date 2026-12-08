<script setup>
import { computed } from 'vue';
import { ChevronDown } from '@lucide/vue';
import { anomalyNoteRoles, mallAnomalyExplanationEntries } from './mall-opportunity-amounts_web.js';

const props = defineProps({ metrics: { type: Object, default: null } });
const entries = computed(() => mallAnomalyExplanationEntries(props.metrics));
const visible = computed(() => props.metrics?.hasPricingAnomaly === true || entries.value.length > 0);
const rows = computed(() => anomalyNoteRoles.map(role => {
  const notes = entries.value.filter(entry => entry.role === role.key);
  return {
    ...role, notes,
    author: [...new Set(notes.map(note => note.userName).filter(Boolean))].join('、') || (notes.length ? '未记录' : '待填写'),
    content: notes.map(note => note.content).join('；') || '—',
  };
}));
const statusLabel = status => ({ revoked: '已撤销', invalidated: '已失效' }[status] || '');
const formatTime = value => value ? new Date(value).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false }) : '';
</script>

<template>
  <details v-if="visible" data-anomaly-explanation class="group/anomaly mt-2 min-w-0 border-t border-gray-100 pt-2 text-xs"
    @pointerdown.stop @pointerup.stop @mousedown.stop @mouseup.stop @click.stop @keydown.stop>
    <summary data-anomaly-summary aria-label="异常说明"
      class="relative block cursor-pointer list-none rounded pr-4 leading-5 text-gray-700 outline-none hover:text-blue-700 focus-visible:ring-2 focus-visible:ring-blue-400 [&::-webkit-details-marker]:hidden">
      异常说明
      <ChevronDown aria-hidden="true" class="absolute right-0 top-0.5 h-3.5 w-3.5 text-gray-400 transition-transform group-open/anomaly:rotate-180" />
    </summary>
    <details class="group/anomaly-notes mt-1 min-w-0">
    <summary data-anomaly-roles-summary aria-label="四栏异常说明，点击展开或收起明细"
      class="relative block cursor-pointer list-none rounded text-gray-700 outline-none hover:text-blue-700 focus-visible:ring-2 focus-visible:ring-blue-400 [&::-webkit-details-marker]:hidden">
      <span v-for="row in rows" :key="row.key" data-anomaly-role-row class="block truncate pr-4 leading-5">
        {{ row.label }}【{{ row.author }}】：{{ row.content }}
      </span>
      <ChevronDown aria-hidden="true" class="absolute right-0 top-0.5 h-3.5 w-3.5 text-gray-400 transition-transform group-open/anomaly-notes:rotate-180" />
    </summary>
    <div data-anomaly-details class="mt-2 space-y-2 rounded-md border border-blue-100 bg-blue-50/60 p-2 text-gray-700">
      <p v-if="metrics?.hasPricingAnomaly === true" class="break-words text-gray-500">
        当前异常：{{ metrics.pricingAnomalyReasons?.join(' · ') || '暂无具体说明' }}
      </p>
      <section v-for="row in rows" :key="row.key" :aria-label="`${row.label}说明明细`" class="min-w-0">
        <p class="font-medium">{{ row.label }}</p>
        <p v-if="!row.notes.length" class="mt-0.5 text-gray-400">暂未填写</p>
        <div v-for="note in row.notes" :key="note.key" class="mt-0.5 min-w-0">
          <div class="flex flex-wrap gap-x-2 text-gray-500">
            <span v-if="note.showSource">{{ note.solutionName }}</span>
            <span>{{ note.userName || '未记录填写人' }}</span>
            <time v-if="note.writtenAt" :datetime="note.writtenAt">{{ formatTime(note.writtenAt) }}</time>
            <span v-if="statusLabel(note.status)">{{ statusLabel(note.status) }}</span>
          </div>
          <p class="mt-0.5 whitespace-pre-wrap break-words">{{ note.content }}</p>
        </div>
      </section>
    </div>
    </details>
  </details>
</template>
