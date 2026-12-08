<script setup>
import { matchesEmployeeSearch } from './employee-search.js';
import { computed, onMounted, ref } from 'vue';
import { LoaderCircle, RefreshCw, Search, UsersRound } from '@lucide/vue';

const props = defineProps({ loadMembers: { type: Function, required: true } });
const loading = ref(false);
const error = ref('');
const items = ref([]);
const excludedActiveMembers = ref([]);
const keyword = ref('');
const shownItems = computed(() => {
  const query = keyword.value.trim().toLocaleLowerCase();
  return items.value.filter(row => matchesEmployeeSearch(query, row) || [row.name, row.userId,
    ...row.formerSystemDepartments.map(dept => dept.pathText || dept.name),
    ...row.formerCrmDepartments, row.handoverToName,
  ].some(value => String(value || '').toLocaleLowerCase().includes(query)));
});
const dateFormatter = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});
function displayTime(value) {
  if (!value) return '未记录';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '未记录' : dateFormatter.format(date);
}
async function reload() {
  if (loading.value) return;
  loading.value = true;
  error.value = '';
  try {
    const data = await props.loadMembers();
    items.value = data.items;
    excludedActiveMembers.value = data.excludedActiveMembers || [];
  } catch (err) {
    error.value = err instanceof Error ? err.message : '离职成员加载失败';
  } finally {
    loading.value = false;
  }
}
onMounted(reload);
</script>

<template>
  <section class="flex min-h-0 min-w-0 flex-col rounded-md border border-slate-200 bg-white shadow-sm xl:col-span-2" aria-label="离职成员">
    <div class="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-4 py-3">
      <div class="flex items-center gap-2">
        <UsersRound class="h-4 w-4 text-blue-600" />
        <h3 class="text-sm font-semibold text-slate-900">离职成员</h3>
        <span v-if="!loading && !error" class="text-xs text-slate-500">{{ shownItems.length }} 人</span>
      </div>
      <div class="flex items-center gap-2">
        <label class="flex h-9 items-center gap-2 rounded-md border border-slate-200 px-3 focus-within:border-blue-400">
          <Search class="h-4 w-4 text-slate-400" />
          <input v-model="keyword" type="search" aria-label="搜索离职成员" placeholder="搜索姓名、部门、交接人" class="w-52 bg-transparent text-sm outline-none" />
        </label>
        <button type="button" aria-label="刷新离职成员" :disabled="loading" class="inline-flex h-9 items-center gap-1.5 rounded-md border border-slate-200 px-3 text-sm text-slate-600 hover:bg-slate-50 disabled:opacity-50" @click="reload">
          <RefreshCw class="h-4 w-4" :class="{ 'animate-spin': loading }" />刷新
        </button>
      </div>
    </div>
    <p class="border-b border-slate-100 bg-slate-50 px-4 py-2 text-xs leading-5 text-slate-500">部门按离职前已保存的记录展示；记录时间为系统发现离职的时间（北京时间）。缺失信息显示“未记录”。</p>
    <div v-if="loading" role="status" class="flex items-center justify-center gap-2 p-12 text-sm text-slate-500"><LoaderCircle class="h-4 w-4 animate-spin" />正在加载离职成员…</div>
    <div v-else-if="error" role="alert" class="m-4 rounded-md border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">
      {{ error }}<button type="button" class="ml-3 underline" @click="reload">重试</button>
    </div>
    <template v-else>
      <p v-if="excludedActiveMembers.length" role="status" class="border-b border-amber-200 bg-amber-50 px-4 py-2 text-xs leading-5 text-amber-800">{{ excludedActiveMembers.map(row => row.name).join('、') }}在系统组织中为在职，未列入离职成员。</p>
      <div class="min-h-0 flex-1 overflow-auto" tabindex="0" role="region" aria-label="离职成员表格，可左右滚动">
        <table class="w-full min-w-[1060px] table-fixed border-collapse text-sm">
          <caption class="sr-only">离职成员及离职前部门、交接记录</caption>
          <colgroup><col class="w-[110px]" /><col class="w-[230px]" /><col class="w-[140px]" /><col class="w-[90px]" /><col class="w-[155px]" /><col class="w-[100px]" /><col class="w-[95px]" /><col class="w-[155px]" /></colgroup>
          <thead class="sticky top-0 z-10 bg-slate-50 text-center text-xs text-slate-500">
            <tr><th v-for="label in ['姓名', '离职前系统部门', '离职前 CRM 部门', '人员状态', '离职记录时间', '交接人', '交接状态', '交接完成时间']" :key="label" scope="col" class="border-b border-r border-slate-200 px-3 py-3 font-semibold">{{ label }}</th></tr>
          </thead>
          <tbody>
            <tr v-if="!shownItems.length"><td colspan="8" class="p-12 text-center text-slate-400">{{ keyword.trim() ? '没有匹配的离职成员' : '暂无离职成员记录' }}</td></tr>
            <tr v-for="row in shownItems" :key="row.key" class="text-center even:bg-slate-50/50 hover:bg-blue-50/50">
              <td class="break-words border-b border-r border-slate-100 px-3 py-3 font-medium text-slate-900" :title="row.userId">{{ row.name || '未记录' }}</td>
              <td class="border-b border-r border-slate-100 px-3 py-3 text-left text-slate-600"><div v-for="(dept, index) in row.formerSystemDepartments" :key="`${dept.deptId}:${index}`" class="break-words leading-6">{{ dept.pathText || dept.name }}</div><span v-if="!row.formerSystemDepartments.length" class="text-slate-400">未记录</span></td>
              <td class="border-b border-r border-slate-100 px-3 py-3 text-slate-600">{{ row.formerCrmDepartments.join('、') || '未记录' }}</td>
              <td class="border-b border-r border-slate-100 px-3 py-3"><span class="inline-flex rounded px-2 py-1 text-xs" :class="row.status === '离职' ? 'bg-slate-100 text-slate-600' : 'bg-amber-50 text-amber-700'">{{ row.status }}</span></td>
              <td class="border-b border-r border-slate-100 px-3 py-3 text-xs tabular-nums text-slate-600">{{ displayTime(row.departureRecordedAt) }}</td>
              <td class="border-b border-r border-slate-100 px-3 py-3 text-slate-600">{{ row.handoverToName || '未记录' }}</td>
              <td class="border-b border-r border-slate-100 px-3 py-3"><span class="inline-flex rounded px-2 py-1 text-xs" :title="row.handoverReason" :class="row.handoverState === 'completed' ? 'bg-blue-50 text-blue-700' : row.handoverState === 'attention' ? 'bg-amber-50 text-amber-700' : 'bg-slate-100 text-slate-600'">{{ row.handoverStateLabel }}</span><p v-if="row.handoverReason" class="mt-1 break-words text-xs leading-5 text-slate-500">{{ row.handoverReason }}</p></td>
              <td class="border-b border-slate-100 px-3 py-3 text-xs tabular-nums text-slate-600">{{ displayTime(row.handoverCompletedAt) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
  </section>
</template>
