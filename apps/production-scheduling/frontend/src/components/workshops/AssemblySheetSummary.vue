<script setup>
import { computed } from 'vue';
import { CalendarDays, FileText, Hash, ListChecks, Package, UserRound, Users } from '@lucide/vue';

const props = defineProps({ sheet: Object });
const orderFields = computed(() => [
  { label: '合同名称', value: props.sheet.contractName, icon: FileText, class: 'ws-assembly-summary-contract' },
  { label: '订单编号', value: props.sheet.orderNumber, icon: Hash, class: 'ws-assembly-summary-number' },
  { label: '制单日期', value: props.sheet.documentDate, icon: CalendarDays },
  { label: '任务类型', value: { standard: '标准', custom: '定制', sample: '样品' }[props.sheet.taskType], icon: ListChecks },
  { label: '生产用途', value: props.sheet.purposes.join('、'), icon: Package },
]);
const assignments = computed(() => [
  { label: '装配小组', value: props.sheet.groupName, icon: Users },
  { label: '组长', value: props.sheet.leaderName, icon: UserRound },
  { label: '编制人', value: props.sheet.compilerName, icon: UserRound },
]);
</script>

<template>
  <section class="ws-assembly-document-section" aria-label="订单信息">
    <div class="ws-assembly-document-heading"><h3>订单信息</h3></div>
    <dl class="ws-assembly-summary ws-assembly-summary-order">
      <div v-for="field in orderFields" :key="field.label" :class="field.class">
        <dt><component :is="field.icon" :size="14" aria-hidden="true"/>{{field.label}}</dt><dd>{{field.value || '未填写'}}</dd>
      </div>
    </dl>
  </section>
  <section class="ws-assembly-document-section" aria-label="装配分工">
    <div class="ws-assembly-document-heading"><h3>装配分工</h3></div>
    <dl class="ws-assembly-summary ws-assembly-summary-assignment">
      <div v-for="field in assignments" :key="field.label"><dt><component :is="field.icon" :size="14" aria-hidden="true"/>{{field.label}}</dt><dd>{{field.value || '未填写'}}</dd></div>
    </dl>
    <slot/>
  </section>
</template>

<style src="../../styles/assembly-document.css"></style>
