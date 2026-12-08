<script setup>
import { onBeforeUnmount, onMounted, shallowRef, watch } from "vue";
import { formatCompactCurrency, formatCurrency } from "@/utils/formatters";

const props = defineProps({
  rows: { type: Array, default: () => [] },
  categories: { type: Array, default: () => [] },
  entityLabel: { type: String, default: "成员" },
});

const activeSegment = shallowRef(null);

function showSegment(row, segment, event) {
  const rect = event.currentTarget.getBoundingClientRect();
  const below = rect.top < 100;
  const halfTooltipWidth = Math.min(120, (window.innerWidth - 24) / 2);
  activeSegment.value = {
    ...segment, rowKey: row.key, rowLabel: row.label, below,
    left: Math.min(Math.max(rect.left + rect.width / 2, halfTooltipWidth + 12), window.innerWidth - halfTooltipWidth - 12),
    top: below ? rect.bottom + 10 : rect.top - 10,
  };
}

function hideSegment() {
  activeSegment.value = null;
}

watch(() => props.rows, hideSegment);

onMounted(() => {
  window.addEventListener("scroll", hideSegment, true);
  window.addEventListener("resize", hideSegment);
});
onBeforeUnmount(() => {
  window.removeEventListener("scroll", hideSegment, true);
  window.removeEventListener("resize", hideSegment);
});
</script>

