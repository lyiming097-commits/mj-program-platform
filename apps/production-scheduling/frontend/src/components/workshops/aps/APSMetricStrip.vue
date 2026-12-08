<script setup>
import {ClipboardList, CalendarDays, Users, Clock3, CircleCheck, TriangleAlert, Layers, ChartNoAxesCombined} from '@lucide/vue';
defineProps({items:{type:Array,default:()=>[]}});
const icons={tasks:ClipboardList,calendar:CalendarDays,people:Users,hours:Clock3,check:CircleCheck,risk:TriangleAlert,plans:Layers,load:ChartNoAxesCombined};
</script>
<template>
 <dl class="aps-metrics" aria-label="当前视图概览">
  <div v-for="item in items" :key="item.label" class="aps-metric" :class="'aps-tone-'+(item.tone||'blue')">
   <dt><span>{{item.label}}</span><span class="aps-metric-icon" aria-hidden="true"><component :is="icons[item.icon]||icons.tasks" :size="18"/></span></dt>
   <dd>{{item.value}}<span v-if="item.unit" class="aps-metric-unit">{{item.unit}}</span><small class="aps-metric-note">{{item.note}}</small></dd>
  </div>
 </dl>
</template>
