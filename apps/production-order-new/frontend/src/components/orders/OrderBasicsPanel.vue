<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { PlatformSearchSelect } from '@platform-ui';
import { loadCompanyEntities, loadCrmProducts, updateCrmContract } from '@/api/crmParityApi';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';
import { useUnsavedChangesGuard } from '@/composables/useUnsavedChangesGuard';

const props = defineProps({ order: { type: Object, required: true }, externalActions: Boolean });
const emit = defineEmits(['changed', 'blocked']);
const discardOpen = ref(false);
const editing = ref(false), busy = ref(false), error = ref(''), notice = ref('');
const draft = ref({}), saved = ref(''), companies = ref([]), companyLoading = ref(false);
const products = ref([]), productId = ref(''), productLoading = ref(false), productError = ref('');
let searchSequence = 0, searchTimer;
const canEdit = computed(() => (props.order.canEnterOrder === true) && !(props.order.orderReviewVerified ?? props.order.contractLocked) && !['completed', 'cancelled'].includes(props.order.orderLifecycle));
const dirty = computed(() => editing.value && JSON.stringify(draft.value) !== saved.value);
useUnsavedChangesGuard(() => dirty.value || busy.value);
watch([dirty, busy], () => emit('blocked', dirty.value || busy.value));
const details = computed(() => props.order.contractDetails || {});
const lines = computed(() => editing.value ? draft.value.productLines || [] : details.value.productLines || []);
const money = value => Number(value || 0).toLocaleString('zh-CN', { style: 'currency', currency: 'CNY' });
async function edit() {
  if (!canEdit.value || busy.value || editing.value) return;
  draft.value = {
    name: props.order.name || '', companyEntityId: props.order.companyEntityId || props.order.companyBusinessInfo?.id || '',
    deliveryAddress: details.value.delivery?.address || '',
    productLines: JSON.parse(JSON.stringify(details.value.productLines || [])).map(row => ({ ...row, salePrice: row.salePrice ?? row.unitPrice ?? 0 })),
  };
  saved.value = JSON.stringify(draft.value); editing.value = true; error.value = ''; notice.value = '';
  companyLoading.value = true;
  try { companies.value = await loadCompanyEntities(); }
  catch (failure) { error.value = failure.message; }
  finally { companyLoading.value = false; }
}
function searchProducts(value = '') {
  clearTimeout(searchTimer); const current = ++searchSequence; productLoading.value = true; productError.value = '';
  searchTimer = setTimeout(async () => {
    try { const result = await loadCrmProducts({ q: value, pageSize: 50 }); if (current === searchSequence) products.value = result.items; }
    catch (failure) { if (current === searchSequence) productError.value = failure.message; }
    finally { if (current === searchSequence) productLoading.value = false; }
  }, 200);
}
function addProduct() {
  const row = products.value.find(item => String(item.id || item.productId) === productId.value);
  if (!row) return;
  draft.value.productLines.push({ id: crypto.randomUUID(), productId: row.id || row.productId, productName: row.productName || row.name || '', specModel: row.specModel || row.specification || row.model || '', kingdeeCode: row.kingdeeCode || '', brandModel: row.brandModel || row.brand || '', unit: row.unit || row.quantityUnit || '件', quantity: 1, salePrice: row.salePrice ?? row.unitPrice ?? row.price ?? 0, taxRate: row.taxRate ?? 13 });
  productId.value = '';
}
async function save() {
  if (busy.value || !canEdit.value || !editing.value) return;
  error.value = ''; notice.value = '';
  if (!draft.value.name.trim()) { error.value = '请填写订单名称'; return; }
  if (!draft.value.companyEntityId) { error.value = '请选择我司主体'; return; }
  if (draft.value.productLines.some(row => !row.productName?.trim() || !row.unit?.trim() || !(Number(row.quantity) > 0) || !Number.isFinite(Number(row.quantity)) || String(row.salePrice ?? '').trim() === '' || String(row.taxRate ?? '').trim() === '' || !Number.isFinite(Number(row.salePrice)) || Number(row.salePrice) < 0 || !Number.isFinite(Number(row.taxRate)) || Number(row.taxRate) < 0 || Number(row.taxRate) > 100)) { error.value = '请核对产品名称、单位、数量、单价和税率'; return; }
  const company = companies.value.find(row => String(row.id) === draft.value.companyEntityId);
  busy.value = true;
  try {
    await updateCrmContract(props.order.id, {
      name: draft.value.name, customerId: props.order.customerId, customerName: props.order.customerName,
      companyEntityId: draft.value.companyEntityId, companyBusinessInfo: company,
      sellerName: company?.companyName || props.order.sellerName,
      contractDetails: { ...details.value, productLines: draft.value.productLines.map(row => ({ ...row, unitPrice: Number(row.salePrice), salePrice: Number(row.salePrice) })), delivery: { ...(details.value.delivery || {}), address: draft.value.deliveryAddress } },
      updatedAt: props.order.updatedAt,
    });
    editing.value = false; notice.value = '订单资料已保存'; emit('changed');
  } catch (failure) { error.value = failure.message || '保存失败，当前输入已保留'; }
  finally { busy.value = false; }
}
function cancel() { if (busy.value) return; if (dirty.value) discardOpen.value = true; else editing.value = false; }
onBeforeUnmount(() => { ++searchSequence; clearTimeout(searchTimer); emit('blocked', false); });
</script>

