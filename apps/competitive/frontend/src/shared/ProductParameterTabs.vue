<script setup>
import { computed, ref, useId, watch } from "vue";

import { parameterItems } from "@/features/productArchiveFields";
import NumberedParameterValue from "@/shared/NumberedParameterValue.vue";

const props = defineProps({ product: { type: Object, default: null } });
const instanceId = useId();
const activeKey = ref("bidPara");
const tabs = computed(() => [
  { key: "bidPara", label: "投标参数", value: props.product?.bidPara || "" },
  { key: "tenderPara", label: "招标参数", value: props.product?.tenderPara || "" },
  { key: "planPara", label: "方案参数", value: props.product?.planPara || "" },
]);
const activeTab = computed(() => tabs.value.find((tab) => tab.key === activeKey.value) || tabs.value[0]);

function selectTab(key) {
  activeKey.value = key;
}

function moveTab(event, index) {
  const direction = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
  if (!direction) return;
  event.preventDefault();
  const nextIndex = (index + direction + tabs.value.length) % tabs.value.length;
  activeKey.value = tabs.value[nextIndex].key;
  event.currentTarget.parentElement?.children[nextIndex]?.focus();
}

watch(
  () => [props.product?.id, props.product?.bidPara, props.product?.tenderPara, props.product?.planPara],
  (current, previous) => {
    const productChanged = !previous || current[0] !== previous[0];
    const activeHasContent = parameterItems(activeTab.value?.value).length > 0;
    if (productChanged || !activeHasContent) {
      activeKey.value = tabs.value.find((tab) => parameterItems(tab.value).length)?.key || tabs.value[0].key;
    }
  },
  { immediate: true },
);
</script>

<template>
  <section class="product-parameter-tabs" aria-label="产品参数">
    <div class="parameter-tab-list" role="tablist" aria-label="参数类型">
      <button
        v-for="(tab, index) in tabs"
        :id="`${instanceId}-${tab.key}-tab`"
        :key="tab.key"
        type="button"
        role="tab"
        :aria-controls="`${instanceId}-${tab.key}-panel`"
        :aria-selected="activeKey === tab.key"
        :tabindex="activeKey === tab.key ? 0 : -1"
        :class="{ active: activeKey === tab.key }"
        @click="selectTab(tab.key)"
        @keydown="moveTab($event, index)"
      >
        {{ tab.label }}
      </button>
    </div>
    <div
      :id="`${instanceId}-${activeTab.key}-panel`"
      class="parameter-tab-panel"
      role="tabpanel"
      :aria-labelledby="`${instanceId}-${activeTab.key}-tab`"
    >
      <NumberedParameterValue :value="activeTab.value" empty="暂未录入" />
    </div>
  </section>
</template>

<style scoped>
.product-parameter-tabs { min-width: 0; }
.parameter-tab-list { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); overflow: hidden; border: 1px solid #dbe5f0; border-radius: 6px; background: #f4f7fb; padding: 2px; }
.parameter-tab-list button { min-width: 0; min-height: 30px; border: 0; border-radius: 4px; background: transparent; padding: 0 4px; color: #64748b; font-size: 9px; font-weight: 700; cursor: pointer; }
.parameter-tab-list button:hover { color: #245a9e; }
.parameter-tab-list button.active { background: #fff; color: #155eef; box-shadow: 0 1px 3px rgba(15, 23, 42, .12); }
.parameter-tab-list button:focus-visible { outline: 2px solid #2563eb; outline-offset: -2px; }
.parameter-tab-panel { min-height: 50px; padding-top: 8px; color: #64748b; font-size: 10px; }
@media (max-width: 767px) {
  .parameter-tab-list button { min-height: 40px; font-size: 10px; }
  .parameter-tab-panel { padding-top: 10px; }
}
</style>
