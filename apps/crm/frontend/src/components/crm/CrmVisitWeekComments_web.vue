<script setup>
import { computed, nextTick, onBeforeUnmount, ref, useId } from 'vue';
import { RotateCcw, X } from '@lucide/vue';
import CrmAttendanceDialog from './CrmAttendanceDialog_web.vue';
import CrmQaDiscardDialog from './CrmQaDiscardDialog_web.vue';
import { createVisitWeekComment, loadVisitWeekComments, markVisitWeekCommentsRead, weekCommentTime } from './visit-week-comments_web.js';
const props = defineProps({ target: { type: Object, required: true } });
const emit = defineEmits(['close', 'updated']);
const titleId = useId(), errorId = useId(), inputId = useId();
const content = ref(''), items = ref([]), loading = ref(false), saving = ref(false), reading = ref(false);
const loadError = ref(''), actionError = ref(''), status = ref(''), preview = ref(false), canComment = ref(false);
const hasMore = ref(false), nextCursor = ref(''), discard = ref(false), input = ref(null);
const failedAvatars = ref(new Set());
const busy = computed(() => saving.value || reading.value);
const dirty = computed(() => Boolean(content.value.trim()));
const unreadIds = computed(() => items.value.filter(row => row.isUnread).map(row => row.id));
let requestId = '', requestContent = '';
let disposed = false;
onBeforeUnmount(() => { disposed = true; });
function close() {
  if (busy.value) return;
  if (dirty.value) { discard.value = true; return; }
  emit('close');
}
async function load(more = false) {
  if (loading.value) return;
  loading.value = true; loadError.value = ''; status.value = '';
  try {
    const result = await loadVisitWeekComments(props.target, more ? nextCursor.value : '');
    if (disposed) return;
    items.value = more ? [...new Map([...items.value, ...result.items].map(item => [item.id, item])).values()] : result.items;
    hasMore.value = Boolean(result.hasMore); nextCursor.value = result.nextCursor || '';
    preview.value = Boolean(result.preview); canComment.value = Boolean(result.canComment);
    emit('updated');
  } catch (error) {
    if (disposed) return;
    loadError.value = error.message || '说明读取失败，请重试';
    if ([401, 403].includes(error?.status)) { canComment.value = false; items.value = []; hasMore.value = false; }
  }
  finally { loading.value = false; }
}
async function publish() {
  if (busy.value || loading.value || !canComment.value) return;
  const value = content.value.trim();
  actionError.value = ''; status.value = '';
  if (!value) { actionError.value = '请填写说明内容'; await nextTick(); input.value?.focus(); return; }
  if (!requestId || requestContent !== value) { requestId = crypto.randomUUID(); requestContent = value; }
  saving.value = true;
  try {
    const result = await createVisitWeekComment(props.target, { content: value, requestId });
    if (disposed) return;
    items.value = [result.item, ...items.value.filter(item => item.id !== result.item.id)];
    content.value = ''; requestId = ''; requestContent = '';
    status.value = result.preview ? '已加入本次预览，未保存到系统' : '说明已发布';
    emit('updated');
  } catch (error) { if (!disposed) actionError.value = error.message || '发布失败，请重试'; }
  finally { saving.value = false; }
}
async function readAll() {
  if (busy.value || loading.value || !unreadIds.value.length) return;
  // Capture loaded IDs once; later arrivals must remain unread.
  const ids = [...unreadIds.value]; reading.value = true; actionError.value = ''; status.value = '';
  try {
    for (let offset = 0; offset < ids.length; offset += 100) {
      const result = await markVisitWeekCommentsRead(props.target, ids.slice(offset, offset + 100));
      if (disposed) return;
      const read = new Set(result.readIds);
      items.value = items.value.map(item => read.has(item.id) ? { ...item, isUnread: false } : item);
    }
    status.value = '已将本次加载的说明标为已读';
  } catch (error) { actionError.value = error.message || '标记失败，请重试'; }
  finally { reading.value = false; if (!disposed) emit('updated'); }
}
defineExpose({ hasPendingChanges: () => dirty.value, isBusy: () => busy.value });
load();
</script>

