<script setup>
import {computed} from 'vue';
import WarehouseTableScroll from '@/components/common/WarehouseTableScroll.vue';
import {sourceDetailCell} from '@/data/movementSourceDetail.js';
const props=defineProps({detail:{type:Object,required:true},label:{type:String,default:'来源单物料明细'},scrollLabel:{type:String,default:''},feeding:Boolean});
const width=computed(()=>`${props.detail.columns.reduce((total,column)=>total+column.width,0)}px`);
</script>
<template>
  <WarehouseTableScroll :label="scrollLabel || label" :min-width="width">
    <table :class="feeding?'wm-source-feeding-table':'wm-source-detail-table'" :aria-label="label">
      <colgroup><col v-for="field in detail.columns" :key="field.key" :style="{width:`${field.width}px`}" /></colgroup>
      <thead><tr><th v-for="field in detail.columns" :key="field.key" scope="col">{{field.label}}</th></tr></thead>
      <tbody>
        <tr v-for="line in detail.rows" :key="line.key"><td v-for="field in detail.columns" :key="field.key" :class="{'wm-mono-value':field.quantity||field.key==='code'}">{{sourceDetailCell(line.values[field.key],field.quantity)}}</td></tr>
        <tr v-if="!detail.rows.length"><td :colspan="detail.columns.length" class="wm-source-detail-empty">暂无物料明细</td></tr>
      </tbody>
    </table>
  </WarehouseTableScroll>
</template>
