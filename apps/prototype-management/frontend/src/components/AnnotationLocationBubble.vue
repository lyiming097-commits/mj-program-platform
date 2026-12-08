<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { X } from '@lucide/vue';
import { intersectLocation, locationText } from '../ui/annotation-location.js';
const props = defineProps({ record: { type: Object, required: true }, geometry: { type: Function, required: true } });
const emit = defineEmits(['close', 'invalidated']);
const root = ref(null), placement = ref(null);
const text = computed(() => locationText(props.record));
let raf = 0, previous = '', invalid = false;
function update() {
  const geometry = props.geometry();
  if (geometry?.error && !invalid) { invalid = true; emit('invalidated', geometry.error); }
  const clip = geometry?.clip, target = intersectLocation(geometry?.rect, clip);
  let result = null;
  if (target && clip && !geometry.error) {
    const inset = 8, gap = 12, preferredWidth = 320;
    const width = Math.min(preferredWidth, clip.width - inset * 2);
    let maxHeight = Math.min(260, clip.height - inset * 2);
    const right = target.x + target.width + gap, left = target.x - width - gap;
    let side = right + width <= clip.x + clip.width - inset ? 'right' : left >= clip.x + inset ? 'left' : 'below';
    if (side === 'below') {
      const below = clip.y + clip.height - inset - target.y - target.height - gap;
      const above = target.y - gap - clip.y - inset;
      if (below < Math.min(maxHeight, 120) && above > below) side = 'above';
      const available = side === 'above' ? above : below;
      if (available > 48) maxHeight = Math.min(maxHeight, available);
    }
    if (width > 48 && maxHeight > 48) {
      const height = Math.min(root.value?.offsetHeight || 120, maxHeight);
      const x = Math.max(clip.x + inset, Math.min(side === 'right' ? right : side === 'left' ? left : target.x, clip.x + clip.width - width - inset));
      const preferredY = side === 'below' ? target.y + target.height + gap : side === 'above' ? target.y - height - gap : target.y;
      const y = Math.max(clip.y + inset, Math.min(preferredY, clip.y + clip.height - height - inset));
      result = { target, side, style: { left: `${x}px`, top: `${y}px`, width: `${width}px`, maxHeight: `${maxHeight}px`, '--location-arrow-x': `${Math.max(16, Math.min(width - 24, target.x + Math.min(target.width / 2, 24) - x))}px`, '--location-arrow-y': `${Math.max(12, Math.min(height - 24, target.y + Math.min(target.height / 2, 24) - y))}px` } };
    }
  }
  const signature = JSON.stringify(result);
  if (signature !== previous) { previous = signature; placement.value = result; }
  raf = requestAnimationFrame(update);
}
function close(keyboard = false) { emit('close', { keyboard }); }
function outside(event) {
  if (event.composedPath().some(node => node instanceof Element && node.hasAttribute('data-preview-location-preserve'))) return;
  if (event.button === 0 && !root.value?.contains(event.target)) close(false);
}
function key(event) {
  if (event.key !== 'Escape' || event.isComposing || event.defaultPrevented) return;
  event.preventDefault(); event.stopImmediatePropagation(); close(true);
}
onMounted(() => { update(); window.addEventListener('pointerdown', outside, true); window.addEventListener('keydown', key, true); });
onBeforeUnmount(() => { cancelAnimationFrame(raf); window.removeEventListener('pointerdown', outside, true); window.removeEventListener('keydown', key, true); });
</script>
<template>
  <Teleport to="body">
    <template v-if="placement">
      <div class="annotation-location-highlight" :style="{left:`${placement.target.x}px`,top:`${placement.target.y}px`,width:`${placement.target.width}px`,height:`${placement.target.height}px`}" role="img" aria-label="当前定位的标注位置"/>
      <section ref="root" class="annotation-location-bubble" :class="`is-${placement.side}`" :style="placement.style" role="region" aria-label="标注提议说明">
        <button type="button" class="annotation-location-bubble-close" aria-label="关闭标注说明" @click="close($event.detail===0)"><X :size="16" aria-hidden="true"/></button>
        <div class="annotation-location-bubble-text" tabindex="0" aria-label="提议完整文字说明">{{text}}</div>
      </section>
    </template>
  </Teleport>
</template>
<style scoped>
.annotation-location-highlight{position:fixed;box-sizing:border-box;pointer-events:none;z-index:var(--mj-layer-preview-markers,155);border:2px solid var(--mj-primary,#2563eb);background:color-mix(in srgb,var(--mj-primary,#2563eb) 10%,transparent)}
.annotation-location-bubble{--location-bubble-arrow:8px;position:fixed;box-sizing:border-box;display:flex;padding:14px 32px 14px 16px;z-index:var(--mj-layer-preview-comment,170);color:var(--mj-text,#334155);background:var(--mj-surface,#fff);border:1px solid var(--mj-primary,#2563eb);border-radius:12px;box-shadow:0 4px 18px #0f172a18;font-size:14px;line-height:1.6}
.annotation-location-bubble:before{content:'';position:absolute;width:var(--location-bubble-arrow);height:var(--location-bubble-arrow);background:inherit;border:inherit;transform:rotate(45deg)}
.annotation-location-bubble.is-right:before{left:-5px;top:var(--location-arrow-y);border-right:0;border-top:0}.annotation-location-bubble.is-left:before{right:-5px;top:var(--location-arrow-y);border-left:0;border-bottom:0}.annotation-location-bubble.is-below:before{left:var(--location-arrow-x);top:-5px;border-bottom:0;border-right:0}.annotation-location-bubble.is-above:before{left:var(--location-arrow-x);bottom:-5px;border-top:0;border-left:0}
.annotation-location-bubble-text{min-width:0;min-height:0;overflow:auto;overscroll-behavior:contain;white-space:pre-wrap;overflow-wrap:anywhere;user-select:text}.annotation-location-bubble-text:focus-visible{outline:2px solid var(--mj-primary,#2563eb);outline-offset:3px}
.annotation-location-bubble-close{position:absolute;right:6px;top:6px;display:flex;align-items:center;justify-content:center;width:24px;height:24px;padding:0;border:0;border-radius:50%;background:transparent;color:var(--mj-muted,#64748b);cursor:pointer}.annotation-location-bubble-close:hover{background:var(--mj-workspace,#f1f5f9)}.annotation-location-bubble-close:focus-visible{outline:2px solid var(--mj-primary,#2563eb);outline-offset:2px}
</style>
