<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, useId, watch } from 'vue';
import { Pencil, MoveUpRight, Square, Type, Undo2, Redo2, Trash2, X } from '@lucide/vue';
import { useModalFocus } from '../composables/useModalFocus.js';
import { backdropDismiss as vBackdropDismiss } from '@platform-ui/backdrop-dismiss.js';
import { clampRegion, drawAnnotations } from '../ui/capture-canvas.js';

const props = defineProps({ request: { type: Object, required: true } });
const emit = defineEmits(['complete', 'dirty-change', 'saving-change']);
const id = useId(), panel = ref(null), confirmPanel = ref(null), cancelButton = ref(null), continueButton = ref(null);
const stage = ref(null), surface = ref(null), output = ref(null), open = ref(false), confirmOpen = ref(false);
const selecting = computed(() => props.request.kind === 'select');
const source = props.request.canvas;
const region = ref(props.request.defaultRegion || { x: 0, y: 0, width: source.width, height: source.height });
const selectionConfirmed = ref(!!props.request.defaultRegion), reselect = ref(!props.request.defaultRegion);
const fitted = ref({ width: 1, height: 1 });
const tool = ref('pen'), color = ref('#dc2626'), thickness = ref(3), text = ref('');
const textPoint = ref({ x: Math.min(16, source.width - 1), y: Math.min(16, source.height - 1) });
const history = shallowRef([[]]), position = ref(0), draft = shallowRef(null), error = ref(''), saving = ref(false);
const annotations = computed(() => history.value[position.value]);
const dirty = computed(() => history.value.length > 1 || !!text.value.trim() || !!draft.value);
const tools = [{ id: 'pen', label: '画笔', icon: Pencil }, { id: 'arrow', label: '箭头', icon: MoveUpRight }, { id: 'rectangle', label: '矩形', icon: Square }, { id: 'text', label: '文字', icon: Type }];
let observer, gesture = null, finished = false;
function finish(value) { if (finished) return; finished = true; emit('complete', value); }
function cancel() { if (saving.value) return; if (!selecting.value && dirty.value) confirmOpen.value = true; else finish(null); }
useModalFocus(open, panel, { initialFocus: cancelButton, onEscape: cancel });
useModalFocus(confirmOpen, confirmPanel, { initialFocus: continueButton, onEscape: () => { confirmOpen.value = false; } });
function fit() {
  if (!stage.value) return;
  const scale = Math.min((stage.value.clientWidth - 32) / source.width, (stage.value.clientHeight - 32) / source.height, 1);
  fitted.value = { width: Math.max(1, source.width * scale), height: Math.max(1, source.height * scale) };
}
function render() {
  const context = output.value?.getContext('2d');
  if (!context) return;
  context.clearRect(0, 0, source.width, source.height); context.drawImage(source, 0, 0);
  if (!selecting.value) {
    drawAnnotations(context, [...annotations.value, ...(draft.value ? [draft.value] : []), ...(text.value.trim() ? [{ tool: 'text', text: text.value, points: [textPoint.value], color: color.value, width: thickness.value }] : [])]);
  }
}
function commit(items) { history.value = [...history.value.slice(0, position.value + 1), items]; position.value++; }
function addText() {
  if (!text.value.trim()) return;
  commit([...annotations.value, { tool: 'text', text: text.value, points: [{ ...textPoint.value }], color: color.value, width: Number(thickness.value) }]); text.value = '';
}
function undo() { if (text.value) text.value = ''; else if (position.value) position.value--; }
function redo() { if (position.value < history.value.length - 1) position.value++; }
function changeRegion(key, value) {
  region.value = clampRegion({ ...region.value, [key]: Number(value) }, source.width, source.height); selectionConfirmed.value = true;
}
function point(event) {
  const rect = surface.value.getBoundingClientRect();
  return { x: Math.max(0, Math.min(source.width, (event.clientX - rect.left) * source.width / rect.width)), y: Math.max(0, Math.min(source.height, (event.clientY - rect.top) * source.height / rect.height)) };
}
function down(event) {
  if (event.button !== 0 || saving.value) return;
  event.preventDefault(); surface.value.focus({ preventScroll: true }); surface.value.setPointerCapture(event.pointerId);
  const start = point(event);
  if (selecting.value) {
    const direction = event.target.dataset.handle;
    const moving = !reselect.value && !direction && !!event.target.closest('[data-selection]');
    gesture = { start, original: { ...region.value }, direction, moving };
    if (!direction && !moving) region.value = { x: Math.floor(start.x), y: Math.floor(start.y), width: 1, height: 1 };
    selectionConfirmed.value = true; reselect.value = false;
  } else if (tool.value === 'text') { textPoint.value = start; nextTick(() => panel.value?.querySelector('textarea')?.focus()); }
  else {
    gesture = { start }; draft.value = { tool: tool.value, color: color.value, width: Number(thickness.value), points: [start] };
  }
}
function move(event) {
  if (!gesture) return;
  const end = point(event), { start, original, direction, moving } = gesture;
  if (selecting.value) {
    let area;
    if (moving) area = { ...original, x: Math.max(0, Math.min(source.width - original.width, original.x + end.x - start.x)), y: Math.max(0, Math.min(source.height - original.height, original.y + end.y - start.y)) };
    else if (direction) {
      let left = original.x, right = original.x + original.width, top = original.y, bottom = original.y + original.height;
      if (direction.includes('w')) left = Math.min(right - 1, original.x + end.x - start.x);
      if (direction.includes('e')) right = Math.max(left + 1, original.x + original.width + end.x - start.x);
      if (direction.includes('n')) top = Math.min(bottom - 1, original.y + end.y - start.y);
      if (direction.includes('s')) bottom = Math.max(top + 1, original.y + original.height + end.y - start.y);
      area = { x: left, y: top, width: right - left, height: bottom - top };
    } else area = { x: Math.min(start.x, end.x), y: Math.min(start.y, end.y), width: Math.abs(end.x - start.x), height: Math.abs(end.y - start.y) };
    region.value = clampRegion(area, source.width, source.height);
  } else if (draft.value) {
    draft.value = { ...draft.value, points: draft.value.tool === 'pen' ? [...draft.value.points, end] : [start, end] };
  }
}
function up(event) {
  if (!gesture) return;
  move(event); gesture = null;
  if (draft.value) { commit([...annotations.value, draft.value]); draft.value = null; }
  if (surface.value.hasPointerCapture(event.pointerId)) surface.value.releasePointerCapture(event.pointerId);
}
function pointerCancel() { gesture = null; draft.value = null; }
function keyboard(event) {
  if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(event.key)) return;
  event.preventDefault();
  const step = event.shiftKey ? 10 : 1, dx = event.key === 'ArrowLeft' ? -step : event.key === 'ArrowRight' ? step : 0, dy = event.key === 'ArrowUp' ? -step : event.key === 'ArrowDown' ? step : 0;
  if (selecting.value) {
    const r = region.value;
    region.value = clampRegion(event.altKey ? { ...r, width: r.width + dx, height: r.height + dy } : { ...r, x: Math.max(0, Math.min(source.width - r.width, r.x + dx)), y: Math.max(0, Math.min(source.height - r.height, r.y + dy)) }, source.width, source.height);
    selectionConfirmed.value = true;
  } else textPoint.value = { x: Math.max(0, Math.min(source.width - 1, textPoint.value.x + dx)), y: Math.max(0, Math.min(source.height - 1, textPoint.value.y + dy)) };
}
async function confirm() {
  if (saving.value) return;
  if (selecting.value) {
    if (!selectionConfirmed.value) return;
    if (props.request.mode === 'recording' && (region.value.width < 2 || region.value.height < 2)) { error.value = '录屏区域宽高至少为 2 像素。'; return; }
    finish({ ...region.value }); return;
  }
  saving.value = true; error.value = ''; addText();
  try {
    await nextTick(); render();
    const blob = await new Promise(resolve => output.value.toBlob(resolve, 'image/png'));
    if (!blob?.size) throw new Error('图片生成失败，请重试；批注仍保留。');
    finish(blob);
  } catch (reason) { error.value = reason.message || '图片生成失败，请重试；批注仍保留。'; }
  finally { saving.value = false; }
}
watch(dirty, value => emit('dirty-change', value), { immediate: true });
watch(saving, value => emit('saving-change', value), { immediate: true, flush: 'sync' });
watch([annotations, draft, text, textPoint, color, thickness], render, { deep: true, flush: 'post' });
onMounted(() => { open.value = true; observer = new ResizeObserver(fit); observer.observe(stage.value); fit(); render(); });
onBeforeUnmount(() => { observer?.disconnect(); pointerCancel(); if (output.value) output.value.width = output.value.height = 0; });
</script>

