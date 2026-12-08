<script setup>
import { computed, ref, useId } from "vue";
import ProductFilterSelect from "./ProductFilterSelect.vue";
import RequirementRichTextEditor from "./RequirementRichTextEditor.vue";

const props = defineProps({
  draft: { type: Object, required: true },
  kind: { type: String, default: "hardware" },
  typeOptions: { type: Array, default: () => [] },
  priorityOptions: { type: Array, default: () => [] },
  monthOptions: { type: Array, default: () => [] },
  disabled: { type: Boolean, default: false },
  wideSchedule: { type: Boolean, default: true },
  errors: { type: Object, default: () => ({}) },
});
const label = computed(() => props.kind === "software" ? "软件" : "硬件");
const nameInput = ref(null);
const formId = useId();
defineExpose({ focus: () => nameInput.value?.focus() });
</script>

<template>
  <div class="requirement-create-fields">
    <section class="product-edit-card">
      <header class="product-edit-card-head"><h3>基础信息</h3></header>
      <div class="product-form-grid">
        <label class="product-form-field product-form-field--wide">
          <span>{{ label }}需求名称 <em>*</em></span>
          <input ref="nameInput" v-model="draft.title" type="text" required :disabled="disabled" :aria-invalid="Boolean(errors.title)" :aria-describedby="errors.title ? `${formId}-title-error` : undefined" placeholder="例如：增加设备巡检能力" />
          <small v-if="errors.title" :id="`${formId}-title-error`" role="alert">{{ errors.title }}</small>
        </label>
        <div class="product-form-field">
          <span>{{ label }}需求类型 <em>*</em></span>
          <ProductFilterSelect v-model="draft.requirementType" :options="typeOptions" :searchable="false" :clearable="false" :disabled="disabled || !typeOptions.length" :placeholder="`请选择${label}需求类型`" :aria-label="`选择${label}需求类型（必填）`" :aria-invalid="Boolean(errors.requirementType)" :aria-describedby="errors.requirementType ? `${formId}-type-error` : ''" control-height="35px" teleport-menu />
          <small v-if="errors.requirementType" :id="`${formId}-type-error`" role="alert">{{ errors.requirementType }}</small>
        </div>
        <div class="product-form-field">
          <span>优先级</span>
          <ProductFilterSelect v-model="draft.priority" :options="priorityOptions" :searchable="false" :clearable="false" :disabled="disabled || !priorityOptions.length" :aria-label="`选择${label}需求优先级`" control-height="35px" teleport-menu />
        </div>
      </div>
    </section>
    <section class="product-edit-card">
      <header class="product-edit-card-head"><h3>{{ label }}需求内容</h3></header>
      <div class="product-edit-content-fields">
        <div class="product-form-field product-form-field--wide"><span>{{ label }}需求描述</span><RequirementRichTextEditor v-model="draft.description" :aria-label="`${label}需求描述`" placeholder="描述背景、使用场景和现状问题" :disabled="disabled" /></div>
        <div class="product-form-field product-form-field--wide"><span>预期结果</span><RequirementRichTextEditor v-model="draft.expectedOutcome" aria-label="预期结果" placeholder="描述希望达成的结果和验收方向" :disabled="disabled" /></div>
      </div>
    </section>
    <section class="product-edit-card">
      <header class="product-edit-card-head"><h3>执行安排</h3></header>
      <div class="product-form-grid">
        <div class="product-form-field" :class="{ 'product-form-field--wide': wideSchedule }">
          <span>执行月份 <em>*</em></span>
          <ProductFilterSelect v-model="draft.targetMonth" :options="monthOptions" :searchable="false" :clearable="false" :disabled="disabled" placeholder="请选择执行月份" aria-label="选择执行月份（必填）" :aria-invalid="Boolean(errors.targetMonth)" :aria-describedby="errors.targetMonth ? `${formId}-month-error` : ''" control-height="35px" teleport-menu />
          <small v-if="errors.targetMonth" :id="`${formId}-month-error`" role="alert">{{ errors.targetMonth }}</small>
        </div>
        <slot name="owner" />
      </div>
    </section>
  </div>
</template>

<style scoped>
.requirement-create-fields { display: contents; }
.product-edit-card { display: grid; gap: 13px; border: 1px solid #dbe5ef; border-radius: 8px; background: #fff; padding: 14px; box-shadow: 0 1px 2px rgb(15 23 42 / 4%); }
.product-edit-card-head { display: flex; min-height: 24px; align-items: center; justify-content: space-between; gap: 10px; border-bottom: 1px solid #eef2f7; padding-bottom: 9px; }
.product-edit-card-head h3 { margin: 0; color: #334155; font-size: 13px; font-weight: 800; line-height: 20px; }
.product-form-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 15px 12px; }
.product-form-field { display: flex; min-width: 0; flex-direction: column; gap: 6px; }
.product-form-field--wide { width: 100%; grid-column: 1 / -1; }
.product-form-field > span { color: #475569; font-size: 11px; font-weight: 750; line-height: 16px; }
.product-form-field em, .product-form-field small { color: #dc2626; font-style: normal; }
.product-form-field input { width: 100%; height: 35px; box-sizing: border-box; border: 1px solid #dbe5ef; border-radius: 6px; outline: 0; background: #fff; padding: 8px 10px; color: #334155; font-size: 12px; font-weight: 600; }
.product-form-field input:focus { border-color: #60a5fa; box-shadow: 0 0 0 3px rgb(96 165 250 / 13%); }
.product-form-field input::placeholder { color: #cbd5e1; }
.product-edit-content-fields { display: grid; gap: 14px; }
</style>
