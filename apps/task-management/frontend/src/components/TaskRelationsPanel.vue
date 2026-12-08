<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { Link, Plus, X } from "@lucide/vue";
import { taskApi } from "@/taskApi";

const props = defineProps({
  taskId: { type: [String, Number], required: true },
  readOnly: { type: Boolean, default: false },
  subjectUserId: { type: String, default: "" },
  disabled: { type: Boolean, default: false },
});
const emit = defineEmits(["open-task", "busy-change", "response-context"]);
const items = ref([]), candidates = ref([]), loading = ref(false), searching = ref(false), busy = ref(false);
const error = ref(""), searchError = ref(""), notice = ref(""), unsupported = ref(false);
const open = ref(false), query = ref(""), nextCursor = ref(null), pendingRemoval = ref(null);
const canLink = ref(false), orgRevision = ref(null);
const searchInput = ref(null), addButton = ref(null), candidateList = ref(null), panelRoot = ref(null);
let sequence = 0, searchSequence = 0, timer = null, disposed = false;
const canChange = computed(() => !props.readOnly && !props.disabled && !busy.value && !unsupported.value);
const context = () => ({ personalWorkUserId: props.subjectUserId || undefined });

function serviceError(reason) {
  if ((reason?.status === 404 && reason?.code !== "TASK_NOT_FOUND") || reason?.status === 502) {
    unsupported.value = true;
    return "当前关联服务未启用，任务的其他功能可继续使用";
  }
  return reason?.message || "关联任务加载失败，请重试";
}

function requireCapability(result) {
  if (result?.capabilities?.taskRelations !== 1) {
    unsupported.value = true;
    throw new Error("当前关联服务未启用，任务的其他功能可继续使用");
  }
}

async function load() {
  const current = ++sequence, id = String(props.taskId);
  loading.value = true; error.value = ""; unsupported.value = false;
  try {
    const result = await taskApi.listTaskRelations(id, context());
    if (disposed || current !== sequence) return;
    requireCapability(result);
    items.value = result.items || [];
    canLink.value = result.canLink === true && result.readOnly !== true;
    orgRevision.value = result.orgRevision;
  } catch (reason) {
    if (!disposed && current === sequence) { error.value = serviceError(reason); items.value = []; canLink.value = false; }
  } finally { if (!disposed && current === sequence) loading.value = false; }
}

async function search(more = false) {
  if (!open.value || !canChange.value) return;
  const current = ++searchSequence, id = String(props.taskId), term = query.value;
  searching.value = true; searchError.value = "";
  if (!more) { candidates.value = []; nextCursor.value = null; }
  try {
    const result = await taskApi.searchTaskRelationCandidates(id, { q: term, after: more ? nextCursor.value : undefined });
    if (disposed || current !== searchSequence || !open.value || id !== String(props.taskId)) return;
    requireCapability(result);
    candidates.value = more ? [...candidates.value, ...(result.items || [])] : result.items || [];
    nextCursor.value = result.nextCursor || null;
    orgRevision.value = result.orgRevision;
  } catch (reason) {
    if (!disposed && current === searchSequence) searchError.value = serviceError(reason);
  } finally { if (!disposed && current === searchSequence) searching.value = false; }
}

async function toggleSearch() {
  if (!canChange.value) return;
  open.value = !open.value;
  pendingRemoval.value = null;
  if (open.value) { await nextTick(); searchInput.value?.focus(); search(); }
  else { ++searchSequence; clearTimeout(timer); addButton.value?.focus(); }
}

function closeSearch(event) {
  if (!open.value) return;
  event?.preventDefault(); event?.stopPropagation();
  if (!busy.value) { open.value = false; ++searchSequence; clearTimeout(timer); addButton.value?.focus(); }
}

async function confirmRemoval(item) {
  if (!canChange.value) return;
  pendingRemoval.value = item.id;
  await nextTick();
  panelRoot.value?.querySelector("[data-relation-confirm]")?.focus();
}

async function cancelRemoval(event) {
  if (!pendingRemoval.value) return;
  event?.preventDefault(); event?.stopPropagation();
  if (busy.value) return;
  const id = pendingRemoval.value;
  pendingRemoval.value = null;
  await nextTick();
  panelRoot.value?.querySelector(`[data-relation-id="${CSS.escape(String(id))}"] .task-relations-icon`)?.focus();
}

