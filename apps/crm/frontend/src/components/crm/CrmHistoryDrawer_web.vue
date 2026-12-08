<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, ref, watch } from 'vue';
import { Clock3, Loader2, X } from '@lucide/vue';
import { loadCrmHistory } from './crm-api_web.js';

const props = defineProps({
  open: {
    type: Boolean,
    default: false,
  },
  module: {
    type: String,
    default: '',
  },
  targetId: {
    type: String,
    default: '',
  },
  title: {
    type: String,
    default: '',
  },
});

const emit = defineEmits(['close']);

const rows = ref([]);
const loading = ref(false);
const errorMessage = ref('');

const drawerTitle = computed(() => props.title || '历史记录');

function formatTime(value) {
  if (!value) return '-';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value).replace('T', ' ').slice(0, 19);
  const pad = number => String(number).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
}

function summarizeHtmlHistoryText(value) {
  const raw = String(value || '').trim();
  if (!/<[a-z][\s\S]*>/i.test(raw)) return raw;
  const wrapper = document.createElement('div');
  wrapper.innerHTML = raw;
  wrapper.querySelectorAll('script,style,iframe,object,embed,link,meta').forEach(node => node.remove());
  const fileNodes = wrapper.querySelectorAll('[data-contract-info-file="1"]');
  const imageCount = wrapper.querySelectorAll('img[data-contract-info-file="1"]').length;
  const fileCount = Math.max(0, fileNodes.length - imageCount);
  const text = (wrapper.textContent || '')
    .replace(/\s+/g, ' ')
    .trim();
  const parts = [];
  if (text) parts.push(text.length > 120 ? `${text.slice(0, 120)}...` : text);
  if (imageCount) parts.push(`${imageCount}张图片`);
  if (fileCount) parts.push(`${fileCount}个附件`);
  return parts.join('；') || '已填写';
}

function cleanHistorySummaryLine(value) {
  const text = String(value || '').trim();
  if (!text) return '';
  const labelMatch = text.match(/^(【[^】]+】)([\s\S]*)$/);
  if (labelMatch) {
    return `${labelMatch[1]}${summarizeHtmlHistoryText(labelMatch[2])}`;
  }
  return summarizeHtmlHistoryText(text);
}

function splitHistorySummary(value, fallback = '更新记录') {
  const text = String(value || fallback || '')
    .replace(/集成商\s*\/\s*运营商/g, '经销商')
    .trim();
  if (!text) return { title: fallback, details: [] };
  const lines = text
    .replace(/\r\n/g, '\n')
    .replace(/\r/g, '\n')
    .split('\n')
    .map(line => cleanHistorySummaryLine(line))
    .filter(Boolean);
  const titleParts = [];
  const details = [];

  lines.forEach((line, lineIndex) => {
    const parts = line.split(/(?=【[^】]+】)/g).map(part => part.trim()).filter(Boolean);
    parts.forEach((part, partIndex) => {
      if (part.startsWith('【')) {
        details.push(cleanHistorySummaryLine(part));
      } else if (lineIndex === 0 && partIndex === 0) {
        titleParts.push(cleanHistorySummaryLine(part));
      } else {
        details.push(cleanHistorySummaryLine(part));
      }
    });
  });

  return {
    title: titleParts.join(' ') || lines[0] || fallback,
    details,
  };
}

function historySummaryTitle(item) {
  return splitHistorySummary(item?.summary, item?.action || '更新记录').title;
}

function historySummaryDetails(item) {
  return splitHistorySummary(item?.summary, item?.action || '更新记录').details;
}

async function fetchHistory() {
  if (!props.open || !props.module || !props.targetId) return;
  loading.value = true;
  errorMessage.value = '';
  try {
    rows.value = await loadCrmHistory(props.module, props.targetId);
  } catch (error) {
    rows.value = [];
    errorMessage.value = error?.message || '历史记录加载失败';
  } finally {
    loading.value = false;
  }
}

watch(
  () => [props.open, props.module, props.targetId],
  fetchHistory,
  { immediate: true },
);
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="fixed inset-0 z-[180] flex justify-end">
      <div class="absolute inset-0 bg-black/30" v-backdrop-dismiss="() => { emit('close') }" />
      <div class="relative flex h-full w-[420px] max-w-[92vw] flex-col bg-white shadow-2xl">
        <div class="flex shrink-0 items-center justify-between border-b border-gray-100 px-5 py-4">
          <div class="min-w-0">
            <div class="text-xs font-medium text-gray-400">历史记录</div>
            <h3 class="mt-1 truncate text-sm font-semibold text-gray-900">{{ drawerTitle }}</h3>
          </div>
          <button class="rounded-md p-1.5 text-gray-400 transition-colors hover:bg-gray-100 hover:text-gray-700" @click="emit('close')">
            <X class="h-4.5 w-4.5" />
          </button>
        </div>
        <div class="flex-1 overflow-y-auto bg-[#F6F7F9] p-5">
          <div v-if="loading" class="flex h-36 items-center justify-center gap-2 text-sm text-gray-400">
            <Loader2 class="h-4 w-4 animate-spin" />加载中...
          </div>
          <div v-else-if="errorMessage" class="rounded-lg border border-red-100 bg-red-50 px-4 py-3 text-sm text-red-600">
            {{ errorMessage }}
          </div>
          <div v-else-if="!rows.length" class="rounded-lg border border-gray-200 bg-white px-4 py-10 text-center text-sm text-gray-400">
            暂无历史记录
          </div>
          <div v-else class="space-y-3">
            <div v-for="item in rows" :key="item.id" class="rounded-lg border border-gray-200 bg-white p-4 shadow-sm">
              <div class="flex items-start justify-between gap-3">
                <div class="min-w-0 flex-1">
                  <p class="text-sm font-semibold leading-6 text-gray-900">{{ historySummaryTitle(item) }}</p>
                  <div v-if="historySummaryDetails(item).length" class="mt-2 space-y-1">
                    <p v-for="(line, index) in historySummaryDetails(item)" :key="index" class="text-xs font-normal leading-5 text-gray-500">{{ line }}</p>
                  </div>
                  <p class="mt-2 text-xs text-gray-500">{{ item.actorName || item.actorUserId || '-' }}</p>
                </div>
                <div class="flex shrink-0 items-center gap-1 text-xs text-gray-400">
                  <Clock3 class="h-3.5 w-3.5" />{{ formatTime(item.createdAt) }}
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  </Teleport>
</template>
