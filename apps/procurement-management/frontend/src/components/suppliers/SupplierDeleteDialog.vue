<script setup>
import { computed, onScopeDispose, ref, watch } from 'vue';
import BusinessDialog from '../procurement/BusinessDialog.vue';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import { supplierSupplyGateway as gateway } from '../../data/supplier-supply-gateway.js';
import { useProcurementBusiness } from '../../composables/procurement-business.js';
import { canUseBusiness } from '../../domain/access.js';
import { useProcurementToast } from '../../composables/useProcurementToast.js';

const props = defineProps({ supplierId: String, suspended: Boolean });
const emit = defineEmits(['close', 'deleted', 'busy-change']);
const business = useProcurementBusiness(), feedback = useProcurementToast();
const loading = ref(false), saving = ref(false), error = ref(''), supplier = ref(null);
const allowed = computed(() => business.state.value.server?.access?.features?.supplierDeletion === true
  && business.writable?.value !== false && canUseBusiness(business.state.value));
watch(saving, value => emit('busy-change', value), { flush: 'sync' });
let controller, command;
async function load() {
  if (saving.value) return;
  controller?.abort(); const current = new AbortController(); controller = current;
  loading.value = true; error.value = ''; supplier.value = null; command = null;
  try {
    const result = await gateway.supplierDeletion(props.supplierId, { signal: current.signal });
    if (!current.signal.aborted) supplier.value = result;
  } catch (cause) { if (!current.signal.aborted) error.value = cause.message || '删除条件读取失败，请重试。'; }
  finally { if (controller === current) loading.value = false; }
}
async function remove() {
  if (loading.value || saving.value || !allowed.value || !supplier.value?.canDelete) return;
  command ||= { operationId: crypto.randomUUID(), expectedVersion: Number(supplier.value.version) };
  saving.value = true; error.value = '';
  try {
    await gateway.deleteSupplier(props.supplierId, command);
    feedback.success(`已删除供应商“${supplier.value.name}”`);
    emit('deleted');
  } catch (cause) { error.value = cause.message || '删除失败，请重试。'; }
  finally { saving.value = false; }
}
onScopeDispose(() => { controller?.abort(); emit('busy-change', false); });
void load();
</script>

<template>
  <BusinessDialog open title="删除供应商" :suspended="suspended" :busy="saving" @close="emit('close')">
    <div class="pm-dialog-body">
      <p v-if="loading" role="status">正在核对供应商及业务引用…</p>
      <template v-if="supplier">
        <p>确认删除供应商“{{supplier.name}}”（{{supplier.code}}）？</p>
        <p class="pm-inline-warning">供应商由全部账套共用。删除后无法再选择该供应商，合作资料及默认结算设置一并删除，审计记录保留。</p>
        <p v-if="!supplier.canDelete" role="alert" class="pm-error">已有以下引用，不能删除：{{supplier.blockingReferences.join('、')}}。请先核对处理相关记录。</p>
      </template>
      <p v-if="error" role="alert" class="pm-error">{{error}}</p>
      <ProcurementDisabledHint v-if="!loading && (error || supplier?.canDelete===false)" :disabled="saving" reason="正在删除供应商，请等待操作完成。">
        <button type="button" class="pm-link-button" :disabled="saving" @click="load">重新核对删除条件</button>
      </ProcurementDisabledHint>
    </div>
    <footer class="pm-dialog-footer">
      <ProcurementDisabledHint :disabled="saving" reason="正在删除供应商，请等待操作完成。">
        <button type="button" class="pm-button" :disabled="saving" @click="emit('close')">取消</button>
      </ProcurementDisabledHint>
      <ProcurementDisabledHint :disabled="loading || saving || !allowed || !supplier?.canDelete" :reason="!allowed?'当前身份无删除权限或后端尚未支持删除。':!supplier?.canDelete?'请先完成引用核对；有业务引用的供应商不能删除。':'正在删除，请稍候。'">
        <button type="button" class="pm-button pm-danger" :disabled="loading || saving || !allowed || !supplier?.canDelete" @click="remove">{{saving?'正在删除…':'确认删除供应商'}}</button>
      </ProcurementDisabledHint>
    </footer>
  </BusinessDialog>
</template>
