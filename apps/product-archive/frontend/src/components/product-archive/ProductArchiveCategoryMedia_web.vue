<script setup>
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { ArrowDown, ArrowUp, ChevronDown, ChevronRight, Loader2, RefreshCw, Save, Trash2, Upload, Video } from "@lucide/vue";
import { PlatformUnsavedChangesDialog } from "@platform-ui";
import { useProductArchiveApi } from '@/api';
const { apiDelete, apiGet, apiPatch, apiUpload } = useProductArchiveApi();

const props = defineProps({ categories: { type: Array, default: () => [] }, requestLeave: Function });
const emit = defineEmits(["guard-change"]);
const categoryId = ref("");
const collapsed = ref(new Set());
const focusedCategoryId = ref("");
const tree = ref(null);
const media = ref(null);
const drafts = ref([]);
const loading = ref(false);
const busy = ref(false);
const error = ref("");
const notice = ref("");
const confirmRemoval = ref("");
const videoInput = ref(null);
const replacementId = ref("");
const selectedId = ref("");
const player = ref(null);
const localConfirm = ref(false);
let pendingAction;
let loadSequence = 0;

const categoryNodes = computed(() => {
  const nodes = [];
  function visit(rows, parents = []) {
    for (const row of rows || []) {
      const node = { ...row, depth: parents.length, parents, path: [...parents.map(parent => parent.name), row.name] };
      nodes.push(node);
      visit(row.children, [...parents, { id: row.id, name: row.name }]);
    }
  }
  visit(props.categories);
  return nodes;
});
const visibleNodes = computed(() => categoryNodes.value.filter(node => !node.parents.some(parent => collapsed.value.has(parent.id))));
const selectedCategory = computed(() => categoryNodes.value.find(node => node.id === categoryId.value));
const treeTabId = computed(() => visibleNodes.value.some(node => node.id === focusedCategoryId.value) ? focusedCategoryId.value : visibleNodes.value[0]?.id);
const categoryEndpoint = computed(() => selectedCategory.value ? `/api/product-archive/categories/by-key/${encodeURIComponent(selectedCategory.value.id)}/media/` : "");
function toggleNode(node) {
  const next = new Set(collapsed.value);
  next.has(node.id) ? next.delete(node.id) : next.add(node.id);
  collapsed.value = next;
  // A clicked disclosure button is not a keyboard navigation stop. Return
  // focus to its row, including when its previously focused child is hidden.
  focusedCategoryId.value = node.id;
  tree.value?.querySelector(`[data-category-key="${CSS.escape(node.id)}"]`)?.focus();
}
function selectNode(node) { requestAction(() => { categoryId.value = node.id; }); }
function onTreeKeydown(event, node) {
  if (['Enter', ' '].includes(event.key)) { event.preventDefault(); selectNode(node); return; }
  const rows = visibleNodes.value;
  const index = rows.findIndex(row => row.id === node.id);
  let target;
  if (event.key === 'ArrowDown') target = rows[Math.min(index + 1, rows.length - 1)];
  else if (event.key === 'ArrowUp') target = rows[Math.max(index - 1, 0)];
  else if (event.key === 'Home') target = rows[0];
  else if (event.key === 'End') target = rows.at(-1);
  else if (event.key === 'ArrowRight') {
    if (node.children?.length && collapsed.value.has(node.id)) toggleNode(node);
    else if (node.children?.length) target = rows[index + 1];
  } else if (event.key === 'ArrowLeft') {
    if (node.children?.length && !collapsed.value.has(node.id)) toggleNode(node);
    else target = rows.find(row => row.id === node.parents.at(-1)?.id);
  } else return;
  event.preventDefault();
  if (target) event.currentTarget.closest('[role="tree"]').querySelector(`[data-category-key="${CSS.escape(target.id)}"]`)?.focus();
}
const savedRows = computed(() => (media.value?.videos || (media.value?.video ? [media.value.video] : []))
  .map(item => ({ id: item.id, title: item.title || item.name || "系列介绍视频", body: item.body || "" })));
