<script setup>
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import {quantity} from '../../data/workshop-presentation.js';
defineProps({order:Object,sheets:Array,canEdit:Boolean,busy:Boolean});
const emit=defineEmits(['action','open']);
</script>
<template>
 <section class="pm-info-section" aria-label="本订单装配任务单">
  <h3>任务单列表 · {{sheets.length}} 份</h3>
  <article v-for="sheet in sheets" :key="sheet.id" class="ws-sheet-row" :data-sheet-id="sheet.id">
   <div><strong>{{sheet.number}}</strong><small>{{sheet.lines.map(line=>line.specificationSnapshot.name+' × '+quantity(line.quantity)).join('；')}}</small><small>{{sheet.groupName}} · {{sheet.leaderName}}</small></div>
   <span class="ws-badge">{{sheet.status==='issued'?'已下发':'草稿'}}</span>
   <ProcurementDisabledHint v-if="canEdit&&sheet.status==='draft'&&!sheet.dispatchLocked" :disabled="busy" reason="正在办理操作，请稍候再试。"><button class="pm-button pm-small" type="button" :disabled="busy" @click="emit('action','assembly',{sheet,order})">编辑</button></ProcurementDisabledHint>
   <ProcurementDisabledHint :disabled="busy" reason="正在读取任务单，请稍候再试。"><button class="pm-button pm-small" type="button" :disabled="busy" @click="emit('open',sheet.id)">预览</button></ProcurementDisabledHint>
  </article>
  <p v-if="!sheets.length" class="pm-muted">本订单尚未编制装配任务单。</p>
 </section>
</template>
