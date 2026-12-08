<script setup>
import { useId, nextTick } from 'vue';
const props = defineProps({ modelValue: {type:String,default:'all'}, disabled:Boolean });
const emit = defineEmits(['update:modelValue']);
const id = 'project-views-' + useId();
const views = [{value:'drafts',label:'草稿箱'},{value:'mine',label:'我的项目'},{value:'all',label:'全部项目'}];
function key(event,index){
 let next=index;
 if(event.key==='ArrowRight')next=(index+1)%views.length;
 else if(event.key==='ArrowLeft')next=(index+views.length-1)%views.length;
 else if(event.key==='Home')next=0;
 else if(event.key==='End')next=views.length-1;
 else return;
 event.preventDefault();if(props.disabled)return;
 emit('update:modelValue',views[next].value);
 const parent=event.currentTarget.parentElement;void nextTick(()=>parent.querySelectorAll('[role=tab]')[next]?.focus({preventScroll:true}));
}
</script>
<template><div class="project-lifecycle-tabs" role="tablist" aria-label="项目范围"><button v-for="(view,index) in views" :id="id+'-'+view.value" :key="view.value" type="button" role="tab" :aria-selected="modelValue===view.value" :tabindex="modelValue===view.value?0:-1" :disabled="disabled" @click="emit('update:modelValue',view.value)" @keydown="key($event,index)">{{view.label}}</button></div></template>
<style scoped>
.project-lifecycle-tabs{--project-tabs-height:32px;--project-tabs-gap:12px;--project-tabs-inset:16px;--project-tabs-font-size:13px;display:flex;align-items:center;flex-shrink:0;gap:var(--project-tabs-gap);height:var(--project-tabs-height);padding:0 var(--project-tabs-inset);background:var(--mj-surface,#fff)}
.project-lifecycle-tabs button{align-self:stretch;border:0;border-bottom:2px solid transparent;background:transparent;color:var(--mj-muted,#64748b);font:inherit;font-size:var(--project-tabs-font-size);white-space:nowrap;cursor:pointer;padding:0 2px}
.project-lifecycle-tabs button[aria-selected=true]{border-bottom-color:var(--mj-primary,#2563eb);color:var(--mj-primary,#2563eb);font-weight:600}
.project-lifecycle-tabs button:focus-visible{outline:2px solid var(--mj-primary,#2563eb);outline-offset:-4px}
.project-lifecycle-tabs button:disabled{cursor:default;opacity:.6}
</style>
