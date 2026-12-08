<script setup>
import { PlatformDetailDrawer } from '@platform-ui';
defineProps({open:Boolean,labelledBy:String,suspended:Boolean});
const emit=defineEmits(['close','after-leave']);
</script>
<template><PlatformDetailDrawer :open="open" :labelled-by="labelledBy" :suspended="suspended" @close="emit('close')"><slot/></PlatformDetailDrawer></template>
