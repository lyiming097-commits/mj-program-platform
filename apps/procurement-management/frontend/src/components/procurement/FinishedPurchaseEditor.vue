<script setup>
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';

import FormField from './FormField.vue';
import SupplierHistorySelect from './SupplierHistorySelect.vue';
import PreparationArrivalRecords from './PreparationArrivalRecords.vue';
import { contractAmount } from '../../domain/contracts.js';
import { money } from '../../domain/constants.js';
defineProps({ draft: Object, errors: Object, purchase: Object });
const emit = defineEmits(['contract','action']);
</script>
<template>
 <div class="pm-form-grid">
  <FormField label="成品名称" required :error="errors.itemName"><ProcurementDisabledHint :disabled="Boolean(draft.locked)" reason="该采购登记已进入执行流程，不能直接修改；请在关联采购单中维护。"><input v-validation-field="{ key: 'itemName', value: draft.itemName }" v-model="draft.itemName" :readonly="draft.locked" :tabindex="(draft.locked) ? -1 : undefined"/></ProcurementDisabledHint></FormField>
  <FormField label="采购数量" required :error="errors.purchaseQty"><ProcurementDisabledHint :disabled="Boolean(draft.locked)" reason="该采购登记已进入执行流程，不能直接修改；请在关联采购单中维护。"><input v-validation-field="{ key: 'purchaseQty', value: draft.purchaseQty }" v-model="draft.purchaseQty" type="number" min="1" step="1" :readonly="draft.locked" :tabindex="(draft.locked) ? -1 : undefined"/></ProcurementDisabledHint></FormField>
  <FormField label="单位"><ProcurementDisabledHint :disabled="Boolean(draft.locked)" reason="该采购登记已进入执行流程，不能直接修改；请在关联采购单中维护。"><input v-validation-field="{ key: 'quantityUnit', value: draft.quantityUnit }" v-model="draft.quantityUnit" :readonly="draft.locked" :tabindex="(draft.locked) ? -1 : undefined"/></ProcurementDisabledHint></FormField>
  <FormField label="采购单位" required :error="errors.supplier"><SupplierHistorySelect v-model="draft.supplier" :candidates="draft.supplierCandidates" :suggested="draft.suggestedSupplier" :disabled="draft.locked" @price="draft.unitPrice=$event"/></FormField>
  <FormField label="采购单价" required :error="errors.unitPrice"><ProcurementDisabledHint :disabled="Boolean(draft.locked)" reason="该采购登记已进入执行流程，不能直接修改；请在关联采购单中维护。"><input data-money="true" v-validation-field="{ key: 'unitPrice', value: draft.unitPrice }" v-model="draft.unitPrice" type="text" inputmode="decimal" min="0" step="0.000001" :readonly="draft.locked" :tabindex="(draft.locked) ? -1 : undefined"/></ProcurementDisabledHint></FormField>
  <FormField label="采购金额"><output>{{money(contractAmount(draft.purchaseQty||'0',draft.unitPrice||'0'))}}</output></FormField>
  <FormField label="要求到货时间" required :error="errors.arrivalDate"><ProcurementDisabledHint :disabled="Boolean(draft.locked)" reason="该采购登记已进入执行流程，不能直接修改；请在关联采购单中维护。"><input v-validation-field="{ key: 'arrivalDate', value: draft.arrivalDate }" v-model="draft.arrivalDate" type="date" :readonly="draft.locked" :tabindex="(draft.locked) ? -1 : undefined"/></ProcurementDisabledHint></FormField>
  <FormField label="实际到货时间"><input v-validation-field="{ key: [].join('.'), value: draft.actualArrivalAt||'' }" :value="draft.actualArrivalAt||''" type="date" readonly/></FormField>
  <FormField v-for="[label,value] in [['采购总数量',draft.purchaseQty],['已累计完成数',draft.completedQty],['本次到货数量',0],['当前剩余数',Math.max(0,Number(draft.purchaseQty)-Number(draft.completedQty))]]" :key="label" :label="label"><input v-validation-field="{ key: [].join('.'), value: `${value||0} ${draft.quantityUnit}` }" :value="`${value||0} ${draft.quantityUnit}`" readonly/></FormField>
 </div>
 <p class="pm-muted">到货与检验由仓库登记，收到全部合格入库回执后可确认采购完毕。</p>
 <div class="pm-toolbar">
  <button type="button" class="pm-button" @click="emit('contract')">制作采购单</button>
  <ProcurementDisabledHint :disabled="purchase?.status!=='ordered'||Boolean(purchase?.warehouseDocument)" :reason="(purchase?.status!=='ordered') ? ('请先完成采购审批并下单，再下推仓库。') : (Boolean(purchase?.warehouseDocument)) ? ('该采购单已下推仓库，请查看同步状态和仓库回执。') : ''"><button type="button" class="pm-button" :disabled="purchase?.status!=='ordered'||Boolean(purchase?.warehouseDocument)" @click="emit('action','warehouseDispatch',{purchaseId:purchase.id})">下推仓库</button></ProcurementDisabledHint>
  <ProcurementDisabledHint :disabled="!purchase" reason="尚未生成采购合同，无法查看到货情况。"><button type="button" class="pm-button" :disabled="!purchase" @click="emit('action','purchase-execution',{purchaseId:purchase.id})">到货情况</button></ProcurementDisabledHint>
 </div>
 <PreparationArrivalRecords :records="draft.arrivalRecords" :total="Number(draft.purchaseQty)" :unit="draft.quantityUnit" finished/>
</template>
