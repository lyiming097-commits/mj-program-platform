<script setup>
import { computed } from "vue";
import { Star, User } from "@lucide/vue";
import { boardStage, boardDisplayStage, displayStage, breakdownStages, cardDetails, metricRows, recent } from "./opportunityDisplay";
const props = defineProps({ item: { type: Object, required: true }, index: Number, integrators: { type: Array, default: () => [] } });
const emit = defineEmits(["open", "order"]);
const stage = computed(() => boardStage(props.item));
const rows = computed(() => metricRows(props.item));
const details = computed(() => cardDetails(props.item, props.integrators));
const overdue = computed(() => stage.value === "挂网投标" && /^\d{4}-\d{2}-\d{2}/.test(props.item.bidTime || "") && String(props.item.bidTime).slice(0, 10) < new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date()));
</script>

<template>
  <article class="opportunity-card" :class="{ 'is-overdue': overdue, 'is-failed': stage === '失败/放弃' }" :aria-label="item.name" :data-opportunity-id="item.id" :data-board-stage="boardDisplayStage(item)">
    <h3 class="opportunity-card__title"><button type="button" data-opportunity-drag-surface :aria-label="`查看商机：${item.name}`" @click="emit('open', item)"><span class="opportunity-card__number">{{ index }}</span><span v-if="recent(item)" class="opportunity-card__new">新</span>{{ item.name || '未命名商机' }}</button></h3>
    <Star class="opportunity-card__star" :class="{ 'is-starred': item.starred }" role="img" :aria-label="item.starred ? '已收藏' : '未收藏'" />
    <p v-if="item.localWorkflowStage" class="mt-1 mb-2 text-xs text-slate-500">CRM 阶段：{{ stage }} · 本地进度：{{ displayStage(item) }}</p>
    <dl class="opportunity-card__amounts">
      <div v-for="row in rows" :key="row.key" :class="{ 'is-primary': row.primary, 'is-profit': row.profit }"><dt>{{ row.label }}</dt><dd>{{ row.value }}</dd></div>
      <div v-if="!breakdownStages.has(stage)" class="opportunity-card__project-time"><dt>项目时间</dt><dd>{{ item.projectTime || '-' }}</dd></div>
    </dl>
    <dl class="opportunity-card__details"><div v-for="[label, value] in details" :key="label"><dt>{{ label }}</dt><dd><span v-for="(text, line) in Array.isArray(value) ? value : [value]" :key="line" :title="text">{{ text }}</span></dd></div></dl>
    <div class="opportunity-card__footer">
      <span class="opportunity-card__owner"><span><User /></span>{{ item.owner || '-' }}</span>
      <div class="opportunity-card__badges">
        <span v-if="['方案渗透', '标前准备', '挂网投标'].includes(stage)" class="opportunity-card__badge" :class="item.projectSituation === '主动项目' ? 'is-active' : 'is-passive'">{{ item.projectSituation === '主动项目' ? '主动' : item.projectSituation === '被动项目' ? '被动' : '-' }}</span>
        <span class="opportunity-card__badge" :class="item.orderType === '项目销售' ? 'is-project' : 'is-product'">{{ item.orderType || '-' }}</span>
        <span v-if="stage === '待审合同'" class="opportunity-card__badge is-review">待审核</span>
      </div>
    </div>
    <button type="button" class="opportunity-card__workflow" :aria-label="`${item.localOrderLinked ? '查看订单' : '创建订单'}：${item.name}`" @click.stop="emit('order', item)">{{ item.localOrderLinked ? '查看订单' : '创建订单' }}<span v-if="item.localContractCount"> · {{ item.localContractCount }} 份合同</span></button>
  </article>
</template>

