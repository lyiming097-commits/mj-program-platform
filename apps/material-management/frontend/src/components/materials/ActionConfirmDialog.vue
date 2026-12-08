<script setup>
import { computed, ref } from 'vue';
import { backdropDismiss as vBackdropDismiss } from '@platform-ui/backdrop-dismiss.js';
import { useModalFocus } from '@/composables/useModalFocus';
const props=defineProps({open:Boolean,title:String,message:String,busy:Boolean,error:String,confirmLabel:String,cancelLabel:String});
const emit=defineEmits(['cancel','confirm']);const panel=ref(null);
function close(){if(!props.busy)emit('cancel');}
useModalFocus(computed(()=>props.open),panel,{onEscape:close});
</script>
<template><Teleport to="body"><div v-if="open" class="mm-modal-backdrop" v-backdrop-dismiss="close"><section ref="panel" class="mm-confirm-dialog" role="alertdialog" aria-modal="true" aria-labelledby="mm-action-title" aria-describedby="mm-action-message" tabindex="-1" :aria-busy="busy"><h2 id="mm-action-title">{{title}}</h2><p id="mm-action-message">{{message}}</p><p v-if="error" class="mm-error" role="alert">{{error}}</p><footer class="mm-actions"><button class="mm-button" :disabled="busy" @click="close">{{cancelLabel||'取消'}}</button><button class="mm-button is-danger" :disabled="busy" @click="emit('confirm')">{{busy?'处理中…':(confirmLabel||'确认')}}</button></footer></section></div></Teleport></template>
