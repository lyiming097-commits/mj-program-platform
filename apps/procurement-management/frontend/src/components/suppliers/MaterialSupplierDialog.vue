<script setup>
import { computed, onScopeDispose, ref, watch } from 'vue';
import PlatformSearchSelect from '@platform-ui/PlatformSearchSelect.vue';
import BusinessDialog from '../procurement/BusinessDialog.vue';
import FormField from '../procurement/FormField.vue';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import SupplierSupplyPagination from './SupplierSupplyPagination.vue';
import { supplierSupplyGateway as gateway } from '../../data/supplier-supply-gateway.js';
import { useProcurementBusiness } from '../../composables/procurement-business.js';
import { canUseBusiness } from '../../domain/access.js';
import { useProcurementToast } from '../../composables/useProcurementToast.js';

const props = defineProps({ material: Object, mode: String, suspended: Boolean, requestLeave: Function });
const emit = defineEmits(['close', 'saved', 'dirty-change', 'busy-change']);
const business = useProcurementBusiness(), feedback = useProcurementToast();
const removing = computed(() => props.mode === 'remove');
const allowed = computed(() => business.state.value.server?.access?.features?.materialSupplierMaintenance === true
  && business.writable?.value !== false && canUseBusiness(business.state.value));
const supplierId = ref(''), selected = ref(null), kind = ref(props.material.supply?.kind || 'purchase');
const term = ref(''), page = ref(1), totalPages = ref(1), rows = ref([]);
const loading = ref(false), loadError = ref(''), saving = ref(false), error = ref('');
const dirty = computed(() => !removing.value && Boolean(supplierId.value || kind.value !== (props.material.supply?.kind || 'purchase')));
const options = computed(() => {
  const values = new Map(rows.value.map(row => [row.id, row]));
  if (selected.value) values.set(selected.value.id, selected.value);
  return [...values.values()].map(row => ({value:row.id, label:row.name, description:row.code}));
});
watch(supplierId, value => { selected.value = rows.value.find(row => row.id === value) || selected.value; });
watch(dirty, value => emit('dirty-change', value), {immediate:true, flush:'sync'});
watch(saving, value => emit('busy-change', value), {flush:'sync'});
let controller = null, timer, command = null;
async function load() {
  controller?.abort();
  const current = new AbortController(); controller = current;
  loading.value = true; loadError.value = '';
  try {
    const result = await gateway.suppliers({q:term.value, page:page.value, pageSize:20}, {signal:current.signal});
    if (controller !== current || current.signal.aborted) return;
    rows.value = result.items; totalPages.value = result.totalPages;
  } catch (cause) { if (!current.signal.aborted) loadError.value = cause.message || '供应商加载失败'; }
  finally { if (controller === current) loading.value = false; }
}
watch(term, () => { clearTimeout(timer); controller?.abort(); rows.value=[]; page.value=1; loading.value=true; timer=setTimeout(load,250); });
function changePage(value) { if (!loading.value) {page.value=value;void load();} }
function close() { if (!saving.value) props.requestLeave ? props.requestLeave(() => emit('close')) : emit('close'); }
async function save() {
  if (saving.value || !allowed.value) return;
  if (!removing.value && !supplierId.value) {error.value='请选择供应商。';return;}
  const body = removing.value ? {itemId:props.material.itemId, expectedVersion:Number(props.material.supply.version)}
    : {supplierId:supplierId.value, itemIds:[props.material.itemId], kind:kind.value, enabled:true, isPreferred:false, note:''};
  const signature = JSON.stringify(body);
  if (command?.signature !== signature) command = {signature, body:{...body, operationId:crypto.randomUUID()}};
  saving.value=true; error.value='';
  try {
    if (removing.value) await gateway.remove(props.material.supply.id, command.body);
    else await gateway.create(command.body);
    emit('dirty-change',false);
    feedback.success(removing.value ? '已删除该物料的供应商供货关系' : '已添加物料供应商');
    emit('saved'); emit('close');
  } catch (cause) {error.value=cause.message || '操作失败，请重试。';}
  finally {saving.value=false;}
}
onScopeDispose(() => {clearTimeout(timer);controller?.abort();emit('dirty-change',false);emit('busy-change',false);});
if (!removing.value) void load();
</script>

<template>
  <BusinessDialog open panel-class="pm-material-supplier-dialog" :title="removing?'删除物料供应商':'添加物料供应商'" :subtitle="`${material.itemCode} · ${material.itemName} · ${material.unit}`" :busy="saving" :suspended="suspended" @close="close">
    <form class="pm-dialog-form" @submit.prevent="save">
      <div class="pm-dialog-body">
        <template v-if="removing">
          <p>确认删除“{{material.supply.supplierName}}”对该物料的{{material.supply.kind==='outsource'?'委外加工':'普通供货'}}关系？</p>
          <p class="pm-inline-warning">全部账套将共用此变更，该关系不再参与新单推荐和制单校验。供应商主档、其他物料关系及历史单据保留。</p>
        </template>
        <template v-else>
          <p class="pm-inline-info">从共享供应商档案中选择，添加后全部账套共用该供货关系。</p>
          <ProcurementDisabledHint region :disabled="saving||!allowed" reason="正在保存或当前身份无维护权限。" label="物料供应商资料">
            <fieldset class="pm-flow-preparation-fields" :disabled="saving||!allowed">
              <div class="pm-form-grid">
                <FormField label="搜索供应商" wide><input v-model="term" type="search" aria-label="搜索供应商档案" placeholder="名称或编码"/></FormField>
                <p v-if="loading" role="status" class="pm-inline-info pm-form-full">正在读取供应商…</p>
                <p v-if="loadError" role="alert" class="pm-error pm-form-full">{{loadError}} <button type="button" class="pm-link-button" @click="load">重试供应商</button></p>
                <FormField label="供应商" required><PlatformSearchSelect v-model="supplierId" v-validation-field="{key:'supplierId',value:supplierId}" :options="options" aria-label="选择供货供应商" :menu-z-index="180" required/></FormField>
                <FormField label="供货类型" required><PlatformSearchSelect v-model="kind" :options="[{value:'purchase',label:'普通供货'},{value:'outsource',label:'委外加工'}]" aria-label="新增供货类型" :searchable="false" :clearable="false" :menu-z-index="180"/></FormField>
              </div>
              <SupplierSupplyPagination :page="page" :total-pages="totalPages" :loading="loading" @change="changePage"/>
            </fieldset>
          </ProcurementDisabledHint>
        </template>
        <p v-if="error" role="alert" class="pm-error">{{error}}</p>
      </div>
      <footer class="pm-dialog-footer">
        <ProcurementDisabledHint :disabled="saving" reason="正在保存，请稍候。"><button type="button" class="pm-button" :disabled="saving" @click="close">取消</button></ProcurementDisabledHint>
        <ProcurementDisabledHint :disabled="saving||!allowed" :reason="saving?'正在保存，请稍候。':'当前身份无维护权限或需配套后端更新。'"><button type="submit" class="pm-button" :class="removing?'pm-danger':'pm-primary'" :disabled="saving||!allowed">{{saving?'正在保存…':removing?'确认删除':'添加供应商'}}</button></ProcurementDisabledHint>
      </footer>
    </form>
  </BusinessDialog>
</template>
