<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { Eye, ZoomIn, ZoomOut, Maximize2, Minimize2, LocateFixed, Scan, ChevronDown, ChevronUp } from '@lucide/vue';
import type { Proposal, Version } from './contracts';
import { kinds, statuses, time } from './contracts';
import { canPreviewProposal, graphMetrics, layoutGraph, previewState, spatialNeighbor } from './graph-layout';
import type { GraphEdge, GraphNode } from './graph-layout';
import type { GraphSession } from './graph-session';

const props = defineProps<{ versions: Version[]; proposals: Proposal[]; session: GraphSession; suspended?: boolean; active?: boolean }>();
const emit = defineEmits<{ version: [Version]; proposal: [Proposal]; 'preview-version': [Version]; 'preview-proposal': [Proposal] }>();
const root = ref<HTMLElement | null>(null), scroller = ref<HTMLElement | null>(null);
const fullscreen = ref(false), error = ref(''), opening = ref(false);
const blocked = computed(() => props.suspended || props.active === false || opening.value);
const graph = computed(() => layoutGraph(props.versions, props.proposals, props.session));
const nodesByKey = computed(() => new Map(graph.value.nodes.map(node => [node.key, node])));
const historyLabel = computed(() => [graph.value.hiddenVersions ? `${graph.value.hiddenVersions} 个历史版本` : "", graph.value.hiddenProposals ? `${graph.value.hiddenProposals} 个历史方案` : ""].filter(Boolean).join("、"));
const selectedKey = computed(() => props.session.selectedProposalId ? `p:${props.session.selectedProposalId}` : `v:${props.session.selectedVersionId}`);
const relatedKeys = computed(() => {
  const result = new Set([selectedKey.value]);
  for (const edge of graph.value.edges) if (edge.from === selectedKey.value || edge.to === selectedKey.value) { result.add(edge.from); result.add(edge.to); }
  return result;
});
const selectedMissing = computed(() => !!(props.session.selectedProposalId || props.session.selectedVersionId) &&
  !(props.session.selectedProposalId ? props.proposals.some(p => p.id === props.session.selectedProposalId) : props.versions.some(v => v.id === props.session.selectedVersionId)));
