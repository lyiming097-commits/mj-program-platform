<script setup>
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from 'vue';
import { Monitor, Smartphone, X } from '@lucide/vue';
import SearchSelect from '../school/DesktopFilterSelect.vue';
import { desktopViewports, mobileDeviceOptions, deviceFrameColors, deviceViewport, validDeviceDimension, validDeviceBackground } from '../ui/preview-device.js';

const props = defineProps({ modelValue: { type: Object, required: true }, disabled: Boolean, metrics: Object });
const emit = defineEmits(['update:modelValue', 'open-change']);
const id = useId(), root = ref(null), trigger = ref(null), popup = ref(null), open = ref(false), position = ref({});
const width = ref(''), height = ref(''), background = ref(''), sizeError = ref(''), colorError = ref('');
const mobile = computed(() => props.modelValue.mode === 'mobile');
const viewport = computed(() => deviceViewport(props.modelValue) || props.metrics || { width: 0, height: 0 });
const fill = computed(() => !mobile.value && props.modelValue.desktop === 'fill');
const scale = computed(() => Math.round((props.metrics?.scale || 1) * 100));
function syncDrafts() { width.value = String(viewport.value.width); height.value = String(viewport.value.height); background.value = props.modelValue.background; sizeError.value = colorError.value = ''; }
function update(patch) { if (!props.disabled) emit('update:modelValue', { ...props.modelValue, ...patch }); }
watch(() => [props.modelValue.mode, props.modelValue.desktop, props.modelValue.mobile, props.modelValue.orientation, viewport.value.width, viewport.value.height], () => { width.value = String(viewport.value.width); height.value = String(viewport.value.height); sizeError.value = ''; }, { immediate: true });
watch(() => props.modelValue.background, value => { background.value = value; colorError.value = ''; }, { immediate: true });
watch(() => props.metrics, () => { if (fill.value) { width.value = String(viewport.value.width); height.value = String(viewport.value.height); } });
function dimensions() {
  if (!validDeviceDimension(width.value) || !validDeviceDimension(height.value)) { sizeError.value = '宽高须为 240—3840 的整数像素。'; return; }
  sizeError.value = '';
  const w = Number(width.value), h = Number(height.value);
  update(mobile.value ? { mobile: 'custom', mobileWidth: props.modelValue.orientation === 'landscape' ? h : w, mobileHeight: props.modelValue.orientation === 'landscape' ? w : h } : { desktop: 'custom', desktopWidth: w, desktopHeight: h });
}
function color(value) {
  background.value = value;
  if (!validDeviceBackground(value)) { colorError.value = '请输入 # 开头的六位十六进制颜色。'; return; }
  colorError.value = ''; update({ background: value.toUpperCase() });
}
function place() {
  if (!open.value || !trigger.value || !popup.value) return;
  const anchor = trigger.value.getBoundingClientRect(), gap = 8, inset = 12;
  const width = Math.min(340, innerWidth - inset * 2), height = Math.min(popup.value.scrollHeight, innerHeight - inset * 2);
  const below = innerHeight - anchor.bottom - gap - inset;
  position.value = { width: `${width}px`, left: `${Math.max(inset, Math.min(anchor.right - width, innerWidth - width - inset))}px`, top: `${Math.max(inset, below >= height ? anchor.bottom + gap : anchor.top - gap - height)}px`, maxHeight: `${innerHeight - inset * 2}px` };
}
async function show() {
  if (props.disabled) return;
  if (open.value) { close(true); return; }
  syncDrafts(); open.value = true; emit('open-change', true);
  await nextTick(); place(); popup.value?.querySelector('button')?.focus({ preventScroll: true });
}
function close(keyboard = false) {
  if (!open.value) return;
  open.value = false; emit('open-change', false);
  if (keyboard) void nextTick(() => trigger.value?.focus({ preventScroll: true }));
}
function inSelect(target) {
  return [...(popup.value?.querySelectorAll('[role="combobox"]') || [])].some(input => document.getElementById(input.getAttribute('aria-controls'))?.contains(target));
}
function outside(event) { if (open.value && !root.value?.contains(event.target) && !inSelect(event.target)) close(); }
function key(event) {
  if (!open.value || event.defaultPrevented || event.isComposing) return;
  if (popup.value?.querySelector('[role="combobox"][aria-expanded="true"]')) return;
  if (event.key === 'Escape') { event.preventDefault(); event.stopImmediatePropagation(); close(true); }
  if (event.key === 'Tab') {
    const controls = [...(popup.value?.querySelectorAll('button:not(:disabled),input:not(:disabled),[tabindex="0"]') || [])].filter(el => el.getClientRects().length);
    if (!controls.length) return;
    const index = controls.indexOf(document.activeElement);
    if (event.shiftKey ? index <= 0 : index < 0 || index === controls.length - 1) { event.preventDefault(); (event.shiftKey ? controls.at(-1) : controls[0]).focus(); }
  }
}
let blurTimer, observer;
function blur() { clearTimeout(blurTimer); blurTimer = setTimeout(() => { if (document.activeElement?.tagName === 'IFRAME') close(); }, 0); }
watch(open, value => {
  if (value) {
    window.addEventListener('pointerdown', outside, true); window.addEventListener('keydown', key); window.addEventListener('resize', place); window.addEventListener('blur', blur);
    void nextTick(() => { if (popup.value) { observer = new ResizeObserver(place); observer.observe(popup.value); } });
  } else cleanup();
});
function cleanup() { observer?.disconnect(); observer = null; clearTimeout(blurTimer); window.removeEventListener('pointerdown', outside, true); window.removeEventListener('keydown', key); window.removeEventListener('resize', place); window.removeEventListener('blur', blur); }
watch(() => props.disabled, value => { if (value) close(); });
onBeforeUnmount(() => { cleanup(); if (open.value) emit('open-change', false); });
defineExpose({ close });
</script>