const dirty = computed(() => JSON.stringify(drafts.value) !== JSON.stringify(savedRows.value));
const selectedVideo = computed(() => media.value?.videos?.find(item => item.id === selectedId.value) || media.value?.video);

function discard() { drafts.value = savedRows.value.map(item => ({ ...item })); }
watch([dirty, busy], () => emit("guard-change", { dirty: dirty.value, busy: busy.value, discard }), { immediate: true });
function requestAction(action) {
  if (busy.value) return;
  if (props.requestLeave) return props.requestLeave(action);
  if (!dirty.value) return action();
  pendingAction = action;
  localConfirm.value = true;
}
function confirmDiscard() {
  discard();
  localConfirm.value = false;
  const action = pendingAction;
  pendingAction = null;
  action?.();
}
function acceptMedia(data) {
  media.value = data;
  discard();
  if (!data.videos?.some(item => item.id === selectedId.value)) selectedId.value = data.videos?.[0]?.id || data.video?.id || "";
}
watch(categoryNodes, rows => {
  if (!rows.some(row => row.id === categoryId.value)) categoryId.value = rows[0]?.id || "";
  collapsed.value = new Set([...collapsed.value].filter(id => rows.some(row => row.id === id)));
}, { immediate: true });

async function load() {
  const sequence = ++loadSequence;
  player.value?.pause();
  media.value = null;
  drafts.value = [];
  confirmRemoval.value = "";
  error.value = "";
  notice.value = "";
  loading.value = Boolean(categoryEndpoint.value);
  if (!categoryEndpoint.value) return;
  try {
    const data = await apiGet(categoryEndpoint.value);
    if (sequence === loadSequence) acceptMedia(data);
  } catch (failure) {
    if (sequence === loadSequence) error.value = failure.message || "分类资料加载失败";
  } finally { if (sequence === loadSequence) loading.value = false; }
}
watch(categoryEndpoint, load, { immediate: true });

function chooseUpload(id = "") {
  requestAction(() => { replacementId.value = id; videoInput.value?.click(); });
}
async function upload(event) {
  const input = event.target;
  const file = input.files?.[0];
  input.value = "";
  if (!file || busy.value || !media.value) return;
  if (!/\.(mp4|webm)$/i.test(file.name) || !file.size || file.size > 40 * 1024 * 1024) {
    error.value = "请选择不超过40MB的MP4或WebM视频";
    return;
  }
  const endpoint = categoryEndpoint.value;
  const body = new FormData();
  body.append("kind", "video");
  body.append("revision", media.value.revision);
  body.append("file", file);
  if (replacementId.value) body.append("id", replacementId.value);
  busy.value = true;
  error.value = "";
  notice.value = "";
  try {
    const result = await apiUpload(endpoint, body, { timeoutMs: 180000 });
    if (categoryEndpoint.value === endpoint) {
      acceptMedia(result);
      selectedId.value = result.videos?.at(-1)?.id || "";
      notice.value = "视频已保存，可继续编辑标题和正文";
    }
  } catch (failure) { error.value = failure.message || "上传失败"; }
  finally { busy.value = false; }
}
function move(index, direction) {
  const target = index + direction;
  if (busy.value || target < 0 || target >= drafts.value.length) return;
  const rows = [...drafts.value];
  [rows[index], rows[target]] = [rows[target], rows[index]];
  drafts.value = rows;
}
async function save() {
  if (busy.value || !dirty.value || !media.value) return;
  if (drafts.value.some(item => !item.title.trim())) { error.value = "请填写每个视频的标题"; return; }
  busy.value = true;
  error.value = "";
  notice.value = "";
  try {
    const result = await apiPatch(categoryEndpoint.value, { revision: media.value.revision, videos: drafts.value });
    acceptMedia(result);
    notice.value = "标题、正文和播放顺序已保存";
  } catch (failure) { error.value = failure.message || "保存失败，修改已保留"; }
  finally { busy.value = false; }
}
async function remove(id) {
  if (!media.value || busy.value) return;
  busy.value = true;
  error.value = "";
  notice.value = "";
  try {
    const result = await apiDelete(categoryEndpoint.value, { body: { kind: "video", id, revision: media.value.revision } });
    acceptMedia(result);
    notice.value = "视频已删除";
  } catch (failure) { error.value = failure.message || "删除失败"; }
  finally { confirmRemoval.value = ""; busy.value = false; }
}
function beforeUnload(event) {
  if (!dirty.value && !busy.value) return;
  event.preventDefault();
  event.returnValue = "";
}
window.addEventListener("beforeunload", beforeUnload);
onBeforeUnmount(() => {
  ++loadSequence;
  player.value?.pause();
  window.removeEventListener("beforeunload", beforeUnload);
  emit("guard-change", { dirty: false, busy: false, discard: null });
});
</script>