<template>
  <Teleport to="body">
    <div class="capture-editor-backdrop" v-backdrop-dismiss="cancel">
      <section ref="panel" class="capture-editor" role="dialog" aria-modal="true" :aria-labelledby="`${id}-title`" :aria-describedby="`${id}-help`" :inert="confirmOpen ? true : undefined" :aria-hidden="confirmOpen ? 'true' : undefined" tabindex="-1">
        <header><h2 :id="`${id}-title`">{{ request.title || (selecting ? '选择采集区域' : '截图批注') }}</h2><button ref="cancelButton" class="capture-button capture-icon" type="button" :disabled="saving" :aria-label="selecting ? '取消区域选择' : '关闭截图批注'" @click="cancel"><X :size="18"/></button></header>
        <p :id="`${id}-help`" class="capture-help">{{ request.help || (selecting ? (request.defaultRegion ? '已默认框选原型当前可见画面，可调整后确认。' : '无法自动定位原型，请在所选共享画面中框选区域。') : '选择工具后在图片上批注；也可直接确认原图。文字位置可通过画面上的方向键微调。') }}<span v-if="selecting"> 拖动框选或移动，边角调整大小；方向键微调，Shift 加速，Alt＋方向键调整尺寸。</span></p>
        <div v-if="selecting" class="capture-tools">
          <label v-for="field in [{ key: 'x', label: 'X' }, { key: 'y', label: 'Y' }, { key: 'width', label: '宽度' }, { key: 'height', label: '高度' }]" :key="field.key">{{ field.label }}<input type="number" :aria-label="`选区${field.label}`" :min="field.key === 'x' || field.key === 'y' ? 0 : 1" :max="field.key === 'x' || field.key === 'width' ? source.width : source.height" step="1" :value="region[field.key]" @change="changeRegion(field.key, $event.target.value)"></label>
          <button class="capture-button" type="button" :aria-pressed="reselect" @click="reselect = true; selectionConfirmed = false">重新框选</button>
          <button class="capture-button" type="button" @click="reselect = false; region = { x: 0, y: 0, width: source.width, height: source.height }; selectionConfirmed = true">选择整个共享画面</button>
          <span class="capture-size">{{ region.width }} × {{ region.height }} 像素</span>
        </div>
        <div v-else class="capture-tools" aria-label="批注工具">
          <button v-for="item in tools" :key="item.id" type="button" class="capture-button" :aria-pressed="tool === item.id" :disabled="saving" @click="tool = item.id"><component :is="item.icon" :size="16" aria-hidden="true"/>{{ item.label }}</button>
          <label>颜色<input v-model="color" type="color" aria-label="批注颜色" :disabled="saving"></label>
          <label>粗细<select v-model.number="thickness" aria-label="批注粗细" :disabled="saving"><option :value="2">细</option><option :value="3">中</option><option :value="6">粗</option></select></label>
          <button class="capture-button" type="button" :disabled="saving || (!position && !text)" @click="undo"><Undo2 :size="16"/>撤销</button>
          <button class="capture-button" type="button" :disabled="saving || position === history.length - 1" @click="redo"><Redo2 :size="16"/>重做</button>
          <button class="capture-button" type="button" :disabled="saving || (!annotations.length && !text)" @click="commit([]); text = ''"><Trash2 :size="16"/>清空</button>
        </div>
        <div v-if="!selecting && (tool === 'text' || text)" class="capture-text-row"><label :for="`${id}-text`">批注文字</label><textarea :id="`${id}-text`" v-model="text" rows="2" maxlength="1000" :disabled="saving" placeholder="输入文字，点击画面选择位置"/><button class="capture-button" type="button" :disabled="saving || !text.trim()" @click="addText">添加文字</button></div>
        <div ref="stage" class="capture-stage">
          <div ref="surface" class="capture-surface" :class="{ 'is-selecting': selecting }" :style="{ width: `${fitted.width}px`, height: `${fitted.height}px` }" tabindex="0" role="group" :aria-label="selecting ? '采集选区画面，方向键移动，Alt加方向键调整大小' : '批注画面，方向键调整文字位置'" @pointerdown="down" @pointermove="move" @pointerup="up" @pointercancel="pointerCancel" @keydown="keyboard">
            <canvas ref="output" :width="source.width" :height="source.height" aria-hidden="true"/>
            <div v-if="selecting" data-selection class="capture-selection" :style="{ left: `${region.x / source.width * 100}%`, top: `${region.y / source.height * 100}%`, width: `${region.width / source.width * 100}%`, height: `${region.height / source.height * 100}%` }"><span v-for="handle in ['nw','n','ne','e','se','s','sw','w']" :key="handle" :data-handle="handle" :class="`capture-handle handle-${handle}`" aria-hidden="true"/></div>
          </div>
        </div>
        <p v-if="error" class="capture-error" role="alert">{{ error }}</p>
        <footer><button class="capture-button" type="button" :disabled="saving" @click="cancel">取消</button><button class="capture-button primary" type="button" :disabled="saving || (selecting && !selectionConfirmed)" @click="confirm">{{ saving ? '正在生成图片…' : request.confirmText || (selecting ? (request.mode === 'recording' ? '确认区域并开始录屏' : '确认区域并批注') : '确认并新增提议') }}</button></footer>
      </section>
    </div>
    <div v-if="confirmOpen" class="capture-confirm-backdrop" v-backdrop-dismiss="() => confirmOpen = false">
      <section ref="confirmPanel" class="capture-confirm" role="alertdialog" aria-modal="true" :aria-labelledby="`${id}-discard-title`" tabindex="-1"><h2 :id="`${id}-discard-title`">是否放弃截图批注</h2><p>本次截图和批注尚未加入提议，放弃后不会保留。</p><footer><button ref="continueButton" class="capture-button" type="button" @click="confirmOpen = false">继续编辑</button><button class="capture-button danger" type="button" @click="finish(null)">确认放弃</button></footer></section>
    </div>
  </Teleport>
