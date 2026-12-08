<script setup>
import { computed } from "vue";

import StructuredParameterEditor from "./StructuredParameterEditor.vue";

const props = defineProps({
  modelValue: { type: Object, required: true },
  parameterSource: { type: Object, default: null },
  mobile: { type: Boolean, default: false },
});
const emit = defineEmits(["update:modelValue"]);

const draft = computed({
  get: () => props.modelValue,
  set: (value) => emit("update:modelValue", value),
});

function fieldId(name) {
  return `formal-competitor-${props.modelValue.id || "new"}-${name}`;
}
</script>

<template>
  <div class="competitor-edit-form" :class="{ mobile }">
    <section class="edit-section">
      <header><h3>基础资料</h3><span>正式竞品档案</span></header>
      <div class="field-grid">
        <label :for="fieldId('brand')"><span>竞品品牌<em>*</em></span><input :id="fieldId('brand')" v-model="draft.brand" class="control" maxlength="160" required /></label>
        <label :for="fieldId('name')"><span>产品名称<em>*</em></span><input :id="fieldId('name')" v-model="draft.name" class="control" maxlength="200" required /></label>
        <label :for="fieldId('model')"><span>产品型号</span><input :id="fieldId('model')" v-model="draft.model" class="control" maxlength="160" /></label>
        <label :for="fieldId('price')"><span>单价</span><input :id="fieldId('price')" v-model="draft.price" class="control" maxlength="120" /></label>
        <label :for="fieldId('expires')"><span>有效期至<em>*</em></span><input :id="fieldId('expires')" v-model="draft.expires" type="date" class="control" required /></label>
        <label :for="fieldId('dealer')"><span>经销商</span><input :id="fieldId('dealer')" v-model="draft.dealer" class="control" /></label>
      </div>
    </section>

    <section class="edit-section">
      <header><h3>竞争分析</h3><span>审核口径</span></header>
      <div class="field-grid analysis-fields">
        <label :for="fieldId('advantage')"><span>竞品优势</span><textarea :id="fieldId('advantage')" v-model="draft.advantage" class="control" maxlength="2000" rows="4" /></label>
        <label :for="fieldId('weakness')"><span>竞品劣势</span><textarea :id="fieldId('weakness')" v-model="draft.weakness" class="control" maxlength="2000" rows="4" /></label>
        <label class="wide" :for="fieldId('tactic')"><span>销售应对策略</span><textarea :id="fieldId('tactic')" v-model="draft.tactic" class="control" maxlength="2000" rows="4" /></label>
      </div>
    </section>

    <section class="edit-section">
      <header><h3>竞品参数</h3><span>支持自动分割和逐条调整</span></header>
      <div class="parameter-body"><StructuredParameterEditor v-model="draft.competitorParameterText" :source-value="parameterSource?.text || ''" :source-label="parameterSource ? `${parameterSource.owner} · ${parameterSource.date}` : ''" :rows="mobile ? 7 : 8" /></div>
    </section>
  </div>
</template>

<style scoped>
.competitor-edit-form{display:grid;gap:12px}.edit-section{overflow:hidden;border:1px solid #dfe6ee;border-radius:8px;background:#fff}.edit-section>header{display:flex;min-height:44px;align-items:center;justify-content:space-between;gap:10px;border-bottom:1px solid #e7edf4;background:#fbfdff;padding:0 14px}.edit-section h3{margin:0;color:#17345e;font-size:12px}.edit-section header span{color:#8493a8;font-size:10px}.field-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;padding:14px}.field-grid label{display:block;min-width:0}.field-grid label>span{display:block;margin-bottom:6px;color:#63758f;font-size:10px;font-weight:700}.field-grid em{margin-left:3px;color:#dc2626;font-style:normal}.field-grid .control{width:100%}.field-grid textarea{min-height:92px;resize:vertical;line-height:1.6}.analysis-fields .wide{grid-column:1/-1}.parameter-body{padding:14px}.mobile{gap:10px}.mobile .edit-section>header{min-height:42px;padding:0 12px}.mobile .field-grid{grid-template-columns:1fr;gap:10px;padding:12px}.mobile .analysis-fields .wide{grid-column:auto}.mobile .field-grid label>span{font-size:11px}.mobile .field-grid .control{min-height:42px}.mobile .field-grid textarea{min-height:96px}.mobile .parameter-body{padding:12px}
</style>
