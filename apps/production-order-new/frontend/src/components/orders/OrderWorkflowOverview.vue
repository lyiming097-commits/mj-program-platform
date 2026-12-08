<script setup>
import { computed } from "vue";

const props = defineProps({
  counts: { type: Object, default: () => ({}) },
  modelValue: { type: String, default: "" },
  loaded: { type: Boolean, default: false },
  loading: { type: Boolean, default: false },
  error: { type: String, default: "" },
});

const emit = defineEmits(["update:modelValue"]);

const stages = Object.freeze([
  { id: "contract", label: "合同" },
  { id: "split", label: "拆单" },
  { id: "production", label: "生产" },
  { id: "shipping", label: "发货" },
  { id: "invoice", label: "开票" },
  { id: "payment", label: "收款" },
  { id: "expense", label: "费用" },
  { id: "archive", label: "归档" },
]);

function stageCount(stageId) {
  const value = Number(props.counts?.[stageId]);
  return Number.isFinite(value) ? Math.max(0, Math.trunc(value)) : 0;
}

function stageAriaLabel(stage) {
  const action = props.modelValue === stage.id ? "取消筛选" : "查看";
  if (props.loaded) return `${action}${stage.label}进行中的 ${stageCount(stage.id)} 个项目`;
  return props.error
    ? `${action}${stage.label}进行中的项目，数量暂不可用`
    : `${action}${stage.label}进行中的项目，数量正在统计`;
}

function selectStage(stage) {
  emit("update:modelValue", props.modelValue === stage.id ? "" : stage.id);
}

const liveSummary = computed(() => {
  if (!props.loaded) return props.error ? "订单阶段进行中数量暂不可用" : "正在统计订单阶段进行中数量";
  return stages.map((stage) => `${stage.label} ${stageCount(stage.id)} 个`).join("，");
});
</script>

<template>
  <Teleport to="#production-order-tabs-host" defer>
    <section
      class="order-workflow-overview"
      aria-label="订单阶段进行中概览"
      :aria-busy="loading && !loaded ? 'true' : undefined"
      data-ai-component="orders.stage-in-progress-overview"
    >
      <span class="order-workflow-overview__context">
        <span aria-hidden="true" />
        进行中
      </span>
      <ul class="order-workflow-overview__list" role="list">
        <li
          v-for="stage in stages"
          :key="stage.id"
          class="order-workflow-overview__item"
          :data-workflow-stage="stage.id"
          :data-in-progress-count="loaded ? stageCount(stage.id) : undefined"
        >
          <button
            type="button"
            class="order-workflow-overview__button"
            :class="{ 'is-active': modelValue === stage.id }"
            :aria-label="stageAriaLabel(stage)"
            :aria-pressed="modelValue === stage.id"
            data-ai-action="orders.workflow-in-progress.filter"
            @click="selectStage(stage)"
          >
            <span>{{ stage.label }}</span>
            <strong aria-hidden="true">{{ loaded ? stageCount(stage.id) : '-' }}</strong>
          </button>
        </li>
      </ul>
      <span class="sr-only" aria-live="polite">{{ liveSummary }}</span>
    </section>
  </Teleport>
</template>

<style scoped>
.order-workflow-overview {
  display: flex;
  width: 100%;
  min-width: 0;
  min-height: 48px;
  align-items: center;
  overflow: hidden;
  background: #fff;
  padding: 0 16px;
}

.order-workflow-overview__context {
  display: inline-flex;
  height: 30px;
  flex: 0 0 auto;
  align-items: center;
  gap: 7px;
  border-right: 1px solid #e2e8f0;
  padding-right: 15px;
  color: #475569;
  font-size: 12px;
  font-weight: 700;
  white-space: nowrap;
}

.order-workflow-overview__context > span {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #2563eb;
  box-shadow: 0 0 0 3px #dbeafe;
}

.order-workflow-overview__list {
  display: flex;
  min-width: 0;
  flex: 1 1 auto;
  align-items: center;
  gap: 6px;
  overflow-x: auto;
  margin: 0;
  padding: 0 0 0 12px;
  list-style: none;
  scrollbar-width: none;
}

.order-workflow-overview__list::-webkit-scrollbar { display: none; }

.order-workflow-overview__item {
  min-width: 92px;
  flex: 0 0 auto;
}

.order-workflow-overview__button {
  display: inline-flex;
  width: 100%;
  height: 32px;
  align-items: center;
  justify-content: center;
  gap: 8px;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  background: #f8fafc;
  padding: 0 10px;
  color: #475569;
  font-size: 12px;
  font-weight: 700;
  white-space: nowrap;
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease;
}

.order-workflow-overview__button:hover {
  border-color: #bfdbfe;
  background: #eff6ff;
  color: #1d4ed8;
}

.order-workflow-overview__button.is-active {
  border-color: #1d4ed8;
  background: #1d4ed8;
  color: #fff;
  box-shadow: 0 1px 2px rgb(29 78 216 / 20%);
}

.order-workflow-overview__button:focus-visible {
  position: relative;
  z-index: 1;
}

.order-workflow-overview__button strong {
  display: inline-flex;
  min-width: 22px;
  height: 20px;
  align-items: center;
  justify-content: center;
  border-radius: 999px;
  background: #e8f1ff;
  color: #1d4ed8;
  padding: 0 6px;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
  line-height: 20px;
}

.order-workflow-overview__button.is-active strong {
  background: rgb(255 255 255 / 18%);
  color: #fff;
}
</style>
