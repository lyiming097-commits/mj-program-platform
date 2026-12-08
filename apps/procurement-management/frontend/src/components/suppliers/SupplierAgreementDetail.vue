<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import PlatformDetailDrawer from '../common/ValidatedDetailDrawer.vue';
import {Handshake, X} from '@lucide/vue';
import {money, agreementStatus, agreementType} from '../../domain/supplier-relations.js';

defineProps({row:Object, suspended:Boolean, canWrite:Boolean, busy:Boolean});
const emit=defineEmits(['close','request']);

</script>
<template>
  <PlatformDetailDrawer :open="Boolean(row)" :suspended="suspended" labelled-by="pm-supplier-agreement-detail-title" @close="!busy&&emit('close')"><template v-if="row">
    <header class="pm-drawer-header" data-supplier-drawer="agreement-detail"><span class="pm-drawer-icon"><Handshake :size="21"/></span><div><h2 id="pm-supplier-agreement-detail-title">{{('商务约定详情')}}</h2><p>{{row.itemName || agreementType(row.agreementType)}} · {{agreementStatus(row.summaryStatus)}}</p></div><ProcurementDisabledHint  :disabled="busy" reason="正在办理或读取数据，请稍候再操作。"><button type="button" class="pm-icon-button" :aria-label="('关闭商务约定详情')" :disabled="busy" @click="emit('close')"><X :size="18"/></button></ProcurementDisabledHint></header>
    <div class="pm-drawer-body"><section class="pm-info-section"><h3>约定内容与进度</h3><dl class="pm-fields-grid"><template v-for="[label,value] in [['类型',agreementType(row.agreementType)],['累计指标',row.metric==='amount'?'采购金额':'采购数量'],['物料',row.itemName || '本供应商全部商品'],['编码',row.itemCode],['型号',row.model],['门槛',row.metric==='amount'?money(row.thresholdAmount):`${formatDecimal(row.thresholdQuantity)} ${row.unit}`],['已累计',row.metric==='amount'?money(row.progress):`${formatDecimal(row.progress)} ${row.unit}`],['有效期',`${row.effectiveFrom} 至 ${row.effectiveTo}`],['约定返还',row.returnAmount==null?'未约定金额':money(row.returnAmount)],['已兑现',money(row.receiptAmount)],['剩余待兑现',money(row.remainingAmount)],['兑现方式',row.fulfillmentMethod],['负责人',row.ownerName],['约定依据',row.basis]]" :key="label"><dt>{{label}}</dt><dd>{{value || '未记录'}}</dd></template></dl></section><p class="pm-inline-info">累计按约定有效期内有效采购计算，不受概览日期筛选影响。申请跟进不代表退款到账或已抵扣。</p></div>
    <footer class="pm-drawer-actions pm-supplier-agreement-footer"><ProcurementDisabledHint  :disabled="busy" reason="正在办理或读取数据，请稍候再操作。"><button type="button" class="pm-button pm-button-secondary" :disabled="busy" @click="emit('close')">关闭</button></ProcurementDisabledHint><ProcurementDisabledHint v-if="canWrite&&row.status==='active'&&row.achieved" :disabled="busy" reason="正在办理或读取数据，请稍候再操作。"><button  type="button" class="pm-button" :disabled="busy" @click="emit('request',row)">申请跟进</button></ProcurementDisabledHint></footer>
  </template></PlatformDetailDrawer>
</template>
