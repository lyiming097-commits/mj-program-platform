<script setup>
import { onBeforeUnmount, ref, watch } from 'vue';
import { ClipboardList, X } from '@lucide/vue';
import { PlatformDetailDrawer, PlatformSearchSelect } from '@platform-ui';
import { apiGet } from '@/api';
import OpportunityWorkflowPanel from '@/components/opportunities/OpportunityWorkflowPanel.vue';

const props = defineProps({ open: Boolean, suspended: Boolean, opportunity: { type: Object, default: null } });
const emit = defineEmits(['close', 'open-order', 'changed']);
const selected = ref(null), options = ref([]), query = ref('');
const loading = ref(false), error = ref(''), blocked = ref(false);
let sequence = 0, timer;
const selectedOption = () => selected.value ? {
  value: selected.value.id, label: selected.value.name,
  description: selected.value.customerName, searchText: selected.value.customerName,
} : null;

function search(value = '') {
  query.value = value;
  clearTimeout(timer);
  const current = ++sequence;
  loading.value = true; error.value = '';
  timer = setTimeout(async () => {
    try {
      const result = await apiGet(`/api/production-order-new/contract-register/opportunities?q=${encodeURIComponent(value)}`);
      if (current !== sequence) return;
      options.value = result.items || [];
      if (selected.value && !options.value.some(row => row.value === selected.value.id)) {
        options.value.unshift(selectedOption());
      }
    } catch (reason) {
      if (current === sequence) { error.value = reason.message || '商机读取失败'; options.value = selected.value ? [selectedOption()] : []; }
    } finally { if (current === sequence) loading.value = false; }
  }, 200);
}
function select(value) {
  if (blocked.value || props.suspended) return;
  const row = options.value.find(item => item.value === value);
  selected.value = row ? { id: row.value, name: row.label, customerName: row.description || '' } : null;
}
function close() { if (!blocked.value && !props.suspended) emit('close'); }
watch(() => props.open, open => {
  ++sequence; clearTimeout(timer);
  selected.value = open ? props.opportunity : null;
  blocked.value = false; loading.value = false; error.value = ''; query.value = ''; options.value = [];
  if (open && !props.opportunity) search();
}, { immediate: true });
onBeforeUnmount(() => { ++sequence; clearTimeout(timer); });
</script>

<template>
  <PlatformDetailDrawer :open="open" :suspended="suspended" :close-on-backdrop="!blocked" :close-on-escape="!blocked" labelled-by="order-from-opportunity-title" @close="close">
    <header class="flex shrink-0 items-center justify-between gap-4 border-b border-slate-200 bg-white px-6 py-5">
      <div class="flex min-w-0 items-center gap-3">
        <span class="flex h-10 w-10 shrink-0 items-center justify-center rounded-full border border-blue-100 bg-blue-50 text-blue-600"><ClipboardList class="h-5 w-5" aria-hidden="true" /></span>
        <div class="min-w-0"><h2 id="order-from-opportunity-title" class="text-base font-bold text-slate-900">{{ opportunity?.localOrderLinked ? '查看商机关联订单' : '从商机创建订单' }}</h2><p class="mt-1 text-xs text-slate-500">创建或绑定后，在订单详情中办理后续业务。</p></div>
      </div>
      <button type="button" class="rounded-full p-2 text-slate-400 hover:bg-slate-100" aria-label="关闭商机选择" :disabled="blocked || suspended" @click="close"><X class="h-5 w-5" /></button>
    </header>
    <div class="min-h-0 flex-1 space-y-5 overflow-y-auto p-6">
      <section class="rounded-lg border border-slate-200 bg-white p-5 shadow-sm" aria-label="订单来源商机">
        <h3 class="mb-4 border-l-4 border-blue-600 pl-2 text-sm font-semibold text-slate-900">订单来源商机</h3>
        <template v-if="opportunity"><p class="text-sm font-medium text-slate-900">{{ opportunity.name }}</p><p class="mt-2 text-xs text-slate-500">{{ opportunity.customerName || '未填写客户' }}</p></template>
        <template v-else>
          <PlatformSearchSelect :model-value="selected?.id || ''" :options="options" :loading="loading" :disabled="blocked || suspended" aria-label="选择来源商机" placeholder="搜索商机名称或客户" search-placeholder="搜索商机名称或客户" empty-text="没有符合条件的商机" @change="select" @input="search($event.target.value)" />
          <p v-if="error" role="alert" class="mt-3 text-sm text-red-600">{{ error }}<button type="button" class="ml-3 text-blue-600 underline" :disabled="loading" @click="search(query)">重试商机查询</button></p>
          <p v-else-if="!loading && !options.length" role="status" class="mt-3 text-sm text-slate-500">没有符合条件的商机，请调整关键词。</p>
          <p v-if="selected?.customerName" class="mt-3 text-xs text-slate-500">客户：{{ selected.customerName }}</p>
        </template>
      </section>
      <OpportunityWorkflowPanel v-if="open && selected" :key="selected.id" :item="selected" order-only :auto-open-existing="Boolean(opportunity?.localOrderLinked)" :suspended="suspended" @blocked="blocked = $event" @changed="emit('changed', $event)" @open-order="emit('open-order', $event)" />
      <p v-else class="text-sm text-slate-500">请选择来源商机。已有关联订单的商机可直接查看原订单。</p>
    </div>
    <footer class="flex shrink-0 justify-center border-t border-slate-200 bg-white px-6 py-3"><button type="button" class="rounded-md border border-slate-200 px-4 py-2 text-sm text-slate-600 hover:bg-slate-50" :disabled="blocked || suspended" @click="close">关闭</button></footer>
  </PlatformDetailDrawer>
</template>
