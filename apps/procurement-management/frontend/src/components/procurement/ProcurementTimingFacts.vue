<script setup>
defineProps({ plans: {type:Array,default:()=>[]} });
const names={request:'需求登记',approval:'接单审批',quote:'询价/比价',order:'采购下单',placed:'供应商备货',arrival:'到货跟进',inspect:'验收',warehouse:'入库',invoice:'发票',payment:'付款',expense:'辅助费用',archive:'归档'};
</script>
<template>
  <section v-if="plans.length" class="pm-info-section">
    <h3>采购节点计划</h3>
    <p class="pm-muted">按节点进入时的规则保存，已保存的计划保持原日期。</p>
    <dl class="pm-fields-grid">
      <div v-for="plan in plans" :key="plan.id">
        <dt>{{names[plan.nodeKey] || plan.nodeKey}} · {{plan.standardDays}} 天</dt>
        <dd>{{plan.dueDate}} 截止 · {{plan.completedAt?'已完成':'进行中'}}</dd>
      </div>
    </dl>
  </section>
</template>