const filteredEmpty = computed(() => (props.session.kind !== 'all' || props.session.status !== 'all') && graph.value.matchingProposals === 0);
const point = (node: GraphNode) => ({ x: node.x + graphMetrics.width / 2, y: node.y + graphMetrics.height / 2 });
function edgePath(edge: GraphEdge) {
  const a = nodesByKey.value.get(edge.from)!, b = nodesByKey.value.get(edge.to)!;
  if (a.y !== b.y && Math.abs(a.x - b.x) < graphMetrics.width) {
    const from = { x: point(a).x, y: a.y < b.y ? a.y + graphMetrics.height : a.y };
    const to = { x: point(b).x, y: a.y < b.y ? b.y : b.y + graphMetrics.height };
    const middle = (from.y + to.y) / 2;
    return `M ${from.x} ${from.y} C ${from.x} ${middle}, ${to.x} ${middle}, ${to.x} ${to.y}`;
  }
  const leftToRight = a.x < b.x;
  const from = { x: a.x + (leftToRight ? graphMetrics.width : 0), y: point(a).y };
  const to = { x: b.x + (leftToRight ? 0 : graphMetrics.width), y: point(b).y };
  const middle = (from.x + to.x) / 2;
  return `M ${from.x} ${from.y} C ${middle} ${from.y}, ${middle} ${to.y}, ${to.x} ${to.y}`;
}
function rememberScroll() {
  if (!scroller.value?.clientWidth) return;
  props.session.left = scroller.value.scrollLeft; props.session.top = scroller.value.scrollTop;
}
async function restoreScroll() { await nextTick(); if (scroller.value) { scroller.value.scrollLeft = props.session.left; scroller.value.scrollTop = props.session.top; } }
function saveSelection(node: GraphNode) {
  props.session.selectedProposalId = node.proposal?.id || '';
  if (node.version) props.session.selectedVersionId = node.version.id;
}
async function exitFullscreen() { if (document.fullscreenElement === root.value) await document.exitFullscreen(); }
function contextInactive() { return props.suspended || props.active === false || disposed; }
async function activate(node: GraphNode, preview = false, trigger?: EventTarget | null) {
  if (blocked.value || node.unavailable) return;
  if (preview && (node.proposal ? !canPreviewProposal(node.proposal) : !node.version?.attachments.length)) return;
  opening.value = true; error.value = '';
  try {
    await exitFullscreen();
    if (contextInactive()) return;
    const current = nodesByKey.value.get(node.key);
    if (!current) { error.value = "记录已删除或无法访问，请重新选择。"; return; }
    if (preview && current.proposal && !canPreviewProposal(current.proposal)) { error.value = "方案预览已失效，请重新生成。"; return; }
    node = current;
    opening.value = false;
    await nextTick();
    if (contextInactive()) return;
    if (trigger instanceof HTMLElement && trigger.isConnected) trigger.focus({ preventScroll: true });
    saveSelection(node);
    if (node.version) { if (preview) emit('preview-version', node.version); else emit('version', node.version); }
    if (node.proposal) { if (preview) emit('preview-proposal', node.proposal); else emit('proposal', node.proposal); }
  } catch { error.value = '无法退出全屏，请先按 Esc 后重试。'; }
  finally { opening.value = false; }
}
async function toggleFullscreen() {
  error.value = '';
  try {
    if (fullscreen.value) await exitFullscreen();
    else if (!document.fullscreenEnabled || !root.value?.requestFullscreen) error.value = '当前浏览器或页面不支持全屏，仍可缩放和滚动浏览。';
    else await root.value.requestFullscreen();
  } catch { error.value = '浏览器未允许进入全屏，仍可缩放和滚动浏览。'; }
}
function fullscreenChanged() { fullscreen.value = document.fullscreenElement === root.value; }
async function zoomTo(value: number) {
  const el = scroller.value;
  if (!el) return;
  const center = { x: (el.scrollLeft + el.clientWidth / 2) / props.session.zoom, y: (el.scrollTop + el.clientHeight / 2) / props.session.zoom };
  props.session.zoom = Math.max(.25, Math.min(2, Math.round(value * 100) / 100));
  await nextTick();
  el.scrollLeft = center.x * props.session.zoom - el.clientWidth / 2;
  el.scrollTop = center.y * props.session.zoom - el.clientHeight / 2;
  rememberScroll();
}
async function fit() {
  const el = scroller.value; if (!el) return;
  props.session.zoom = Math.max(.25, Math.min(2, (el.clientWidth - 24) / graph.value.width, (el.clientHeight - 24) / graph.value.height));
  props.session.left = props.session.top = 0; await restoreScroll();
}
async function latest() {
  const node = graph.value.nodes.find(n => n.version?.id === graph.value.latestId);
  if (!node) return;
  const el = scroller.value; if (!el) return;
  el.scrollLeft = point(node).x * props.session.zoom - el.clientWidth / 2;
  el.scrollTop = 0; rememberScroll();
}
let drag: { x: number; y: number; left: number; top: number; moved: boolean } | null = null;
let suppressClick = false, clickTimer: ReturnType<typeof setTimeout> | undefined;
function down(event: PointerEvent) {
  if (event.button !== 0 || (event.target as Element).closest('button,input,select,a') || !scroller.value) return;
  drag = { x: event.clientX, y: event.clientY, left: scroller.value.scrollLeft, top: scroller.value.scrollTop, moved: false };
  scroller.value.setPointerCapture(event.pointerId);
}
function move(event: PointerEvent) {
  if (!drag || !scroller.value) return;
  if (Math.hypot(event.clientX - drag.x, event.clientY - drag.y) > 4) drag.moved = true;
  if (drag.moved) { scroller.value.scrollLeft = drag.left - (event.clientX - drag.x); scroller.value.scrollTop = drag.top - (event.clientY - drag.y); }
}
function up() {
  suppressClick = !!drag?.moved; drag = null;
  clearTimeout(clickTimer); clickTimer = setTimeout(() => { suppressClick = false; }, 0);
}
function preventDragClick(event: MouseEvent) { if (suppressClick) { event.preventDefault(); event.stopImmediatePropagation(); } }
function keyboard(event: KeyboardEvent, node: GraphNode) {
  if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home', 'End'].includes(event.key)) return;
  event.preventDefault();
  const next = spatialNeighbor(graph.value.nodes, node.key, event.key);
  if (!next) return;
  const button = Array.from(root.value?.querySelectorAll<HTMLButtonElement>('[data-graph-node]') || []).find(b => b.dataset.graphNode === next.key);
  button?.focus({ preventScroll: true }); button?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
}
defineExpose({ exitFullscreen });
let disposed = false;
watch(graph, async (value, old) => {
  const el = scroller.value;
  if (!el || !props.session.initialized || !old) return;
  const focused = document.activeElement instanceof HTMLElement ? document.activeElement.closest<HTMLElement>('[data-node-key]')?.dataset.nodeKey : undefined;
  const anchor = old.nodes.find(n => n.key === focused) || old.nodes.find(n =>
    n.x * props.session.zoom + graphMetrics.width * props.session.zoom > el.scrollLeft && n.y * props.session.zoom >= el.scrollTop);
  const replacement = value.nodes.find(n => n.key === anchor?.key);
  if (!anchor || !replacement) return;
  const left = el.scrollLeft + (replacement.x - anchor.x) * props.session.zoom;
  const top = el.scrollTop + (replacement.y - anchor.y) * props.session.zoom;
  await nextTick(); if (disposed || !scroller.value) return;
  scroller.value.scrollLeft = left; scroller.value.scrollTop = top; rememberScroll();
}, { flush: 'pre' });
watch(() => props.active, async active => {
  if (active === false) { rememberScroll(); await exitFullscreen().catch(() => {}); }
  else { await restoreScroll(); if (!props.session.initialized && scroller.value?.clientWidth) { props.session.initialized = true; await latest(); } }
});
onMounted(async () => {
  document.addEventListener('fullscreenchange', fullscreenChanged);
  await restoreScroll();
  if (!props.session.initialized && scroller.value?.clientWidth) { props.session.initialized = true; await latest(); }
});
onBeforeUnmount(() => { disposed = true; rememberScroll(); clearTimeout(clickTimer); document.removeEventListener('fullscreenchange', fullscreenChanged); void exitFullscreen().catch(() => {}); });
</script>

