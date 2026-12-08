<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { Clock3, Loader2, X } from '@lucide/vue';
import { markMobileBackHandled, MOBILE_BACK_REQUEST_EVENT } from '@/router-lite';
import { loadCrmHistory } from './crm-api_phone.js';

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
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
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
    .map(line => line.trim())
    .filter(Boolean);
  const titleParts = [];
  const details = [];

  lines.forEach((line, lineIndex) => {
    const parts = line.split(/(?=【[^】]+】)/g).map(part => part.trim()).filter(Boolean);
    parts.forEach((part, partIndex) => {
      if (part.startsWith('【')) {
        details.push(part);
      } else if (lineIndex === 0 && partIndex === 0) {
        titleParts.push(part);
      } else {
        details.push(part);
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

function handleMobileBackRequest(event) {
  if (!props.open) return;
  emit('close');
  markMobileBackHandled(event);
}

watch(
  () => [props.open, props.module, props.targetId],
  fetchHistory,
  { immediate: true },
);

onMounted(() => {
  window.addEventListener(MOBILE_BACK_REQUEST_EVENT, handleMobileBackRequest, true);
});

onBeforeUnmount(() => {
  window.removeEventListener(MOBILE_BACK_REQUEST_EVENT, handleMobileBackRequest, true);
});
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="crm-phone-history-wrap fixed inset-0 z-[190] flex items-end justify-center">
      <div class="absolute inset-0 bg-slate-950/35" v-backdrop-dismiss="() => { emit('close') }" />
      <div class="crm-phone-history-sheet relative flex w-full max-w-[560px] flex-col bg-white shadow-2xl" @click.stop>
        <div class="mx-auto mt-2 h-[0.22rem] w-9 rounded-full bg-slate-300" />
        <div class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-100 px-4 py-3">
          <div class="min-w-0">
            <div class="text-[11px] font-bold text-slate-400">历史记录</div>
            <h3 class="mt-0.5 truncate text-[15px] font-extrabold text-slate-900">{{ drawerTitle }}</h3>
          </div>
          <button class="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-slate-100 text-slate-400" @click="emit('close')">
            <X class="h-4.5 w-4.5" />
          </button>
        </div>
        <div class="min-h-0 flex-1 overflow-y-auto bg-slate-100 px-4 py-3">
          <div v-if="loading" class="flex h-28 items-center justify-center gap-2 text-sm font-semibold text-slate-400">
            <Loader2 class="h-4 w-4 animate-spin" />加载中...
          </div>
          <div v-else-if="errorMessage" class="rounded-lg border border-red-100 bg-red-50 px-3 py-2 text-sm font-semibold text-red-600">
            {{ errorMessage }}
          </div>
          <div v-else-if="!rows.length" class="rounded-lg border border-slate-200 bg-white px-3 py-8 text-center text-sm font-semibold text-slate-400">
            暂无历史记录
          </div>
          <div v-else class="space-y-2.5">
            <div v-for="item in rows" :key="item.id" class="rounded-lg border border-slate-200 bg-white p-3 shadow-sm">
              <div class="flex items-start gap-3">
                <div class="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-blue-50 text-blue-600">
                  <Clock3 class="h-3.5 w-3.5" />
                </div>
                <div class="min-w-0 flex-1">
                  <p class="text-[13px] font-bold leading-5 text-slate-900">{{ historySummaryTitle(item) }}</p>
                  <div v-if="historySummaryDetails(item).length" class="mt-1.5 space-y-1">
                    <p v-for="(line, index) in historySummaryDetails(item)" :key="index" class="text-[12px] font-normal leading-5 text-slate-500">{{ line }}</p>
                  </div>
                  <div class="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] font-semibold text-slate-400">
                    <span>{{ item.actorName || item.actorUserId || '-' }}</span>
                    <span>{{ formatTime(item.createdAt) }}</span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.crm-phone-history-sheet {
  height: 78vh;
  max-height: calc(100vh - 12px);
  border-radius: 14px 14px 0 0;
  border: 1px solid rgba(226, 232, 240, 0.95);
  border-bottom: 0;
  overflow: hidden;
}

@supports (height: 100dvh) {
  .crm-phone-history-sheet {
    height: min(78dvh, calc(100dvh - 12px));
    max-height: calc(100dvh - 12px);
  }
}
</style>
