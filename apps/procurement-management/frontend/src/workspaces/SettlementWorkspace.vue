<script setup>
import { ref } from 'vue';
import SettlementDesktopWorkspace from './SettlementV3Workspace.vue';
const props=defineProps({page:String,requestLeave:Function,suspended:Boolean});
const emit=defineEmits(['navigate','dirty-change','busy-change']);
const child=ref(null);
defineExpose({discard:()=>child.value?.discard?.()});
</script>
<template><SettlementDesktopWorkspace ref="child" v-bind="props" @navigate="emit('navigate',$event)" @dirty-change="emit('dirty-change',$event)" @busy-change="emit('busy-change',$event)"/></template>
