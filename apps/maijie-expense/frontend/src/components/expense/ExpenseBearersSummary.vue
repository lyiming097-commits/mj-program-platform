<script setup>
import { computed } from "vue";
import { accountingBearerLabels } from "@/utils/accountingDepartment";

const props = defineProps({ item: { type: Object, required: true }, employees: { type: Array, default: () => [] }, hideAmounts: Boolean });
const labels = computed(() => accountingBearerLabels(props.item, props.employees, false, props.hideAmounts));
</script>

<template>
  <span class="expense-bearers-summary"><template v-for="(label, index) in labels" :key="index"><span v-if="index" class="md:hidden">、</span><span class="expense-bearers-summary-person wrap-anywhere md:block" :title="label">{{ label }}</span></template></span>
</template>
