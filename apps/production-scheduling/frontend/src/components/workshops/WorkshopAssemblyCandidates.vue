<script setup>
import {quantity} from '../../data/workshop-presentation.js';
defineProps({products:Array});
function scroll(event){
 if(event.target!==event.currentTarget||!['ArrowLeft','ArrowRight'].includes(event.key))return;
 event.preventDefault();event.currentTarget.scrollLeft+=event.key==='ArrowRight'?120:-120;
}
</script>
<template>
 <div class="ws-table-scroll ws-assembly-candidates" tabindex="0" role="region" aria-label="待装配产品" @keydown="scroll">
  <table class="ws-table">
   <thead><tr><th>产品 / 编码</th><th>规格型号</th><th>需装配数量</th><th>待下发数量</th><th>纳期</th><th>状态</th></tr></thead>
   <tbody><tr v-for="product in products" :key="product.id" :data-product-id="product.id">
    <td><strong>{{product.name}}</strong><small>{{product.itemCode||'无编码'}}</small></td>
    <td>{{product.model||'未填写'}}</td>
    <td>{{quantity(product.requiredQuantity)}} {{product.unit}}</td>
    <td>{{quantity(product.availableQuantity)}} {{product.unit}}</td>
    <td>{{product.requiredDate||'未填写'}}</td>
    <td><span class="ws-badge">{{product.statusLabel}}</span></td>
   </tr></tbody>
  </table>
 </div>
</template>
