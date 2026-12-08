<script setup>
import { ref, watch } from 'vue';
import { createValidationGate } from '../../validation/validation-gate.js';
import PlatformDetailDrawer from '../common/ValidatedDetailDrawer.vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
const props=defineProps({message:String,value:String,busy:Boolean,error:String,fieldErrors:Object,suspended:Boolean,validationGate:Object});
const emit=defineEmits(['cancel','submit','dirty-change']);
const input=ref(props.value||'');
const validation=props.validationGate||createValidationGate();
watch(input,value=>emit('dirty-change',value!==(props.value||'')),{flush:'sync'});
function submit(){if(!props.busy&&validation.validate())emit('submit',input.value);}
</script>
<template>
 <PlatformDetailDrawer open :suspended="suspended" labelled-by="module-prompt-title" @close="!busy&&emit('cancel')">
  <form v-form-validation="{gate:validation,errors:fieldErrors}" class="pm-drawer" @submit.prevent="submit">
   <header class="pm-drawer-header"><h2 id="module-prompt-title">{{ message }}</h2></header>
   <div class="pm-drawer-body"><label>{{ message }}<ProcurementDisabledHint :disabled="busy" reason="正在保存，请稍候。"><input v-validation-field="{ key: 'reason', value: input }" v-model="input" :disabled="busy" required autofocus :aria-label="message"/></ProcurementDisabledHint></label><p v-if="error" class="pm-inline-warning" role="alert">{{error}}</p></div>
   <footer class="pm-drawer-footer"><ProcurementDisabledHint :disabled="busy" reason="正在保存，请稍候。"><button type="button" class="pm-button" :disabled="busy" @click="emit('cancel')">取消</button></ProcurementDisabledHint><ProcurementDisabledHint :disabled="busy" reason="正在保存，请稍候。"><button class="pm-button pm-primary" :disabled="busy">确定</button></ProcurementDisabledHint></footer>
  </form>
 </PlatformDetailDrawer>
</template>
