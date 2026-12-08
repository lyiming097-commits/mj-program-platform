<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import { readOnlyReason } from '../../domain/disabled-reasons.js';

import { computed,ref } from 'vue';
import DataTable from './DataTable.vue';
import StatusBadge from './StatusBadge.vue';
import { preparationTargets,preparationActionRule } from '../../domain/preparation.js';
import { productNodeRatio,targetNodeRatio,ratioPercent } from '../../domain/execution.js';
import { canPurchase,canUseBusiness } from '../../domain/access.js';
import { technicalReadiness } from '../../domain/technical-readiness.js';
const props=defineProps({task:Object,state:Object,writable:Boolean,productId:String});
const emit=defineEmits(['action','bom','purchase']);
const custom=ref('');
const targets=computed(()=>preparationTargets(props.state,props.task));
const editable=computed(()=>props.writable&&props.task.receivedAt&&props.task.stage!=='completed'&&(canPurchase(props.state)||canUseBusiness(props.state)));
const columns=[['name','产品名称（带编码）',225],['brand','品牌',105],['unit','单位',75],['quantity','数量',85],['custom','定制标识',100],['drawing','图纸情况',105],['bom','BOM情况',105],['status','完成状态',155],['actions','本阶段操作内容',400]].map(([key,label,width])=>({key,label,width}));
function completion(product,target){
 const ratio=target?targetNodeRatio(target,'purchase',product):productNodeRatio(props.state,props.task,product,'purchase');
 const ready=target?target.kit?.remaining>0:targets.value.some(row=>row.product.id===product.id&&row.kit?.remaining>0);
 return ratio>=1?'备料完成 100%':ready?`可装配 · 备料 ${ratioPercent(ratio)}%`:ratio?`备料 ${ratioPercent(ratio)}%`:'待备料';
}
const rows=computed(()=>props.task.products.filter(product=>!props.productId||product.id===props.productId).map(product=>({
 id:product.id,product,target:targets.value.find(target=>target.product.id===product.id),name:product.name,
 brand:product.brand||product.brandModel||product.purchaseIdentity?.brand||'未匹配',unit:product.unit,
 quantity:product.quantity,custom:product.custom,status:completion(product),
})));
function open(row,action){emit('action',action==='库存调用'?'inventoryCall':'preparation',{taskId:props.task.id,productId:row.product.id,splitId:row.target?.splitId||'',action});}
const customProduct=computed(()=>props.task.products.find(product=>product.id===custom.value));
const labels={grade:'适用年级',logo:'标识 / LOGO',packaging:'包装要求',acceptance:'验收要求',notes:'定制说明',files:'定制附件',confirmFiles:'客户确认附件'};
</script>
<template>
 <section class="pm-info-section" aria-label="备料操作">
  <div class="pm-section-heading"><div><h3>备料操作</h3><p class="pm-muted">逐条产品处理；库存调用与成品采购、零部件采购、车间生产互斥。</p></div><ProcurementDisabledHint :disabled="!editable" :reason="!writable ? readOnlyReason(state) : !task.receivedAt ? '请先接收待办理的产品。' : task.stage === 'completed' ? '任务已归档，不能继续备料。' : '当前账号没有备料办理权限。'"><button type="button" class="pm-button" :disabled="!editable" @click="emit('bom',task.id)">BOM拆料与分流</button></ProcurementDisabledHint></div>
  <p v-if="!task.receivedAt" class="pm-inline-warning">请完成接单审批并接收任务后处理备料。</p>
  <DataTable :columns="columns" :rows="rows" label="备料操作产品表" empty-text="该订单暂无产品明细。"><template #cell="{row,column,value}">
   <div v-if="column.key==='name'" class="pm-cell-stack" ><strong>{{value}}</strong><small>{{row.product.code||row.product.purchaseIdentity?.code||row.product.id}}</small></div>
   <template v-else-if="column.key==='custom'"><button v-if="row.custom" type="button" class="pm-link" @click="custom=custom===row.product.id?'':row.product.id">定制</button><span v-else>标准</span></template>
   <ProcurementDisabledHint v-else-if="['drawing','bom'].includes(column.key)" :disabled="!writable||!canUseBusiness(state)" :reason="(!writable) ? (readOnlyReason(state)) : (!canUseBusiness(state)) ? ('当前账号没有办理该采购任务的岗位权限。') : ''"><button type="button" class="pm-link" :aria-pressed="technicalReadiness(task,row.product,null,column.key).done" :title="`点击切换为${technicalReadiness(task,row.product,null,column.key).next}`" :disabled="!writable||!canUseBusiness(state)" @click="emit('action','toggleTechnical',{taskId:task.id,productId:row.product.id,splitId:'',kind:column.key})">{{technicalReadiness(task,row.product,null,column.key).label}}</button></ProcurementDisabledHint>
   <StatusBadge v-else-if="column.key==='status'" :value="value"/>
   <div v-else-if="column.key==='actions'" class="pm-toolbar"><ProcurementDisabledHint v-for="action in ['库存调用','成品采购','零部件采购','车间生产']" :key="action" :disabled="!editable||!preparationActionRule(row.product,row.target,action).canOpen" :reason="(!editable) ? (!writable ? readOnlyReason(state) : !task.receivedAt ? '请先接收待办理的产品。' : task.stage === 'completed' ? '任务已归档，不能继续备料。' : '当前账号没有备料办理权限。') : (!preparationActionRule(row.product,row.target,action).canOpen) ? (preparationActionRule(row.product,row.target,action).reason) : ''"><button type="button" class="pm-button pm-small" :disabled="!editable||!preparationActionRule(row.product,row.target,action).canOpen" :title="preparationActionRule(row.product,row.target,action).reason||'点击填写详细执行内容'" @click="open(row,action)"><span aria-hidden="true">{{preparationActionRule(row.product,row.target,action).started?'✓':preparationActionRule(row.product,row.target,action).reason?'×':'□'}}</span>{{action}}</button></ProcurementDisabledHint></div>
   <span v-else>{{column.key==='quantity'?formatDecimal(value):value??'—'}}</span>
  </template></DataTable>
  <section v-if="customProduct" class="pm-info-section" aria-label="定制内容"><h4>{{customProduct.name}} · 定制内容</h4><p>{{customProduct.requirement||'定制要求待确认'}}</p><dl class="pm-fields-grid"><div v-for="(value,key) in customProduct.customDetails||{}" :key="key"><dt>{{labels[key]||key}}</dt><dd>{{Array.isArray(value)?value.join('、'):value||'未填写'}}</dd></div></dl></section>
 </section>
</template>