<template>
  <section class="space-y-4 py-4" aria-label="订单资料与产品" :aria-busy="busy">
    <p v-if="error" role="alert" class="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">{{ error }}</p>
    <p v-if="notice" role="status" class="text-sm text-blue-700">{{ notice }}</p>
    <div class="rounded-lg border border-slate-200 bg-white p-5">
      <div class="flex items-center justify-between"><h3 class="text-sm font-semibold">订单信息</h3><button v-if="canEdit && !editing && !externalActions" type="button" class="secondary-button" @click="edit">编辑订单资料</button></div>
      <div class="mt-4 grid grid-cols-2 gap-4 text-sm">
        <div><span class="text-xs text-slate-500">订单编号</span><p class="mt-1 font-medium">{{ order.orderNumber }}</p></div>
        <div><span class="text-xs text-slate-500">来源商机</span><p class="mt-1">{{ order.opportunityName || '直接新增' }}</p></div>
        <label class="col-span-2"><span class="text-xs text-slate-500">订单名称</span><input v-if="editing" v-model="draft.name" class="order-field" aria-label="订单名称" maxlength="255" :disabled="busy" /><p v-else class="mt-1 font-medium">{{ order.name }}</p></label>
        <div><span class="text-xs text-slate-500">客户</span><p class="mt-1">{{ order.customerName || '尚未关联客户' }}</p></div>
        <div><span class="text-xs text-slate-500">我司主体</span><PlatformSearchSelect v-if="editing" :model-value="draft.companyEntityId" :options="companies.map(row => ({ value: String(row.id), label: row.companyName }))" :loading="companyLoading" :disabled="busy" aria-label="订单我司主体" @change="draft.companyEntityId = $event" /><p v-else class="mt-1">{{ order.sellerName || '未设置' }}</p></div>
        <div><span class="text-xs text-slate-500">有效订单金额</span><p class="mt-1 font-medium">{{ money(order.contractAmount) }}</p></div>
        <div><span class="text-xs text-slate-500">金额依据</span><p class="mt-1">已签主合同与金额变更协议</p></div>
        <label class="col-span-2"><span class="text-xs text-slate-500">收货地址和收货人</span><textarea v-if="editing" v-model="draft.deliveryAddress" class="order-field min-h-20" aria-label="订单收货信息" :disabled="busy" /><p v-else class="mt-1 whitespace-pre-wrap">{{ details.delivery?.address || '未设置' }}</p></label>
      </div>
    </div>
    <div class="rounded-lg border border-slate-200 bg-white p-5">
      <h3 class="text-sm font-semibold">订单产品</h3>
      <div v-if="editing" class="mt-3 flex gap-2"><PlatformSearchSelect :model-value="productId" :options="products.map(row => ({ value: String(row.id || row.productId), label: row.productName || row.name, description: row.specModel || row.specification }))" :loading="productLoading" :disabled="busy" aria-label="选择订单产品" placeholder="搜索并添加产品" @change="productId = $event" @focusin="searchProducts('')" @input="searchProducts($event.target.value)" /><button type="button" class="secondary-button" :disabled="busy || !productId" @click="addProduct">添加产品</button></div>
      <p v-if="productError" role="alert" class="mt-2 text-sm text-red-600">{{ productError }}</p>
      <div class="mt-3 overflow-x-auto"><table class="w-full text-left text-sm" aria-label="订单产品明细"><thead class="bg-slate-50 text-xs text-slate-600"><tr><th class="p-2">产品名称</th><th class="p-2">规格型号</th><th class="p-2">单位</th><th class="p-2">数量</th><th class="p-2">含税单价</th><th class="p-2">税率（%）</th><th v-if="editing" class="p-2">操作</th></tr></thead><tbody>
        <tr v-for="(row, index) in lines" :key="row.id || index" class="border-b border-slate-100">
          <td v-for="field in [{ key: 'productName', label: '产品名称' }, { key: 'specModel', label: '规格型号' }, { key: 'unit', label: '单位' }, { key: 'quantity', label: '数量', type: 'number' }, { key: 'salePrice', label: '含税单价', type: 'number' }, { key: 'taxRate', label: '税率', type: 'number' }]" :key="field.key" class="p-2"><input v-if="editing" v-model="row[field.key]" class="order-field min-w-20" :type="field.type || 'text'" :step="field.key === 'quantity' ? '0.001' : '0.01'" :min="field.type ? 0 : undefined" :aria-label="`第${index + 1}行${field.label}`" :disabled="busy" /><span v-else>{{ row[field.key] ?? '—' }}</span></td>
          <td v-if="editing" class="p-2"><button type="button" class="text-red-600" :aria-label="`移除第${index + 1}行产品`" :disabled="busy" @click="draft.productLines.splice(index, 1)">移除</button></td>
        </tr>
      </tbody></table></div>
      <p v-if="!lines.length" class="py-4 text-sm text-slate-500">暂无产品，补齐产品后可按实际数量分批发货。</p>
    </div>
    <div v-if="editing" class="flex justify-center gap-2"><button type="button" class="secondary-button" :disabled="busy" @click="cancel">取消</button><button type="button" class="primary-button" :disabled="busy || !dirty" @click="save">{{ busy ? '保存中…' : '保存订单资料' }}</button></div>
    <UnsavedChangesDialog :open="discardOpen" @cancel="discardOpen = false" @confirm="discardOpen = false; editing = false" />
  </section>
</template>

<style scoped>
@reference "../../styles.css";
.order-field { @apply mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800 outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100 disabled:bg-slate-50; }
</style>
