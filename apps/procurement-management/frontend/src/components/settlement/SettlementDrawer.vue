<script setup>
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import { useId } from 'vue';
import { FileText, X } from '@lucide/vue';
import PlatformDetailDrawer from '../common/ValidatedDetailDrawer.vue';
defineProps({title:String,subtitle:String,busy:Boolean,error:String,suspended:Boolean,layer:{type:Number,default:70}});
const emit=defineEmits(['close']);
const id=useId();
</script>
<template><PlatformDetailDrawer :open="true" :labelled-by="id" :suspended="suspended" :close-on-escape="!busy" :close-on-backdrop="!busy" @close="!busy && emit('close')">
    <header class="pm-drawer-header"><span class="pm-drawer-icon"><FileText :size="21"/></span><div><h2 :id="id">{{title}}</h2><p>{{subtitle}}</p></div><ProcurementDisabledHint  :disabled="busy" reason="正在办理或加载数据，请完成后再操作。"><button class="pm-icon-button" type="button" aria-label="关闭结算窗口" :disabled="busy" @click="emit('close')"><X :size="19"/></button></ProcurementDisabledHint></header>
    <div class="pm-drawer-body pm-settlement-drawer" :data-settlement-layer="layer"><slot/></div>
    <p v-if="error" class="pm-settlement-error" role="alert">{{error}}</p>
    <footer class="pm-drawer-footer"><slot name="footer"><ProcurementDisabledHint  :disabled="busy" reason="正在办理或加载数据，请完成后再操作。"><button class="pm-button" type="button" :disabled="busy" @click="emit('close')">关闭</button></ProcurementDisabledHint></slot></footer>
  </PlatformDetailDrawer></template>
