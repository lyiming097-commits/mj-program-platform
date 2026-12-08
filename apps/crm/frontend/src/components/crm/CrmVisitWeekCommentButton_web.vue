<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue';
import { weekCommentTime } from './visit-week-comments_web.js';
const props = defineProps({ name: String, summary: Object, disabledReason: String, loading: Boolean, error: String });
const emit = defineEmits(['open']);
const tipId = useId();
const trigger = ref(null), tip = ref(null), visible = ref(false), position = ref({});
const latest = computed(() => props.summary?.latest);
let timer;
async function show() {
  window.dispatchEvent(new Event('crm-week-note-tooltip-open'));
  clearTimeout(timer);
  visible.value = true;
  await nextTick();
  const box = trigger.value?.getBoundingClientRect(), height = tip.value?.offsetHeight || 100;
  if (!box) return;
  const fitsRight = box.right + 336 <= window.innerWidth;
  position.value = { left: `${Math.max(8, fitsRight ? box.right + 8 : box.left - 328)}px`,
    top: `${Math.max(8, Math.min(box.top, window.innerHeight - height - 8))}px` };
}
function hide() { clearTimeout(timer); visible.value = false; }
function leave() { timer = setTimeout(hide, 120); }
function open() { hide(); if (!props.disabledReason) emit('open'); }
watch(() => props.disabledReason, hide);
onMounted(() => {
  window.addEventListener('crm-week-note-tooltip-open', hide);
  window.addEventListener('resize', hide);
  window.addEventListener('scroll', onScroll, true);
});
function onScroll(event) { if (!(event.target instanceof Node) || !tip.value?.contains(event.target)) hide(); }
onBeforeUnmount(() => {
  clearTimeout(timer);
  window.removeEventListener('crm-week-note-tooltip-open', hide);
  window.removeEventListener('resize', hide);
  window.removeEventListener('scroll', onScroll, true);
});
</script>

<template>
  <button ref="trigger" type="button" class="week-note-button" :class="{ 'has-content': summary?.count > 0 }"
    :aria-label="`${name}的周说明${summary?.hasUnread ? '，有未读' : ''}`" :aria-disabled="Boolean(disabledReason)"
    :aria-describedby="visible ? tipId : undefined" aria-haspopup="dialog"
    @mouseenter="show" @mouseleave="leave" @focus="show" @blur="hide" @keydown.esc.stop="hide" @click.stop="open">
    说明<span v-if="summary?.hasUnread" class="week-note-dot" aria-hidden="true" />
  </button>
  <Teleport to="body">
    <div v-if="visible" :id="tipId" ref="tip" role="tooltip" class="week-note-tip" :style="position"
      @mouseenter="clearTimeout(timer)" @mouseleave="leave">
      <p v-if="disabledReason || loading || error" class="text-slate-500">{{ disabledReason || (loading ? '加载说明中…' : error) }}</p>
      <template v-else-if="latest">
        <p class="week-note-latest">{{ latest.content }}</p>
        <p class="mt-2 text-xs text-slate-500">{{ latest.authorName }} <span class="ml-2">{{ weekCommentTime(latest.createdAt) }}</span></p>
      </template>
      <p v-else class="text-slate-500">暂无说明，点击填写</p>
    </div>
  </Teleport>
</template>

<style scoped>
.week-note-button { position:relative; width:42px; min-height:28px; border-radius:6px; color:var(--mj-text-secondary,#64748b); background:var(--mj-surface-soft,#f1f5f9); font-size:12px; }
.week-note-button.has-content { color:var(--mj-primary,#2563eb); background:var(--mj-primary-soft,#eff6ff); }
.week-note-button:hover { background:#dbeafe; color:var(--mj-primary,#2563eb); }
.week-note-button:focus-visible { outline:2px solid var(--mj-primary,#2563eb); outline-offset:2px; }
.week-note-button[aria-disabled="true"] { opacity:.6; cursor:not-allowed; }
.week-note-dot { position:absolute; top:-2px; right:-2px; width:8px; height:8px; border-radius:50%; background:#ef4444; box-shadow:0 0 0 2px white; }
.week-note-tip { position:fixed; z-index:165; width:320px; max-width:calc(100vw - 16px); padding:12px; border:1px solid var(--mj-border,#e2e8f0); border-radius:8px; background:white; box-shadow:0 8px 24px rgb(15 23 42 / 14%); font-size:13px; }
.week-note-latest { white-space:pre-wrap; overflow-wrap:anywhere; max-height:156px; overflow:auto; line-height:1.6; color:var(--mj-text,#0f172a); }
</style>
