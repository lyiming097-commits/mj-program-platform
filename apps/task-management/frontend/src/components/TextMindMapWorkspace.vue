<script setup>
import { computed, nextTick, onBeforeUnmount, provide, ref, shallowReactive, watch } from "vue";
import { Plus, X } from "@lucide/vue";
import { apiGet, apiPut } from "@/api";
import TextMindMapPane from "./TextMindMapPane.vue";
import TextMindMapTabs from "./TextMindMapTabs.vue";
import { newId } from "@/textMindMap";
import { createTextMindMapSessions, textMindMapSessionsKey } from "@/textMindMapSessions";
import { writeTextMapPreference } from "@/textMindMapStorage";

const props = defineProps({ session: { type: Object, required: true }, initialId: { type: String, default: "" }, suspended: Boolean });
const emit = defineEmits(["document-change", "dirty-change", "busy-change", "toast"]);
const identity = JSON.stringify([props.session.userId, props.session.actorUserId || props.session.userId, Boolean(props.session.isProxying)]);
let tabId;
try {
  tabId = sessionStorage.getItem("mj-text-map-tab") || newId();
  sessionStorage.setItem("mj-text-map-tab", tabId);
} catch { tabId = newId(); }
const shared = createTextMindMapSessions({ identity, draftIdentity: `${identity}:${tabId}`, get: apiGet, put: apiPut });
provide(textMindMapSessionsKey, shared);
const panes = ref([{ key: "first", initialId: props.initialId, secondary: false }]);
const paneRefs = shallowReactive({}), focused = ref("first"), splitContent = ref(null), splitRatio = ref(.5), operating = ref(false);
let sequence = 0, resizePointer = null;
const split = computed(() => panes.value.length === 2);
const active = computed(() => paneRefs[focused.value]);
const otherId = computed(() => paneRefs[panes.value.find((pane) => pane.key !== focused.value)?.key]?.current?.id || "");
const sortedMaps = computed(() => [...shared.maps.value].sort((a, b) => a.sortOrder - b.sortOrder));
const modalOpen = computed(() => panes.value.some((pane) => paneRefs[pane.key]?.modalOpen));
const tabsDisabled = computed(() => operating.value || props.suspended || modalOpen.value || !active.value || active.value.tabsDisabled);
const statusText = shared.statusText;
const tabRename = ref(null);
watch(() => shared.dirty.value || Boolean(tabRename.value && tabRename.value.value !== tabRename.value.original),
  (value) => emit("dirty-change", value), { immediate: true });