function focusCandidate(event, index = -1) {
  if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
  const buttons = [...(candidateList.value?.querySelectorAll("button[data-relation-candidate]") || [])];
  if (!buttons.length) return;
  event.preventDefault(); event.stopPropagation();
  const target = event.key === "Home" ? 0 : event.key === "End" ? buttons.length - 1
    : index < 0 ? (event.key === "ArrowUp" ? buttons.length - 1 : 0)
      : (index + (event.key === "ArrowUp" ? -1 : 1) + buttons.length) % buttons.length;
  buttons[target].focus();
}

async function change(action, item) {
  if (!canChange.value) return;
  const id = String(props.taskId), current = sequence;
  busy.value = true; emit("busy-change", true); error.value = ""; notice.value = "";
  ++searchSequence; clearTimeout(timer); searching.value = false;
  try {
    const result = await taskApi.changeTaskRelation(id, { action, targetTaskId: item.task.id,
      relationVersion: item.relationVersion, orgRevision: orgRevision.value });
    if (disposed || current !== sequence || id !== String(props.taskId)) return;
    requireCapability(result);
    emit("response-context", result);
    pendingRemoval.value = null;
    notice.value = action === "link" ? "已关联任务" : "已移除关联，两个任务均保留";
    open.value = false;
    await load();
    await nextTick(); addButton.value?.focus();
  } catch (reason) {
    if (!disposed && current === sequence) {
      const message = serviceError(reason);
      if (reason?.status === 409) {
        // Fetch a fresh relation version for review; never silently replay a stale command.
        await load();
        pendingRemoval.value = null;
        open.value = false;
      }
      error.value = message;
    }
  } finally {
    if (!disposed) { busy.value = false; emit("busy-change", false); }
  }
}

watch(query, () => {
  ++searchSequence; clearTimeout(timer);
  timer = setTimeout(() => search(), 200);
});
watch(() => [props.taskId, props.subjectUserId], () => {
  ++sequence; ++searchSequence; clearTimeout(timer);
  items.value = []; candidates.value = []; query.value = ""; open.value = false;
  pendingRemoval.value = null; notice.value = ""; canLink.value = false;
  load();
}, { immediate: true });
watch(() => props.readOnly, (value) => { if (value) { open.value = false; pendingRemoval.value = null; ++searchSequence; } });
onBeforeUnmount(() => { disposed = true; ++sequence; ++searchSequence; clearTimeout(timer); emit("busy-change", false); });
defineExpose({ reload: load });
</script>

<template>
  <section ref="panelRoot" class="task-relations" aria-label="关联任务" data-ai-surface="task.relations" :aria-busy="loading || busy">
    <header class="task-relations-heading">
      <h3><Link :size="16" aria-hidden="true" />关联任务</h3>
      <button v-if="canLink && !readOnly" ref="addButton" type="button" class="task-relations-button"
        :disabled="!canChange || loading" :aria-expanded="open" @click="toggleSearch">
        <Plus :size="14" aria-hidden="true" />关联任务
      </button>
    </header>
    <p v-if="loading" class="task-relations-message" role="status">正在加载关联任务…</p>
    <p v-else-if="!items.length && !error" class="task-relations-message">暂无关联任务</p>
    <div v-if="error" class="task-relations-error" role="alert">
      {{ error }} <button type="button" class="task-relations-text-button" :disabled="busy" @click="load">重试</button>
    </div>
    <p v-if="notice" class="task-relations-message" role="status">{{ notice }}</p>
    <ul v-if="items.length" class="task-relations-list">
      <li v-for="item in items" :key="item.id" :data-relation-id="item.id">
        <button type="button" class="task-relations-title" :disabled="busy || disabled"
          :aria-label="`打开关联任务：${item.task.content}`" @click="emit('open-task', item.task)">{{ item.task.content }}</button>
        <span class="task-relations-state">{{ item.task.workflowStateLabel }}</span>
        <button v-if="item.canRemove && !readOnly && pendingRemoval !== item.id" type="button" class="task-relations-icon"
          :disabled="!canChange" :aria-label="`移除与${item.task.content}的关联`" @click="confirmRemoval(item)">
          <X :size="14" aria-hidden="true" />
        </button>
        <div v-if="pendingRemoval === item.id" class="task-relations-confirm" role="group" aria-label="确认移除关联" @keydown.esc="cancelRemoval">
          <span>仅移除关联，保留两个任务</span>
          <button data-relation-confirm type="button" class="task-relations-text-button" :disabled="busy" @click="cancelRemoval">取消</button>
          <button type="button" class="task-relations-text-button is-danger" :disabled="!canChange" @click="change('unlink', item)">确认移除</button>
        </div>
      </li>
    </ul>
    <div v-if="open" class="task-relations-search" @keydown.esc="closeSearch">
      <label>搜索要关联的任务
        <input ref="searchInput" v-model="query" type="search" placeholder="输入任务标题或编号" :disabled="!canChange"
          @keydown="focusCandidate($event)" @keydown.enter.prevent="search()" />
      </label>
      <p v-if="searching" class="task-relations-message" role="status">正在搜索…</p>
      <div v-if="searchError" role="alert" class="task-relations-error">{{ searchError }}
        <button type="button" class="task-relations-text-button" :disabled="!canChange" @click="search()">重试搜索</button>
      </div>
      <p v-else-if="!searching && !candidates.length" class="task-relations-message">没有可关联的任务</p>
      <ul ref="candidateList" class="task-relations-candidates" aria-label="可关联的任务">
        <li v-for="(item, index) in candidates" :key="item.task.id">
          <button type="button" :disabled="!canChange" :data-relation-candidate="item.task.id"
            :aria-label="`关联：${item.task.content}`" @keydown="focusCandidate($event, index)" @click="change('link', item)">
            <span>{{ item.task.content }}</span><small>{{ item.task.assigneeDepartmentName || item.task.assigneeUserName || '未分配' }} · {{ item.task.workflowStateLabel }}</small>
          </button>
        </li>
      </ul>
      <button v-if="nextCursor" type="button" class="task-relations-text-button" :disabled="searching || !canChange" @click="search(true)">加载更多</button>
    </div>
  </section>