<template>
  <div ref="root" class="preview-device-settings" data-preview-display-toggle>
    <button ref="trigger" type="button" class="icon-button prototype-icon-button" aria-label="预览设置" title="预览设置" :aria-expanded="open" aria-haspopup="dialog" :aria-controls="`${id}-settings`" :disabled="disabled" @click="show"><Smartphone v-if="mobile" :size="18"/><Monitor v-else :size="18"/></button>
    <section v-if="open" :id="`${id}-settings`" ref="popup" class="preview-device-popup" :style="position" role="dialog" aria-label="预览设置" data-composer-popup data-preview-device-popup>
      <header><strong>预览设置</strong><button type="button" class="icon-button" aria-label="关闭预览设置" @click="close(true)"><X :size="16"/></button></header>
      <div class="device-segment" role="group" aria-label="设备模式"><button type="button" :aria-pressed="!mobile" @click="update({mode:'desktop'})"><Monitor :size="15"/>桌面</button><button type="button" :aria-pressed="mobile" @click="update({mode:'mobile'})"><Smartphone :size="15"/>移动设备</button></div>
      <div class="device-field"><span :id="`${id}-device-label`">{{ mobile ? '设备' : '桌面尺寸' }}</span><SearchSelect :model-value="mobile ? modelValue.mobile : modelValue.desktop" :options="mobile ? mobileDeviceOptions : desktopViewports" :aria-label="mobile ? '移动设备型号' : '桌面尺寸'" @update:model-value="update(mobile ? {mobile:$event} : {desktop:$event})"/></div>
      <div class="device-dimensions"><label :for="`${id}-width`">宽度<input :id="`${id}-width`" v-model="width" inputmode="numeric" :disabled="fill" :aria-invalid="!!sizeError" :aria-describedby="sizeError ? `${id}-size-error` : undefined" @input="dimensions"/></label><span aria-hidden="true">×</span><label :for="`${id}-height`">高度<input :id="`${id}-height`" v-model="height" inputmode="numeric" :disabled="fill" :aria-invalid="!!sizeError" :aria-describedby="sizeError ? `${id}-size-error` : undefined" @input="dimensions"/></label><span class="device-unit">px</span></div>
      <p v-if="sizeError" :id="`${id}-size-error`" class="device-error" role="alert">{{ sizeError }}</p>
      <template v-if="mobile">
        <div class="device-row"><span>方向</span><div class="device-segment" role="group" aria-label="屏幕方向"><button type="button" :aria-pressed="modelValue.orientation==='portrait'" @click="update({orientation:'portrait'})">竖屏</button><button type="button" :aria-pressed="modelValue.orientation==='landscape'" @click="update({orientation:'landscape'})">横屏</button></div></div>
        <div class="device-row"><span>外框</span><div class="device-frame-colors" role="group" aria-label="设备外框颜色"><button v-for="c in deviceFrameColors" :key="c.value" type="button" :aria-label="`${c.label}外框`" :title="c.label" :aria-pressed="modelValue.frameColor===c.value" :class="`swatch-${c.value}`" @click="update({frameColor:c.value})"><span v-if="modelValue.frameColor===c.value">✓</span></button></div></div>
      </template>
      <div class="device-row"><label :for="`${id}-background`">画布背景</label><div class="device-background"><input type="color" aria-label="选择画布背景颜色" :value="modelValue.background" @input="color($event.target.value)"/><input :id="`${id}-background`" :value="background" :aria-invalid="!!colorError" :aria-describedby="colorError ? `${id}-color-error` : undefined" spellcheck="false" @input="color($event.target.value)"/></div></div>
      <p v-if="colorError" :id="`${id}-color-error`" class="device-error" role="alert">{{ colorError }}</p>
      <div class="device-row"><span>缩放 <output aria-label="实际缩放比例">{{ scale }}%</output></span><div class="device-segment" role="group" aria-label="预览缩放"><button type="button" :aria-pressed="modelValue.scaleMode==='fit'" @click="update({scaleMode:'fit'})">自动适应</button><button type="button" :aria-pressed="modelValue.scaleMode==='actual'" @click="update({scaleMode:'actual'})">100%</button></div></div>
      <p class="device-hint">仅模拟屏幕尺寸，原型按自身响应式规则显示。</p>
    </section>
  </div>
