<script setup>
import {quantity,dateTime} from '../../data/workshop-presentation.js';
defineProps({statistics:Object});
</script>
<template>
 <div class="ws-time-statistics">
  <section class="ws-time-estimates" aria-labelledby="ws-time-estimates-title">
   <h4 id="ws-time-estimates-title">计划时间</h4>
   <dl>
    <div><dt>理论短板工序加工时间</dt><dd>{{statistics.processingDays==null?'未维护工时':quantity(Number(statistics.processingDays).toFixed(2))+' 天'}}</dd></div>
    <div><dt>理论其他工序加工时间</dt><dd>{{quantity(statistics.otherProcessDays)}} 天</dd></div>
    <div class="ws-time-total"><dt>理论生产时间测算</dt><dd>{{statistics.processingDays==null?'未维护工时':quantity((Number(statistics.processingDays)+Number(statistics.otherProcessDays||0)).toFixed(2))+' 天'}}</dd></div>
   </dl>
  </section>
  <section class="ws-time-actuals" aria-labelledby="ws-time-actuals-title">
   <h4 id="ws-time-actuals-title">实际时间</h4>
   <dl>
    <div><dt>计划生产开始时间</dt><dd>{{dateTime(statistics.plannedStart)}}</dd></div>
    <div><dt>实际生产开始时间</dt><dd>{{dateTime(statistics.actualStart)}}<span v-if="statistics.actualStart&&statistics.plannedStart" class="ws-badge">{{new Date(statistics.actualStart)>new Date(statistics.plannedStart)?'晚于计划开工':'准时开工'}}</span></dd></div>
    <div><dt>计划生产完成时间</dt><dd>{{dateTime(statistics.plannedEnd)}}</dd></div>
    <div><dt>实际生产完成时间</dt><dd>{{dateTime(statistics.actualEnd)}}<span v-if="statistics.actualEnd&&statistics.plannedEnd" class="ws-badge">{{new Date(statistics.actualEnd)>new Date(statistics.plannedEnd)?'逾期完成':'按期完成'}}</span></dd></div>
    <div><dt>实际生产时间</dt><dd>{{statistics.actualDays?quantity(Number(statistics.actualDays).toFixed(2))+' 天':'未记录'}}</dd></div>
   </dl>
  </section>
 </div>
</template>