</template>

<style scoped>
.task-relations {
  --relations-gap: 8px; --relations-padding: 16px; --relations-control-height: 30px; --relations-list-height: 240px;
  border: 1px solid var(--task-border); border-radius: var(--task-radius); background: var(--task-surface);
  padding: var(--relations-padding); color: var(--task-body); font-size: 13px;
}
.task-relations-heading, .task-relations-heading h3, .task-relations-button { display: flex; align-items: center; gap: var(--relations-gap); }
.task-relations-heading { justify-content: space-between; }
.task-relations-heading h3 { margin: 0; font-size: inherit; font-weight: 600; }
.task-relations button { font: inherit; cursor: pointer; }
.task-relations button:disabled { opacity: .5; cursor: default; }
.task-relations-button, .task-relations-search input { border: 1px solid var(--task-border); border-radius: var(--task-radius); background: var(--task-surface); padding: 0 var(--relations-gap); min-height: var(--relations-control-height); color: var(--task-primary); }
.task-relations-message { margin: var(--relations-gap) 0 0; color: var(--task-muted); font-size: 12px; }
.task-relations-error { margin-top: var(--relations-gap); color: var(--task-danger); font-size: 12px; }
.task-relations-text-button, .task-relations-icon, .task-relations-title { border: 0; background: transparent; padding: 0; color: var(--task-primary); }
.task-relations-text-button { padding: 0 var(--relations-gap); min-height: var(--relations-control-height); }
.task-relations-list, .task-relations-candidates { list-style: none; margin: var(--relations-gap) 0 0; padding: 0; }
.task-relations-list > li { display: flex; align-items: center; gap: var(--relations-gap); flex-wrap: wrap; padding: var(--relations-gap) 0; border-top: 1px solid var(--task-border); }
.task-relations-title { flex: 1; min-width: 0; text-align: left; overflow-wrap: anywhere; }
.task-relations-title:hover { text-decoration: underline; }
.task-relations-state { color: var(--task-muted); font-size: 12px; }
.task-relations-icon { width: var(--relations-control-height); height: var(--relations-control-height); display: grid; place-items: center; }
.task-relations-confirm { display: flex; align-items: center; flex-wrap: wrap; justify-content: flex-end; width: 100%; color: var(--task-muted); font-size: 12px; }
.task-relations .is-danger { color: var(--task-danger); }
.task-relations-search { margin-top: var(--relations-gap); border-top: 1px solid var(--task-border); padding-top: var(--relations-gap); }
.task-relations-search label { display: flex; flex-direction: column; gap: var(--relations-gap); font-size: 12px; }
.task-relations-search input { box-sizing: border-box; width: 100%; color: var(--task-body); font: inherit; }
.task-relations-candidates { max-height: var(--relations-list-height); overflow: auto; }
.task-relations-candidates button { display: flex; width: 100%; gap: var(--relations-gap); align-items: center; text-align: left; border: 0; border-radius: var(--task-radius); background: var(--task-surface); padding: var(--relations-gap); color: var(--task-body); }
.task-relations-candidates button:hover, .task-relations-candidates button:focus-visible { background: var(--task-primary-soft); }
.task-relations-candidates button > span { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.task-relations-candidates small { flex-shrink: 0; color: var(--task-muted); font-size: 12px; }
</style>
