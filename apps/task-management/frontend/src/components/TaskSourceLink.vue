<script setup>
import { computed, inject, nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { taskSourceDisplayLabel, taskSourceNavigationKey, taskSourceTaskId } from "@/taskSource";
import { taskSourcePathKey } from "@/taskSourcePath";
import { showTaskTooltip } from "@/taskTooltipLayer";

defineOptions({ inheritAttrs: false });
const props = defineProps({ node: { type: Object, required: true }, label: { type: String, required: true } });
const navigation = inject(taskSourceNavigationKey, null);
const loadPath = inject(taskSourcePathKey, null);
const taskId = computed(() => taskSourceTaskId(props.node));
const displayLabel = computed(() => taskSourceDisplayLabel(props.label));
const viewName = computed(() => {
  const task = props.node.task || props.node;
  const sourceKey = task.source?.key || "";
  const customView = sourceKey.startsWith("view:") && sourceKey !== "view:personal"
    || task.sourceViewId && !["personal", "todo_timeline", "memo"].includes(task.sourceViewKey);
  return customView ? props.label.replace(/^我的-/, "") : props.label;
});
const clickable = computed(() => Boolean(navigation && taskId.value));
const busy = computed(() => navigation?.busy.value === taskId.value);
const tooltipId = `task-source-path-${useId()}`;
const tooltip = ref(null), visible = ref(false), message = ref("");
const pathSegments = ref([]), labelWidth = ref(0);
const pathRows = computed(() => {
  const rows = [];
  for (const segment of pathSegments.value) {
    if (segment.type === "text" && rows.at(-1)?.type === "text") rows.at(-1).segments.push(segment);
    else rows.push({ type: segment.type, segments: [segment] });
  }
  return rows;
});
const portalTarget = ref("body"), position = ref({ left: "0px", top: "0px" });
const margin = 8, pointerGap = 14;
let timer = null, frame = null, request = 0, point = { x: 0, y: 0 };

function positionTooltip() {
  showTaskTooltip(tooltip.value);
  const box = tooltip.value?.getBoundingClientRect();
  if (!box) return;
  const left = Math.max(margin, Math.min(point.x + pointerGap, window.innerWidth - box.width - margin));
  const below = point.y + pointerGap;
  const top = Math.max(margin, below + box.height <= window.innerHeight - margin
    ? below : point.y - pointerGap - box.height);
  position.value = { left: `${left}px`, top: `${top}px` };
}
function move(event) {
  if (event.pointerType === "touch") return;
  point = { x: event.clientX, y: event.clientY };
  if (visible.value && frame === null) frame = requestAnimationFrame(() => { frame = null; positionTooltip(); });
}
function hide() {
  request++;
  clearTimeout(timer); timer = null;
  if (frame !== null) cancelAnimationFrame(frame);
  frame = null;
  visible.value = false;
}
function show(event) {
  if (event.pointerType === "touch" || !taskId.value) return;
  hide();
  portalTarget.value = event.currentTarget.closest('dialog[open], [role="dialog"][aria-modal="true"]') || "body";
  if (event.type === "focus") {
    const box = event.currentTarget.getBoundingClientRect();
    point = { x: box.left, y: box.bottom };
  } else move(event);
  const token = request;
  timer = setTimeout(async () => {
    pathSegments.value = [];
    labelWidth.value = 0;
    message.value = "正在读取来源路径…";
    visible.value = true;
    await nextTick();
    positionTooltip();
    try {
      const path = loadPath ? await loadPath(props.node) : [];
      if (token !== request) return;
      pathSegments.value = path;
      message.value = path.length ? "" : "暂无可查看的来源路径";
    } catch {
      if (token !== request) return;
      message.value = "来源路径暂不可用，请移开后重试";
    }
    await nextTick();
    if (token !== request) return;
    // A label stays in one piece. Widen the usual tooltip for a long label,
    // up to the viewport boundary, without widening it for long task titles.
    const element = tooltip.value;
    const labels = [...(element?.querySelectorAll(".task-source-path-label") || [])];
    if (labels.length) {
      const style = getComputedStyle(element);
      const inset = parseFloat(style.paddingLeft) + parseFloat(style.paddingRight)
        + parseFloat(style.borderLeftWidth) + parseFloat(style.borderRightWidth);
      const widths = labels.map(label => {
        const range = document.createRange();
        range.selectNodeContents(label);
        return range.getBoundingClientRect().width;
      });
      labelWidth.value = Math.ceil(Math.max(...widths) + inset);
      await nextTick();
    }
    if (token === request) positionTooltip();
  }, 180);
}
function escape(event) { if (event.key === "Escape") hide(); }
function removeListeners() {
  window.removeEventListener("keydown", escape, true);
  window.removeEventListener("scroll", hide, true);
  window.removeEventListener("resize", hide);
}
watch(visible, value => {
  removeListeners();
  if (value) {
    window.addEventListener("keydown", escape, true);
    window.addEventListener("scroll", hide, true);
    window.addEventListener("resize", hide);
  }
}, { flush: "sync" });
watch(() => [props.node, props.label], hide);
onBeforeUnmount(() => { hide(); removeListeners(); });
</script>

<template>
  <button v-if="clickable" v-bind="$attrs" type="button" class="task-source-link" :aria-label="`来源：${label}`"
    :aria-description="busy ? '正在定位来源' : '并列打开来源视图并定位任务'"
    :aria-describedby="visible ? tooltipId : undefined"
    :aria-busy="busy" :disabled="Boolean(navigation.busy.value)"
    @pointerenter="show" @pointermove="move" @pointerleave="hide" @focus="show" @blur="hide"
    @pointerdown.stop.prevent="hide" @click.stop="hide(); navigation.open(node)" @dblclick.stop @keydown.stop @keyup.stop @contextmenu.stop.prevent>
    来源：{{ displayLabel }}
  </button>
  <span v-else v-bind="$attrs" :aria-label="`来源：${label}`" :tabindex="taskId ? 0 : undefined"
    :aria-describedby="visible ? tooltipId : undefined"
    @pointerenter="show" @pointermove="move" @pointerleave="hide" @focus="show" @blur="hide">来源：{{ displayLabel }}</span>
  <Teleport :to="portalTarget">
    <div v-if="visible" :id="tooltipId" ref="tooltip" role="tooltip" class="task-source-path-tooltip"
      :style="{ ...position, '--task-source-label-width': `${labelWidth}px` }">
      <div class="task-source-view-name">【{{ viewName }}】</div>
      <template v-if="pathRows.length">
        <div v-for="(row, index) in pathRows" :key="index" class="task-source-path-row"
          :class="row.type === 'task' ? 'task-source-path-task' : 'task-source-path-labels'">
          <template v-if="row.type === 'task'">
            <span class="task-source-path-marker">&gt;&gt;</span>
            <span class="task-source-path-title">{{ row.segments[0].text }}</span>
          </template>
          <template v-else>
            <span v-for="(segment, segmentIndex) in row.segments" :key="segmentIndex"
              class="task-source-path-label">&gt; {{ segment.text }}</span>
          </template>
        </div>
      </template>
      <template v-else>{{ message }}</template>
    </div>
  </Teleport>
</template>

<style scoped>
.task-source-link { padding: 0; border: 0; border-radius: 0; background: transparent; color: inherit; font: inherit; cursor: pointer; }
.task-source-link:hover:not(:disabled), .task-source-link:focus-visible { color: var(--task-accent, var(--mvp-accent)); text-decoration: underline; }
.task-source-link:focus-visible { outline: 1px solid currentColor; outline-offset: 2px; }
.task-source-link:disabled { cursor: progress; }
.task-source-path-tooltip {
  --task-source-tooltip-layer: 240;
  --task-source-path-gap: .4em;
  position: fixed; z-index: var(--task-source-tooltip-layer); pointer-events: none;
  right: auto; bottom: auto; margin: 0;
  box-sizing: border-box;
  width: max-content; max-width: min(480px, calc(100vw - 16px)); max-height: calc(100vh - 16px);
  min-width: min(var(--task-source-label-width, 0px), calc(100vw - 16px));
  overflow: hidden; white-space: normal;
  padding: 8px 10px; border: 1px solid var(--task-border); border-radius: 8px;
  background: var(--task-surface, #fff); color: var(--task-body); box-shadow: 0 4px 16px #0f172a26;
  font-family: inherit; font-size: 12px; line-height: 1.6; font-weight: 400; text-align: left;
}
.task-source-path-tooltip::backdrop { display: none; }
.task-source-view-name { overflow-wrap: anywhere; }
.task-source-path-labels { display: flex; flex-wrap: wrap; column-gap: var(--task-source-path-gap); }
.task-source-path-label { flex: 0 0 auto; max-width: 100%; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.task-source-path-task { display: grid; grid-template-columns: max-content minmax(0, 1fr); column-gap: var(--task-source-path-gap); }
.task-source-path-marker { white-space: nowrap; }
.task-source-path-title { min-width: 0; overflow-wrap: anywhere; }
</style>