<template>
  <div class="flex min-h-0 flex-1 overflow-hidden bg-white">
    <aside class="flex w-72 max-w-[40%] shrink-0 flex-col border-r border-slate-200" aria-label="分类介绍资料目录">
      <h2 class="border-b border-slate-100 px-4 py-3 text-sm font-semibold text-slate-900">分类目录</h2>
      <div ref="tree" role="tree" aria-label="分类目录" class="min-h-0 flex-1 overflow-y-auto p-2">
        <div v-for="node in visibleNodes" :key="node.id" role="treeitem" :data-category-key="node.id"
          :aria-label="node.name" :aria-level="node.depth + 1" :aria-selected="categoryId === node.id"
          :aria-expanded="node.children?.length ? !collapsed.has(node.id) : undefined"
          :tabindex="treeTabId === node.id ? 0 : -1" :aria-disabled="busy"
          class="mb-1 flex cursor-pointer items-start rounded-md py-2 pr-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-blue-400"
          :class="[node.id === categoryId ? 'bg-blue-50 font-semibold text-blue-700' : 'text-slate-700 hover:bg-slate-50', ['pl-1', 'pl-5', 'pl-9', 'pl-13'][node.depth]]"
          @focus="focusedCategoryId = node.id" @click="selectNode(node)" @keydown="onTreeKeydown($event, node)">
          <button v-if="node.children?.length" type="button" tabindex="-1" class="mr-1 flex h-5 w-5 shrink-0 items-center justify-center rounded hover:bg-slate-200"
            :aria-label="`${collapsed.has(node.id) ? '展开' : '收起'}${node.name}`" @click.stop="toggleNode(node)" @keydown.stop>
            <component :is="collapsed.has(node.id) ? ChevronRight : ChevronDown" :size="16" />
          </button>
          <span v-else class="mr-1 h-5 w-5 shrink-0" aria-hidden="true"></span>
          <span class="min-w-0 break-words leading-5">{{ node.name }}</span>
        </div>
        <p v-if="!visibleNodes.length" class="px-3 py-8 text-sm text-slate-400">暂无分类</p>
      </div>
    </aside>
    <main class="min-w-0 flex-1 overflow-y-auto px-5 py-4">
      <header class="mb-4 flex items-center justify-between gap-3 border-b border-slate-100 pb-3">
        <div class="min-w-0"><h2 class="truncate text-base font-semibold text-slate-900">{{ selectedCategory?.name || '分类介绍资料' }}</h2><div class="truncate text-xs text-slate-500">{{ selectedCategory?.path.join(' / ') }}</div></div>
        <button type="button" class="flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-slate-500 hover:bg-slate-100" aria-label="刷新分类资料" :disabled="busy || loading || !selectedCategory" @click="requestAction(load)"><RefreshCw :size="16" /></button>
      </header>
      <p v-if="error" role="alert" class="mb-3 text-sm text-red-600">{{ error }}</p>
      <p v-if="notice" role="status" class="mb-3 text-sm text-green-700">{{ notice }}</p>
      <div v-if="loading" role="status" class="flex items-center gap-2 text-sm text-slate-500"><Loader2 :size="16" class="animate-spin" />加载中</div>
      <section v-else-if="media" aria-label="分类介绍视频">
        <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h3 class="flex items-center gap-2 text-sm font-semibold text-slate-900"><Video :size="17" />介绍视频 <span class="text-xs font-normal text-slate-500">{{ drafts.length }}/12</span></h3>
          <div class="flex flex-wrap gap-2">
            <button type="button" class="inline-flex h-9 items-center gap-1 rounded-lg border border-slate-200 px-3 text-sm text-slate-700 disabled:opacity-50" :disabled="busy || !dirty" @click="save"><Save :size="16" />保存文字和顺序</button>
            <button type="button" class="inline-flex h-9 items-center gap-1 rounded-lg bg-blue-600 px-3 text-sm text-white hover:bg-blue-700 disabled:opacity-50" :disabled="busy || drafts.length >= 12" @click="chooseUpload()"><Upload :size="16" />添加视频</button>
            <input ref="videoInput" type="file" accept=".mp4,.webm,video/mp4,video/webm" class="sr-only" aria-label="上传分类介绍视频" @change="upload" />
          </div>
        </div>
        <p class="mb-3 text-xs text-slate-500">支持MP4、WebM，单个不超过40MB。列表顺序就是商城的播放顺序。</p>
        <p v-if="dirty" role="status" class="mb-3 text-sm text-amber-700">文字或顺序有未保存的修改</p>
        <p v-if="busy" role="status" class="mb-3 text-sm text-slate-500">正在保存，请稍候…</p>
        <video v-if="selectedVideo" ref="player" :key="selectedVideo.url" class="mb-4 aspect-video w-full max-w-[680px] bg-slate-900" :src="selectedVideo.url" controls preload="metadata" playsinline aria-label="分类视频预览"></video>
        <div v-if="!drafts.length" class="flex h-32 items-center justify-center border border-dashed border-slate-200 bg-slate-50 text-sm text-slate-500">暂无介绍视频</div>
        <ol class="space-y-4" aria-label="视频播放顺序">
          <li v-for="(item, index) in drafts" :key="item.id" class="border-t border-slate-200 pt-4">
            <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
              <button type="button" class="text-sm text-blue-700 hover:underline" :aria-pressed="selectedId === item.id" @click="selectedId = item.id">预览视频 {{ index + 1 }}</button>
              <div class="flex flex-wrap items-center gap-3 text-sm">
                <button type="button" :aria-label="`上移视频 ${index + 1}`" :disabled="busy || index === 0" class="text-slate-600 disabled:opacity-30" @click="move(index, -1)"><ArrowUp :size="16" /></button>
                <button type="button" :aria-label="`下移视频 ${index + 1}`" :disabled="busy || index === drafts.length - 1" class="text-slate-600 disabled:opacity-30" @click="move(index, 1)"><ArrowDown :size="16" /></button>
                <button type="button" :disabled="busy" class="text-blue-700" :aria-label="`替换视频 ${index + 1}`" @click="chooseUpload(item.id)">替换</button>
                <template v-if="confirmRemoval === item.id"><button type="button" class="text-red-600" :disabled="busy" @click="requestAction(() => remove(item.id))">确认删除</button><button type="button" :disabled="busy" class="text-slate-500" @click="confirmRemoval = ''">取消</button></template>
                <button v-else type="button" :disabled="busy" class="text-red-600" :aria-label="`删除视频 ${index + 1}`" @click="requestAction(() => confirmRemoval = item.id)"><Trash2 :size="16" /></button>
              </div>
            </div>
            <label class="mb-3 block text-sm text-slate-700">视频 {{ index + 1 }} 标题<input v-model="item.title" type="text" required maxlength="200" :disabled="busy" class="mt-1 h-9 w-full rounded-lg border border-slate-200 px-3 disabled:bg-slate-50" /></label>
            <label class="block text-sm text-slate-700">视频 {{ index + 1 }} 正文<textarea v-model="item.body" rows="3" maxlength="10000" :disabled="busy" class="mt-1 w-full resize-y rounded-lg border border-slate-200 px-3 py-2 disabled:bg-slate-50"></textarea></label>
          </li>
        </ol>
      </section>
      <p v-else-if="!selectedCategory" class="py-12 text-center text-sm text-slate-500">请选择模块或分类</p>
    </main>
  </div>
  <PlatformUnsavedChangesDialog :open="localConfirm" @cancel="localConfirm = false; pendingAction = null" @confirm="confirmDiscard" />
</template>
