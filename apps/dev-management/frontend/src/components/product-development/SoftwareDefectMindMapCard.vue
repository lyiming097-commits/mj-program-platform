<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";

import SoftwareDefectMindMapCardFooter from "./SoftwareDefectMindMapCardFooter.vue";
import {
  expandedRequirementMindMapCardHeight,
  nextRequirementMindMapCardFit,
} from "./requirement-mind-map-card-fit";
import {
  REQUIREMENT_MIND_MAP_METRICS,
  normalizeRequirementMindMapRequirementNodeSize,
} from "./requirement-mind-map-layout";
import { requirementStageToneClass } from "./requirement-stage";

const props = defineProps({
  requirementType: { type: String, required: true },
  priority: { type: String, required: true },
  title: { type: String, required: true },
  stage: { type: String, required: true },
  targetMonth: { type: String, default: "" },
  creator: { type: String, required: true },
  owner: { type: String, required: true },
  ariaLabel: { type: String, required: true },
  sourceLabel: { type: String, default: "" },
  sourcePath: { type: String, default: "" },
  batchMode: { type: Boolean, default: false },
  selected: { type: Boolean, default: false },
  selectionDisabled: { type: Boolean, default: false },
});
const emit = defineEmits(["open", "content-size-change", "toggle-select"]);

const cardElement = ref(null);
const contentElement = ref(null);
const headElement = ref(null);
const titleElement = ref(null);
const fit = ref("normal");
const wrapped = ref(false);
let resizeObserver = null;
let measureFrame = null;
let followupFrame = null;
let lastPublishedSize = "";
let mounted = false;

const contentSignature = computed(() => [
  props.requirementType,
  props.priority,
  props.title,
  props.stage,
  props.targetMonth,
  props.creator,
  props.owner,
  props.sourceLabel,
  props.sourcePath,
].join("\u0000"));

function nodeElement() {
  return cardElement.value?.closest?.(".requirement-map-requirement") || null;
}

function scheduleMeasurement() {
  if (!mounted || typeof window === "undefined" || measureFrame !== null) return;
  measureFrame = window.requestAnimationFrame(measureCard);
}

function publishSize(width, height) {
  const size = normalizeRequirementMindMapRequirementNodeSize({ width, height });
  const signature = `${size.width}:${size.height}`;
  if (signature === lastPublishedSize) return;
  lastPublishedSize = signature;
  emit("content-size-change", size);
  if (typeof window === "undefined") return;
  if (followupFrame !== null) window.cancelAnimationFrame(followupFrame);
  followupFrame = window.requestAnimationFrame(() => {
    followupFrame = null;
    scheduleMeasurement();
  });
}

function requiredContentWidth() {
  return Math.max(
    headElement.value?.scrollWidth || 0,
    titleElement.value?.scrollWidth || 0,
    contentElement.value?.querySelector?.(".software-defect-map-details")?.scrollWidth || 0,
  );
}

function measureCard() {
  measureFrame = null;
  const node = nodeElement();
  const content = contentElement.value;
  if (!node || !content) return;

  const currentHeight = node.offsetHeight || REQUIREMENT_MIND_MAP_METRICS.requirementHeight;
  const availableWidth = content.clientWidth;
  const requiredWidth = requiredContentWidth();
  const overflowsHorizontally = requiredWidth > availableWidth + 0.5
    || (props.sourceLabel && content.scrollHeight > content.clientHeight + 0.5);

  if (!wrapped.value && overflowsHorizontally) {
    const nextFit = nextRequirementMindMapCardFit(fit.value);
    if (nextFit) {
      fit.value = nextFit;
      void nextTick(scheduleMeasurement);
      return;
    }

    wrapped.value = true;
    void nextTick(scheduleMeasurement);
    return;
  }

  const nextHeight = wrapped.value
    ? expandedRequirementMindMapCardHeight({
      current: currentHeight,
      available: content.clientHeight,
      required: content.scrollHeight,
      minimum: REQUIREMENT_MIND_MAP_METRICS.requirementHeight,
    })
    : REQUIREMENT_MIND_MAP_METRICS.requirementHeight;
  publishSize(REQUIREMENT_MIND_MAP_METRICS.requirementWidth, nextHeight);
}

function resetMeasurement() {
  fit.value = "normal";
  wrapped.value = false;
  publishSize(
    REQUIREMENT_MIND_MAP_METRICS.requirementWidth,
    REQUIREMENT_MIND_MAP_METRICS.requirementHeight,
  );
  void nextTick(scheduleMeasurement);
}

function activateCard(event) {
  if (props.batchMode) {
    if (!props.selectionDisabled) emit("toggle-select", !props.selected);
    return;
  }
  emit("open", event);
}