<template>
  <div class="expense-ranking-chart">
    <div class="expense-ranking-legend" aria-label="排行费用类型图例">
      <span v-for="category in categories" :key="category.name"><i :style="{ backgroundColor: category.color }" />{{ category.name }}</span>
      <small>悬停色块查看金额和占比</small>
    </div>
    <div v-for="(row, index) in rows" :key="row.key" class="expense-ranking-row">
      <strong class="expense-ranking-position">{{ index + 1 }}</strong>
      <span class="expense-ranking-name" :title="row.label">{{ row.label }}</span>
      <div class="expense-ranking-bar-region">
        <div class="expense-ranking-track">
          <div class="expense-ranking-filled" :style="{ width: `${row.percent}%` }">
            <button
              v-for="segment in row.segments"
              :key="segment.name"
              type="button"
              class="expense-ranking-segment"
              :class="{ 'is-active': activeSegment?.rowKey === row.key && activeSegment.name === segment.name, 'is-muted': activeSegment?.rowKey === row.key && activeSegment.name !== segment.name }"
              :style="{ width: `${segment.percent}%`, backgroundColor: segment.color }"
              :aria-label="`${row.label} · ${segment.name}：${formatCurrency(segment.amount)}，占 ${segment.percent.toFixed(1)}%`"
              :aria-describedby="activeSegment?.rowKey === row.key && activeSegment.name === segment.name ? 'expense-ranking-tooltip' : undefined"
              @mouseenter="showSegment(row, segment, $event)"
              @mouseleave="hideSegment"
              @focus="showSegment(row, segment, $event)"
              @blur="hideSegment"
              @click="showSegment(row, segment, $event)"
              @keydown.esc="hideSegment"
            />
          </div>
        </div>
      </div>
      <strong class="expense-ranking-total">{{ formatCompactCurrency(row.amount) }}</strong>
      <span class="expense-ranking-count">{{ row.count }} 单</span>
    </div>

    <Teleport to="body">
      <div v-if="activeSegment" id="expense-ranking-tooltip" class="expense-ranking-tooltip" :class="{ 'is-below': activeSegment.below }" :style="{ left: `${activeSegment.left}px`, top: `${activeSegment.top}px` }" role="tooltip">
        <p>{{ activeSegment.rowLabel }}</p>
        <div><span><i :style="{ backgroundColor: activeSegment.color }" />{{ activeSegment.name }}</span><strong>{{ formatCurrency(activeSegment.amount) }}</strong></div>
        <small>占该{{ entityLabel }}报销的 {{ activeSegment.percent.toFixed(1) }}%</small>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.expense-ranking-legend { display: flex; flex-wrap: wrap; align-items: center; gap: 9px 18px; border-bottom: 1px solid #e2e8f0; padding: 12px 20px; background: #f8fafc; }
.expense-ranking-legend > span { display: inline-flex; align-items: center; gap: 6px; color: #475569; font-size: 12px; }
.expense-ranking-legend i { width: 8px; height: 8px; flex-shrink: 0; border-radius: 2px; }
.expense-ranking-legend small { margin-left: auto; color: #94a3b8; font-size: 11px; }
.expense-ranking-row { display: grid; grid-template-columns: 28px minmax(100px, 200px) minmax(120px, 1fr) 110px 60px; align-items: center; gap: 12px; min-height: 56px; border-bottom: 1px solid #f1f5f9; padding: 10px 20px; font-size: 13px; }
.expense-ranking-row:last-of-type { border-bottom: 0; }
.expense-ranking-position { color: #94a3b8; font-weight: 650; }
.expense-ranking-name { overflow: hidden; color: #334155; font-weight: 650; text-overflow: ellipsis; white-space: nowrap; }
.expense-ranking-bar-region { display: flex; min-width: 0; min-height: 32px; align-items: center; }
.expense-ranking-track { width: 100%; height: 12px; border-radius: 6px; background: #f1f5f9; }
.expense-ranking-filled { display: flex; height: 100%; overflow: hidden; border-radius: inherit; }
.expense-ranking-segment { display: block; height: 100%; flex-shrink: 0; border: 0; padding: 0; cursor: pointer; transition: opacity 150ms ease, filter 150ms ease; }
.expense-ranking-segment + .expense-ranking-segment { box-shadow: inset 1px 0 0 rgb(255 255 255 / 55%); }
.expense-ranking-segment.is-active { filter: brightness(1.12); box-shadow: inset 0 0 0 1px rgb(255 255 255 / 85%); }
.expense-ranking-segment.is-muted { opacity: .45; }
.expense-ranking-segment:focus-visible { outline: 2px solid #0f172a; outline-offset: -2px; }
.expense-ranking-total { color: #1e293b; font-weight: 700; text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
.expense-ranking-count { color: #94a3b8; font-size: 12px; text-align: right; white-space: nowrap; }
.expense-ranking-tooltip { position: fixed; z-index: 170; width: 240px; max-width: calc(100vw - 24px); pointer-events: none; transform: translate(-50%, -100%); border: 1px solid #dbe4ee; border-radius: 8px; padding: 11px 12px; background: #fff; box-shadow: 0 8px 28px rgb(15 23 42 / 16%); }
.expense-ranking-tooltip.is-below { transform: translate(-50%, 0); }
.expense-ranking-tooltip p { overflow: hidden; color: #64748b; font-size: 11px; text-overflow: ellipsis; white-space: nowrap; }
.expense-ranking-tooltip > div { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-top: 7px; font-size: 12px; }
.expense-ranking-tooltip span { display: inline-flex; min-width: 0; align-items: center; gap: 6px; color: #334155; overflow-wrap: anywhere; }
.expense-ranking-tooltip i { width: 8px; height: 8px; flex-shrink: 0; border-radius: 2px; }
.expense-ranking-tooltip strong { flex-shrink: 0; color: #0f172a; font-variant-numeric: tabular-nums; }
.expense-ranking-tooltip small { display: block; margin-top: 7px; color: #94a3b8; font-size: 11px; }
@media (max-width: 639px) {
  .expense-ranking-legend { padding: 10px 14px; gap: 8px 12px; }
  .expense-ranking-legend small { width: 100%; margin-left: 0; }
  .expense-ranking-row { grid-template-columns: 22px minmax(0, 1fr) auto; gap: 2px 10px; padding: 10px 14px; }
  .expense-ranking-total { grid-column: 3; grid-row: 1; }
  .expense-ranking-bar-region { grid-column: 2; grid-row: 2; }
  .expense-ranking-count { grid-column: 3; grid-row: 2; }
}
@media (prefers-reduced-motion: reduce) {
  .expense-ranking-segment { transition: none; }
}
</style>
