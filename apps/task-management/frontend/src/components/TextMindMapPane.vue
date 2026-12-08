<script setup>
import { computed, inject, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, useId, watch } from "vue";
import { GitBranch, Keyboard, Maximize, Minus, Plus, Redo2, RotateCcw, Search, Settings2, Undo2, X } from "@lucide/vue";
import { PlatformDetailDrawer } from "@platform-ui";
import { apiGet, apiPut } from "@/api";
import MindMapCanvas from "@/components/MindMapCanvas.vue";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import { addTextNode, canvasTextTree, clone, copyTextBranches, deleteTextNodes, moveTextNodes,
  newId, newTextDocument, nextTextMindMapTitle, pasteTextBranches, selectedRoots, textDocumentDepth, textTreeIndex } from "@/textMindMap";
import { htmlOutline, pasteTextOutline, readOutlineClipboard, readOutlineEvent, textOutline, writeOutlineClipboard } from "@/textMindMapClipboard";
import { emptyTextSaveState, textMindMapSessionsKey } from "@/textMindMapSessions";
import { retryTextMindMapOperation } from "@/textMindMapSaver";
import { readTextMapPreference, textDraftStorage, writeTextMapPreference } from "@/textMindMapStorage";
import { focusModeCollapsedTreeNodeIds } from "@/treeLayout";

const SETTINGS_WIDTH = 214, SETTINGS_HEIGHT = 105, SETTINGS_INSET = 8;
const TEXT_MINIMAP_BOTTOM_INSET = 60; // Leave room for the zoom controls below the overview.
const TEXT_COLLAPSE_MODE = "single-level";

const props = defineProps({ initialId: { type: String, default: "" }, suspended: Boolean, secondary: Boolean, paneKey: String });
const emit = defineEmits(["document-change", "toast"]);
const shared = inject(textMindMapSessionsKey);
const { identity, draftIdentity, maps, supportsBranchSides, managing, creating, patchList, draftIndex, indexDraft } = shared;
const record = shallowRef(null), loading = ref(true), loadError = ref("");
const current = computed({ get: () => record.value?.current.value || null, set: (value) => { if (record.value) record.value.current.value = value; } });
const saveState = computed(() => record.value?.state.value || emptyTextSaveState());
const undoStack = computed({ get: () => record.value?.undo.value || [], set: (value) => { if (record.value) record.value.undo.value = value; } });
const redoStack = computed({ get: () => record.value?.redo.value || [], set: (value) => { if (record.value) record.value.redo.value = value; } });
const panelTitleId = useId();
const selected = ref([]), collapsed = ref([]), zoom = ref(1), canvas = ref(null), searchInput = ref(null);
const initialViewport = ref(null);
const rename = ref({}), search = ref(""), searchIndex = ref(0);
const deletedOpen = ref(false), helpOpen = ref(false), deleted = ref([]), deleteTarget = ref(null);
const deletedLoading = ref(false), deletedError = ref(""), operationError = ref("");
const menu = ref(null), menuRef = ref(null);
const settingsId = useId(), settingsOpen = ref(false), settingsTrigger = ref(null), settingsPanel = ref(null), firstSetting = ref(null);
const settingsPosition = ref({});
const focusMode = computed(() => record.value?.displayPreferences.value?.focusMode === true);
const showGlobalMinimap = computed(() => record.value?.displayPreferences.value?.showGlobalMinimap === true);
const clipboardBusy = ref(false);
let saver, disposed = false, loadSequence = 0, editBaseline = null, viewTimer, clickAway, loadTargetId = "";
const endpoint = "/api/task-management/text-mindmaps";
const tree = computed(() => current.value ? canvasTextTree(current.value.document, current.value.id) : null);
const primary = computed(() => selected.value.at(-1) || "");
const matches = computed(() => {
  const query = search.value.trim().toLocaleLowerCase();
  return query ? current.value?.document.nodes.filter((node) => node.text.toLocaleLowerCase().includes(query)).map((node) => node.id) || [] : [];
});
const matchId = computed(() => matches.value[searchIndex.value % Math.max(1, matches.value.length)] || "");
const sortedMaps = computed(() => [...maps.value].sort((a, b) => a.sortOrder - b.sortOrder));
const mutable = computed(() => Boolean(current.value) && !loading.value && !managing.value && !props.suspended);
const tabsDisabled = computed(() => loading.value || managing.value || creating.value || props.suspended || !!deleteTarget.value || deletedOpen.value || helpOpen.value);

