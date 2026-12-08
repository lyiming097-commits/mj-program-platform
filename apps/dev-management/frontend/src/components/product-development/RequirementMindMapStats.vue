<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";

import { fitRequirementMapStatsFontSize } from "./requirement-mind-map-stats";
import { displayedHardwareRequirementCount } from "./requirement-mind-map-display.js";

const DIRECTORY_STATS_MAX_FONT_SIZE = 9;

const props = defineProps({
  proposalCount: { type: Number, default: 0 },
  requirementCount: { type: Number, default: 0 },
  requirementLabel: { type: String, default: "硬件需求" },
  softwareRequirementCount: { type: Number, default: 0 },
  requirementCountLoading: { type: Boolean, default: false },
  requirementCountError: { type: Boolean, default: false },
  commentCount: { type: Number, default: 0 },
  commentLoading: { type: Boolean, default: false },
  commentError: { type: Boolean, default: false },
  showProposals: { type: Boolean, default: true },
  showRequirements: { type: Boolean, default: true },
  showComments: { type: Boolean, default: true },
});

const element = ref(null);
const fontSize = ref(DIRECTORY_STATS_MAX_FONT_SIZE);
const displayedRequirementCount = computed(() => displayedHardwareRequirementCount(
  props.requirementCount,
  props.softwareRequirementCount,
));
let fitFrame = null;
let fitSequence = 0;
let resizeObserver = null;
let lastWidth = 0;

const countSummary = computed(() => [
  props.showProposals ? `${props.proposalCount} 条提议` : "",
  props.showRequirements ? props.requirementCountLoading
    ? "需求数量加载中"
    : props.requirementCountError
      ? "需求数量加载失败"
      : `${displayedRequirementCount.value} 条${props.requirementLabel}` : "",
].filter(Boolean).join("，"));

const accessibleLabel = computed(() => {
  const prefix = countSummary.value;
  if (!props.showComments) return prefix;
  const separator = prefix ? "，" : "";
  if (props.commentLoading) return `${prefix}${separator}留言数量加载中`;
  if (props.commentError) return `${prefix}${separator}留言数量加载失败，上次已知 ${props.commentCount} 条`;
  return `${prefix}${separator}${props.commentCount} 条留言`;
});

const statusTitle = computed(() => {
  const prefix = countSummary.value;
  const separator = prefix ? "，" : "";
  if (props.commentLoading) return `${prefix}${separator}留言数量加载中`;
  if (props.commentError) return `${prefix}${separator}留言数量加载失败，当前显示上次已知的 ${props.commentCount} 条`;
  return `${prefix}${separator}${props.commentCount} 条留言`;
});

function scheduleFit() {
  const sequence = ++fitSequence;
  fontSize.value = DIRECTORY_STATS_MAX_FONT_SIZE;
  nextTick(() => {
    if (sequence !== fitSequence || !element.value) return;
    if (fitFrame !== null) window.cancelAnimationFrame(fitFrame);
    fitFrame = window.requestAnimationFrame(() => {
      fitFrame = null;
      if (sequence !== fitSequence || !element.value) return;
      fontSize.value = fitRequirementMapStatsFontSize(
        element.value.scrollWidth,
        element.value.clientWidth,
        DIRECTORY_STATS_MAX_FONT_SIZE,
      );
    });
  });
}

watch(
  () => [
    props.proposalCount,
    props.requirementCount,
    props.requirementLabel,
    props.softwareRequirementCount,
    props.requirementCountLoading,
    props.requirementCountError,
    props.commentCount,
    props.commentLoading,
    props.commentError,
    props.showProposals, props.showRequirements, props.showComments,
  ],
  scheduleFit,
  { flush: "post" },
);

onMounted(() => {
  if (typeof ResizeObserver !== "undefined") {
    resizeObserver = new ResizeObserver((entries) => {
      const width = Number(entries[0]?.contentRect?.width) || 0;
      if (Math.abs(width - lastWidth) <= 0.5) return;
      lastWidth = width;
      scheduleFit();
    });
    resizeObserver.observe(element.value);
  }
  scheduleFit();
});

onBeforeUnmount(() => {
  fitSequence += 1;
  resizeObserver?.disconnect();
  if (fitFrame !== null) window.cancelAnimationFrame(fitFrame);
});
</script>

<template>
  <span
    ref="element"
    class="requirement-map-stats"
    role="status"
    :aria-label="accessibleLabel"
    :title="showComments ? statusTitle : accessibleLabel"
    :style="{ '--requirement-map-stats-font-size': `${fontSize}px` }"
  >
    <b v-if="showProposals" class="requirement-map-stats-count requirement-map-proposal-total" :class="{ 'is-zero': Number(proposalCount) === 0 }"><span>{{ proposalCount }}</span> 条提议</b>
    <i v-if="showProposals && showRequirements" aria-hidden="true">·</i>
    <b v-if="showRequirements && !requirementCountLoading && !requirementCountError" class="requirement-map-stats-count" :class="{ 'is-zero': displayedRequirementCount === 0 }"><span>{{ displayedRequirementCount }}</span> 条{{ requirementLabel }}</b>
    <b v-else-if="showRequirements" class="requirement-map-stats-count">{{ requirementCountError ? '需求数量加载失败' : '需求数量加载中' }}</b>
    <i v-if="showComments && (showProposals || showRequirements)" aria-hidden="true">·</i>
    <b
      v-if="showComments"
      class="requirement-map-stats-count requirement-map-comment-total"
      :class="{
        'is-zero': !commentLoading && Number(commentCount) === 0,
        'is-loading': commentLoading,
        'is-error': commentError,
      }"
    >
      <span v-if="commentLoading" class="requirement-map-comment-loading" aria-hidden="true">…</span>
      <span v-else>{{ commentCount }}</span>
      条留言<sup v-if="commentError" aria-hidden="true">!</sup>
    </b>
  </span>
</template>

<style scoped>
.requirement-map-stats { display: flex; width: 100%; min-width: 0; align-items: baseline; gap: .14em; margin-top: 2px; color: #718096; font-size: var(--requirement-map-stats-font-size, 9px); line-height: 12px; white-space: nowrap; }
.requirement-map-stats > span,
.requirement-map-stats > b,
.requirement-map-stats > i { flex: 0 0 auto; }
.requirement-map-stats > i { color: inherit; font-style: normal; }
.requirement-map-stats-count { color: #c7255d; font-weight: 800; }
.requirement-map-proposal-total { color: #15803d; }
.requirement-map-comment-total { color: var(--pd-comment-accent-color); }
.requirement-map-stats-count.is-zero,
.requirement-map-stats-count.is-loading { color: #202938; }
.requirement-map-stats-count > span { color: inherit; font-size: 1.2em; font-variant-numeric: tabular-nums; line-height: 1; }
.requirement-map-stats .requirement-map-stats-count.is-error { color: #c7255d; }
.requirement-map-comment-loading { font-size: 1.2em; line-height: 1; }
.requirement-map-comment-total sup { margin-left: 1px; font-size: .9em; line-height: 1; }
</style>
