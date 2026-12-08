<script setup>
import { computed } from "vue";
import ManualMovementLines from "@/components/actions/ManualMovementLines.vue";
import FinanceDescriptionFields from "@/components/movements/FinanceDescriptionFields.vue";
import { describeQuantities } from "@/utils/quantities.js";

const props = defineProps({
  state: { type: Object, required: true },
  draft: { type: Object, required: true },
});

const quantitySummary = computed(() => {
  try {
    return describeQuantities(props.draft.items || [], line => line.quantity);
  } catch {
    return "存在待修正数量";
  }
});
</script>

<template>
  <section class="wm-other-lines" aria-label="物料明细">
    <ManualMovementLines :state="state" :draft="draft" :show-advanced="false" />
    <p class="wm-other-lines-summary" role="status">本次明细合计：{{ quantitySummary }}</p>

    <section class="wm-other-advanced-section" aria-label="更多业务字段">
      <FinanceDescriptionFields :draft="draft" :profile="`other-${draft.kind}`" label="更多单据业务字段" />
      <div v-if="draft.items?.length" class="wm-other-line-advanced-list">
        <FinanceDescriptionFields
          v-for="(line, index) in draft.items"
          :key="line.key || index"
          :draft="line"
          :profile="`other-${draft.kind}`"
          line
          :label="line.code ? `${line.code} · 明细业务字段` : '明细业务字段'"
        />
      </div>
    </section>
  </section>
</template>
