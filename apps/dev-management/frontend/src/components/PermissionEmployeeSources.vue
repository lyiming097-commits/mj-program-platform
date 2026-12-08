<script setup>
import { Plus, UserRound, X } from "@lucide/vue";
const props = defineProps({ label: String, disabled: Boolean, employees: { type: Array, default: () => [] }, ids: { type: Array, default: () => [] } });
defineEmits(["add", "remove"]);
function name(id) { return props.employees.find(employee => String(employee.userId ?? employee.id) === id)?.name || id; }
</script>
<template>
  <section class="overflow-hidden rounded-md border border-slate-200 bg-white" :aria-label="label">
    <div class="flex items-center justify-between gap-3 border-b border-slate-100 bg-slate-50 px-3 py-2">
      <div class="flex min-w-0 items-center gap-2"><UserRound class="h-4 w-4 shrink-0 text-slate-500" /><h3 class="text-sm font-semibold text-slate-800">{{ label }}</h3></div>
      <button type="button" class="inline-flex h-7 items-center gap-1 rounded-md bg-blue-600 px-2.5 text-xs font-medium text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-blue-300" :disabled="disabled" :aria-label="`添加${label}`" @click="$emit('add')"><Plus class="h-3.5 w-3.5" />添加</button>
    </div>
    <div class="min-h-[64px] p-3">
      <div v-if="ids.length" class="flex flex-wrap gap-2">
        <span v-for="id in ids" :key="id" class="inline-flex min-h-8 max-w-full items-center gap-2 rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700">
          <span class="min-w-0 break-words">{{ name(id) }}</span><button type="button" class="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-sm text-slate-400 hover:bg-rose-50 hover:text-rose-600 disabled:opacity-50" :aria-label="`从${label}移除${name(id)}`" :disabled="disabled" @click="$emit('remove', id)"><X class="h-3 w-3" /></button>
        </span>
      </div>
      <p v-else class="flex h-10 items-center text-sm text-slate-400">未添加人员</p>
    </div>
  </section>
</template>
