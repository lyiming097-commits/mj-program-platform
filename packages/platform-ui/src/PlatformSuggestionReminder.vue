<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";
import { Bell, Lightbulb, X } from "@lucide/vue";
const props = defineProps({
  appId: { type: String, required: true },
  apiGet: { type: Function, required: true },
  identity: { type: String, default: "" },
  closeKey: { type: [String, Number], default: 0 },
});
const emit = defineEmits(["navigate"]);
const root = ref(null);
const trigger = ref(null);
const open = ref(false);
const count = ref(null);
const entries = ref([]);
const error = ref("");
const loading = ref(false);
const toast = ref("");
const popupId = `${useId()}-suggestion-reminders`;
let sequence = 0;
let interval;
let closeTimer;
let toastTimer;
let previousSignature = "";
let disposed = false;
async function refresh(reset = false) {
  const current = ++sequence;
  if (reset) { count.value = null; entries.value = []; toast.value = ""; previousSignature = ""; open.value = false; error.value = ""; }
  loading.value = true;
  try {
    const data = await props.apiGet(`/api/feedback/apps/${encodeURIComponent(props.appId)}/suggestions/summary`);
    if (disposed || current !== sequence) return;
    const nextCount = Number(data.unreadCount);
    if (!Number.isInteger(nextCount) || nextCount < 0) throw new Error("提醒数量暂不可用");
    const signature = JSON.stringify(data.items || []);
    if (nextCount > 0 && nextCount >= (count.value || 0) && signature !== previousSignature) {
      toast.value = `本软件优化建议有 ${nextCount} 条未读动态`;
      window.clearTimeout(toastTimer);
      toastTimer = window.setTimeout(() => { toast.value = ""; }, 7000);
    }
    previousSignature = signature;
    error.value = "";
    count.value = nextCount;
    entries.value = data.items || [];
  } catch (reason) {
    if (disposed || current !== sequence) return;
    count.value = null; entries.value = [];
    error.value = reason.message || "提醒加载失败";
  } finally { if (!disposed && current === sequence) loading.value = false; }
}
function show() { window.clearTimeout(closeTimer); open.value = true; }
function retry() { trigger.value?.focus(); refresh(); }
function hideLater() {
  window.clearTimeout(closeTimer);
  closeTimer = window.setTimeout(() => { if (!root.value?.contains(document.activeElement)) open.value = false; }, 150);
}
function focusOut(event) {
  if (root.value?.contains(event.relatedTarget)) return;
  nextTick(() => { if (!root.value?.contains(document.activeElement)) open.value = false; });
}
function outside(event) {
  if (!root.value?.contains(event.target) && !event.composedPath().includes(root.value)) open.value = false;
}
function escape(event) {
  if (event.key !== "Escape" || !open.value) return;
  event.preventDefault(); event.stopPropagation(); open.value = false;
  nextTick(() => trigger.value?.focus());
}
function go(entry = null, create = false) {
  open.value = false; toast.value = "";
  const params = new URLSearchParams();
  if (entry) params.set("suggestion", String(entry.id));
  else if (create) params.set("new", "1");
  else params.set("view", "unread");
  emit("navigate", `/${props.appId}/suggestions/?${params}`);
}
function changed(event) { if (event.detail?.appId === props.appId) refresh(); }
function frameChanged(event) {
  if (event.origin !== window.location.origin || event.data?.type !== "platform-software-suggestions-changed"
    || event.data?.appId !== props.appId) return;
  const frame = document.getElementById(`portal-frame-${props.appId}`);
  if (event.source === frame?.contentWindow) refresh();
}
function visible() { if (document.visibilityState === "visible") refresh(); }
watch(() => [props.appId, props.identity], () => refresh(true));
watch(() => props.closeKey, () => { open.value = false; });
onMounted(() => {
  refresh(true);
  interval = window.setInterval(() => { if (document.visibilityState === "visible") refresh(); }, 60000);
  window.addEventListener("platform-software-suggestions-changed", changed);
  window.addEventListener("message", frameChanged);
  window.addEventListener("focus", visible);
  document.addEventListener("visibilitychange", visible);
  document.addEventListener("click", outside);
});
onBeforeUnmount(() => {
  disposed = true; ++sequence;
  window.clearInterval(interval); window.clearTimeout(closeTimer); window.clearTimeout(toastTimer);
  window.removeEventListener("platform-software-suggestions-changed", changed);
  window.removeEventListener("message", frameChanged);
  window.removeEventListener("focus", visible);
  document.removeEventListener("visibilitychange", visible);
  document.removeEventListener("click", outside);
});
</script>
<template>
  <div ref="root" class="suggestion-reminder" @mouseenter="show" @mouseleave="hideLater" @focusout="focusOut" @keydown="escape">
    <button ref="trigger" type="button" class="suggestion-reminder-trigger" :aria-expanded="open" :aria-controls="popupId" :aria-label="`本软件优化建议，${count === null ? '提醒数量暂不可用' : `${count} 条未读动态`}`" @click.stop="show" @keydown.arrow-down.prevent="show"><Lightbulb :size="16" aria-hidden="true" /><span>优化建议</span><span class="suggestion-reminder-count" :class="{unread:count>0}" aria-live="polite">{{ count === null ? '—' : count }}</span></button>
    <section v-if="open" :id="popupId" class="suggestion-reminder-popup" aria-label="优化建议提醒" @mouseenter="show">
      <header><strong>本软件优化建议</strong><span>{{ count === null ? '—' : count }} 条未读</span></header>
      <div v-if="error" class="suggestion-reminder-empty" role="alert">{{ error }}<button type="button" :disabled="loading" @click="retry">重试</button></div>
      <p v-else-if="loading && count===null" class="suggestion-reminder-empty" role="status">正在加载提醒…</p>
      <ul v-else-if="entries.length"><li v-for="entry in entries" :key="entry.id"><button type="button" @click="go(entry)"><Bell :size="14" aria-hidden="true" /><span><span class="suggestion-reminder-code">{{ entry.code }}</span>{{ entry.title }}</span></button></li></ul>
      <p v-else class="suggestion-reminder-empty">暂无未读动态。关注的建议有新讨论或任务更新时会在这里提醒。</p>
      <footer><button type="button" @click="go()">查看未读建议</button><button type="button" @click="go(null,true)">新增建议</button></footer>
    </section>
  </div>
  <Teleport to="body"><div v-if="toast" class="suggestion-reminder-toast" role="status" aria-live="polite"><Bell :size="16" aria-hidden="true" /><span>{{ toast }}</span><button type="button" @click="go()">查看</button><button type="button" aria-label="关闭建议提醒" @click="toast=''"><X :size="16" aria-hidden="true" /></button></div></Teleport>
