<script setup>
import TaskBusinessPanel from './TaskBusinessPanel.vue';
defineProps({ task: Object, node: Object, state: Object, writable: Boolean, command: Function });
defineEmits(['reload', 'error']);
</script>
<template><TaskBusinessPanel kind="contract" v-bind="$props" @reload="$emit('reload')" @error="$emit('error', $event)" /></template>
