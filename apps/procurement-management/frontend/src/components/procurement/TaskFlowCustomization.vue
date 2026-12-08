<script setup>
defineProps({row:Object});
</script>
<template>
 <section aria-label="定制内容">
  <h3>{{row.name}} · 定制内容</h3>
  <p>{{row.product.customizationContent || row.product.requirement || '暂无定制内容'}}</p>
  <dl class="pm-fields-grid"><div v-for="(value,key) in row.product.customDetails || {}" :key="key"><dt>{{({size:'尺寸',color:'颜色',function:'功能',packaging:'包装要求',logo:'标识 / LOGO',acceptance:'验收要求',other:'其他要求',notes:'定制说明'})[key]||key}}</dt><dd>{{value||'未填写'}}</dd></div></dl>
 </section>
</template>