<template>
  <CrmAttendanceDialog open width="660px" :labelled-by="titleId" :suspended="discard" :close-on-backdrop="!busy" :close-on-escape="!busy" @close="close">
    <header class="flex shrink-0 items-start justify-between gap-3 border-b border-slate-200 px-5 py-4">
      <div>
        <h2 :id="titleId" class="text-base font-semibold text-slate-900">{{ target.name }} · {{ target.weekLabel }}说明</h2>
        <p class="mt-1 text-xs text-slate-500">{{ target.month }} · {{ target.start }} 至 {{ target.end }}<span class="ml-3">拜访 {{ target.total }} / {{ target.requiredVisitCount ?? '—' }} 次</span></p>
      </div>
      <div class="flex items-center gap-2">
        <button type="button" aria-label="刷新说明" title="刷新说明" :disabled="busy || loading" class="rounded p-1 text-slate-500 hover:bg-slate-100 disabled:opacity-40" @click="load()"><RotateCcw class="h-4 w-4" /></button>
        <button type="button" aria-label="关闭周说明" :disabled="busy" class="rounded p-1 text-slate-500 hover:bg-slate-100 disabled:opacity-40" @click="close"><X class="h-5 w-5" /></button>
      </div>
    </header>
    <div class="week-comments-scroll" :aria-busy="loading">
      <p v-if="preview" role="status" class="mb-3 rounded-md bg-blue-50 px-3 py-2 text-xs text-blue-700">交互预览：说明仅在本次页面中展示，刷新后清除；正式发布后保存到系统。</p>
      <p v-if="loadError" role="alert" class="mb-3 text-sm text-red-600">{{ loadError }} <button type="button" class="underline" :disabled="busy || loading" @click="load(Boolean(items.length && hasMore))">重试</button></p>
      <p v-if="loading && !items.length" class="py-8 text-center text-sm text-slate-500">正在读取说明…</p>
      <p v-else-if="!loadError && !items.length" class="py-8 text-center text-sm text-slate-400">暂无说明</p>
      <ol class="space-y-4" aria-label="周说明历史">
        <li v-for="item in items" :key="item.id" class="flex items-start gap-3" :data-comment-id="item.id">
          <img v-if="item.authorAvatarUrl && !failedAvatars.has(item.id)" :src="item.authorAvatarUrl" alt="" class="h-9 w-9 shrink-0 rounded-md object-cover" @error="failedAvatars.add(item.id)">
          <span v-else class="flex h-9 w-9 shrink-0 items-center justify-center rounded-md bg-blue-50 text-sm text-blue-700" aria-hidden="true">{{ (item.authorName || '?').slice(0, 1) }}</span>
          <div class="min-w-0 flex-1">
            <div class="flex flex-wrap items-center gap-x-3 gap-y-1"><span class="text-sm font-medium text-slate-900">{{ item.authorName }}</span><time :datetime="item.createdAt" class="text-xs text-slate-400">{{ weekCommentTime(item.createdAt) }}</time><span v-if="item.isUnread" class="ml-auto h-2 w-2 rounded-full bg-red-500" aria-label="未读" /></div>
            <p class="mt-1 whitespace-pre-wrap break-words text-sm leading-6 text-slate-700 [overflow-wrap:anywhere]">{{ item.content }}</p>
          </div>
        </li>
      </ol>
      <button v-if="hasMore" type="button" class="mt-4 w-full rounded border border-slate-200 py-2 text-sm text-slate-600 hover:bg-slate-50" :disabled="loading || busy" @click="load(true)">{{ loading ? '读取中…' : '加载更早说明' }}</button>
    </div>
    <footer class="shrink-0 space-y-2 border-t border-slate-200 bg-slate-50 px-5 py-4">
      <label :for="inputId" class="block text-sm font-medium text-slate-900">说明内容</label>
      <textarea :id="inputId" ref="input" v-model="content" tabindex="0" rows="3" maxlength="5000" :disabled="busy || !canComment" :aria-describedby="actionError ? errorId : undefined" :aria-invalid="Boolean(actionError)" class="block w-full resize-y rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100 disabled:bg-slate-100" />
      <p v-if="actionError" :id="errorId" role="alert" class="text-xs text-red-600">{{ actionError }}</p>
      <p v-else-if="status" role="status" class="text-xs text-blue-700">{{ status }}</p>
      <div class="flex items-center justify-between gap-3">
        <button type="button" title="将本次已加载的说明全部标为已读" class="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-600 hover:bg-slate-100 disabled:opacity-40" :disabled="busy || loading || !unreadIds.length" @click="readAll">{{ reading ? '标记中…' : '全部已读' }}</button>
        <button type="button" class="rounded-md bg-blue-600 px-5 py-1.5 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-40" :disabled="busy || loading || !canComment" @click="publish">{{ saving ? '发布中…' : '发布' }}</button>
      </div>
    </footer>
  </CrmAttendanceDialog>
  <CrmQaDiscardDialog :open="discard" @cancel="discard = false" @confirm="discard = false; emit('close')" />
</template>

<style scoped>
.week-comments-scroll { min-height:0; max-height:46vh; overflow:auto; padding:16px 20px; overscroll-behavior:contain; }
textarea { min-height:76px; max-height:140px; }
</style>
