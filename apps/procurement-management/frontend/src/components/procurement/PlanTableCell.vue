<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';


import { computed } from 'vue';
import StatusBadge from './StatusBadge.vue';
import { planRowDisplay } from '../../domain/purchase-plan.js';
import { canPurchase } from '../../domain/access.js';
const props=defineProps({row:Object, column:Object, state:Object, outsourcing:Boolean});
const emit=defineEmits(['open','action']);
const facts=computed(()=>planRowDisplay(props.state,props.row));
const editable=computed(()=>canPurchase(props.state));
const quantity=key=>formatDecimal(props.row.warehouseExact?.[key]??props.row[key]);
</script>
<template>
 <div v-if="column.key==='id'" class="pm-cell-stack"><button type="button" class="pm-cell-link" @click="emit('open',row.id)">{{row.number||row.id||'待制作采购单'}}</button><strong>{{row.name}}</strong><small>{{row.code}}{{row.model?' · '+row.model:''}}</small></div>
 <div v-else-if="column.key==='supplier'" class="pm-cell-stack"><strong>{{row.supplier}}</strong></div>
 <span v-else-if="column.key==='buyer'">{{row.buyer || '未分配'}}</span>
 <span v-else-if="column.key==='category'">{{row.category || '未分类'}}</span>
 <div v-else-if="column.key==='received'" class="pm-cell-stack"><strong>{{quantity('received')}}</strong><span>/ {{quantity('quantity')}} {{row.unit}}</span><strong>{{row.remaining?(outsourcing?'未回 ':'未到 ')+quantity('remaining'):(outsourcing?'已回齐':'已到齐')}}</strong><template v-if="outsourcing"><progress :value="row.received" :max="row.quantity" :aria-label="`已回库 ${facts.percent}%`"/><small>{{row.todayActual?'今日有回库':'累计回库'}} · {{facts.percent}}%</small></template><small v-if="row.warehouseAsOf">来源时间 {{row.warehouseAsOf}}</small></div>
 <div v-else-if="column.key==='due'" class="pm-cell-stack"><span>原定 {{row.due||'待确认'}}</span><span>预计 {{row.expectedDate||'待确认'}}</span><StatusBadge :value="row.arrivalStatus"/></div>
 <div v-else-if="column.key==='inspection'" class="pm-cell-stack"><span>合格入库</span><strong>{{quantity('stored')}} {{row.unit}}</strong><template v-if="row.pendingInspection"><span>待验</span><strong>{{quantity('pendingInspection')}} {{row.unit}}</strong></template><button v-if="row.abnormalQty" type="button" class="pm-link pm-text-danger" @click="emit('action','purchase-execution',{purchaseId:row.id})">{{row.quality==='damaged'?'损坏':'异常'}} {{quantity('abnormalQty')}} {{row.unit}}</button><small v-else-if="!row.received">待到货后验收</small><small v-else-if="row.inspectionApplicable===false">委外未提供质检事实</small><small v-else-if="!row.pendingInspection">仓库已检验</small><StatusBadge v-if="row.openReturns?.length" :value="`退货 ${formatDecimal(facts.returnQuantity)} ${row.unit}`"/></div>
 <div v-else-if="column.key==='purpose'" class="pm-cell-stack"><StatusBadge :value="row.purpose"/><template v-if="outsourcing"><span v-for="label in facts.taskLabels" :key="label">{{label}}</span><span v-if="!facts.taskLabels.length">{{row.purpose==='滚动备库'?'按库存滚动补充':'可独立跟进，无关联任务'}}</span></template><small>{{facts.source}}</small></div>
 <div v-else-if="column.key==='note'" class="pm-cell-stack"><ProcurementDisabledHint :disabled="!editable" :reason="'当前账号没有采购办理权限，需要采购人或主管岗位。'"><button type="button" class="pm-link" :disabled="!editable" title="填写延期原因和跟进备注" @click="emit('action','follow',{purchaseId:row.id})">{{facts.followText}}</button></ProcurementDisabledHint><small v-if="row.nextFollowDate">下次跟进 {{row.nextFollowDate}}</small></div>
 <div v-else-if="column.key==='action'" class="pm-cell-stack"><button type="button" class="pm-link" :data-purchase-entry="`followup:${row.id}`" @click="emit('open',{id:row.id,view:'order'})">{{outsourcing?'委外单办理':'采购单办理'}}</button><button v-if="outsourcing" type="button" class="pm-link" :data-purchase-entry="`followup-contract:${row.id}`" @click="emit('open',{id:row.id,view:'contract'})">委外合同办理</button><button type="button" class="pm-link" @click="emit('action','purchase-execution',{purchaseId:row.id})">查看 / 跟进</button><button v-if="!outsourcing&&row.returnAvailable>0&&editable" type="button" class="pm-link pm-text-danger" @click="emit('action','return',{purchaseId:row.id})">申请退货</button><button v-if="!outsourcing&&row.openReturns?.length" type="button" class="pm-link" @click="emit('action','purchase-execution',{purchaseId:row.id})">退货进展</button><small v-else-if="!outsourcing&&row.pendingInspection">等待仓库验货</small></div>
</template>