</template>
<style scoped>
.suggestion-reminder { position:relative; flex-shrink:0; font-family:inherit; }
.suggestion-reminder-trigger { display:flex; align-items:center; gap:5px; padding:6px 8px; border:0; border-radius:6px; color:#475569; background:transparent; cursor:pointer; font-family:inherit; font-size:12px; font-weight:600; line-height:1.5; }
.suggestion-reminder-trigger:hover, .suggestion-reminder-trigger[aria-expanded=true] { color:#2563eb; background:#eff6ff; }
.suggestion-reminder-count { min-width:18px; padding:0 4px; border-radius:9px; background:#f1f5f9; text-align:center; font-size:11px; }
.suggestion-reminder-count.unread { background:#dc2626; color:#fff; }
.suggestion-reminder-popup { position:absolute; top:calc(100% + 9px); right:0; width:340px; max-width:calc(100vw - 24px); border:1px solid #e2e8f0; border-radius:8px; background:white; box-shadow:0 12px 28px rgb(15 23 42 / 14%); color:#334155; font-size:13px; z-index:1250; }
.suggestion-reminder-popup header, .suggestion-reminder-popup footer { display:flex; justify-content:space-between; gap:12px; padding:12px 14px; }
.suggestion-reminder-popup header { border-bottom:1px solid #e2e8f0; }
.suggestion-reminder-popup header span { color:#94a3b8; font-size:12px; }
.suggestion-reminder-popup ul { margin:0; padding:0; list-style:none; max-height:320px; overflow:auto; }
.suggestion-reminder-popup li button { display:flex; gap:8px; width:100%; border:0; background:white; padding:10px 14px; text-align:left; color:#2563eb; cursor:pointer; font:inherit; }
.suggestion-reminder-popup li button:hover { background:#eff6ff; }
.suggestion-reminder-popup li svg { flex-shrink:0; margin-top:3px; color:#dc2626; }
.suggestion-reminder-popup li span { overflow-wrap:anywhere; }
.suggestion-reminder-code { display:block; font-size:11px; color:#94a3b8; }
.suggestion-reminder-empty { margin:0; padding:18px 14px; color:#94a3b8; line-height:1.8; }
.suggestion-reminder-popup footer { border-top:1px solid #e2e8f0; }
.suggestion-reminder-popup footer button, .suggestion-reminder-empty button, .suggestion-reminder-toast button { border:0; background:transparent; color:#2563eb; cursor:pointer; font:inherit; }
.suggestion-reminder-toast { display:flex; align-items:center; gap:10px; position:fixed; top:72px; right:24px; z-index:1250; padding:11px 14px; border:1px solid #bfdbfe; border-radius:8px; background:#eff6ff; color:#1d4ed8; box-shadow:0 12px 28px rgb(15 23 42 / 14%); font:600 13px/1.5 sans-serif; }
</style>