watch(() => shared.busy.value || operating.value || Boolean(tabRename.value?.saving), (value) => emit("busy-change", value), { immediate: true });
function announceDocument(id) {
  writeTextMapPreference(identity, "last", id);
  emit("document-change", id);
}
function documentChanged(key, id) { if (key === focused.value) announceDocument(id); }
function beginTabRename(id) {
  if (tabsDisabled.value || tabRename.value) return;
  const row = shared.maps.value.find(row => row.id === id);
  if (!row) return;
  shared.commitEditors();
  tabRename.value = { id, value: row.title, original: row.title, saving: false, error: "" };
}
function cancelTabRename(restoreFocus = false) {
  const draft = tabRename.value;
  if (!draft || draft.saving) return;
  tabRename.value = null;
  if (restoreFocus) nextTick(() => document.getElementById(`text-map-tab-${draft.id}`)?.focus());
}
async function saveTabRename(restoreFocus = false) {
  const draft = tabRename.value;
  if (!draft || draft.saving) return;
  const title = draft.value.trim();
  if (!title) {
    if (restoreFocus) draft.error = "请填写脑图名称";
    else cancelTabRename();
    return;
  }
  if (title.length > 200) { draft.error = "脑图名称不能超过 200 个字"; return; }
  if (title === draft.original) { cancelTabRename(restoreFocus); return; }
  draft.saving = true; draft.error = "";
  try {
    const record = await shared.load(draft.id);
    if (!record || tabRename.value !== draft) return;
    record.current.value = { ...record.current.value, title };
    shared.publish(record);
    // Join the document's existing queue, including both panes and local
    // recovery. A rename must never replace the document or use a stale copy.
    tabRename.value = null;
    if (restoreFocus) nextTick(() => document.getElementById(`text-map-tab-${draft.id}`)?.focus());
    await record.saver.flush();
  } catch (error) {
    if (tabRename.value === draft) draft.error = error?.message || "脑图名称保存失败，请重试";
  } finally { draft.saving = false; }
}
function focusPane(key) {
  if (key === focused.value || props.suspended || modalOpen.value || operating.value) return;
  active.value?.commitEdit();
  focused.value = key;
  announceDocument(active.value?.current?.id || "");
}
async function openInPane(id, side) {
  if (tabsDisabled.value || !id) return;
  shared.commitEditors();
  operating.value = true;
  try {
    if (!split.value) {
      const key = `pane-${++sequence}`;
      panes.value.push({ key, initialId: id, secondary: true });
      focused.value = key;
      splitRatio.value = .5;
      await nextTick();
    } else {
      const key = panes.value[side === "left" ? 0 : 1].key;
      focused.value = key;
      await paneRefs[key]?.openMap(id);
      announceDocument(paneRefs[key]?.current?.id || "");
    }
  } finally { operating.value = false; }
}
async function closePane(key) {
  if (!split.value || tabsDisabled.value) return;
  operating.value = true;
  try {
    if (!(await paneRefs[key]?.finishSaving())) return;
    panes.value = panes.value.filter((pane) => pane.key !== key);
    focused.value = panes.value[0].key;
    announceDocument(active.value?.current?.id || "");
    await nextTick();
    document.getElementById(`text-map-tab-${active.value?.current?.id}`)?.focus();
  } finally { operating.value = false; }
}
function setRatio(value) {
  const width = splitContent.value?.clientWidth || 1000;
  const minimum = Math.min(300 / width, .5);
  splitRatio.value = Math.max(minimum, Math.min(1 - minimum, value));
}
function resize(event) {
  if (event.pointerId !== resizePointer) return;
  const rect = splitContent.value?.getBoundingClientRect();
  if (rect?.width) setRatio((event.clientX - rect.left) / rect.width);
}
function stopResize() {
  resizePointer = null;
  window.removeEventListener("pointermove", resize);
  window.removeEventListener("pointerup", stopResize);
  window.removeEventListener("pointercancel", stopResize);
  window.removeEventListener("blur", stopResize);
}
function startResize(event) {
  if (event.button !== 0 || props.suspended || modalOpen.value) return;
  event.preventDefault(); resizePointer = event.pointerId;
  window.addEventListener("pointermove", resize);
  window.addEventListener("pointerup", stopResize);
  window.addEventListener("pointercancel", stopResize);
  window.addEventListener("blur", stopResize);
}
function resizeKey(event) {
  if (props.suspended || modalOpen.value || !["ArrowLeft", "ArrowRight", "Home"].includes(event.key)) return;
  event.preventDefault();
  setRatio(event.key === "Home" ? .5 : splitRatio.value + (event.key === "ArrowRight" ? .05 : -.05));
}
watch(() => props.initialId, (id) => {
  if (id && id !== active.value?.current?.id && !tabsDisabled.value) void active.value?.activateMap(id);
});
onBeforeUnmount(() => { stopResize(); shared.dispose(); emit("dirty-change", false); emit("busy-change", false); });
defineExpose({ discardDraft: () => { cancelTabRename(); return shared.discard(); } });
</script>

<template>
  <section class="text-map-shell" aria-label="文本脑图">
    <div ref="splitContent" class="text-map-panes" :class="{ 'is-split': split }" :style="{ '--text-map-split-left': `${splitRatio * 100}%` }">
      <template v-for="(pane, index) in panes" :key="pane.key">
        <div v-if="index" class="text-map-divider" role="separator" tabindex="0" aria-label="调整左右脑图宽度" aria-orientation="vertical"
          :aria-valuenow="Math.round(splitRatio * 100)" :aria-valuemin="0" :aria-valuemax="100"
          @pointerdown="startResize" @keydown="resizeKey"><span /></div>
        <section class="text-map-pane" :aria-label="split ? (index ? '右侧脑图' : '左侧脑图') : '脑图编辑区'"
          @pointerdown.capture="focusPane(pane.key)" @focusin="focusPane(pane.key)">
          <header v-if="split" class="text-map-pane-heading" :class="{ 'is-focused': focused === pane.key }">
            <span>{{ index ? '右侧' : '左侧' }} · {{ paneRefs[pane.key]?.current?.title || '文本脑图' }}</span>
            <button type="button" :disabled="tabsDisabled" :aria-label="index ? '关闭右侧脑图' : '关闭左侧脑图'" @click="closePane(pane.key)"><X :size="14" /></button>
          </header>
          <TextMindMapPane :ref="(value) => { if (value) paneRefs[pane.key] = value; else delete paneRefs[pane.key]; }"
            :initial-id="pane.initialId" :secondary="pane.secondary" :pane-key="pane.key"
            :suspended="suspended || (modalOpen && !paneRefs[pane.key]?.modalOpen)"
            @document-change="documentChanged(pane.key, $event)" @toast="emit('toast', $event)" />
        </section>
      </template>
    </div>
    <footer class="text-map-footer">
      <TextMindMapTabs :maps="sortedMaps" :current-id="active?.current?.id || ''" :other-id="otherId" :split-active="split" :disabled="tabsDisabled || !!tabRename"
        :rename-state="tabRename" @rename="beginTabRename" @rename-input="tabRename.value = $event"
        @rename-save="saveTabRename" @rename-cancel="cancelTabRename"
        @activate="active?.activateMap($event)" @delete="active?.requestDelete($event)" @reorder="active?.reorderMap($event)"
        @copy="active?.copyMap($event)" @deleted="active?.openDeleted()" @alongside="openInPane($event, 'right')"
        @left="openInPane($event, 'left')" @right="openInPane($event, 'right')" />
      <button type="button" aria-label="新建文本脑图" title="新建文本脑图" :disabled="tabsDisabled || !!active?.loadError" @click="active?.createMap()"><Plus :size="16" /></button>
      <span v-if="sortedMaps.length" class="text-map-save" role="status" aria-live="polite" data-ai-status="text-map.save">{{ statusText }}</span>
    </footer>
  </section>