function publish() {
  if (!disposed) shared.publish(record.value);
}
function rememberView() {
  if (!current.value) return;
  const value = {
    collapseMode: TEXT_COLLAPSE_MODE,
    collapsed: collapsed.value, zoom: zoom.value, viewport: canvas.value?.captureViewport(), selected: selected.value,
  };
  writeTextMapPreference(identity, `view:${current.value.id}:${props.paneKey}`, value);
  writeTextMapPreference(identity, `view:${current.value.id}`, value);
}
function scheduleViewSave() { clearTimeout(viewTimer); viewTimer = setTimeout(rememberView, 180); }
function focusNode(id = primary.value) { nextTick(() => canvas.value?.focusNodeControl(id)); }
function ancestors(id) {
  const { byId } = textTreeIndex(current.value.document), result = [];
  let node = byId.get(id);
  while (node?.parentId) { result.unshift(node.parentId); node = byId.get(node.parentId); }
  return result;
}
function reveal(id) {
  const path = ancestors(id);
  collapsed.value = collapsed.value.filter((value) => !path.includes(value));
  nextTick(() => canvas.value?.locateNode(id, path));
}
function recordUndo(document = current.value.document) {
  undoStack.value = [...undoStack.value.slice(-39), clone(document)];
  redoStack.value = [];
}
function showNotice(message, tone = "warning") {
  emit("toast", { message, tone });
}
function changeDocument(document, { undo = true } = {}) {
  if (!mutable.value) return false;
  // Undo restores content, never downgrades a document already using side data.
  document = { ...document, schemaVersion: Math.max(document.schemaVersion, current.value.document.schemaVersion) };
  if (document.nodes.length > 10000 || textDocumentDepth(document) > 128) {
    showNotice("这张脑图已达到节点或层级上限，请拆分为多张脑图");
    return false;
  }
  if (undo) recordUndo();
  current.value = { ...current.value, document };
  publish();
  return true;
}
function select(id, _node, options = {}) {
  closeMenu(false);
  if (!id) return;
  if (options.additive) selected.value = selected.value.includes(id) ? selected.value.filter((value) => value !== id) : [...selected.value, id];
  else selected.value = [id];
  scheduleViewSave();
}
function selectBox(value) {
  selected.value = value.additive ? [...new Set([...selected.value, ...value.ids])] : value.ids;
  scheduleViewSave();
}
function collapseBranches(ids, { openRoots = false, base = collapsed.value } = {}) {
  const { children } = textTreeIndex(current.value.document);
  const next = new Set(base), roots = new Set(ids), pending = [...roots];
  while (pending.length) {
    const id = pending.pop(), childIds = children.get(id) || [];
    if (openRoots && roots.has(id)) next.delete(id);
    else if (childIds.length) next.add(id);
    pending.push(...childIds);
  }
  return [...next];
}
function toggle(id, { source = "" } = {}) {
  if (!current.value) return;
  const wasCollapsed = collapsed.value.includes(id);
  const focused = focusMode.value && source === "branch-control" ? focusModeCollapsedTreeNodeIds(tree.value, id) : null;
  // Hidden descendants must not retain expansion from an earlier visit.
  collapsed.value = collapseBranches([id], { openRoots: wasCollapsed, base: focused || collapsed.value });
  scheduleViewSave();
}
function closeSettings({ refocus = false } = {}) {
  if (!settingsOpen.value) return;
  settingsOpen.value = false;
  if (refocus) nextTick(() => settingsTrigger.value?.focus({ preventScroll: true }));
}
function toggleSettings() {
  if (settingsOpen.value) { closeSettings({ refocus: true }); return; }
  closeMenu(false);
  const rect = settingsTrigger.value?.getBoundingClientRect();
  if (!rect) return;
  const width = Math.min(SETTINGS_WIDTH, window.innerWidth - SETTINGS_INSET * 2);
  settingsPosition.value = {
    width: `${width}px`,
    left: `${Math.max(SETTINGS_INSET, Math.min(rect.right - width, window.innerWidth - width - SETTINGS_INSET))}px`,
    top: `${Math.max(SETTINGS_INSET, rect.bottom + SETTINGS_INSET + SETTINGS_HEIGHT <= window.innerHeight
      ? rect.bottom + SETTINGS_INSET : rect.top - SETTINGS_HEIGHT - SETTINGS_INSET)}px`,
  };
  settingsOpen.value = true;
  nextTick(() => firstSetting.value?.focus({ preventScroll: true }));
}
function updateDisplayPreference(key, event) {
  if (!current.value || props.suspended) return;
  const value = { ...record.value.displayPreferences.value, [key]: event.currentTarget.checked === true };
  record.value.displayPreferences.value = value;
  writeTextMapPreference(identity, `settings:${current.value.id}`, value);
}
function settingsFocusOut(event) {
  if (!settingsPanel.value?.contains(event.relatedTarget) && event.relatedTarget !== settingsTrigger.value) closeSettings();
}
function startEdit({ nodeId, initialText }) {
  if (!mutable.value) return;
  const node = current.value.document.nodes.find((value) => value.id === nodeId);
  if (!node) return;
  editBaseline = clone(current.value.document);
  selected.value = [nodeId];
  rename.value = { nodeId, kind: nodeId === current.value.document.rootId ? "view-root" : "category", value: node.text };
  if (initialText !== undefined) {
    rename.value.selection = "end";
    inputText(initialText);
  }
}
function inputText(value) {
  rename.value = { ...rename.value, value };
  const document = { ...current.value.document, nodes: current.value.document.nodes.map((node) => node.id === rename.value.nodeId ? { ...node, text: value } : node) };
  changeDocument(document, { undo: false });
}
function finishEdit({ reason = "submit" } = {}) {
  const id = rename.value.nodeId;
  if (!id) return;
  // Entering an editor is not an operation. Preserve redo until a changed
  // edit is committed; cancelled edits restore the baseline without history.
  // Creating a node already recorded its complete pre-creation snapshot.
  if (editBaseline && rename.value.mode !== "create"
      && JSON.stringify(editBaseline) !== JSON.stringify(current.value.document)) recordUndo(editBaseline);
  rename.value = {};
  editBaseline = null;
  if (reason === "tab" || reason === "enter") addNode(reason === "tab" ? "child" : "sibling", id);
  else if (reason !== "pane-switch") focusNode(id);
}
function cancelEdit() {
  if (editBaseline) changeDocument(editBaseline, { undo: false });
  const id = rename.value.nodeId;
  rename.value = {};
  editBaseline = null;
  if (current.value?.document.nodes.some((node) => node.id === id)) focusNode(id);
}
function addNode(relation = "child", targetId = primary.value || current.value?.document.rootId) {
  if (!mutable.value) return;
  closeMenu(false);
  try {
    const baseline = clone(current.value.document), result = addTextNode(baseline, targetId, relation);
    if (!changeDocument(result.document)) return;
    editBaseline = baseline;
    collapsed.value = collapsed.value.filter((id) => id !== result.parentId);
    selected.value = [result.id];
    rename.value = { nodeId: result.id, kind: "category", value: "", mode: "create" };
    reveal(result.id);
  } catch (reason) { showNotice(reason.message); }
}
function move(payload) {
  if (!mutable.value) return;
  try {
    const result = moveTextNodes(current.value.document, payload.sourceIds || [payload.sourceId], payload.targetId, payload.placement, payload.side || undefined);
    if (!changeDocument(result.document)) return;
    collapsed.value = collapsed.value.filter((id) => id !== result.parentId);
    selected.value = result.ids;
    focusNode();
    return true;
  } catch (reason) { showNotice(reason.message); }
}
async function copy(mode = "copy", event) {
  if (!mutable.value || !selected.value.length || clipboardBusy.value) return;
  const sourceRecord = record.value, sourceDocument = current.value.document;
  const roots = selectedRoots(sourceDocument, selected.value, { includeRoot: true });
  if (!roots.length) return;
  const text = textOutline(sourceDocument, roots), html = htmlOutline(sourceDocument, roots);
  clipboardBusy.value = true;
  try {
    await writeOutlineClipboard(text, { event, html });
    if (disposed) return;
    if (mode === "cut") {
      // A delayed clipboard write must never delete newer edits or a different map.
      if (!mutable.value || record.value !== sourceRecord || current.value.document !== sourceDocument || rename.value.nodeId) {
        showNotice("内容已复制；脑图已切换或内容发生变化，原节点已保留");
        return;
      }
      // Copy the central root too, but delete only its descendant branches.
      const includesRoot = roots.includes(sourceDocument.rootId);
      const removalRoots = includesRoot
        ? sourceDocument.nodes.filter((node) => node.parentId === sourceDocument.rootId).map((node) => node.id)
        : roots;
      const parent = includesRoot ? sourceDocument.rootId : sourceDocument.nodes.find((node) => node.id === roots[0]).parentId;
      // A lone root is copy-only: do not add an empty undo or save operation.
      if (removalRoots.length && !changeDocument(deleteTextNodes(sourceDocument, removalRoots))) return;
      selected.value = [parent];
      closeMenu(false);
      focusNode();
    } else if (record.value === sourceRecord) closeMenu();
  } catch (reason) { showNotice(reason.message); }
  finally { clipboardBusy.value = false; }
}
async function paste(targetId = primary.value || current.value?.document.rootId, event) {
  if (!mutable.value || clipboardBusy.value) return;
  const mapId = current.value.id, targetRecord = record.value;
  clipboardBusy.value = true;
  try {
    const value = event?.clipboardData ? readOutlineEvent(event) : await readOutlineClipboard();
    if (disposed || !mutable.value || current.value.id !== mapId || record.value !== targetRecord || rename.value.nodeId) return;
    const result = pasteTextOutline(current.value.document, value.text, targetId, { html: value.html });
    if (!changeDocument(result.document)) return;
    collapsed.value = collapsed.value.filter((id) => id !== result.parentId);
    selected.value = result.ids;
    focusNode();
    closeMenu(false);
  } catch (reason) {
    showNotice(reason.name === "NotAllowedError" ? "浏览器未允许读取剪贴板，请选中目标节点后按 Ctrl+V（Mac：⌘V）粘贴" : reason.message);
  } finally { clipboardBusy.value = false; }
}
function treeClipboardEvent(event) {
  if (event.target.closest?.("input,textarea,[contenteditable=true]")) return;
  if (!mutable.value || rename.value.nodeId || deletedOpen.value || helpOpen.value || deleteTarget.value) return;
  if (!event.target.closest?.(".mind-canvas") && !menuRef.value?.contains(event.target)) return;
  event.preventDefault(); event.stopPropagation();
  if (event.type === "paste") void paste(undefined, event);
  else void copy(event.type === "cut" ? "cut" : "copy", event);
}
function removeNodes() {
  if (!mutable.value) return;
  const roots = selectedRoots(current.value.document, selected.value);
  if (!roots.length) { showNotice("根节点不能删除"); return; }
  const parent = current.value.document.nodes.find((node) => node.id === roots[0])?.parentId;
  changeDocument(deleteTextNodes(current.value.document, roots));
  selected.value = parent ? [parent] : [];
  closeMenu(false);
  focusNode();
}
function history(direction) {
  if (!mutable.value || rename.value.nodeId) return;
  const from = direction === "undo" ? undoStack : redoStack, to = direction === "undo" ? redoStack : undoStack;
  if (!from.value.length) return;
  to.value = [...to.value, clone(current.value.document)];
  const document = from.value.at(-1);
  from.value = from.value.slice(0, -1);
  changeDocument(document, { undo: false });
  selected.value = selected.value.filter((id) => document.nodes.some((node) => node.id === id));
  focusNode();
}
function openMenu(payload) {
  if (!mutable.value) return;
  if (!selected.value.includes(payload.id)) selected.value = [payload.id];
  menu.value = { left: payload.clientX, top: payload.clientY, trigger: payload.trigger };
  nextTick(() => {
    const rect = menuRef.value?.getBoundingClientRect();
    if (!rect || !menu.value) return;
    menu.value.left = Math.max(8, Math.min(menu.value.left, window.innerWidth - rect.width - 8));
    menu.value.top = Math.max(8, Math.min(menu.value.top, window.innerHeight - rect.height - 8));
    menuRef.value.querySelector("button")?.focus();
  });
}
function closeMenu(restore = true) {
  const trigger = menu.value?.trigger;
  menu.value = null;
  if (restore && trigger?.isConnected) trigger.focus();
}
function menuKey(event) {
  if ((event.ctrlKey || event.metaKey) && !event.altKey && ["c", "x", "v"].includes(event.key.toLowerCase())) return;
  const buttons = [...menuRef.value.querySelectorAll("button:not(:disabled)")];
  const index = buttons.indexOf(document.activeElement);
  if (["ArrowLeft", "ArrowRight"].includes(event.key)) {
    const row = document.activeElement?.closest(".text-map-menu-options");
    if (!row) return;
    const options = [...row.querySelectorAll("button:not(:disabled)")];
    event.preventDefault();
    options[(options.indexOf(document.activeElement) + (event.key === "ArrowRight" ? 1 : -1) + options.length) % options.length]?.focus();
  } else if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
    event.preventDefault();
    const next = event.key === "Home" ? 0 : event.key === "End" ? buttons.length - 1 : (index + (event.key === "ArrowDown" ? 1 : -1) + buttons.length) % buttons.length;
    buttons[next]?.focus();
  } else if (["Escape", "Tab"].includes(event.key)) { event.preventDefault(); closeMenu(); }
}
function searchNext(step = 1) {
  if (!matches.value.length) return;
  searchIndex.value = (searchIndex.value + step + matches.value.length) % matches.value.length;
  selected.value = [matchId.value];
  reveal(matchId.value);
}
watch(search, () => { searchIndex.value = 0; if (matchId.value) reveal(matchId.value); });
function hotkey(event) {
  if (props.suspended || deletedOpen.value || helpOpen.value || deleteTarget.value || managing.value) return;
  if (settingsOpen.value) {
    if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); closeSettings({ refocus: true }); }
    return;
  }
  if (event.target.closest?.(".text-map-tabs")) return;
  const control = event.ctrlKey || event.metaKey, key = event.key.toLowerCase();
  if (control && key === "s") { event.preventDefault(); void saver?.flush({ retry: true }); return; }
  if (control && key === "f") { event.preventDefault(); searchInput.value?.focus(); return; }
  if (event.target.closest?.("input,textarea,[contenteditable=true]")) return;
  if (control && !event.altKey && ["c", "x", "v"].includes(key) && event.target.closest?.(".mind-canvas")) {
    // Let the browser dispatch real clipboard events, without canvas's internal clipboard handler.
    event.stopPropagation();
    return;
  }
  if (event.altKey && event.shiftKey && ["ArrowLeft", "ArrowRight"].includes(event.key) && selected.value.length) {
    event.preventDefault(); event.stopPropagation();
    move({ sourceIds: selected.value, targetId: current.value.document.rootId, placement: "inside", side: event.key === "ArrowLeft" ? "left" : "right" });
    return;
  }
  const composing = event.isComposing || event.keyCode === 229 || event.key === "Process";
  if (!control && !event.altKey && !rename.value.nodeId && selected.value.length === 1
    && event.target.closest?.(".mind-canvas") && (composing || event.key.length === 1)) {
    if (!composing) event.preventDefault();
    event.stopPropagation();
    startEdit({ nodeId: primary.value, initialText: composing ? "" : event.key });
    return;
  }
  if (event.isComposing) return;
  if (event.key === "F2" && primary.value) { event.preventDefault(); startEdit({ nodeId: primary.value }); return; }
  if (control && ["z", "y"].includes(key)) {
    event.preventDefault(); event.stopPropagation(); history(key === "y" || event.shiftKey ? "redo" : "undo");
  } else if (event.key === "Delete" || event.key === "Backspace") {
    event.preventDefault(); removeNodes();
  }
}
async function finishSaving() {
  if (!(await shared.flush(current.value?.id))) { showNotice("草稿尚未保存，请重试保存或将草稿另存为新脑图"); return false; }
  return true;
}
function showRecord(value) {
  if (!value || disposed) return;
  closeSettings();
  record.value = value;
  saver = value.saver;
  const row = current.value;
  rename.value = {}; editBaseline = null; search.value = "";
  const view = readTextMapPreference(identity, `view:${row.id}:${props.paneKey}`,
    readTextMapPreference(identity, `view:${row.id}`, {}));
  const ids = new Set(current.value.document.nodes.map((node) => node.id));
  const parentIds = new Set(current.value.document.nodes.map((node) => node.parentId).filter(Boolean));
  const restoreCollapse = view.collapseMode === TEXT_COLLAPSE_MODE && Array.isArray(view.collapsed);
  // Old preferences may contain an entirely expanded tree. Start them folded once;
  // subsequent visits still restore each pane's own browsing state.
  collapsed.value = (restoreCollapse ? view.collapsed : [...parentIds]).filter((id) => ids.has(id));
  selected.value = (restoreCollapse && Array.isArray(view.selected) ? view.selected : [row.document.rootId]).filter((id) => ids.has(id));
  zoom.value = Math.max(0.3, Math.min(2, Number(view.zoom) || 1));
  initialViewport.value = restoreCollapse ? view.viewport || null : null;
  emit("document-change", row.id);
  shared.prune();
}
function install(row, recovered) { showRecord(shared.install(row, recovered)); }
async function openMap(id, { skipSave = false } = {}) {
  if (!id || (id === current.value?.id && !loadError.value)) return;
  if (!skipSave && !(await finishSaving())) return;
  rememberView();
  const sequence = ++loadSequence;
  loadTargetId = id;
  loading.value = true; loadError.value = ""; closeMenu(false);
  try {
    const value = await shared.load(id);
    if (disposed || sequence !== loadSequence) return;
    showRecord(value);
  } catch (reason) {
    if (!disposed && sequence === loadSequence) loadError.value = reason.message || "脑图加载失败";
  } finally { if (!disposed && sequence === loadSequence) loading.value = false; }
}
async function loadList() {
  loading.value = true; loadError.value = "";
  try {
    const preferred = props.initialId || readTextMapPreference(identity, "last", "");
    const localDrafts = draftIndex();
    // A remembered document and its lightweight tab list can arrive together.
    // Only the selected body is requested; permissions still come from the API.
    const prefetch = preferred && !localDrafts.some((row) => row.id === preferred)
      ? apiGet(`${endpoint}/${encodeURIComponent(preferred)}`).then((data) => data.item).catch(() => null) : Promise.resolve(null);
    const [data, prefetched] = await Promise.all([apiGet(endpoint), prefetch]);
    if (disposed) return;
    supportsBranchSides.value = data.capabilities?.branchSides === true;
    const drafts = localDrafts.filter((row) => !data.items.some((item) => item.id === row.id));
    maps.value = [...data.items, ...drafts];
    const id = maps.value.some((row) => row.id === preferred) ? preferred : sortedMaps.value[0]?.id;
    if (id && prefetched?.id === id) {
      const recovered = await textDraftStorage(draftIdentity, id).catch(() => null);
      if (!disposed) install(prefetched, recovered);
    } else if (id) await openMap(id, { skipSave: true });
    else {
      loading.value = false;
      await createMap();
    }
  } catch (reason) {
    if (!disposed) loadError.value = Number(reason.status) === 404
      ? "文本脑图服务尚未启用，请在服务发布后重试" : reason.message || "脑图列表加载失败";
  } finally { if (!disposed) loading.value = false; }
}
async function createMap(source = null, { salvage = false } = {}) {
  if (creating.value || disposed) return;
  creating.value = true;
  try {
    if (!salvage && !(await finishSaving())) return;
    if (disposed) return;
    rememberView();
    if (salvage) {
      const original = current.value;
      shared.commitEditors(original.id);
      await shared.discard(original.id);
      if (!original.revision) {
        maps.value = maps.value.filter((row) => row.id !== original.id);
      }
      // Other panes must also release the discarded queue. The original can
      // then be reopened from the server without resurrecting its old draft.
      await shared.remove(original.id, "");
    }
    const id = newId(), document = newTextDocument();
    const content = source ? pasteTextBranches(document, copyTextBranches(source.document, [source.document.rootId]), document.rootId) : null;
    // A document copy gets a fresh root and fresh node IDs, without an extra wrapper.
    let copied = content?.document;
    if (copied) {
      copied.nodes = copied.nodes.filter((node) => node.id !== document.rootId);
      copied.rootId = content.ids[0];
      copied.nodes.find((node) => node.id === copied.rootId).parentId = "";
    }
    const row = { id, title: source ? `${source.title.slice(0, 194)}（副本）` : nextTextMindMapTitle(maps.value), document: copied || document,
      revision: 0, sortOrder: (sortedMaps.value.at(-1)?.sortOrder || 0) + 1024 };
    indexDraft(row);
    install(row);
    deletedOpen.value = false;
    await nextTick();
    if (!source) startEdit({ nodeId: row.document.rootId });
  } finally { creating.value = false; }
}
function renameMap(value) {
  if (!current.value) return;
  const title = value.trim();
  if (!title || title.length > 200) { showNotice("脑图名称需要 1～200 个字"); return; }
  current.value = { ...current.value, title };
  publish();
}
async function activateMap(id) {
  if (tabsDisabled.value) return;
  managing.value = true;
  try {
    await openMap(id);
    if (!disposed) nextTick(() => document.getElementById(`text-map-tab-${current.value?.id}`)?.focus());
  } finally { managing.value = false; }
}
async function reorderMap({ id, targetId, after }) {
  if (tabsDisabled.value || id === targetId) return;
  const before = sortedMaps.value, rows = before.filter((row) => row.id !== id);
  const moving = before.find((row) => row.id === id), target = rows.findIndex((row) => row.id === targetId);
  if (!moving || target < 0) return;
  const insertion = target + Number(after);
  rows.splice(insertion, 0, moving);
  if (rows.every((row, index) => row.id === before[index].id)) return;
  const left = rows[insertion - 1]?.sortOrder ?? rows[insertion + 1].sortOrder - 2048;
  const right = rows[insertion + 1]?.sortOrder ?? left + 2048;
  const order = (left + right) / 2;
  if (!(left < order && order < right) || Math.abs(order) > 1e15) {
    showNotice("相邻脑图的排序过于接近，请先移到列表两端再调整"); return;
  }
  managing.value = true;
  try {
    // Reuse the selected document's durable save queue and draft recovery.
    // Dropping an inactive tab selects it before saving its new position.
    if (!(await finishSaving()) || disposed) return;
    if (current.value?.id !== id) await openMap(id, { skipSave: true });
    if (disposed || loadError.value || current.value?.id !== id) return;
    current.value = { ...current.value, sortOrder: order };
    publish();
    nextTick(() => document.getElementById(`text-map-tab-${id}`)?.focus());
  } finally { managing.value = false; }
}
async function copyMap(id) {
  if (tabsDisabled.value) return;
  managing.value = true;
  try {
    if (!(await finishSaving()) || disposed) return;
    if (current.value?.id !== id) await openMap(id, { skipSave: true });
    if (!disposed && !loadError.value && current.value?.id === id) await createMap(current.value);
  } finally { managing.value = false; }
}
function requestDelete(id) {
  if (tabsDisabled.value) return;
  closeMenu(false); operationError.value = "";
  deleteTarget.value = maps.value.find((row) => row.id === id) || null;
}
async function loadDeleted() {
  if (deletedLoading.value) return;
  deletedLoading.value = true; deletedError.value = "";
  try {
    const response = await apiGet(`${endpoint}?deleted=1`);
    if (!disposed) deleted.value = response.items;
  } catch (reason) { if (!disposed) deletedError.value = reason.message; }
  finally { deletedLoading.value = false; }
}
function openDeleted() {
  closeMenu(false); deletedOpen.value = true;
  void loadDeleted();
}
async function lifecycle(row, action) {
  if (!row || managing.value) return;
  managing.value = true; operationError.value = "";
  try {
    if (!(await shared.flush()) || disposed) { showNotice("草稿尚未保存，请先重试保存"); return; }
    const revision = shared.sessions.get(row.id)?.current.value.revision ?? row.revision;
    const payload = { operationId: newId(), revision, action };
    deleteTarget.value = null;
    const result = await retryTextMindMapOperation({ payload, isActive: () => !disposed,
      send: request => apiPut(`${endpoint}/${row.id}`, request) });
    if (disposed) return;
    const rows = sortedMaps.value, index = rows.findIndex((item) => item.id === row.id);
    if (action === "delete") {
      maps.value = maps.value.filter((item) => item.id !== row.id);
      deleted.value = [...deleted.value.filter((item) => item.id !== row.id), { ...row, revision: result.revision, deleted: true }];
    } else {
      patchList({ ...row, revision: result.revision, deleted: false });
      deleted.value = deleted.value.filter((item) => item.id !== row.id);
    }
    if (action === "delete") {
      const next = rows[index + 1] || rows[index - 1];
      await shared.remove(row.id, next?.id || "");
    }
    if (!current.value && sortedMaps.value.length) await openMap(sortedMaps.value[0].id, { skipSave: true });
    nextTick(() => document.getElementById(`text-map-tab-${current.value?.id}`)?.focus());
  } catch (reason) {
    operationError.value = `${reason.message}；请刷新页面核对脑图状态后再操作`;
  }
  finally { managing.value = false; }
}
function retryLoad() { if (loadTargetId) void openMap(loadTargetId, { skipSave: true }); else void loadList(); }
function expandSelection(scope = "children") {
  if (!current.value) return;
  const roots = selectedRoots(current.value.document, selected.value.length ? selected.value : [current.value.document.rootId], { includeRoot: true });
  const { children } = textTreeIndex(current.value.document);
  const next = new Set(collapsed.value);
  if (scope === "all") {
    const pending = [...roots];
    while (pending.length) {
      const id = pending.pop();
      next.delete(id);
      pending.push(...(children.get(id) || []));
    }
  }
  collapsed.value = scope === "all" ? [...next] : collapseBranches(roots, { openRoots: true });
  closeMenu(); scheduleViewSave();
}
// Creating, moving, pasting and searching also change the visible selection or
// open branches. Persist those changes just like an explicit fold/zoom action.
watch([zoom, selected, collapsed], scheduleViewSave);
watch(() => current.value?.document, (document) => {
  if (!document) return;
  const ids = new Set(document.nodes.map((node) => node.id));
  // A branch removed in the other pane cannot remain a keyboard target here.
  if (selected.value.some((id) => !ids.has(id))) {
    selected.value = selected.value.filter((id) => ids.has(id));
    if (!selected.value.length) selected.value = [document.rootId];
  }
  if (collapsed.value.some((id) => !ids.has(id))) collapsed.value = collapsed.value.filter((id) => ids.has(id));
});
watch(() => props.suspended, (value) => { if (value) { closeMenu(false); closeSettings(); } });
const editorHandle = {
  id: () => current.value?.id,
  commit: () => { finishEdit({ reason: "pane-switch" }); closeMenu(false); closeSettings(); },
  replace: async (id) => {
    rememberView(); record.value = null; saver = null; rename.value = {}; editBaseline = null;
    loadError.value = ""; loadTargetId = "";
    if (id) await openMap(id, { skipSave: true });
    else { loading.value = false; emit("document-change", ""); }
  },
};
shared.editors.add(editorHandle);
onMounted(() => {
  if (props.secondary) void openMap(props.initialId, { skipSave: true });
  else void loadList();
  clickAway = (event) => {
    if (menu.value && !menuRef.value?.contains(event.target)) closeMenu(false);
    if (!settingsPanel.value?.contains(event.target) && !settingsTrigger.value?.contains(event.target)) closeSettings();
  };
  window.addEventListener("pointerdown", clickAway);
  window.addEventListener("resize", closeMenu);
  window.addEventListener("resize", closeSettings);
  window.addEventListener("scroll", closeSettings, true);
  // A reload does not unmount Vue, and can arrive before the debounce expires.
  window.addEventListener("pagehide", rememberView);
});
onBeforeUnmount(() => {
  rememberView(); disposed = true; loadSequence += 1; clearTimeout(viewTimer);
  shared.editors.delete(editorHandle);
  shared.prune();
  window.removeEventListener("pointerdown", clickAway);
  window.removeEventListener("resize", closeMenu);
  window.removeEventListener("resize", closeSettings);
  window.removeEventListener("scroll", closeSettings, true);
  window.removeEventListener("pagehide", rememberView);
});
const modalOpen = computed(() => deletedOpen.value || helpOpen.value || !!deleteTarget.value);
defineExpose({ current, tabsDisabled, loadError, modalOpen, activateMap, openMap, createMap, copyMap, reorderMap, requestDelete, openDeleted,
  finishSaving, commitEdit: editorHandle.commit });