<style scoped>
.opportunity-card { position: relative; isolation: isolate; flex-shrink: 0; padding: 16px; border: 1px solid #f3f4f6; border-radius: 12px; background: #fff; box-shadow: 0 2px 8px -4px rgb(0 0 0 / 5%); transition: border-color .2s, box-shadow .2s; color: #374151; }
.opportunity-card:hover { border-color: #bfdbfe; box-shadow: 0 8px 20px -8px rgb(0 0 0 / 10%); }
.opportunity-card.is-overdue { background: #fee2e2; border-color: #fca5a5; }
.opportunity-card.is-failed { border-color: #ffe4e6; }
.opportunity-card__title { margin: 0 0 8px; padding-right: 34px; font-size: 14px; font-weight: 700; line-height: 1.4; color: #111827; }
.opportunity-card__title button { border: 0; padding: 0; background: none; text-align: left; font: inherit; color: inherit; cursor: inherit; }
.opportunity-card__title button::after { content: ''; position: absolute; inset: 0; border-radius: 12px; }
.opportunity-card__title button:focus-visible { outline: none; }
.opportunity-card__title button:focus-visible::after { outline: 2px solid #2563eb; outline-offset: 2px; }
.opportunity-card:hover .opportunity-card__title { color: #2563eb; }
.opportunity-card__number,.opportunity-card__new { display: inline-flex; vertical-align: 1px; margin-right: 5px; border: 1px solid #e2e8f0; border-radius: 4px; padding: 2px 5px; background: #f8fafc; font-size: 10px; font-weight: 700; line-height: 1; color: #64748b; }
.opportunity-card__new { border-color: #ffedd5; background: #fff7ed; color: #f97316; }
.opportunity-card__star { position: absolute; top: 17px; right: 18px; height: 18px; width: 18px; color: #d1d5db; }
.opportunity-card__star.is-starred { color: #facc15; fill: #facc15; }
.opportunity-card__amounts,.opportunity-card__details { margin: 0; font-size: 12px; }
.opportunity-card__amounts > div,.opportunity-card__details > div { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-top: 4px; min-height: 16px; }
.opportunity-card dt { flex-shrink: 0; color: #9ca3af; font-weight: 500; }
.opportunity-card dd { margin: 0; min-width: 0; text-align: right; }
.opportunity-card__amounts dd { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-variant-numeric: tabular-nums; font-weight: 500; }
.opportunity-card__amounts .is-primary dt { color: #6b7280; }
.opportunity-card__amounts .is-primary dd { font-size: 18px; font-weight: 800; letter-spacing: -.025em; color: #2563eb; }
.opportunity-card__amounts .is-profit dd { color: #059669; font-weight: 700; }
.opportunity-card__amounts .is-negative dd { color: #dc2626; }
.opportunity-card__project-time dd { border: 1px solid #f3f4f6; border-radius: 6px; padding: 2px 6px; background: #f9fafb; color: #1f2937; font-weight: 700; }
.opportunity-card__details { border-top: 1px solid #f3f4f6; margin-top: 5px; padding-top: 1px; }
.opportunity-card__details > div { align-items: flex-start; }
.opportunity-card__details dd { font-weight: 500; overflow: hidden; }
.opportunity-card__details dd span { display: block; max-width: 160px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.opportunity-card__footer { display: flex; align-items: center; justify-content: space-between; gap: 6px; border-top: 1px solid #f9fafb; padding-top: 8px; margin-top: 8px; }
.opportunity-card__owner { display: inline-flex; align-items: center; gap: 6px; border-radius: 8px; padding: 4px 8px; background: #f9fafbcc; color: #4b5563; font-size: 12px; font-weight: 600; white-space: nowrap; }
.opportunity-card__owner > span { display: flex; align-items: center; justify-content: center; width: 20px; height: 20px; border: 1px solid #f3f4f6; border-radius: 50%; background: white; box-shadow: 0 1px 2px rgb(0 0 0 / 5%); }
.opportunity-card__owner svg { width: 12px; height: 12px; color: #9ca3af; }
.opportunity-card__badges { display: flex; flex-shrink: 0; gap: 6px; }
.opportunity-card__badge { border: 1px solid #e2e8f0; border-radius: 999px; padding: 4px 10px; font-size: 11px; font-weight: 700; line-height: 16px; white-space: nowrap; }
.opportunity-card__badge.is-active,.opportunity-card__badge.is-review { background: #2563eb; border-color: #2563eb; color: white; }
.opportunity-card__badge.is-passive { background: #f8fafc; color: #64748b; }
.opportunity-card__badge.is-project { border-color: #ffedd5; background: #fff7ed; color: #ea580c; }
.opportunity-card__badge.is-product { border-color: #dbeafe; background: #eff6ff; color: #2563eb; }
.opportunity-card__workflow { position: relative; display: block; width: 100%; margin-top: 12px; border: 1px solid #dbeafe; border-radius: 6px; padding: 7px 10px; background: #eff6ff; color: #2563eb; font-size: 12px; }
.opportunity-card__workflow:hover { background: #dbeafe; }
</style>
