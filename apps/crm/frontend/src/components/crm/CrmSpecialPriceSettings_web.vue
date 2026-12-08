<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { ArrowDown, ArrowUp, X } from '@lucide/vue';
import PlatformUnsavedChangesDialog from '@platform-ui/PlatformUnsavedChangesDialog.vue';
import { apiGet, apiPut } from '@/api';

const emit = defineEmits(['dirty-change']);
const endpoint = '/api/crm/special-prices/settings';
const data = ref(null), reviewers = ref([]), selected = ref('');
const error = ref(''), busy = ref(false), confirmReload = ref(false);
let active = true;
const names = computed(() => new Map((data.value?.people || []).map(person => [person.id, person.name])));
const options = computed(() => (data.value?.people || []).filter(person => !reviewers.value.includes(person.id)));
const dirty = computed(() => !!data.value && JSON.stringify(reviewers.value) !== JSON.stringify(data.value.reviewerIds));
const reviewerName = id => names.value.get(id) || '账号不可用';

async function read(save = false) {
  if (busy.value) return;
  busy.value = true;
  error.value = '';
  try {
    const result = save ? await apiPut(endpoint, { reviewerIds: reviewers.value, revision: data.value.revision }) : await apiGet(endpoint);
    if (!active) return;
    data.value = { ...data.value, ...result };
    reviewers.value = [...result.reviewerIds];
    selected.value = '';
  } catch (failure) {
    if (active) error.value = !data.value && failure?.status === 404 ? '特价设置接口暂未上线' : failure?.message || '特价设置读取失败';
  } finally { busy.value = false; }
}
function move(index, change) {
  const order = [...reviewers.value];
  const next = index + change;
  [order[index], order[next]] = [order[next], order[index]];
  reviewers.value = order;
}
function reload() {
  if (dirty.value) confirmReload.value = true;
  else void read();
}
watch(dirty, value => emit('dirty-change', value), { flush: 'sync' });
void read();
onBeforeUnmount(() => { active = false; emit('dirty-change', false); });
defineExpose({ hasPendingChanges: () => dirty.value, isBusy: () => busy.value });
</script>

<template>
  <section class="space-y-3 rounded-md border border-slate-200 bg-white p-3 text-sm text-slate-800" aria-label="特价设置" :aria-busy="busy">
    <div class="flex flex-wrap items-center gap-2">
      <h2 class="mr-1 text-sm font-semibold">特价审批顺序</h2>
      <select v-model="selected" class="price-setting-button min-w-32" :disabled="!data || busy" aria-label="选择审批人">
        <option value="">选择审批人</option>
        <option v-for="person in options" :key="person.id" :value="person.id">{{ person.name }}</option>
      </select>
      <button type="button" class="price-setting-button" :disabled="!selected || busy" @click="reviewers.push(selected); selected = ''">添加</button>
      <button type="button" class="price-setting-button price-setting-primary" :disabled="!data || busy" @click="read(true)">保存顺序</button>
    </div>
    <div v-if="error" class="flex items-center gap-2"><p role="alert" class="text-red-700">{{ error }}</p><button type="button" class="price-setting-button" :disabled="busy" @click="reload">重新读取</button></div>
    <p v-else-if="busy && !data" role="status" class="text-slate-600">正在读取审批顺序…</p>
    <p v-else-if="data && !reviewers.length" class="text-slate-600">尚未配置审批人</p>
    <ol v-if="reviewers.length" aria-label="审批顺序" class="divide-y divide-slate-200 rounded-md border border-slate-200">
      <li v-for="(id, index) in reviewers" :key="id" class="flex items-center gap-2 px-3 py-2">
        <span class="flex-1">{{ index + 1 }}. {{ reviewerName(id) }}</span>
        <button type="button" class="price-setting-button" :aria-label="`上移 ${reviewerName(id)}`" :disabled="busy || index === 0" @click="move(index, -1)"><ArrowUp :size="15" aria-hidden="true" /></button>
        <button type="button" class="price-setting-button" :aria-label="`下移 ${reviewerName(id)}`" :disabled="busy || index === reviewers.length - 1" @click="move(index, 1)"><ArrowDown :size="15" aria-hidden="true" /></button>
        <button type="button" class="price-setting-button" :aria-label="`移除 ${reviewerName(id)}`" :disabled="busy" @click="reviewers.splice(index, 1)"><X :size="15" aria-hidden="true" /></button>
      </li>
    </ol>
    <p class="text-slate-600">按从上到下的顺序逐级审批。提交时自动跳过申请人，至少需要一位有效审批人。</p>
    <PlatformUnsavedChangesDialog :open="confirmReload" @cancel="confirmReload = false" @confirm="confirmReload = false; read()" />
  </section>
</template>

<style scoped>
.price-setting-button { height:32px; display:inline-grid; place-items:center; padding:0 9px; border:1px solid #cbd5e1; border-radius:6px; background:white; }
.price-setting-primary { color:white; background:#2563eb; border-color:#2563eb; }
.price-setting-button:disabled { opacity:.5; }
</style>