function updateSelection(event) {
  emit("toggle-select", Boolean(event?.target?.checked));
}

watch(contentSignature, resetMeasurement);

onMounted(() => {
  mounted = true;
  if (typeof ResizeObserver !== "undefined") {
    resizeObserver = new ResizeObserver(scheduleMeasurement);
    resizeObserver.observe(contentElement.value);
  }
  resetMeasurement();
  if (document.fonts?.ready) document.fonts.ready.then(() => mounted && resetMeasurement()).catch(() => {});
});

onBeforeUnmount(() => {
  mounted = false;
  resizeObserver?.disconnect();
  if (measureFrame !== null) window.cancelAnimationFrame(measureFrame);
  if (followupFrame !== null) window.cancelAnimationFrame(followupFrame);
});
</script>

<template>
  <div
    ref="cardElement"
    class="requirement-map-requirement-card-shell"
    :class="{
      'is-batch-mode': batchMode,
      'is-selected': selected,
      'is-selection-disabled': selectionDisabled,
    }"
  >
    <label
      v-if="batchMode"
      class="requirement-map-requirement-selection nodrag nopan"
      :title="selectionDisabled ? '当前批量操作不能修改该软件需求' : `选择软件需求：${title}`"
    >
      <input
        type="checkbox"
        :checked="selected"
        :disabled="selectionDisabled"
        :aria-label="`选择软件需求：${title}`"
        @change="updateSelection"
      />
    </label>
    <button
      type="button"
      class="requirement-map-requirement-action"
      :disabled="batchMode && selectionDisabled"
      :aria-label="batchMode ? `${selected ? '取消选择' : '选择'}软件需求：${title}` : ariaLabel"
      :aria-pressed="batchMode ? selected : undefined"
      @click="activateCard"
    >
      <span
        ref="contentElement"
        class="requirement-map-requirement-content"
        :data-fit="fit"
        :data-wrapped="wrapped"
      >
        <span ref="headElement" class="requirement-map-requirement-head">
          <b
            class="requirement-map-requirement-stage"
            :class="requirementStageToneClass(stage)"
            :data-requirement-stage="stage || ''"
            :title="`${sourceLabel ? '原硬件需求' : '软件需求'}阶段：${stage}`"
          >{{ stage }}</b>
          <span class="requirement-map-requirement-head-tags">
            <i class="requirement-map-requirement-type" :title="requirementType">{{ requirementType }}</i>
            <i
              class="requirement-map-requirement-priority"
              :class="priority ? `is-${String(priority).toLowerCase()}` : ''"
              :data-requirement-priority="priority || ''"
              :title="`优先级：${priority}`"
            >{{ priority }}</i>
          </span>
        </span>
        <strong ref="titleElement" :title="title">{{ title }}</strong>
        <span v-if="sourceLabel" class="requirement-map-source" :title="sourcePath">{{ sourceLabel }} · {{ sourcePath }}</span>
        <SoftwareDefectMindMapCardFooter
          :target-month="targetMonth"
          :creator="creator"
          :owner="owner"
          :fit="fit"
          :wrapped="wrapped"
        />
      </span>
    </button>
  </div>
</template>