</template>

<style scoped>
.text-map-shell { --map-footer-height: 36px; --map-control-size: 28px; --map-pane-heading-height: 32px; --map-divider-width: 6px; display: flex; flex: 1; flex-direction: column; min-width: 0; min-height: 0; height: 100%; color: var(--task-text); background: var(--task-surface); }
.text-map-panes { display: flex; flex: 1; min-width: 0; min-height: 0; overflow: hidden; }
.text-map-panes.is-split { display: grid; grid-template-columns: minmax(0, calc(var(--text-map-split-left) - var(--map-divider-width) / 2)) var(--map-divider-width) minmax(0, 1fr); }
.text-map-pane { display: flex; flex: 1; flex-direction: column; min-width: 0; min-height: 0; container-type: inline-size; }
.text-map-pane-heading { display: flex; flex: 0 0 var(--map-pane-heading-height); align-items: center; justify-content: space-between; gap: 8px; padding: 0 8px 0 12px; border-bottom: 1px solid var(--task-border); background: var(--task-surface-soft); color: var(--task-muted); font-size: 12px; }
.text-map-pane-heading.is-focused { box-shadow: inset 3px 0 var(--task-primary); color: var(--task-primary); }
.text-map-pane-heading span { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.text-map-pane-heading button { display: inline-flex; align-items: center; justify-content: center; width: var(--map-control-size); height: var(--map-control-size); border: 0; border-radius: 4px; background: transparent; color: inherit; cursor: pointer; }
.text-map-pane-heading button:hover { background: var(--task-primary-soft); }
.text-map-pane-heading button:disabled { opacity: .45; cursor: default; }
.text-map-divider { display: flex; align-items: center; justify-content: center; z-index: 2; border-inline: 1px solid var(--task-border); background: var(--task-surface-soft); cursor: col-resize; touch-action: none; }
.text-map-divider span { width: 2px; height: var(--map-pane-heading-height); border-radius: 2px; background: var(--task-muted); }
.text-map-divider:hover, .text-map-divider:focus-visible { background: var(--task-primary-soft); outline: none; }
.text-map-divider:hover span, .text-map-divider:focus-visible span { background: var(--task-primary); }
.text-map-footer { display: flex; flex: 0 0 var(--map-footer-height); min-width: 0; align-items: center; gap: 6px; padding: 3px 10px; border-top: 1px solid var(--task-border); background: var(--task-surface-soft); }
.text-map-footer > button { display: inline-flex; align-items: center; justify-content: center; flex-shrink: 0; height: var(--map-control-size); border: 1px solid var(--task-border); border-radius: 5px; padding: 3px 8px; background: var(--task-surface); color: var(--task-body); cursor: pointer; }
.text-map-footer > button:hover:not(:disabled) { color: var(--task-primary); background: var(--task-primary-soft); }
.text-map-footer > button:disabled { opacity: .45; cursor: default; }
.text-map-footer > button:focus-visible, .text-map-pane-heading button:focus-visible { outline: 2px solid var(--task-primary); outline-offset: 2px; }
.text-map-save { margin-left: auto; white-space: nowrap; color: var(--task-muted); font-size: 12px; }
</style>
