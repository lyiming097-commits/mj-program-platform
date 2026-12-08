<script setup>
import {computed} from 'vue';
import {useProcurementBusiness} from '../../composables/procurement-business.js';
const {state}=useProcurementBusiness();
const enabled=computed(()=>state.value?.server?.integrations?.taskSource===true);
</script>
<template><span class="ps-integration-note">{{enabled?'采购下达任务 · 材料与执行进度通过接口同步':'任务源及仓储协同尚未接通'}}</span></template>
