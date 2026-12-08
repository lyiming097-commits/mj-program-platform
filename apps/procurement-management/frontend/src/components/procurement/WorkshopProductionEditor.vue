<script setup>
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import { formatStockQuantity } from '../../domain/stock-quantity.js';

import { computed,ref } from 'vue';
import QuantityPlanDifference from './QuantityPlanDifference.vue';
import DataTable from './DataTable.vue';
import FormField from './FormField.vue';
import PartProductionDetails from './PartProductionDetails.vue';
import { isContractCurrent } from '../../domain/contracts.js';
import { outsourcingAccess } from '../../domain/outsourcing.js';
import { configuredWorkshops } from '../../domain/outsourcing.js';
import { workshopNames } from '../../domain/workshop-production.js';
const props=defineProps({draft:Object,errors:Object,state:Object});
const emit=defineEmits(['contract','action']);
const selectedPart=ref(props.draft.focusPart||''),drawing=ref(false);
const part=computed(()=>props.draft.parts?.find(p=>p.code===selectedPart.value));
const columns=[['name','零部件',300],['bomQty','BOM数量',110],['reserveQty','备库数量',110],['suggestedQty','建议生产数量',140],['completedQty','已经完成数 / 加工完成数量',170],['remainingQty','剩余数量',110],['flow','生产进度',140],['status','执行状态',240]].map(([key,label,width])=>({key,label,width}));
const purchase=row=>props.state.purchases.find(p=>p.id===row.purchaseId);
function openPart(row,showDrawing=false){selectedPart.value=row.code;drawing.value=showDrawing;}
function node({workshopId,nodeIndex}){emit('action','workshopNode',{taskId:props.draft.taskId,productId:props.draft.productId,splitId:props.draft.splitId,code:part.value.code,workshopId,nodeIndex});}
const recordText=row=>(row.actionRecords||[]).length?(row.actionRecords||[]).slice(-3).map((record,index)=>`第${Math.max(1,row.actionRecords.length-2+index)}次 ${String(record.time||'').slice(0,10)}，${Number(record.quantity||0)} ${row.unit}`).join('；'):'暂无完成过程记录。';
</script>
<template>
 <h3>车间生产零部件清单</h3>
 <p class="pm-muted">建议数量 = BOM数量 + 本次额外备库数量；可用库存仅供查看。合同已提交或生产已开始后锁定执行数量。</p>
 <DataTable :columns="columns" :rows="draft.parts" label="车间生产执行清单" empty-text="当前产品没有匹配的BOM零部件"><template #cell="{row,column,value}">
  <div v-if="column.key==='name'" class="pm-cell-stack"><strong>{{row.name}} · {{row.code}}</strong><span>{{row.custom?'定制产品':'标准产品'}}</span><small>BOM 用量 {{formatStockQuantity(row.baseQty??row.usage??1)}} {{row.unit}}/产品；{{row.outsourced?'加工方式：委外加工':`工艺：${configuredWorkshops(row).map(type=>workshopNames[type]).join('、')||'未配置'}`}}；可用库存 {{formatStockQuantity(row.availableQty)}} {{row.unit}}（仅供查看）</small><button type="button" class="pm-button pm-small" @click="openPart(row,true)">查看图纸</button></div>
  <FormField v-else-if="column.key==='reserveQty'" :label="row.name+'备库数量'" :error="errors['reserve:'+row.code]"><ProcurementDisabledHint :disabled="row.locked" reason="该明细已生成执行单据，不能直接修改。"><input v-validation-field="{ key: ['parts',draft.parts.indexOf(row),'reserveQty'].join('.'), value: row.reserveQty, identity: row }" v-model="row.reserveQty" type="number" min="0" step="1" :disabled="row.locked"/></ProcurementDisabledHint></FormField>
  <span v-else-if="column.key==='suggestedQty'">{{row.bomQty+Number(row.reserveQty||0)}} {{row.unit}}<small v-if="row.locked"> · 执行数量已锁定</small><QuantityPlanDifference :part="row" :purchase="purchase(row)" :state="state" :suggested="row.bomQty+Number(row.reserveQty||0)" @action="(kind,payload)=>emit('action',kind,payload)"/></span>
  <button v-else-if="column.key==='flow'&&row.outsourced" type="button" class="pm-link" @click="emit('contract',row)">{{isContractCurrent(purchase(row))?'查看委外合同':'制作委外合同'}}</button>
  <button v-else-if="column.key==='flow'" type="button" class="pm-link" @click="openPart(row)">查看生产进度</button>
  <div v-else-if="column.key==='status'&&row.outsourced" class="pm-cell-stack"><ProcurementDisabledHint :disabled="!outsourcingAccess(state,purchase(row))" reason="当前账号没有该委外采购单的办理权限。"><button type="button" class="pm-button pm-small" :disabled="!outsourcingAccess(state,purchase(row))" :title="outsourcingAccess(state,purchase(row))?`点击确认${purchase(row)?.status==='approved'?'已下发':'加工完成'}`:'合同审批通过后，由指定采购人员确认下发及加工完成。'" @click="emit('action','outsourcingStatus',{purchaseId:row.purchaseId})">{{row.outsourcingStatus}}</button></ProcurementDisabledHint><small>完成过程数据记录：{{recordText(row)}}</small></div>
  <div v-else-if="column.key==='status'" class="pm-cell-stack"><span>{{row.productionDone||row.handoffDone?'生产完成':row.completedQty>0?`部分完成 ${Math.round(row.completedQty/row.executionQty*100)}%`:'未开始生产'}}</span><small>完成过程数据记录：{{recordText(row)}}</small></div>
  <span v-else>{{['bomQty','completedQty','remainingQty'].includes(column.key)?formatStockQuantity(value):value??'—'}} {{['bomQty','completedQty','remainingQty'].includes(column.key)?row.unit:''}}</span>
 </template></DataTable>
 <p class="pm-muted">内部生产件点击“查看生产进度”；委外合同在制作窗口下载，审批后点击右侧状态标签，依次确认“已下发”和“加工完成”。</p>
 <PartProductionDetails v-if="part" :key="selectedPart+':'+drawing" :part="part" :product-name="draft.itemName" :initial-drawing="drawing" @node="node"/>
</template>
