<script setup>
import {hours} from './aps-domain.js';
defineProps({day:Object,name:String});
</script>
<template>
 <section class="aps-inspector-block"><h3>{{name}} · {{day.date}}</h3><dl class="aps-properties"><div><dt>总占用</dt><dd>{{hours(day.used)}} 人时</dd></div><div><dt>可用产能</dt><dd>{{day.confirmed?hours(day.available)+' 人时':'未配置，无法评估'}}</dd></div><div><dt>当前筛选占用</dt><dd>{{hours(day.selected)}} 人时</dd></div><div><dt>未计量任务</dt><dd>{{day.unknown}} 条</dd></div><div><dt>产能确认</dt><dd>{{day.confirmed?'已确认':'未配置'}}</dd></div><div><dt>日历来源</dt><dd>{{day.calendarSource==='override'?'每日覆盖':'基础日历'}} · {{!day.confirmed?'未配置':day.isWorkingDay?'工作日':'非工作日'}}</dd></div><div><dt>资源调配</dt><dd>{{day.hasTransfer?'包含借调':'无借调'}}</dd></div></dl><p v-if="day.confirmed&&day.overloaded" class="aps-risk">当日总占用超过可用产能。</p><p v-if="day.unknown" class="aps-risk">缺少工时的任务未计入已知占用，不视作零工时。</p><p v-if="!day.confirmed" class="aps-caption">尚未配置产能，当前不评估负荷；可继续手动安排日期。</p><p class="aps-caption">总占用包括当前页及筛选之外的全部共享任务。</p></section>
</template>
