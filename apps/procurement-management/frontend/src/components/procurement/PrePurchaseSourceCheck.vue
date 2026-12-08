<script setup>
import {sourceCheckLabel,preparationSourceUrl} from '../../domain/prepurchase-bom.js';
defineProps({row:{type:Object,required:true},check:Object,compact:Boolean});
</script>
<template>
 <template v-if="compact">
  <section class="pm-intake-card" aria-label="来源信息">
   <header class="pm-intake-card-heading"><h3>来源信息</h3><span>按登记物料及上级需求核对</span></header>
   <dl class="pm-intake-meta pm-prepurchase-review-meta">
    <div><dt>公司账套</dt><dd>{{row.ledgerName||'—'}}</dd></div>
    <div><dt>来源订单</dt><dd>{{row.orderNumber||'—'}}</dd></div>
    <div><dt>产品</dt><dd>{{row.productName||'—'}}</dd></div>
    <div><dt>来源路径</dt><dd>{{row.sourcePath||'—'}}<template v-if="row.splitKey"> · 分拆 {{row.splitKey}}</template></dd></div>
    <div><dt>物料</dt><dd>{{row.itemSnapshot?.itemName||'—'}}</dd></div>
    <div><dt>物料编码</dt><dd>{{row.itemSnapshot?.itemCode||'—'}}</dd></div>
    <div><dt>规格</dt><dd>{{row.itemSnapshot?.model||'—'}}</dd></div>
    <div><dt>单位</dt><dd>{{row.itemSnapshot?.unit||'—'}}</dd></div>
   </dl>
  </section>
  <section class="pm-intake-card" aria-label="BOM 来源核验结果">
   <header class="pm-intake-card-heading"><h3>BOM 来源核验</h3><span>{{sourceCheckLabel(check)}}</span></header>
   <dl class="pm-intake-meta pm-prepurchase-review-versions">
    <div><dt>登记时 BOM 版本</dt><dd>{{check?.originalRevision||'—'}}</dd></div>
    <div><dt>当前 BOM 版本</dt><dd>{{check?.currentRevision||'—'}}</dd></div>
   </dl>
   <p v-if="check?.status==='review'" class="pm-prepurchase-review-notice is-warning" role="status">请核对下方差异，取消受影响的未制单余额后，再回备料核对并登记。已制单部分继续保留原执行保护。</p>
   <p v-else class="pm-prepurchase-review-notice" role="status">{{check?.status==='verified'?'该物料及上级需求一致；制单提交前仍会再次实时核验。':'制单时会实时核验产品档案来源，提交前再次核验。'}}</p>
  </section>
  <section v-if="check?.status==='review'" class="pm-intake-card" aria-label="来源差异">
   <header class="pm-intake-card-heading"><h3>差异对照</h3><span>{{check.differences?.length||0}} 项待核对</span></header>
   <div v-if="check.differences?.length" class="pm-prepurchase-differences" role="region" aria-label="来源差异对照表" tabindex="0">
    <table class="pm-table"><caption class="pm-sr-only">来源需求登记时与当前的差异</caption><thead><tr><th scope="col">来源路径</th><th scope="col">核验项目</th><th scope="col">登记时</th><th scope="col">当前</th></tr></thead>
     <tbody><tr v-for="(difference,index) in check.differences" :key="index"><td>{{difference.path||'—'}}</td><th scope="row">{{difference.label}}</th><td>{{difference.before??'—'}}</td><td>{{difference.after??'—'}}</td></tr></tbody>
    </table>
   </div>
   <p v-else class="pm-prepurchase-review-notice">来源依据暂无法确认，请返回对应产品备料核对。</p>
  </section>
 </template>
 <section v-else class="pm-info-section" :aria-label="`${row.itemSnapshot?.itemName||'物料'}来源核验`">
  <h3>{{row.itemSnapshot?.itemName}} · {{sourceCheckLabel(check)}}</h3>
  <p>{{row.orderNumber}} · 来源路径 {{row.sourcePath}}<template v-if="row.splitKey"> · 分拆范围 {{row.splitKey}}</template></p>
  <p>原 BOM 版本：{{check?.originalRevision||'—'}}<br/>当前 BOM 版本：{{check?.currentRevision||'—'}}</p>
  <p v-if="check?.status==='pending'" class="pm-muted">制单时会实时核验产品档案来源。</p>
  <p v-else-if="check?.status==='verified'" class="pm-muted">该物料及祖先需求一致；提交前仍会再次核验。</p>
  <template v-else-if="check?.status==='review'">
   <p class="pm-inline-warning">请核对差异，取消受影响的未制单余额后再回备料登记。已制单部分保留现有执行保护。</p>
   <ul><li v-for="(difference,index) in check.differences" :key="index">路径 {{difference.path}} · {{difference.label}}：{{difference.before??'—'}} → {{difference.after??'—'}}</li></ul>
  </template>
  <div class="pm-action-buttons">
   <a v-if="row.taskId&&row.taskProductId" class="pm-link" :href="preparationSourceUrl(row)" target="_blank" rel="noopener">打开对应产品备料</a>
   <slot/>
  </div>
 </section>
</template>
