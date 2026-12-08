<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import FormField from './FormField.vue';
import DataTable from './DataTable.vue';
defineProps({ draft: Object, errors: Object });
</script>
<template>
 <h3>{{draft.workshopName}} · {{draft.nodeName}}登记</h3>
 <dl class="pm-fields-grid"><div><dt>零件</dt><dd>{{draft.name}}</dd></div><div><dt>需求数量</dt><dd>{{draft.demand}} {{draft.unit}}</dd></div><div><dt>当前节点</dt><dd>{{draft.nodeName}}</dd></div><template v-if="draft.final"><div><dt>已累计完成</dt><dd>{{ formatDecimal(draft.completedQty) }} {{draft.unit}}</dd></div><div><dt>允许完成区间</dt><dd>≥{{draft.demand}} {{draft.unit}} 且 &lt;{{draft.demand*1.05}} {{draft.unit}}</dd></div></template><div><dt>当前可交付数量</dt><dd>{{draft.capacity}} {{draft.unit}}</dd></div><div><dt>订单剩余数量</dt><dd>{{draft.orderRemaining}} {{draft.unit}}</dd></div></dl>
 <FormField :label="draft.final?'本次实际完成数量':'实际完成数量'" :error="errors.quantity"><input v-validation-field="{ key: 'quantity', value: draft.quantity }" v-model="draft.quantity" type="number" min="1" step="1" @keydown.enter.prevent="draft.quantity=draft.quantity||draft.remaining"/></FormField>
 <FormField label="说明"><textarea v-validation-field="{ key: 'note', value: draft.note }" v-model="draft.note" rows="3" placeholder="填写本节点操作摘要、异常或返工原因。"/></FormField>
 <p class="pm-muted">{{draft.final?'完成节点支持多次录入，本次数量会累加到已累计完成；不填数量直接保存时，系统会自动填入当前可交付剩余数；累计达到或超过订单数量 105% 不能保存；累计小于订单数量 100% 会保存为部分交付。':'支持手动分批录入；不填数量直接保存时，系统会自动填入当前可交付剩余数。后续工序最多只能按前道已完成数量推进，数量不足时会显示部分交付。'}}</p>
 <h4>过程登记</h4><DataTable :rows="draft.records.map((record,index)=>({...record,id:String(index)}))" :columns="[{key:'time',label:'时间',width:180},{key:'by',label:'经办人'},{key:'nodeName',label:'节点'},{key:'quantity',label:'本次完成'},{key:'completedQty',label:'累计完成'},{key:'conclusion',label:'结论'},{key:'note',label:'备注',width:220}]" label="生产节点过程登记" empty-text="暂无过程登记。" simple-empty/>
</template>
