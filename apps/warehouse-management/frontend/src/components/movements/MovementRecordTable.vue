<script setup>
import MovementLinesTable from './MovementLinesTable.vue';
defineOptions({inheritAttrs:false});
defineProps({records:{type:Array,default:()=>[]}});
</script>
<template><MovementLinesTable v-bind="$attrs" :rows="records" actual /></template>
