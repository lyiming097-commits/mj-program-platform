<script setup>
const props = defineProps({
  modelValue: { type: String, default: "mergeExisting" },
  mobile: { type: Boolean, default: false },
});
const emit = defineEmits(["update:modelValue"]);
const options = [
  {
    value: "mergeExisting",
    label: "归并到已有版本",
    description: "补充所选版本的字段、参数和来源资料",
  },
  {
    value: "newVersion",
    label: "创建新版本",
    description: "将本次采集保存为同一竞品的独立并列版本",
  },
];
</script>

<template>
  <fieldset class="resolution-picker" :class="{ mobile }">
    <legend>采纳方式</legend>
    <div>
      <label v-for="item in options" :key="item.value" :class="{ active: props.modelValue === item.value }">
        <input
          type="radio"
          name="merge-resolution-mode"
          :value="item.value"
          :checked="props.modelValue === item.value"
          @change="emit('update:modelValue', item.value)"
        />
        <span><strong>{{ item.label }}</strong><small>{{ item.description }}</small></span>
      </label>
    </div>
  </fieldset>
</template>

<style scoped>
.resolution-picker{min-width:0;border:0;margin:0;padding:0}.resolution-picker legend{margin-bottom:8px;color:#17345e;font-size:12px;font-weight:700}.resolution-picker>div{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));overflow:hidden;border:1px solid #d7e0eb;border-radius:7px;background:#f8fafc}.resolution-picker label{display:grid;min-width:0;min-height:58px;grid-template-columns:18px minmax(0,1fr);align-items:center;gap:8px;border-right:1px solid #d7e0eb;padding:9px 12px;cursor:pointer}.resolution-picker label:last-child{border-right:0}.resolution-picker label.active{background:#eff6ff;box-shadow:inset 0 -2px #2563eb}.resolution-picker input{width:15px;height:15px;margin:0;accent-color:#2563eb}.resolution-picker span,.resolution-picker strong,.resolution-picker small{display:block;min-width:0}.resolution-picker strong{color:#17345e;font-size:11px}.resolution-picker small{margin-top:3px;color:#64748b;font-size:9px;line-height:1.4}.resolution-picker.mobile>div{grid-template-columns:1fr}.resolution-picker.mobile label{min-height:62px;border-right:0;border-bottom:1px solid #d7e0eb}.resolution-picker.mobile label:last-child{border-bottom:0}.resolution-picker.mobile strong{font-size:11px}.resolution-picker.mobile small{font-size:9px}
</style>
