<script setup>
const props = defineProps({ modelValue: String, disabled: Boolean, panelId: String });
const emit = defineEmits(['update:modelValue']);
const options = [{value:'preview',label:'预览与提议'}, {value:'versions',label:'协作与版本管理'}, {value:'proposals',label:'提议列表'}, {value:'project',label:'项目详情'}];
function key(event,index) {
  let next=index;
  if(event.key==='ArrowRight') next=(index+1)%options.length;
  else if(event.key==='ArrowLeft') next=(index+options.length-1)%options.length;
  else if(event.key==='Home') next=0;
  else if(event.key==='End') next=options.length-1;
  else return;
  event.preventDefault();
  if(props.disabled)return;
  emit('update:modelValue',options[next].value);
  event.currentTarget.parentElement.querySelectorAll('[role="tab"]')[next]?.focus();
}
</script>
<template>
  <nav class="preview-workspace-tabs" role="tablist" aria-label="原型工作区">
    <button v-for="(option,index) in options" :id="`${panelId}-tab-${option.value}`" :key="option.value" type="button" role="tab" :aria-controls="`${panelId}-${option.value}`" :aria-selected="modelValue===option.value" :tabindex="modelValue===option.value?0:-1" :disabled="disabled" :class="{active:modelValue===option.value}" @click="emit('update:modelValue',option.value)" @keydown="key($event,index)">{{option.label}}</button>
  </nav>
</template>
<style scoped>
.preview-workspace-tabs{display:flex;align-self:stretch;align-items:stretch;gap:4px;min-width:0;margin:-6px auto -6px 0;overflow-x:auto}
button{flex-shrink:0;position:relative;min-height:44px;border:0;border-bottom:2px solid transparent;background:transparent;padding:0 16px;font:inherit;font-size:13px;color:var(--mj-muted,#64748b);cursor:pointer}
button.active{border-bottom-color:var(--mj-primary,#2563eb);color:var(--mj-primary,#2563eb);font-weight:600}
button:focus-visible{outline:2px solid var(--mj-primary,#2563eb);outline-offset:-4px;border-radius:4px}
button:disabled{opacity:.5;cursor:not-allowed}
</style>