<template>
  <section ref="root" class="iw-card iw-graph" :inert="suspended || active === false || undefined" aria-label="版本路线图">
    <header class="iw-card-heading graph-heading">
      <div><h3>版本路线图</h3><p>正式版本与修改方案的演进关系</p></div>
      <div class="graph-tools">
        <div class="graph-segment" aria-label="路线图视图">
          <button type="button" :aria-pressed="session.mode === 'graph'" @click="session.mode = 'graph'">分支图</button>
          <button type="button" :aria-pressed="session.mode === 'timeline'" @click="session.mode = 'timeline'">时间线</button>
        </div>
        <select v-model="session.kind" aria-label="筛选方案类型"><option value="all">全部类型</option><option v-for="(label, kind) in kinds" :key="kind" :value="kind">{{ label }}</option></select>
        <select v-model="session.status" aria-label="路线图方案状态"><option value="all">未归档状态</option><option v-for="(label, status) in statuses" :key="status" :value="status">{{ label }}</option></select>
        <slot name="actions" />
      </div>
    </header>
    <div class="graph-toolbar" aria-label="路线图画布控制">
      <button type="button" :disabled="session.zoom <= .25" aria-label="缩小路线图" @click="zoomTo(session.zoom - .1)"><ZoomOut :size="16" /></button>
      <output aria-label="路线图缩放比例">{{ Math.round(session.zoom * 100) }}%</output>
      <button type="button" :disabled="session.zoom >= 2" aria-label="放大路线图" @click="zoomTo(session.zoom + .1)"><ZoomIn :size="16" /></button>
      <button type="button" @click="fit"><Scan :size="15" />适应画布</button>
      <button type="button" :disabled="!graph.latestId" @click="latest"><LocateFixed :size="15" />定位最新版本</button>
      <button v-if="historyLabel || session.expanded" type="button" :aria-expanded="session.expanded" @click="session.expanded = !session.expanded"><component :is="session.expanded ? ChevronUp : ChevronDown" :size="15" />{{ session.expanded ? '折叠历史' : `展开 ${historyLabel}` }}</button>
      <button type="button" class="graph-fullscreen" :aria-pressed="fullscreen" @click="toggleFullscreen"><component :is="fullscreen ? Minimize2 : Maximize2" :size="15" />{{ fullscreen ? '退出全屏' : '全屏' }}</button>
    </div>
    <p v-if="error" class="graph-message" role="alert">{{ error }}</p>
    <p v-if="selectedMissing" class="graph-message" role="status">选中记录已删除或无法访问，请重新选择。</p>
    <p v-if="filteredEmpty" class="graph-message" role="status">没有符合筛选条件的修改方案。</p>
    <div ref="scroller" class="iw-graph-scroll" tabindex="0" aria-label="版本路线图，可横纵滚动或拖动" @scroll.passive="rememberScroll" @pointerdown="down" @pointermove="move" @pointerup="up" @pointercancel="up" @click.capture="preventDragClick">
      <div v-if="!versions.length && !proposals.length" class="graph-empty">
        <p>发布首个正式版本后，即可建立版本路线。</p>
        <slot v-if="!fullscreen" name="first-version-actions" />
      </div>
      <div v-else :style="{ width: `${graph.width * session.zoom}px`, height: `${graph.height * session.zoom}px` }" class="graph-size">
        <div class="graph-canvas" :style="{ width: `${graph.width}px`, height: `${graph.height}px`, transform: `scale(${session.zoom})` }">
          <svg :width="graph.width" :height="graph.height" aria-hidden="true" class="graph-lines">
            <g v-for="edge in graph.edges" :key="edge.key">
              <path :d="edgePath(edge)" :class="['graph-edge', edge.kind, { related: edge.from === selectedKey || edge.to === selectedKey, missing: edge.missing, folded: edge.hidden }]" />
              <text v-if="edge.hidden" :x="(nodesByKey.get(edge.from)!.x + nodesByKey.get(edge.to)!.x + graphMetrics.width) / 2" :y="graphMetrics.top + graphMetrics.height / 2 - 12" text-anchor="middle" class="graph-gap">已折叠 {{ edge.hidden }} 个历史版本</text>
            </g>
          </svg>
          <article v-for="node in graph.nodes" :key="node.key" :data-node-key="node.key" :class="['graph-node', node.proposal?.kind || 'stable', { selected: selectedKey === node.key, connected: relatedKeys.has(node.key), unavailable: node.unavailable }]" :style="{ left: `${node.x}px`, top: `${node.y}px`, width: `${graphMetrics.width}px`, height: `${graphMetrics.height}px` }">
            <template v-if="node.unavailable"><strong>{{ node.unavailable }}</strong><span>关联版本不可用</span></template>
            <template v-else>
              <button type="button" class="graph-node-main" :data-graph-node="node.key" :aria-pressed="selectedKey === node.key" :aria-label="node.version ? `查看 ${node.version.label} 版本信息` : `查看方案 ${node.proposal!.name}`" :disabled="blocked" @click="activate(node, false, $event.currentTarget)" @keydown="keyboard($event, node)">
                <span class="graph-node-title" :title="node.version?.label || node.proposal?.name">{{ node.version?.label || node.proposal?.name }}</span>
                <span class="graph-node-meta"><template v-if="node.version">{{ node.version.id === graph.latestId ? '最新正式版' : '正式版本' }}</template><template v-else-if="node.proposal"><span>{{ kinds[node.proposal.kind] }}</span><span>{{ statuses[node.proposal.status] }}</span></template></span>
                <span v-if="session.mode === 'timeline'" class="graph-node-date">{{ node.date ? time(node.date) : '创建时间未提供' }}</span>
              </button>
              <div class="graph-node-footer">
                <span v-if="node.proposal" :title="node.proposal.latestPreview?.error" :class="{ 'preview-failed': ['预览失败', '预览已失效', '预览附件不可用'].includes(previewState(node.proposal)) }">{{ previewState(node.proposal) }}</span>
                <span v-else>{{ node.version!.attachments.length ? `${node.version!.attachments.length} 个原型附件` : '暂无原型附件' }}</span>
                <button type="button" :aria-label="node.version ? `预览 ${node.version.label}` : `预览方案 ${node.proposal!.name}`" :disabled="blocked || (node.proposal ? !canPreviewProposal(node.proposal) : !node.version?.attachments.length)" @click="activate(node, true, $event.currentTarget)"><Eye :size="14" />预览</button>
              </div>
            </template>
          </article>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.iw-graph { --graph-space: var(--mj-space, 12px); --graph-border: var(--mj-border, #e2e8f0); --graph-muted: var(--mj-muted, #64748b); --graph-blue: var(--mj-primary, #2563eb); --graph-surface: var(--mj-surface, #fff); --graph-green: var(--mj-success, #047857); --graph-purple: #8b5cb5; --graph-orange: var(--mj-warning, #b45309); background: var(--graph-surface); color: var(--mj-text, #0f172a); }
.graph-heading { display: flex; flex-wrap: wrap; align-items: center; gap: var(--graph-space); }
.graph-heading h3, .graph-heading p { margin: 0; }
.graph-heading p { color: var(--graph-muted); font-size: 12px; margin-top: 4px; }
.graph-tools, .graph-toolbar, .graph-segment { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; }
.graph-tools { margin-inline-start: auto; }
.graph-tools select, .graph-toolbar button, .graph-segment button { font: inherit; font-size: 12px; color: inherit; background: var(--graph-surface); border: 1px solid var(--graph-border); border-radius: 6px; padding: 6px 8px; min-height: 32px; }
.graph-tools select { max-width: 132px; }
.graph-toolbar { padding: 8px var(--graph-space); border-bottom: 1px solid var(--graph-border); background: var(--mj-surface-subtle, #f8fafc); }
.graph-toolbar button { display: inline-flex; align-items: center; justify-content: center; gap: 4px; cursor: pointer; }
.graph-toolbar output { font-size: 12px; min-width: 36px; text-align: center; font-variant-numeric: tabular-nums; }
.graph-toolbar .graph-fullscreen { margin-inline-start: auto; }
.graph-segment { gap: 0; }
.graph-segment [aria-pressed='true'] { color: var(--graph-blue); background: var(--mj-selected-bg, #eff6ff); }
button:disabled { opacity: .5; cursor: not-allowed; }
button:focus-visible, select:focus-visible, .iw-graph-scroll:focus-visible { outline: 2px solid var(--graph-blue); outline-offset: 2px; }
.iw-graph-scroll { position: relative; overflow: auto; height: clamp(320px, 48vh, 520px); cursor: grab; touch-action: pan-y; overscroll-behavior: contain; }
.graph-size { position: relative; overflow: clip; }
.graph-canvas { position: absolute; left: 0; top: 0; transform-origin: 0 0; background-image: radial-gradient(var(--graph-border) .7px, transparent .7px); background-size: 24px 24px; }
.graph-lines { position: absolute; inset: 0; max-width: none; pointer-events: none; }
.graph-edge { fill: none; stroke: var(--graph-muted); stroke-width: 1.5; }
.graph-edge.stable, .graph-edge.merged { stroke: var(--graph-green); }
.graph-edge.design { stroke: var(--graph-purple); }
.graph-edge.experiment { stroke: var(--graph-orange); }
.graph-edge.feature { stroke: var(--graph-blue); }
.graph-edge.merged, .graph-edge.missing, .graph-edge.folded { stroke-dasharray: 5 4; }
.graph-edge.related { stroke-width: 3; }
.graph-gap { fill: var(--graph-muted); font-size: 12px; }
.graph-node { --node-color: var(--graph-green); position: absolute; box-sizing: border-box; border: 1px solid var(--graph-border); border-inline-start: 3px solid var(--node-color); border-radius: 8px; background: var(--graph-surface); display: flex; flex-direction: column; box-shadow: 0 1px 2px #0f172a08; cursor: default; }
.graph-node.feature { --node-color: var(--graph-blue); }
.graph-node.design { --node-color: var(--graph-purple); }
.graph-node.experiment { --node-color: var(--graph-orange); }
.graph-node.connected { border-color: var(--node-color); }
.graph-node.selected { outline: 2px solid var(--graph-blue); outline-offset: 2px; background: var(--mj-selected-bg, #eff6ff); }
.graph-node-main { display: flex; flex: 1; min-height: 0; flex-direction: column; justify-content: center; align-items: stretch; gap: 5px; width: 100%; border: 0; border-radius: 6px 6px 0 0; padding: 8px 10px; font: inherit; color: inherit; text-align: start; background: transparent; cursor: pointer; }
.graph-node-title { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font-size: 13px; font-weight: 600; }
.graph-node-meta { display: flex; align-items: center; gap: 8px; color: var(--node-color); font-size: 12px; }
.graph-node-date { font-size: 12px; color: var(--graph-muted); }
.graph-node-footer { display: flex; justify-content: space-between; align-items: center; gap: 4px; padding: 5px 8px; border-top: 1px solid var(--graph-border); font-size: 12px; color: var(--graph-muted); }
.graph-node-footer button { display: flex; align-items: center; gap: 4px; border: 0; border-radius: 4px; background: transparent; padding: 4px; color: var(--graph-blue); font: inherit; cursor: pointer; }
.graph-node-footer .preview-failed { color: var(--mj-danger, #dc2626); }
.graph-node.unavailable { justify-content: center; padding: var(--graph-space); gap: 8px; color: var(--graph-muted); font-size: 12px; border-style: dashed; }
.graph-message { margin: 0; padding: 8px var(--graph-space); color: var(--graph-muted); font-size: 12px; border-bottom: 1px solid var(--graph-border); }
.graph-message[role='alert'] { color: var(--mj-danger, #dc2626); }
.graph-empty { padding: 36px var(--graph-space); text-align: center; color: var(--graph-muted); font-size: 13px; }
.graph-empty p { margin: 0; }
.iw-graph:fullscreen { border-radius: 0; border: 0; display: flex; flex-direction: column; width: 100%; height: 100%; }
.iw-graph:fullscreen .iw-graph-scroll { flex: 1; min-height: 0; height: auto; }
</style>
