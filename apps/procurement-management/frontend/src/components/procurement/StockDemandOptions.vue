<script setup>
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';

import { computed, ref } from 'vue';
import { PlatformSearchSelect } from '@platform-ui';
import FormField from './FormField.vue';
import { inventoryRows, stockDemandRows, scopedTasks } from '../../domain/selectors.js';
const props = defineProps({draft:Object, state:Object, errors:Object});
const choice = ref('');
const inventory = computed(() => inventoryRows(props.state));
const pending = computed(() => stockDemandRows(props.state).filter(row => row.taskId !== props.draft.id && ['待审批','退回修改','待接单','待安排'].includes(row.status)));
const duplicates = computed(() => props.draft.products.some(p => pending.value.some(row => row.code === p.code && row.unit === p.unit)));
const relatedTasks = computed(() => scopedTasks(props.state).filter(t => t.sourceType === '销售任务单').map(t => ({value:t.id,label:`${t.id} · ${t.name}`})));
function addInventory() {
  const item = inventory.value.find(i => i.id === choice.value);
  if (!item) return;
  props.draft.products.push({id:crypto.randomUUID(),itemId:item.itemId,code:item.code,name:item.name,model:item.model,unit:item.unit,price:0,quantity:1,due:props.draft.due,stockCategory:item.category,supply:item.supply || 'buy',inventoryItemId:item.id});
  choice.value = '';
}
</script>
<template>
  <section class="pm-form-section">
    <h3>备库物品与库存核对</h3>
    <FormField label="关联销售任务（选填）"><PlatformSearchSelect v-validation-field="{ key: 'relatedOrderId', value: draft.relatedOrderId }" v-model="draft.relatedOrderId" :options="relatedTasks" placeholder="独立备库" aria-label="关联销售任务" :menu-z-index="180"/></FormField>
    <div class="pm-toolbar">
      <PlatformSearchSelect v-validation-field="{ key: 'choice', value: choice }" v-model="choice" :options="inventory.map(i=>({value:i.id,label:i.name,description:`${i.code} · ${i.category} · ${i.unit}`}))" placeholder="搜索成品、半成品或物料" aria-label="选择备库物品" :menu-z-index="180"/>
      <ProcurementDisabledHint :disabled="!choice" reason="请先选择要加入的物料。"><button type="button" class="pm-button" :disabled="!choice" @click="addInventory">从库存加入明细</button></ProcurementDisabledHint>
    </div>
    <article v-for="(line,index) in draft.products" :key="line.id" class="pm-stock-draft-row">
      <strong>{{line.name}} · {{line.code}}</strong>
      <p class="pm-muted">可用 {{inventory.find(i=>i.code===line.code&&i.unit===line.unit)?.available || 0}} · 采购在途 {{inventory.find(i=>i.code===line.code&&i.unit===line.unit)?.inTransit || 0}} · 生产待入 {{inventory.find(i=>i.code===line.code&&i.unit===line.unit)?.productionIncoming || 0}} · 待落实申请 {{pending.filter(r=>r.code===line.code&&r.unit===line.unit).reduce((sum,r)=>sum+r.remaining,0)}}</p>
      <div class="pm-form-grid">
        <FormField label="物品类别" :error="errors[`products.${index}.stockCategory`]"><select v-validation-field="{ key: ['products',index,'stockCategory'].join('.'), value: line.stockCategory, identity: line }" v-model="line.stockCategory" :aria-label="`第${index+1}项物品类别`"><option>成品</option><option>半成品</option><option>物料</option></select></FormField>
        <FormField label="供应方式" :error="errors[`products.${index}.supply`]"><select v-validation-field="{ key: ['products',index,'supply'].join('.'), value: line.supply, identity: line }" v-model="line.supply" :aria-label="`第${index+1}项供应方式`"><option value="buy">外购</option><option value="make">自制生产</option></select></FormField>
      </div>
    </article>
    <FormField v-if="duplicates" label="重复申请核对" :error="errors.duplicateConfirmed"><label class="pm-check"><input v-validation-field="{ key: 'duplicateConfirmed', value: draft.duplicateConfirmed }" v-model="draft.duplicateConfirmed" type="checkbox"/>已核对该物品已有待落实申请，本次仍需新增备库</label></FormField>
  </section>
</template>