<style scoped>
.requirement-map-source { flex-shrink: 0; color: var(--mj-text-muted, #64748b); font-size: 12px; line-height: 18px; overflow-wrap: anywhere; }
.requirement-map-requirement-card-shell { position: relative; width: 100%; height: 100%; }
.requirement-map-requirement-card-shell.is-selected { box-shadow: inset 0 0 0 2px #2563eb; }
.requirement-map-requirement-action { display: flex; width: 100%; height: 100%; flex-direction: column; justify-content: flex-start; border: 0; background: #fff; padding: 7px 11px; color: inherit; text-align: left; cursor: pointer; }
.requirement-map-requirement-action:hover { background: #f7f9ff; }
.requirement-map-requirement-action:focus-visible { outline: 2px solid #002fa7; outline-offset: -2px; }
.requirement-map-requirement-action:disabled { cursor: not-allowed; opacity: .62; }
.requirement-map-requirement-card-shell.is-batch-mode .requirement-map-requirement-action { padding-left: 38px; }
.requirement-map-requirement-selection { position: absolute; z-index: 2; top: 2px; left: 2px; display: inline-flex; width: 30px; height: 30px; align-items: center; justify-content: center; background: transparent; cursor: pointer; }
.is-selection-disabled .requirement-map-requirement-selection { cursor: not-allowed; opacity: .55; }
.requirement-map-requirement-selection input { width: 18px; height: 18px; margin: 0; accent-color: #246bfe; cursor: inherit; }
.requirement-map-requirement-content {
  display: flex;
  width: 100%;
  height: 100%;
  min-width: 0;
  flex-direction: column;
  letter-spacing: 0;
}
.requirement-map-requirement-head { display: flex; width: 100%; min-width: 0; align-items: center; justify-content: space-between; gap: 8px; }
.requirement-map-requirement-head b { flex: 0 0 auto; font-size: 9px; font-weight: 700; white-space: nowrap; }
.requirement-map-requirement-stage { display: inline-flex; width: fit-content; min-height: 18px; align-items: center; justify-self: start; border: 1px solid transparent; border-radius: 3px; padding: 0 5px; line-height: 1; white-space: nowrap; }
.requirement-map-requirement-stage.is-review { border-color: var(--pd-requirement-stage-border, #fde68a); background: var(--pd-requirement-stage-background, #fffbeb); color: var(--pd-requirement-stage-text, #b45309); }
.requirement-map-requirement-stage.is-scheduled { border-color: var(--pd-requirement-stage-border, #bfdbfe); background: var(--pd-requirement-stage-background, #eff6ff); color: var(--pd-requirement-stage-text, #2563eb); }
.requirement-map-requirement-stage.is-progress { border-color: var(--pd-requirement-stage-border, #bbf7d0); background: var(--pd-requirement-stage-background, #f0fdf4); color: var(--pd-requirement-stage-text, #15803d); }
.requirement-map-requirement-stage.is-paused { border-color: var(--pd-requirement-stage-border, #fecaca); background: var(--pd-requirement-stage-background, #fef2f2); color: var(--pd-requirement-stage-text, #b91c1c); }
.requirement-map-requirement-stage.is-done { border-color: var(--pd-requirement-stage-border, #bbf7d0); background: var(--pd-requirement-stage-background, #f0fdf4); color: var(--pd-requirement-stage-text, #15803d); }
.requirement-map-requirement-stage.is-cleared { border-color: var(--pd-requirement-stage-border, #cbd5e1); background: var(--pd-requirement-stage-background, #f8fafc); color: var(--pd-requirement-stage-text, #64748b); }
.requirement-map-requirement-head-tags { display: flex; min-width: max-content; flex: 0 0 auto; align-items: center; justify-content: flex-end; gap: 4px; }
.requirement-map-requirement-head-tags i { display: inline-flex; min-width: 25px; min-height: 18px; align-items: center; justify-content: center; border-radius: 3px; padding: 0 5px; font-size: 9px; font-style: normal; font-weight: 800; white-space: nowrap; }
.requirement-map-requirement-type { background: #eaf1ff; color: #315b91; }
.requirement-map-requirement-priority { background: var(--pd-requirement-priority-background, #eef0f3); color: var(--pd-requirement-priority-text, #566273); }
.requirement-map-requirement-priority.is-p0 { background: var(--pd-requirement-priority-background, #fce7ef); color: var(--pd-requirement-priority-text, #c7255d); }
.requirement-map-requirement-priority.is-p1 { background: var(--pd-requirement-priority-background, #fff0dc); color: var(--pd-requirement-priority-text, #a95f0c); }
.requirement-map-requirement-priority.is-p2 { background: var(--pd-requirement-priority-background, #e9f0ff); color: var(--pd-requirement-priority-text, #1f57c9); }
.requirement-map-requirement-content > strong { margin-top: 5px; color: #202938; font-size: 12px; font-weight: 750; line-height: 16px; white-space: nowrap; }
.requirement-map-requirement-content[data-fit="compact"] .requirement-map-requirement-head b,
.requirement-map-requirement-content[data-fit="compact"] .requirement-map-requirement-head-tags i { font-size: 8.5px; }
.requirement-map-requirement-content[data-fit="compact"] > strong { font-size: 11px; line-height: 15px; }
.requirement-map-requirement-content[data-fit="dense"] .requirement-map-requirement-head b,
.requirement-map-requirement-content[data-fit="dense"] .requirement-map-requirement-head-tags i { font-size: 8px; }
.requirement-map-requirement-content[data-fit="dense"] > strong { font-size: 10px; line-height: 14px; }
.requirement-map-requirement-content[data-wrapped="true"] .requirement-map-requirement-head {
  display: grid;
  grid-template-columns: max-content minmax(0, 1fr);
  align-items: start;
}
.requirement-map-requirement-content[data-wrapped="true"] .requirement-map-requirement-head-tags i,
.requirement-map-requirement-content[data-wrapped="true"] > strong {
  white-space: normal;
  overflow-wrap: anywhere;
  word-break: break-word;
}
.requirement-map-requirement-content[data-wrapped="true"] .requirement-map-requirement-head-tags {
  min-width: 0;
  flex-wrap: wrap;
}
</style>
