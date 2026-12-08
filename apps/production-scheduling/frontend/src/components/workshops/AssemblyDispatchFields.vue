<script setup>
import { computed } from 'vue';
import AssemblySheetSummary from './AssemblySheetSummary.vue';
import { quantity } from '../../data/workshop-presentation.js';
import { useHorizontalTablePan } from '../../composables/useHorizontalTablePan.js';

const props = defineProps({ sheet: Object });
const routes = computed(() => props.sheet.routes || []);
const pan = useHorizontalTablePan(() => true);
</script>

<template>
  <AssemblySheetSummary :sheet="sheet"><p class="ws-assembly-document-help">下发占用产品额度，实际完成以装配报工为准。</p></AssemblySheetSummary>
  <section class="ws-assembly-document-section" aria-label="确认装配工艺">
    <div class="ws-assembly-document-heading"><h3>装配工艺</h3><span>共 {{routes.length}} 项</span></div>
    <div v-if="routes.length" class="ws-assembly-document-table-scroll" tabindex="0" role="region" aria-label="装配工艺明细" @pointerdown="pan.start" @pointermove="pan.move" @pointerup="pan.finish" @pointercancel="pan.finish" @click.capture="pan.intercept" @keydown="pan.keydown">
      <table class="ws-assembly-document-table ws-assembly-route-table" aria-label="装配工艺确认表">
        <colgroup><col/><col class="ws-assembly-document-quantity-column"/><col class="ws-assembly-route-process-column"/><col class="ws-assembly-route-hours-column"/><col class="ws-assembly-route-action-column"/></colgroup>
        <thead><tr><th scope="col">产品</th><th scope="col">任务数量</th><th scope="col">装配工艺</th><th scope="col">标准工时</th><th scope="col">操作</th></tr></thead>
        <tbody><tr v-for="route in routes" :key="route.lineId">
          <td><strong>{{route.itemName}}</strong><p v-if="route.unitMismatch" class="pm-inline-warning" role="alert">工艺单位 {{route.configuredUnit}} 与任务单位 {{route.unit}} 不一致，请核对来源和配置。</p></td>
          <td class="ws-assembly-document-quantity">{{quantity(route.quantity)}} {{route.unit}}</td>
          <td><span v-for="step in route.steps" :key="step.processCode" class="ws-assembly-route-step">{{step.name}}</span></td>
          <td><span v-for="step in route.steps" :key="step.processCode" class="ws-assembly-route-step">{{step.unitHours?quantity(step.unitHours)+' 小时/'+route.unit:'工时未维护'}}</span></td>
          <td><a class="pm-link" :href="`/production-scheduling/process-routes/${route.itemId?'?item='+route.itemId:''}`" target="_blank" rel="noopener">维护工艺与工时</a></td>
        </tr></tbody>
      </table>
    </div>
    <p v-else class="ws-assembly-document-help">暂无可确认的装配工艺。</p>
  </section>
</template>
