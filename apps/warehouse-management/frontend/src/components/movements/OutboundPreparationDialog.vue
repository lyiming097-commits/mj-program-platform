<script setup>
import WarehouseFieldLabel from "@/components/common/WarehouseFieldLabel.vue";
import {computed,reactive,ref,watch} from "vue";
import WarehouseDialog from "@/components/common/WarehouseDialog.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import {useDraftTransition} from "@/composables/useDraftTransition.js";
import {useWarehouseStore} from "@/data/warehouseStore.js";
import {availableQuantity} from "@/data/warehouseSelectors.js";
import WarehouseEntitySelect from '@/components/common/WarehouseEntitySelect.vue';
const props=defineProps({record:Object,suspended:Boolean});
const emit=defineEmits(["close","saved","dirty-change","busy-change"]);
const {state,actions}=useWarehouseStore();
const draft=reactive({lines:props.record.items.map(line=>({id:line.id,balanceId:line.stockId||""}))});
const snapshot=ref(JSON.stringify(draft)),busy=ref(false),error=ref(""),confirmOpen=ref(false);
const committed=ref(false);
const dirty=computed(()=>JSON.stringify(draft)!==snapshot.value);
const transition=useDraftTransition({dirty,busy,confirmOpen});
function stocks(line){return state.stock.filter(row=>row.companyId===props.record.companyId&&row.materialId===line.materialId&&availableQuantity(row)>0&&["正常"].includes(row.status));}
watch(dirty,value=>emit("dirty-change",value));watch(busy,value=>emit("busy-change",value),{flush:"sync"});
function closeNow(){snapshot.value=JSON.stringify(draft);emit("dirty-change",false);emit("close");}
async function submit(){if(busy.value||committed.value||state.meta.companyId==='all')return;busy.value=true;const result=await actions.prepareSalesShipment(props.record.id,draft.lines);busy.value=false;if(!result.ok){error.value=result.message;return;}emit("saved",result);if(result.refreshRequired){committed.value=true;error.value=result.message;snapshot.value=JSON.stringify(draft);return;}closeNow();}
defineExpose({discardPendingChanges:()=>{transition.cancel();closeNow();}});
</script>
<template>
  <WarehouseDialog :requirements-readonly="committed" :open="true" title="销售出库备货" :subtitle="record.number" :busy="busy" :suspended="suspended||confirmOpen" :confirm-disabled="committed||state.meta.companyId==='all'" :confirm-disabled-reason="state.meta.companyId === 'all' ? '全部公司仅供查看，请先选择具体公司' : (committed ? '本次操作已成功，请勿重复提交；数据未刷新时请重新加载' : ('请完成必填信息并选择可办理明细'))" confirm-text="备货完成" :confirmation="{ title: '确认完成销售出库备货吗？', message: '确认后只保存批次和库位，不扣减库存；确认出库时才记账。', confirmText: '确认完成备货' }" wide movement @close="transition.request(closeNow)" @confirm="submit">
    <p v-if="error" class="wm-form-error" role="alert">{{ error }}</p>
    <div class="wm-movement-form-stack">
      <section class="wm-movement-form-card"><header><h3>备货说明</h3></header><p class="wm-detail-note">需求数量来自销售下推。备货仅保存批次和库位，确认出库时才扣减库存。</p></section>
      <section class="wm-movement-form-card"><header><h3>备货明细</h3></header>
        <div class="wm-movement-flow-table"><table><thead><tr><th>物料</th><th>下推数量</th><th><WarehouseFieldLabel required>库存位置与批次</WarehouseFieldLabel></th></tr></thead><tbody><tr v-for="(line,index) in record.items" :key="line.id"><td>{{ line.code }} · {{ line.name }}</td><td>{{ line.quantity }} {{ line.unit }}</td><td><WarehouseEntitySelect v-model="draft.lines[index].balanceId" resource="inventory/balances" :filters="{materialId:line.materialId,minAvailable:'0.000001'}" :label="`${line.code} 备货库存`" :disabled="busy" :disabled-reason="'正在处理当前操作，请稍候'" required :unavailable="stock=>!['正常'].includes(stock.status)" :display="stock=>`${stock.warehouse} / ${stock.location} / ${stock.batch} · 可用 ${availableQuantity(stock)}`" /></td></tr></tbody></table></div>
      </section>
    </div>
  </WarehouseDialog>
  <UnsavedChangesDialog :open="confirmOpen" @cancel="transition.cancel" @confirm="transition.confirm" />
</template>
