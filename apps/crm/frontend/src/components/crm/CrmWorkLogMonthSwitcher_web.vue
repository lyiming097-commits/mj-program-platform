<script setup>
import { ChevronLeft, ChevronRight } from '@lucide/vue';

defineProps({ label: { type: String, required: true }, current: Boolean });
defineEmits(['change', 'current']);
</script>

<template>
  <div role="group" aria-label="日志月份切换" class="flex shrink-0 items-center gap-1.5">
    <div class="flex h-8 items-center rounded-md border border-slate-200 bg-slate-50 px-1">
      <button type="button" class="flex h-6 w-6 items-center justify-center rounded text-slate-500 hover:bg-white hover:text-blue-600" aria-label="上一个月" @click="$emit('change', -1)"><ChevronLeft class="h-4 w-4" aria-hidden="true" /></button>
      <span class="min-w-[84px] text-center text-xs font-semibold text-slate-700">{{ label }}</span>
      <button type="button" class="flex h-6 w-6 items-center justify-center rounded text-slate-500 hover:bg-white hover:text-blue-600" aria-label="下一个月" @click="$emit('change', 1)"><ChevronRight class="h-4 w-4" aria-hidden="true" /></button>
    </div>
    <button v-if="!current" type="button" class="h-8 rounded-md border border-slate-200 bg-white px-2 text-xs font-semibold text-slate-600 hover:bg-slate-50" @click="$emit('current')">本月</button>
  </div>
</template>