</template>

<style scoped>
.capture-editor-backdrop, .capture-confirm-backdrop { position: fixed; inset: 0; display: flex; align-items: center; justify-content: center; padding: 16px; background: rgb(15 23 42 / 40%); }
.capture-editor-backdrop { z-index: calc(var(--mj-layer-dialog, 1300) + 10); }
.capture-confirm-backdrop { z-index: calc(var(--mj-layer-confirm, 1400) + 10); }
.capture-editor, .capture-confirm { color: var(--mj-text); font: var(--mj-text-size, 14px)/1.5 var(--mj-font, sans-serif); border: 1px solid var(--mj-border); border-radius: var(--mj-dialog-radius, 8px); background: var(--mj-surface); box-shadow: 0 20px 60px rgb(15 23 42 / 20%); min-width: 0; }
.capture-editor { width: min(1280px, var(--prototype-desktop-width)); height: 100%; display: flex; flex-direction: column; overflow: hidden; }
.capture-editor header, footer { display: flex; align-items: center; flex-shrink: 0; gap: 8px; padding: 12px 16px; }
.capture-editor header { justify-content: space-between; border-bottom: 1px solid var(--mj-border); }
.capture-editor h2, .capture-confirm h2 { font-size: 16px; font-weight: 600; margin: 0; }
.capture-help { margin: 0; padding: 8px 16px; color: var(--mj-muted); font-size: var(--mj-caption-size, 12px); flex-shrink: 0; }
.capture-tools { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; padding: 8px 16px; border-bottom: 1px solid var(--mj-border); flex-shrink: 0; }
.capture-tools label { display: inline-flex; align-items: center; gap: 6px; font-size: var(--mj-caption-size, 12px); }
.capture-tools input[type=number] { width: 76px; }
.capture-tools input, .capture-tools select, .capture-text-row textarea { border: 1px solid var(--mj-border); border-radius: var(--mj-control-radius, 6px); min-height: var(--mj-filter-height, 32px); padding: 4px 8px; color: var(--mj-text); background: var(--mj-surface); font: inherit; }
.capture-tools input[type=color] { width: 36px; padding: 3px; }
.capture-size { color: var(--mj-muted); font-size: var(--mj-caption-size, 12px); }
.capture-stage { display: flex; flex: 1; min-height: 0; min-width: 0; overflow: hidden; align-items: center; justify-content: center; background: var(--mj-workspace); padding: 16px; }
.capture-surface { position: relative; flex-shrink: 0; touch-action: none; user-select: none; cursor: crosshair; overflow: hidden; }
.capture-surface canvas { display: block; width: 100%; height: 100%; pointer-events: none; }
.capture-selection { position: absolute; border: 2px solid var(--mj-primary); box-shadow: 0 0 0 9999px rgb(15 23 42 / 48%); cursor: move; box-sizing: border-box; }
.capture-handle { position: absolute; width: 10px; height: 10px; border: 1px solid var(--mj-primary); background: var(--mj-surface); transform: translate(-50%, -50%); }
.handle-nw, .handle-n, .handle-ne { top: 0; }.handle-sw, .handle-s, .handle-se { top: 100%; }.handle-w, .handle-e { top: 50%; }
.handle-nw, .handle-w, .handle-sw { left: 0; }.handle-n, .handle-s { left: 50%; }.handle-ne, .handle-e, .handle-se { left: 100%; }
.handle-nw, .handle-se { cursor: nwse-resize; }.handle-ne, .handle-sw { cursor: nesw-resize; }.handle-n, .handle-s { cursor: ns-resize; }.handle-e, .handle-w { cursor: ew-resize; }
.capture-button { display: inline-flex; align-items: center; justify-content: center; gap: 6px; min-height: var(--mj-filter-height, 32px); padding: 5px 10px; border: 1px solid var(--mj-border); border-radius: var(--mj-control-radius, 6px); font: inherit; font-size: 13px; background: var(--mj-surface); color: var(--mj-body); cursor: pointer; white-space: nowrap; }
.capture-button:hover:not(:disabled), .capture-button[aria-pressed=true] { color: var(--mj-primary); border-color: var(--mj-primary); background: var(--mj-primary-soft); }
.capture-button.primary { color: white; background: var(--mj-primary); border-color: var(--mj-primary); }.capture-button.danger { color: var(--mj-danger); }
.capture-button:disabled { opacity: .5; cursor: not-allowed; }.capture-icon { padding: 5px; }
.capture-button:focus-visible, .capture-surface:focus-visible, .capture-tools input:focus-visible, .capture-tools select:focus-visible, .capture-text-row textarea:focus-visible { outline: 2px solid var(--mj-field-focus-border, #60a5fa); outline-offset: 2px; box-shadow: var(--mj-field-focus-shadow, 0 0 0 3px rgb(96 165 250 / 13%)); }
footer { justify-content: flex-end; border-top: 1px solid var(--mj-border); }
.capture-text-row { display: flex; align-items: center; gap: 8px; padding: 8px 16px; flex-shrink: 0; }.capture-text-row textarea { flex: 1; min-width: 0; resize: vertical; max-height: 100px; }
.capture-error { margin: 0; padding: 8px 16px; color: var(--mj-danger); }
.capture-confirm { width: 400px; max-width: 100%; padding-top: 16px; }.capture-confirm h2, .capture-confirm p { margin: 0 16px 12px; }.capture-confirm p { color: var(--mj-body); }
</style>