</script>

<template>
  <section class="text-map-workspace" aria-label="文本脑图工作区" @keydown.capture="hotkey" @copy.capture="treeClipboardEvent" @cut.capture="treeClipboardEvent" @paste.capture="treeClipboardEvent" @pointerup="scheduleViewSave" @wheel.passive="scheduleViewSave">
    <header class="text-map-toolbar">
      <GitBranch :size="17" aria-hidden="true" />
      <input v-if="current" class="text-map-name" aria-label="脑图名称" :value="current.title" maxlength="200"
        :disabled="!mutable" @input="renameMap($event.target.value)" @keydown.enter="$event.target.blur()" />
      <strong v-else>文本脑图</strong>
      <div class="text-map-tools">
        <label class="text-map-search"><Search :size="14" aria-hidden="true" /><input ref="searchInput" v-model="search" type="search" aria-label="搜索当前脑图"
          placeholder="搜索当前脑图" @keydown.enter.prevent="searchNext($event.shiftKey ? -1 : 1)" /></label>
        <span v-if="search" class="text-map-muted" role="status">{{ matches.length ? `${searchIndex % matches.length + 1}/${matches.length}` : '无匹配' }}</span>
        <button type="button" :disabled="!undoStack.length || !!rename.nodeId" aria-label="撤销" title="撤销 Ctrl+Z" @click="history('undo')"><Undo2 :size="16" /></button>
        <button type="button" :disabled="!redoStack.length || !!rename.nodeId" aria-label="重做" title="重做 Ctrl+Shift+Z" @click="history('redo')"><Redo2 :size="16" /></button>
        <button type="button" :disabled="!current" aria-label="适应画布" title="适应画布" @click="canvas?.resetView()"><Maximize :size="16" /></button>
        <button type="button" aria-label="快捷键说明" title="快捷键说明" @click="helpOpen = true"><Keyboard :size="16" /></button>
        <button ref="settingsTrigger" type="button" :disabled="!current || loading || suspended" :class="{ 'is-open': settingsOpen }"
          aria-haspopup="dialog" :aria-expanded="settingsOpen" :aria-controls="settingsId" @click="toggleSettings">
          <Settings2 :size="15" aria-hidden="true" /><span>更多设置</span>
        </button>
      </div>
    </header>
    <div v-if="saveState.error || saveState.cacheError" class="text-map-message" :class="{ 'is-error': saveState.error }" role="alert">
      <span>{{ saveState.error || saveState.cacheError }}</span>
      <template v-if="saveState.error">
        <button type="button" :disabled="saveState.saving" @click="saver?.flush({ retry: true })">重试保存</button>
        <button type="button" :disabled="saveState.saving" @click="createMap(current, { salvage: true })">草稿另存为新脑图</button>
      </template>
    </div>
    <div v-if="operationError" class="text-map-message is-error" role="alert"><span>{{ operationError }}</span>
      <button type="button" aria-label="关闭操作提示" @click="operationError = ''"><X :size="14" /></button></div>
    <div v-if="loadError" class="text-map-empty" role="alert"><p>{{ loadError }}</p><button type="button" @click="retryLoad">重试加载</button></div>
    <div v-else-if="loading" class="text-map-empty" role="status">正在打开脑图…</div>
    <div v-else-if="!current" class="text-map-empty"><p>还没有文本脑图</p><button type="button" class="is-primary" :disabled="tabsDisabled" @click="createMap()"><Plus :size="16" />新建脑图</button>
      <button type="button" :disabled="tabsDisabled" @click="openDeleted">已删除脑图</button></div>
    <div v-else class="text-map-canvas-wrap" role="tabpanel" :aria-labelledby="`text-map-tab-${current.id}`">
      <MindMapCanvas :key="current.id" ref="canvas" :node="tree" label="文本脑图画布" :selected-id="primary" :selected-ids="selected"
        :collapsed-ids="collapsed" :zoom="zoom" :initial-viewport="initialViewport" :drag-enabled="mutable" :supports-task-nodes="false"
        :show-task-workflow-state="false" :show-task-assignee="false" :show-task-estimated-completion-date="false"
        :show-task-planning-horizon="false" :show-task-source="false"
        :show-global-minimap="showGlobalMinimap" :minimap-bottom-inset="TEXT_MINIMAP_BOTTOM_INSET" :branch-context-menu-enabled="!focusMode"
        :node-rename="rename" :search-active="!!search.trim()" :search-match-ids="matches" :search-current-id="matchId"
        @select="select" @selection-change="selectBox" @toggle="toggle" @zoom-change="zoom = $event"
        @node-rename-start="startEdit" @node-rename-input="inputText" @node-rename-save="finishEdit" @node-rename-cancel="cancelEdit"
        @node-quick-create="addNode($event.relation === 'sibling' ? 'sibling' : 'child', $event.id)"
        @move="move" @move-rejected="showNotice($event.message)" @context-menu="openMenu" @dismiss-context-menu="closeMenu(false)"
        @node-copy="copy('copy')" @node-cut="copy('cut')" @node-paste="paste($event.targetId)" />
      <div class="text-map-zoom"><button type="button" aria-label="缩小" @click="zoom = Math.max(.3, zoom - .1)"><Minus :size="14" /></button>
        <span>{{ Math.round(zoom * 100) }}%</span><button type="button" aria-label="放大" @click="zoom = Math.min(2, zoom + .1)"><Plus :size="14" /></button></div>
    </div>

    <Teleport to="body">
      <div v-if="settingsOpen" :id="settingsId" ref="settingsPanel" class="text-map-settings" :style="settingsPosition"
        role="dialog" aria-label="文本脑图更多设置" @keydown.esc.stop.prevent="closeSettings({ refocus: true })" @focusout="settingsFocusOut">
        <p>{{ current.title }} · 仅当前脑图</p>
        <label><input ref="firstSetting" type="checkbox" :checked="focusMode" @change="updateDisplayPreference('focusMode', $event)" /><span>专注模式</span></label>
        <label><input type="checkbox" :checked="showGlobalMinimap" @change="updateDisplayPreference('showGlobalMinimap', $event)" /><span>全局缩略图</span></label>
      </div>
      <div v-if="menu" ref="menuRef" class="text-map-menu" role="menu" aria-label="文本节点操作"
        :style="{ left: `${menu.left}px`, top: `${menu.top}px` }" @keydown="menuKey" @contextmenu.prevent
        @copy="treeClipboardEvent" @cut="treeClipboardEvent" @paste="treeClipboardEvent">
        <button type="button" role="menuitem" :disabled="clipboardBusy" @click="copy('copy')">复制（全级） <kbd>Ctrl+C</kbd></button>
        <button type="button" role="menuitem" :disabled="clipboardBusy" @click="copy('cut')">剪切（全级） <kbd>Ctrl+X</kbd></button>
        <button type="button" role="menuitem" :disabled="clipboardBusy" @click="paste()">粘贴 <kbd>Ctrl+V</kbd></button>
        <hr />
        <div class="text-map-menu-options" role="none">
          <button type="button" role="menuitem" @click="expandSelection()">展开</button>
          <button type="button" role="menuitem" class="text-map-menu-option" aria-label="展开：仅下级" @click="expandSelection()">仅下级</button>
          <button type="button" role="menuitem" class="text-map-menu-option" aria-label="展开：逐级" @click="expandSelection('all')">逐级</button>
        </div>
        <button type="button" role="menuitem" aria-label="删除" class="is-danger" :disabled="primary === current.document.rootId && selected.length === 1" @click="removeNodes">删除 <kbd>Delete</kbd></button>
      </div>
    </Teleport>

    <PlatformDetailDrawer :open="deletedOpen || helpOpen" :labelled-by="panelTitleId" :suspended="!!deleteTarget || managing || suspended" @close="deletedOpen = false; helpOpen = false">
      <header class="text-map-panel-header"><h2 :id="panelTitleId">{{ helpOpen ? '文本脑图快捷键' : '已删除脑图' }}</h2>
        <button type="button" aria-label="关闭面板" :disabled="managing" @click="deletedOpen = false; helpOpen = false"><X :size="18" /></button></header>
      <div v-if="helpOpen" class="text-map-panel-body">
        <dl class="text-map-shortcuts"><div v-for="[keys, text] in [
          ['Tab / Enter', '新增子级／同级；输入中可连续新增'], ['双击 / F2', '直接编辑节点文字'], ['Ctrl + 单击 / 左键框选', '多选节点'],
          ['Ctrl + C / X / V', '复制整枝／复制成功后删除整枝／按文本层级粘贴'], ['Delete', '删除选中分支，可撤销'], ['Ctrl + Z / Ctrl + Shift + Z', '撤销／重做（当前打开期间）'],
          ['Alt + Shift + ← / →', '将选中分支放到根节点左侧／右侧'],
          ['长按底部脑图页签', '拖动调整脑图顺序；Esc 取消'], ['页签上 Alt + Shift + ← / →', '向左／向右调整脑图顺序'],
          ['右键脑图页签 / Shift + F10', '并列打开、复制整张脑图、恢复已删除脑图'],
          ['并列视图', '点击左／右画布选择操作侧；拖动中间分隔条调整宽度'],
          ['Ctrl + F', '搜索当前脑图'], ['Ctrl + S', '立即保存'], ['右键拖动 / 方向键', '平移画布'],
          ['双指滑动', '在脑图任意位置平移画布'], ['鼠标滚轮 / 双指捏合', '缩放画布；也支持 Ctrl + 滚轮'],
          ['+ / −', '放大／缩小画布'], ['Esc', '取消当前文字编辑或菜单']
        ]" :key="keys"><dt>{{ keys }}</dt><dd>{{ text }}</dd></div></dl>
        <p class="text-map-muted">Mac 使用 ⌘ 替代 Ctrl。复制为每行一个节点的文本，每级缩进一个 Tab，不加列表符号；富文本编辑器可保留多级列表样式。粘贴到所选节点下，按列表或文本缩进还原层级。不同脑图之间复制的节点各自独立。</p>
        <p class="text-map-muted">剪切包含所选节点和全部下级，复制成功后立即删除原分支，可撤销。剪切中心根节点时复制整棵树，只删除下级，保留根节点及其文字；剪贴板内容可跨脑图或重复粘贴，每次生成独立节点。</p>
      </div>
      <div v-else class="text-map-panel-body">
        <div v-if="operationError" role="alert" class="text-map-muted">{{ operationError }}</div>
        <section class="text-map-deleted-section"><p v-if="deletedLoading" class="text-map-muted" role="status">正在读取已删除脑图…</p>
          <div v-else-if="deletedError" role="alert"><p>{{ deletedError }}</p><button type="button" @click="loadDeleted">重试加载</button></div>
          <p v-else-if="!deleted.length" class="text-map-muted">没有已删除的脑图</p>
          <div v-for="row in deletedLoading || deletedError ? [] : deleted" :key="row.id" class="text-map-deleted-row"><span>{{ row.title }}</span>
            <button type="button" :disabled="managing" :aria-label="`恢复 ${row.title}`" @click="lifecycle(row, 'restore')"><RotateCcw :size="14" />恢复</button></div>
        </section>
      </div>
    </PlatformDetailDrawer>
    <ConfirmDialog :open="!!deleteTarget" title="删除这张脑图？" :message="`将删除「${deleteTarget?.title || ''}」及其全部节点。可在脑图页签右键菜单的「已删除脑图」中恢复。`" confirm-label="删除脑图"
      @cancel="deleteTarget = null" @confirm="lifecycle(deleteTarget, 'delete')" />
  </section>
