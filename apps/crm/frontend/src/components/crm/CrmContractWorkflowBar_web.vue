<script setup>
import { computed } from 'vue';
import { Check } from '@lucide/vue';

const props = defineProps({
  modelValue: { type: String, default: 'contract' },
  locked: { type: Boolean, default: false },
  contractUploaded: { type: Boolean, default: false },
  editing: { type: Boolean, default: false },
});

const emit = defineEmits(['update:modelValue']);

const steps = computed(() => [
  {
    key: 'contract',
    label: '合同',
    state: props.locked ? 'completed' : 'current',
    status: props.locked ? '已完成' : '进行中',
    disabled: props.editing,
  },
  {
    key: 'split',
    label: '拆单',
    state: props.locked ? 'current' : 'pending',
    status: props.locked ? '进行中' : '未开始',
    // 拆单页签允许提前查看合同产品；是否可编辑仍由锁单状态单独控制。
    disabled: props.editing,
  },
]);

const currentStageLabel = computed(() => (props.modelValue === 'split' ? '拆单' : '合同'));

function selectStep(step) {
  if (step.disabled) return;
  emit('update:modelValue', step.key);
}
</script>

<template>
  <section class="contract-workflow" aria-label="合同办理进度">
    <header class="contract-workflow__header">
      <h3 class="contract-workflow__title">合同办理进度</h3>
      <span class="contract-workflow__current">当前阶段：{{ currentStageLabel }}</span>
    </header>

    <div class="contract-workflow__track" role="tablist" aria-label="合同办理阶段">
      <div class="contract-workflow__line" :class="locked ? 'contract-workflow__line--completed' : ''" aria-hidden="true" />
      <button
        v-for="step in steps"
        :key="step.key"
        type="button"
        role="tab"
        class="contract-workflow__step"
        :class="[
          `contract-workflow__step--${step.state}`,
          modelValue === step.key ? 'contract-workflow__step--selected' : '',
        ]"
        :aria-selected="modelValue === step.key"
        :aria-disabled="step.disabled"
        :disabled="step.disabled"
        @click="selectStep(step)"
      >
        <span class="contract-workflow__status">{{ step.status }}</span>
        <span class="contract-workflow__node" aria-hidden="true">
          <Check v-if="step.state === 'completed'" class="h-3 w-3" :stroke-width="3" />
          <span v-else-if="step.state === 'current'" class="contract-workflow__node-dot" />
        </span>
        <span class="contract-workflow__label">{{ step.label }}</span>
      </button>
      <div class="contract-workflow__flags" aria-label="合同状态">
      <span
        class="contract-workflow__flag"
        :class="locked ? 'contract-workflow__flag--blue' : 'contract-workflow__flag--orange'"
      >{{ locked ? '已锁定' : '未锁定' }}</span>
      <span
        class="contract-workflow__flag"
        :class="contractUploaded ? 'contract-workflow__flag--blue' : 'contract-workflow__flag--orange'"
      >{{ contractUploaded ? '已上传合同' : '待上传合同' }}</span>
      </div>
    </div>
  </section>
</template>

<style scoped>
.contract-workflow {
  --workflow-border: #dbe3ee;
  --workflow-muted: #94a3b8;
  --workflow-primary: #2563eb;
  --workflow-success: #16a34a;
  border: 1px solid var(--workflow-border);
  border-radius: 8px;
  background: #fff;
  padding: 10px 14px 12px;
}

.contract-workflow__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.contract-workflow__title {
  color: #334155;
  font-size: 13px;
  font-weight: 700;
}

.contract-workflow__current {
  color: #64748b;
  font-size: 12px;
  font-weight: 600;
}

.contract-workflow__track {
  position: relative;
  display: grid;
  grid-template-columns: repeat(2, minmax(120px, 1fr));
  margin-top: 8px;
}

.contract-workflow__line {
  position: absolute;
  top: 35px;
  right: 25%;
  left: 25%;
  height: 3px;
  border-radius: 999px;
  background: #d7dee8;
}

.contract-workflow__line--completed {
  background: var(--workflow-success);
}

.contract-workflow__step {
  position: relative;
  z-index: 1;
  display: grid;
  justify-self: center;
  width: fit-content;
  min-width: 88px;
  max-width: 100%;
  min-height: 72px;
  place-items: center;
  align-content: start;
  gap: 4px;
  border: 1px solid transparent;
  border-radius: 8px;
  padding: 3px 10px 5px;
  background: transparent;
  color: #475569;
  transition: border-color 120ms ease, background-color 120ms ease;
}

.contract-workflow__step:not(:disabled):hover {
  background: #f8fafc;
}

.contract-workflow__step--selected {
  border-color: #bfdbfe;
  background: #eff6ff;
}

.contract-workflow__step:disabled {
  cursor: not-allowed;
}

.contract-workflow__status {
  display: inline-flex;
  min-height: 22px;
  align-items: center;
  border: 1px solid #dbe3ee;
  border-radius: 6px;
  padding: 2px 9px;
  background: #f8fafc;
  color: #64748b;
  font-size: 11px;
  font-weight: 700;
  line-height: 16px;
}

.contract-workflow__node {
  display: inline-flex;
  width: 20px;
  height: 20px;
  align-items: center;
  justify-content: center;
  border: 3px solid #cbd5e1;
  border-radius: 50%;
  background: #fff;
  color: #fff;
}

.contract-workflow__node-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: currentColor;
}

.contract-workflow__label {
  color: #64748b;
  font-size: 12px;
  font-weight: 700;
  line-height: 16px;
}

.contract-workflow__step--current .contract-workflow__status {
  border-color: #bfdbfe;
  background: #eff6ff;
  color: #1d4ed8;
}

.contract-workflow__step--current .contract-workflow__node {
  border-color: var(--workflow-primary);
  color: var(--workflow-primary);
}

.contract-workflow__step--current .contract-workflow__label {
  color: #1d4ed8;
}

.contract-workflow__step--completed .contract-workflow__status {
  border-color: #bbf7d0;
  background: #f0fdf4;
  color: #047857;
}

.contract-workflow__step--completed .contract-workflow__node {
  border-color: var(--workflow-success);
  background: var(--workflow-success);
}

.contract-workflow__step--completed .contract-workflow__label {
  color: #047857;
}

.contract-workflow__step--pending .contract-workflow__label {
  color: var(--workflow-muted);
}

.contract-workflow__flags {
  grid-column: 1;
  grid-row: 2;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4px;
  margin-top: 1px;
}

.contract-workflow__flag {
  display: inline-flex;
  min-height: 24px;
  align-items: center;
  border: 1px solid transparent;
  border-radius: 6px;
  padding: 2px 10px;
  font-size: 11px;
  font-weight: 700;
  line-height: 18px;
}

.contract-workflow__flag--orange {
  border-color: #fed7aa;
  background: #fff7ed;
  color: #c2410c;
}

.contract-workflow__flag--blue {
  border-color: #bfdbfe;
  background: #eff6ff;
  color: #1d4ed8;
}

@media (max-width: 640px) {
  .contract-workflow {
    padding-inline: 10px;
  }

  .contract-workflow__track {
    grid-template-columns: repeat(2, minmax(96px, 1fr));
  }

  .contract-workflow__current {
    display: none;
  }
}
</style>