</template>

<style scoped>
.preview-device-settings{display:inline-flex}
.preview-device-popup{--device-gap:12px;position:fixed;z-index:var(--mj-layer-dialog-menu,180);box-sizing:border-box;overflow:auto;padding:var(--device-gap);border:1px solid var(--mj-border,#e2e8f0);border-radius:var(--mj-dialog-radius,10px);background:var(--mj-surface,#fff);color:var(--mj-text,#0f172a);box-shadow:0 12px 36px #0f172a26;font-size:var(--mj-caption-size,12px);display:flex;flex-direction:column;gap:var(--device-gap)}
.preview-device-popup header{display:flex;align-items:center;justify-content:space-between}.preview-device-popup strong{font-size:var(--mj-body-size,14px);font-weight:600}.preview-device-popup header .icon-button{width:28px;height:28px;min-height:28px}
.device-segment{display:flex;gap:2px;border:1px solid var(--mj-border,#e2e8f0);padding:2px;border-radius:var(--mj-control-radius,6px);background:var(--mj-workspace,#f8fafc)}
.device-segment button{display:inline-flex;flex:1;align-items:center;justify-content:center;gap:6px;border:0;border-radius:4px;padding:6px 12px;font:inherit;color:var(--mj-muted,#64748b);background:transparent;cursor:pointer;white-space:nowrap}.device-segment button[aria-pressed="true"]{background:var(--mj-surface,#fff);color:var(--mj-primary,#2563eb);box-shadow:0 1px 3px #0f172a1a}
.device-field{display:grid;gap:6px}.device-dimensions{display:flex;align-items:flex-end;gap:8px}.device-dimensions label{min-width:0;flex:1;display:grid;gap:6px}.device-dimensions>span{line-height:32px;color:var(--mj-muted,#64748b)}
.preview-device-popup input:not([type="color"]){box-sizing:border-box;min-width:0;width:100%;height:32px;border:1px solid var(--mj-border,#e2e8f0);border-radius:var(--mj-control-radius,6px);padding:5px 8px;background:var(--mj-surface,#fff);color:inherit;font:inherit}.preview-device-popup input:disabled{color:var(--mj-muted,#64748b);background:var(--mj-workspace,#f8fafc)}.preview-device-popup input[aria-invalid="true"]{border-color:var(--mj-danger,#dc2626)}
.device-row{display:flex;align-items:center;justify-content:space-between;gap:12px}.device-row>span,.device-row>label{flex-shrink:0}.device-row output{margin-left:4px;color:var(--mj-muted,#64748b);font-variant-numeric:tabular-nums}.device-background{display:flex;gap:8px;width:168px}.device-background input[type="color"]{height:32px;width:36px;flex-shrink:0;padding:3px;border:1px solid var(--mj-border,#e2e8f0);border-radius:var(--mj-control-radius,6px);background:var(--mj-surface,#fff);cursor:pointer}
.device-frame-colors{display:flex;gap:8px}.device-frame-colors button{width:28px;height:28px;border:1px solid #cbd5e1;border-radius:50%;cursor:pointer}.device-frame-colors button[aria-pressed="true"]{outline:2px solid var(--mj-primary,#2563eb);outline-offset:2px}.swatch-black{background:#171717;color:#fff}.swatch-white{background:#fff;color:#0f172a}.swatch-silver{background:#cbd5e1;color:#0f172a}
.device-error{margin:0;color:var(--mj-danger,#dc2626)}.device-hint{margin:0;padding-top:10px;border-top:1px solid var(--mj-border,#e2e8f0);color:var(--mj-muted,#64748b);font-size:11px;line-height:1.5}
.preview-device-popup button:focus-visible,.preview-device-popup input:focus-visible{outline:2px solid var(--mj-primary,#2563eb);outline-offset:2px}
</style>