</template>

<style scoped>
.text-map-workspace { --map-toolbar-height: 40px; --map-footer-height: 36px; --map-control-size: 28px; --map-radius: 5px; --map-gap: 8px; display: flex; flex: 1; flex-direction: column; min-width: 0; min-height: 0; height: 100%; background: var(--task-surface); color: var(--task-text); }
.text-map-workspace button, .text-map-panel-header button, .text-map-panel-body button { display: inline-flex; align-items: center; justify-content: center; gap: 5px; min-height: var(--map-control-size, 28px); border: 1px solid var(--task-border); border-radius: var(--map-radius, 5px); padding: 3px 8px; background: var(--task-surface); color: var(--task-body); font-size: 12px; cursor: pointer; }
.text-map-workspace button:hover:not(:disabled), .text-map-panel-body button:hover:not(:disabled) { color: var(--task-primary); background: var(--task-primary-soft); }
.text-map-workspace button:disabled, .text-map-panel-body button:disabled { opacity: .45; cursor: default; }
.text-map-workspace button:focus-visible, .text-map-workspace input:focus-visible, .text-map-panel-body button:focus-visible, .text-map-menu button:focus-visible { outline: 2px solid var(--task-primary); outline-offset: 2px; }
.text-map-toolbar { display: flex; flex: 0 0 var(--map-toolbar-height); align-items: center; gap: var(--map-gap); padding: 4px 12px; border-bottom: 1px solid var(--task-border); }
.text-map-toolbar strong { font-size: 13px; }
.text-map-name { width: 240px; min-width: 80px; max-width: 30%; height: var(--map-control-size); border: 1px solid transparent; border-radius: var(--map-radius); padding: 3px 5px; color: var(--task-text); background: transparent; font-size: 13px; font-weight: 600; text-overflow: ellipsis; }
.text-map-name:hover, .text-map-name:focus { border-color: var(--task-border); }
.text-map-tools { display: flex; align-items: center; gap: 6px; margin-left: auto; }
.text-map-tools button.is-open { color: var(--task-primary); background: var(--task-primary-soft); border-color: var(--task-primary); }
.text-map-settings { position: fixed; z-index: 90; display: flex; flex-direction: column; gap: 2px; padding: 6px 11px 8px; border: 1px solid var(--task-control-border); border-radius: 6px; background: var(--task-surface); box-shadow: 0 8px 20px rgb(15 23 42 / 14%); }
.text-map-settings p { margin: 0; padding-bottom: 4px; border-bottom: 1px solid var(--task-border); color: var(--task-muted); font-size: 12px; line-height: 20px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.text-map-settings label { display: flex; align-items: center; gap: 8px; height: 30px; color: var(--task-text); font-size: 12px; font-weight: 600; cursor: pointer; }
.text-map-settings input { width: 14px; height: 14px; margin: 0; accent-color: var(--task-primary); cursor: pointer; }
.text-map-settings input:focus-visible { outline: 2px solid var(--task-primary); outline-offset: 2px; }
.text-map-search { display: inline-flex; align-items: center; gap: 5px; border: 1px solid var(--task-border); border-radius: var(--map-radius); height: var(--map-control-size); padding: 0 7px; color: var(--task-muted); }
.text-map-search input { width: 150px; border: 0; font-size: 12px; background: transparent; color: var(--task-text); }
.text-map-canvas-wrap { position: relative; flex: 1; min-height: 0; }
.text-map-canvas-wrap :deep(.mind-canvas) { height: 100%; border: 0; border-radius: 0; background-color: var(--task-tree-surface); background-image: none; }
.text-map-zoom { position: absolute; z-index: 10; display: flex; align-items: center; gap: 4px; padding: 4px; background: var(--task-surface); border: 1px solid var(--task-border); border-radius: var(--map-radius); }
.text-map-zoom { right: 12px; bottom: 12px; }
.text-map-zoom span { width: 42px; text-align: center; font-size: 12px; color: var(--task-muted); }
.text-map-empty { display: flex; flex: 1; align-items: center; justify-content: center; flex-direction: column; gap: 12px; color: var(--task-muted); font-size: 14px; }
.text-map-empty .is-primary { background: var(--task-primary); color: var(--task-surface); border-color: var(--task-primary); }
.text-map-message { display: flex; align-items: center; gap: var(--map-gap); padding: 6px 12px; font-size: 12px; background: var(--task-warning-soft); color: var(--task-body); }
.text-map-message span { flex: 1; }
.text-map-message.is-error { background: var(--task-danger-soft); color: var(--task-danger); }
.text-map-muted { color: var(--task-muted); font-size: 12px; }
.text-map-menu { position: fixed; z-index: 90; width: 210px; padding: 5px; border: 1px solid var(--task-border); border-radius: 8px; background: var(--task-surface); box-shadow: 0 5px 20px rgb(15 23 42 / 12%); }
.text-map-menu button { display: flex; align-items: center; justify-content: space-between; width: 100%; min-height: 30px; border: 0; padding: 5px 8px; border-radius: 4px; background: transparent; color: var(--task-body); font-size: 12px; cursor: pointer; }
.text-map-menu button:hover:not(:disabled), .text-map-menu button:focus { background: var(--task-primary-soft); color: var(--task-primary); }
.text-map-menu button:disabled { opacity: .4; cursor: default; }
.text-map-menu-options { display: flex; align-items: center; border-radius: 4px; }
.text-map-menu-options > button:first-child { flex: 1; width: auto; min-width: 0; }
.text-map-menu button.text-map-menu-option { position: relative; flex: 0 0 auto; width: auto; padding-inline: 5px; white-space: nowrap; }
.text-map-menu-option + .text-map-menu-option::before { position: absolute; top: 50%; left: 0; height: 12px; border-left: 1px solid var(--task-border); content: ""; transform: translateY(-50%); }
.text-map-menu-options > button:first-child:is(:hover, :focus-visible) + .text-map-menu-option { background: var(--task-primary-soft); color: var(--task-primary); }
.text-map-menu kbd { color: var(--task-muted); font-size: 11px; font-family: inherit; }
.text-map-menu hr { border: 0; border-top: 1px solid var(--task-border); margin: 4px 0; }
.text-map-menu .is-danger, .text-map-panel-body button.is-danger { color: var(--task-danger); }
.text-map-panel-header { display: flex; align-items: center; justify-content: space-between; padding: 16px; border-bottom: 1px solid var(--task-border); background: var(--task-surface); }
.text-map-panel-header h2 { margin: 0; font-size: 16px; }
.text-map-panel-body { flex: 1; overflow-y: auto; padding: 16px; background: var(--task-surface-soft); }
.text-map-deleted-section { padding: 16px; background: var(--task-surface); border: 1px solid var(--task-border); border-radius: 8px; }
.text-map-deleted-row { display: flex; align-items: center; gap: 12px; padding: 10px 0; border-bottom: 1px solid var(--task-border); font-size: 13px; }
.text-map-deleted-row span { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.text-map-shortcuts { margin: 0; }
.text-map-shortcuts > div { display: grid; grid-template-columns: minmax(150px, 40%) 1fr; gap: 12px; padding: 12px 0; border-bottom: 1px solid var(--task-border); font-size: 13px; }
.text-map-shortcuts dd { margin: 0; color: var(--task-body); }
@container (max-width: 700px) {
  .text-map-toolbar { flex-wrap: wrap; flex-basis: auto; gap: 4px; }
  .text-map-name { width: auto; flex: 1; max-width: none; }
  .text-map-tools { flex: 1 1 100%; min-width: 0; }
  .text-map-search { flex: 1; min-width: 0; }
  .text-map-search input { width: 100%; min-width: 0; }
  .text-map-tools > button { flex-shrink: 0; padding-inline: 5px; }
}
</style>
