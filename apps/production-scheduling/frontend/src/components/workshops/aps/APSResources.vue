<script setup>
import {computed} from 'vue';
import APSMetricStrip from './APSMetricStrip.vue';
import {weekdays,hours,shops} from './aps-domain.js';
const props=defineProps({context:Object,result:Object});const emit=defineEmits(['action']);
const metrics=computed(()=>[
 {label:'共享实体车间',value:props.context.resources.length,icon:'people',note:'统一维护实际人数'},
 {label:'已确认车间',value:props.context.resources.filter(x=>x.confirmed).length,unit:'/ '+props.context.resources.length,icon:'check',tone:'green',note:'确认后可评估共享产能负荷'},
 {label:'基础配置人数',value:props.context.resources.reduce((n,x)=>n+Number(x.staff),0),unit:'人',icon:'people',note:'人工维护值，不代表真实到岗'},
 {label:'窗口可用产能',value:hours((props.result.days||[]).reduce((n,x)=>n+Number(x.available),0)),unit:'人时',icon:'hours',tone:'amber',note:'含每日覆盖与有效借调'}
]);
</script>
<template>
 <div class="aps-view-body aps-view-scroll">
  <p class="aps-notice">人工维护产能 · 人数、工时及日历须按实体车间核对，不代表真实考勤；车间办理参数仅作参考。</p>
  <APSMetricStrip :items="metrics"/>
  <section class="aps-panel" aria-label="车间资源状态总览">
   <header class="aps-panel-head"><div><h2>车间资源状态总览</h2><p>维护共享基础产能，指定日期覆盖优先于每周日历。</p></div><span class="aps-badge">{{context.resources.length}} 个车间</span></header>
   <div class="aps-scroll" tabindex="0" aria-label="共享车间基础产能表"><table class="aps-table"><thead><tr><th>实体车间</th><th>确认状态</th><th>基础人数</th><th>每日工时</th><th>基础日人时</th><th>工作日</th><th>操作</th></tr></thead><tbody><tr v-for="r in context.resources" :key="r.id"><td><strong>{{r.name}}</strong><small>全部生产任务共享</small></td><td><span class="aps-tag" :class="r.confirmed?'aps-tag-green':'aps-tag-amber'">{{r.confirmed?'已确认':'待确认'}}</span></td><td class="aps-number">{{r.staff}} 人</td><td class="aps-number">{{hours(r.dailyHours)}} 小时</td><td class="aps-number">{{hours(Number(r.staff)*Number(r.dailyHours))}}</td><td>{{r.weekdays.map(x=>weekdays[x]).join('、')||'未设置'}}</td><td><div class="aps-row-actions"><button class="pm-button pm-small" @click="emit('action','resource',r)">配置基础产能</button><button class="pm-link" @click="emit('action','calendar',r)">调整指定日期</button></div></td></tr></tbody></table></div>
   <footer class="aps-panel-foot">自动排程暂时停用；未配置产能仍可手动排程及发布，负荷暂不评估。已知超载或未计量任务仍须主管确认。</footer>
  </section>
  <div class="aps-two-columns">
   <section class="aps-panel"><header class="aps-panel-head"><div><h2>每日产能覆盖</h2><p>当前时间窗的例外配置及调整原因。</p></div><span class="aps-tag aps-tag-blue">{{result.items?.length||0}} 条覆盖</span></header><div class="aps-scroll" tabindex="0" aria-label="每日产能覆盖表"><table class="aps-table"><thead><tr><th>日期／车间</th><th>人数／工时</th><th>原因</th></tr></thead><tbody><tr v-for="d in result.items" :key="d.id"><td>{{d.date}}<small>{{context.resources.find(x=>x.id===d.resourceId)?.name}}</small></td><td>{{d.staff}} 人 × {{hours(d.dailyHours)}} 小时</td><td>{{d.reason}}</td></tr></tbody></table><p v-if="!result.items?.length" class="aps-empty">当前时间窗没有每日覆盖值。</p></div>
    <details class="aps-disclosure"><summary>每日可用产能（含每日覆盖及借调）</summary><div class="aps-scroll"><table class="aps-table"><thead><tr><th>日期</th><th>车间</th><th>可用人时</th></tr></thead><tbody><tr v-for="day in result.days" :key="day.date+day.workshop"><td>{{day.date}}</td><td>{{shops[day.workshop]}}</td><td>{{hours(day.available)}}</td></tr></tbody></table></div></details>
   </section>
   <section class="aps-panel"><header class="aps-panel-head"><div><h2>产能调整记录</h2><p>最近 50 条基础配置和每日覆盖记录。</p></div><span class="aps-tag aps-tag-gray">可追溯</span></header><div class="aps-scroll aps-history-scroll" tabindex="0" aria-label="产能调整记录"><table class="aps-table"><thead><tr><th>时间／办理人</th><th>车间／调整内容</th></tr></thead><tbody><tr v-for="event in result.history" :key="event.id"><td>{{event.created_at}}<small>{{event.effective_user_id}}</small></td><td><strong>{{context.resources.find(x=>x.id===event.object_id)?.name||'共享车间'}}</strong><small>{{event.action==='aps.calendar'?(event.detail.remove?'移除覆盖':'每日覆盖'):'基础产能'}} {{event.detail.date}} · {{event.detail.staff}} 人 × {{event.detail.dailyHours}} 小时</small><small>{{event.detail.reason}}</small></td></tr></tbody></table><p v-if="!result.history?.length" class="aps-empty">暂无调整记录。</p></div></section>
  </div>
  <section class="aps-panel"><details class="aps-disclosure"><summary>查看车间办理参数参考（不会自动计入共享产能）</summary><div class="aps-scroll"><table class="aps-table"><thead><tr><th>车间</th><th>人数</th><th>每日工时</th></tr></thead><tbody><tr v-for="(r,i) in context.legacyConfigurations" :key="i"><td>{{context.resources.find(x=>x.code===r.code)?.name}}</td><td>{{r.staff}}</td><td>{{r.daily_hours}}</td></tr></tbody></table></div></details></section>
  <div class="aps-actions"><button class="pm-button" @click="emit('action','navigate-view','allocation')">前往资源调配</button><button class="pm-button" @click="emit('action','navigate-view','capacity')">查看产能负荷</button></div>
 </div>
</template>
