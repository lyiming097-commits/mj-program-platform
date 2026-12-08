<script setup>
defineProps({purchase:{type:Object,required:true}});
const statusLabel={pending:'待同步',ready:'已同步',blocked:'同步失败'};
const quantities=[['登记','registeredQuantity'],['实收','receivedQuantity'],['已检','inspectedQuantity'],
 ['质检合格','acceptedQuantity'],['质检不合格','rejectedQuantity'],['实际入库（累计）','postedQuantity'],
 ['入库后实际退回','returnedPostedQuantity'],['未入库实际退回','returnedUnpostedQuantity']];
</script>
<template>
 <section v-if="purchase.collaboration" class="pm-info-section" aria-label="仓储协同事实">
  <h3>仓储协同</h3>
  <p>来源：{{statusLabel[purchase.collaboration.syncStatus]||purchase.collaboration.syncStatus}} · {{purchase.collaboration.released?'本行已发布':'本行尚未下推'}}</p>
  <p v-if="purchase.collaboration.syncError" role="alert">{{purchase.collaboration.syncError}}</p>
  <p v-else-if="purchase.collaboration.syncStatus==='pending'" class="pm-muted">等待仓储同步；请确认该公司已绑定采购账套并配置有效收货仓库。</p>
  <p>最近来源同步：{{purchase.collaboration.syncedAt||'尚未同步'}}；最近回执：{{purchase.warehouseFacts?.asOf||'尚未回传'}}</p>
  <dl v-if="purchase.warehouseFacts" class="pm-fields-grid">
   <template v-for="[label,key] in quantities" :key="key"><div v-if="purchase.inspectionApplicable||!['inspectedQuantity','acceptedQuantity','rejectedQuantity'].includes(key)"><dt>{{label}}</dt><dd>{{purchase.warehouseFacts[key]||'0.000000'}} {{purchase.unit}}</dd></div></template>
   <div v-if="!purchase.inspectionApplicable"><dt>质检</dt><dd>不适用（委外待上架流程）</dd></div>
  </dl>
  <p v-else class="pm-muted">尚无仓储收货事实。来源发布和质检合格均不代表库存已经增加。</p>
  <p v-for="doc in purchase.warehouseFacts?.documents||[]" :key="doc.lineId">{{doc.number}} · {{doc.status}} · {{doc.stockPosted?'已记账':'尚未记账'}} · 批次 {{doc.batch||'—'}}</p>
  <p v-if="purchase.inspectionApplicable" class="pm-muted">协同退货请在仓储关联原收货单发起；采购维护供应商跟进，实际退回和财务退款分别核实。</p>
 </section>
</template>
