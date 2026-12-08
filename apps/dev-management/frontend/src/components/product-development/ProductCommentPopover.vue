<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { MessageCircle, Send, Trash2, X } from "@lucide/vue";

import {
  acceptProductComment,
  completeProductComment,
  createProductComment,
  deleteProductComment,
  listProductComments,
} from "@/api/dev-management";
import { mergeProductComments, productCommentKey } from "@/data/product-comments";
import { createProductCommentDraftStore } from "@/data/product-comment-drafts";
import DevManagementLayerTransition from "../DevManagementLayerTransition.vue";
import UnsavedChangesDialog from "../UnsavedChangesDialog.vue";
import { clampProductCommentPosition, positionProductCommentBeside } from "./product-comment-position";

const POPOVER_MARGIN = 8;
const POPOVER_GAP = 7;
const POPOVER_MAX_HEIGHT = 574;
const POPOVER_MIN_USABLE_HEIGHT = 220;

const DRAG_KEYBOARD_STEP = 16;
const LATEST_SCROLL_THRESHOLD = 40;
const DESKTOP_COMPOSER_MIN_HEIGHT = 40;
const DESKTOP_COMPOSER_MAX_HEIGHT = 106;
const drafts = createProductCommentDraftStore();

const props = defineProps({
  open: { type: Boolean, default: false },
  target: { type: Object, default: null },
  anchorElement: { type: Object, default: null },
  cardElement: { type: Object, default: null },
  focusComposer: { type: Boolean, default: false },
  commentCount: { type: Number, default: 0 },
  commentRevision: { type: String, default: "" },
  draftIdentity: { type: String, default: "" },
  searchQuery: { type: String, default: "" },
  contentFilterEnabled: { type: Boolean, default: false },
  dataSource: { type: Object, default: null },
  title: { type: String, default: "产品留言" },
  subjectName: { type: String, default: "" },
  guarded: { type: Boolean, default: false },
  suspended: { type: Boolean, default: false },
  pendingLabel: { type: String, default: "等待他人受理" },
});

const emit = defineEmits(["close", "state-change", "dirty-change", "busy-change"]);
const commentApi = computed(() => props.dataSource || { list: listProductComments, create: createProductComment,
  remove: deleteProductComment, accept: acceptProductComment, complete: completeProductComment });
const projectWorkflow = computed(() => props.dataSource?.kind === "project");
const canComment = ref(true), leaveConfirmOpen = ref(false);
let pendingLeave = null;
const popoverRef = ref(null);
const messageScrollerRef = ref(null);
const deleteMenuRef = ref(null);
const desktopTextareaRef = ref(null);

const comments = ref([]);
const draft = ref("");
const loading = ref(false);
const loadingEarlier = ref(false);
const submitting = ref(false);
const deletingId = ref(null);
const acceptingId = ref(null);
const completingId = ref(null);
const acknowledgingId = ref(null);
const deleteConfirmId = ref(null);
const deleteError = ref(null);
const deleteMenu = ref(null);
const error = ref("");
const workflowError = ref(null);
const loadedPages = ref(1);
const totalPages = ref(1);
const knownServerTotal = ref(0);
const knownServerRevision = ref("");
const matchedServerTotal = ref(0);
const showingAllComments = ref(false);
const activeSearch = computed(() => !showingAllComments.value ? props.searchQuery.trim() : "");
const position = ref({
  left: POPOVER_MARGIN,
  top: POPOVER_MARGIN,
  maxHeight: POPOVER_MAX_HEIGHT,
});
let requestSequence = 0;
let submitSequence = 0;
let deleteSequence = 0;
let workflowSequence = 0;
let deleteMenuTrigger = null;
let popoverResizeObserver = null;
let desktopPlacement = null;
let dragPointer = null;
let positionSequence = 0;
let draftOwner = { identity: "", key: "" };
let pendingLoad = null;
let pendingLoadKey = "";

const targetKey = computed(() => props.dataSource ? String(props.target?.key || "") : productCommentKey(
  props.target?.productSource,
  props.target?.productId,
));
const hasEarlier = computed(() => loadedPages.value < totalPages.value);
const workflowBusy = computed(() => acceptingId.value !== null || completingId.value !== null || acknowledgingId.value !== null);
const mutationBusy = computed(() => submitting.value || deletingId.value !== null || workflowBusy.value);
const titleId = computed(() => `product-comment-title-${targetKey.value.replace(":", "-") || "none"}`);
const deleteMenuId = computed(() => `${titleId.value}-delete-menu`);

function saveDraft() {
  drafts.save(draftOwner.identity, draftOwner.key, draft.value);
}

function formatTime(value) {
  if (!value) return "时间未知";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return new Intl.DateTimeFormat("zh-CN", {
    year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hour12: false,
  }).format(date);
}

async function positionPopover() {
  const sequence = ++positionSequence;
  await nextTick();
  const anchor = props.anchorElement;
  const placementAnchor = props.cardElement?.isConnected ? props.cardElement : anchor;
  const popover = popoverRef.value;
  if (!props.open || !popover || (!desktopPlacement && !placementAnchor?.isConnected)) return;
  const anchorRect = placementAnchor?.isConnected ? placementAnchor.getBoundingClientRect() : null;
  const viewportHeight = Math.max(1, window.innerHeight - (POPOVER_MARGIN * 2));
  const availableAbove = Math.max(1, (anchorRect?.top ?? window.innerHeight) - POPOVER_GAP - POPOVER_MARGIN);
  const minimumHeight = Math.min(POPOVER_MIN_USABLE_HEIGHT, viewportHeight);
  const maxHeight = Math.min(POPOVER_MAX_HEIGHT, viewportHeight);
  position.value = { ...position.value, maxHeight };
  await nextTick();
  if (sequence !== positionSequence || dragPointer || !props.open) return;
  const popoverRect = popover.getBoundingClientRect();
  if (desktopPlacement?.key === targetKey.value && desktopPlacement.moved) {
    const next = clampProductCommentPosition(
      desktopPlacement.left, desktopPlacement.top,
      popoverRect.width, popoverRect.height, window.innerWidth, window.innerHeight, POPOVER_MARGIN,
    );
    desktopPlacement = { ...desktopPlacement, ...next };
    position.value = { ...next, maxHeight };
    return;
  }
  if (!anchorRect) return;
  const next = positionProductCommentBeside(
      anchorRect, popoverRect.width, popoverRect.height, window.innerWidth, window.innerHeight, POPOVER_MARGIN, POPOVER_GAP,
    );
  position.value = {
    ...next,
    maxHeight,
  };
  desktopPlacement = { key: targetKey.value, ...next, moved: false };
}

function moveDesktopPopover(left, top) {
  const popover = popoverRef.value;
  if (!popover) return;
  const rect = popover.getBoundingClientRect();
  const next = clampProductCommentPosition(
    left, top, rect.width, rect.height, window.innerWidth, window.innerHeight, POPOVER_MARGIN,
  );
  desktopPlacement = { ...desktopPlacement, key: targetKey.value, ...next, moved: true };
  position.value = { ...position.value, ...next };
}

function startDrag(event) {
  if (event.button !== 0) return;
  const rect = popoverRef.value?.getBoundingClientRect();
  if (!rect) return;
  event.preventDefault();
  event.currentTarget.focus({ preventScroll: true });
  event.currentTarget.setPointerCapture(event.pointerId);
  dragPointer = { id: event.pointerId, x: event.clientX - rect.left, y: event.clientY - rect.top };
  positionSequence += 1;
  closeDeleteMenu();
}

function dragPopover(event) {
  if (dragPointer?.id !== event.pointerId) return;
  moveDesktopPopover(event.clientX - dragPointer.x, event.clientY - dragPointer.y);
}

function endDrag(event) {
  if (dragPointer?.id !== event.pointerId) return;
  dragPointer = null;
  if (event.currentTarget.hasPointerCapture?.(event.pointerId)) {
    event.currentTarget.releasePointerCapture(event.pointerId);
  }
  void positionPopover();
}

function moveWithKeyboard(event) {
  if (event.target !== event.currentTarget || !["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(event.key)) return;
  event.preventDefault();
  const step = DRAG_KEYBOARD_STEP * (event.shiftKey ? 3 : 1);
  moveDesktopPopover(
    position.value.left + (event.key === "ArrowRight" ? step : event.key === "ArrowLeft" ? -step : 0),
    position.value.top + (event.key === "ArrowDown" ? step : event.key === "ArrowUp" ? -step : 0),
  );
  void positionPopover();
}

function resizeDesktopComposer() {
  const field = desktopTextareaRef.value;
  if (!field) return;
  field.style.height = "auto";
  field.style.height = `${Math.max(DESKTOP_COMPOSER_MIN_HEIGHT, Math.min(field.scrollHeight + field.clientTop * 2, DESKTOP_COMPOSER_MAX_HEIGHT))}px`;
}

function handleDesktopComposerKeydown(event) {
  if (event.key !== "Enter" || event.shiftKey || event.isComposing || event.keyCode === 229 || event.repeat) return;
  event.preventDefault();
  void submitComment();
}

function observePopoverResize() {
  popoverResizeObserver?.disconnect();
  if (props.open && popoverRef.value) popoverResizeObserver?.observe(popoverRef.value);
}

function isNearLatestMessage() {
  const scroller = messageScrollerRef.value;
  if (!scroller) return true;
  return scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight <= LATEST_SCROLL_THRESHOLD;
}

async function scrollToLatestMessage() {
  await nextTick();
  const scroller = messageScrollerRef.value;
  if (scroller) scroller.scrollTop = scroller.scrollHeight;
}

function captureScrollPosition() {
  const scroller = messageScrollerRef.value;
  return scroller
    ? { scrollTop: scroller.scrollTop, scrollHeight: scroller.scrollHeight }
    : null;
}

async function restoreScrollAfterPrepend(previous) {
  if (!previous) return;
  await nextTick();
  const scroller = messageScrollerRef.value;
  if (!scroller) return;
  scroller.scrollTop = previous.scrollTop + (scroller.scrollHeight - previous.scrollHeight);
}

function applyTargetState(response) {
  knownServerTotal.value = Math.max(0, Number(response.commentCount ?? response.total ?? response.count) || 0);
  knownServerRevision.value = String(response.revision || "");
  emit("state-change", {
    count: knownServerTotal.value,
    revision: knownServerRevision.value,
    ...(response.unacknowledgedCount !== undefined && { unacknowledgedCount: response.unacknowledgedCount }),
  });
}

function applyResponseState(response = {}) {
  matchedServerTotal.value = Math.max(0, Number(response.total ?? response.count) || 0);
  applyTargetState(response);
}

function invalidateCommentReads() {
  requestSequence += 1;
  pendingLoad = null;
  loading.value = false;
  loadingEarlier.value = false;
}

function applyResponses(responses) {
  const allItems = responses.flatMap((response) => response.items);
  comments.value = mergeProductComments(allItems);
  const first = responses[0];
  canComment.value = first?.canComment !== false;
  totalPages.value = first?.totalPages || 1;
  loadedPages.value = Math.min(loadedPages.value, totalPages.value);
  applyResponseState(first);
}

function loadComments(options = {}) {
  const key = JSON.stringify([targetKey.value, activeSearch.value, loadedPages.value, props.commentRevision, requestSequence]);
  if (pendingLoad && pendingLoadKey === key) return pendingLoad;
  const pending = performLoadComments(options).finally(() => { if (pendingLoad === pending) pendingLoad = null; });
  pendingLoadKey = JSON.stringify([targetKey.value, activeSearch.value, loadedPages.value, props.commentRevision, requestSequence]);
  pendingLoad = pending;
  return pending;
}

async function performLoadComments({ preserve = false, followLatest = false } = {}) {
  if (!targetKey.value) return false;
  const shouldFollowLatest = followLatest || (preserve && isNearLatestMessage());
  const revisionAtStart = String(props.commentRevision || "");
  const sequence = ++requestSequence;
  const requestedSearch = activeSearch.value;
  let loaded = false;
  loading.value = true;
  error.value = "";
  try {
    const first = await commentApi.value.list(
      props.target.productSource,
      props.target.productId,
      { page: 1, pageSize: 50, search: requestedSearch },
    );
    if (sequence !== requestSequence || !props.open) return;
    const remainingPages = Array.from(
      { length: Math.max(0, Math.min(loadedPages.value, first.totalPages) - 1) },
      (_, index) => index + 2,
    );
    const responses = [first, ...await Promise.all(remainingPages.map((page) => commentApi.value.list(
      props.target.productSource,
      props.target.productId,
      { page, pageSize: 50, search: requestedSearch },
    )))];
    if (sequence !== requestSequence || !props.open) return;
    const currentExternalRevision = String(props.commentRevision || "");
    if (
      currentExternalRevision !== revisionAtStart
      && String(first.revision || "") !== currentExternalRevision
    ) {
      void nextTick(() => loadComments({ preserve: true }));
      return false;
    }
    // The fetched pages are authoritative, including remotely removed comments.
    applyResponses(responses);
    loaded = true;
  } catch (requestError) {
    if (sequence !== requestSequence) return;
    if (props.guarded) { canComment.value = false; if (requestError?.status === 403 || requestError?.status === 404) comments.value = []; }
    error.value = String(requestError?.message || "留言加载失败");
  } finally {
    if (sequence === requestSequence) loading.value = false;
  }
  await positionPopover();
  if (shouldFollowLatest) await scrollToLatestMessage();
  return loaded;
}

async function loadEarlier() {
  if (!hasEarlier.value || loadingEarlier.value) return;
  const previousScroll = captureScrollPosition();
  const nextPage = loadedPages.value + 1;
  const revisionAtStart = String(props.commentRevision || "");
  const requestedSearch = activeSearch.value;
  const sequence = ++requestSequence;
  let loaded = false;
  loadingEarlier.value = true;
  error.value = "";
  try {
    const response = await commentApi.value.list(
      props.target.productSource,
      props.target.productId,
      { page: nextPage, pageSize: 50, search: requestedSearch },
    );
    if (sequence !== requestSequence || !props.open) return;
    const currentExternalRevision = String(props.commentRevision || "");
    if (
      currentExternalRevision !== revisionAtStart
      && String(response.revision || "") !== currentExternalRevision
    ) {
      void nextTick(() => loadComments({ preserve: true }));
      return;
    }
    comments.value = mergeProductComments(response.items, comments.value);
    loadedPages.value = nextPage;
    totalPages.value = response.totalPages;
    applyResponseState(response);
    loaded = true;
  } catch (requestError) {
    if (sequence !== requestSequence) return;
    error.value = String(requestError?.message || "更早留言加载失败");
  } finally {
    if (sequence === requestSequence) loadingEarlier.value = false;
  }
  await positionPopover();
  if (loaded) await restoreScrollAfterPrepend(previousScroll);
}

async function submitComment() {
  if (!canComment.value || props.suspended || leaveConfirmOpen.value) return;
  const content = draft.value.trim();
  if (!content || submitting.value || loading.value || loadingEarlier.value || workflowBusy.value || deletingId.value !== null) {
    if (!content) error.value = "请输入留言内容";
    return;
  }
  const activeTargetKey = targetKey.value;
  const sequence = ++submitSequence;
  submitting.value = true;
  error.value = "";
  let sent = false;
  try {
    const response = await commentApi.value.create(
      props.target.productSource,
      props.target.productId,
      content,
    );
    if (sequence !== submitSequence || !props.open || targetKey.value !== activeTargetKey) return;
    invalidateCommentReads();
    comments.value = mergeProductComments(comments.value, [response.item]);
    applyTargetState(response);
    draft.value = "";
    saveDraft();
    sent = true;
  } catch (requestError) {
    if (sequence === submitSequence && props.open && targetKey.value === activeTargetKey) {
      if (props.guarded && [403, 404].includes(requestError?.status)) { canComment.value = false; comments.value = []; }
      error.value = String(requestError?.message || "留言发送失败");
    }
  } finally {
    if (sequence === submitSequence) submitting.value = false;
  }
  if (sequence !== submitSequence || !props.open) return;
  await positionPopover();
  if (sent) {
    if (activeSearch.value) {
      showingAllComments.value = true;
      loadedPages.value = 1;
      comments.value = [];
      await loadComments({ followLatest: true });
    }
    await scrollToLatestMessage();
    desktopTextareaRef.value?.focus?.();
  }
}

async function confirmDelete(comment) {
  if (deletingId.value !== null || submitting.value || loading.value || loadingEarlier.value || workflowBusy.value) return;
  const activeTargetKey = targetKey.value;
  const sequence = ++deleteSequence;
  deletingId.value = comment.id;
  error.value = "";
  deleteError.value = null;
  try {
    const response = await commentApi.value.remove(comment.id);
    if (sequence !== deleteSequence || !props.open || targetKey.value !== activeTargetKey) return;
    invalidateCommentReads();
    comments.value = comments.value.filter((item) => item.id !== comment.id);
    applyTargetState(response);
    deleteConfirmId.value = null;
  } catch (requestError) {
    if (sequence !== deleteSequence || !props.open || targetKey.value !== activeTargetKey) return;
    deleteError.value = {
      id: comment.id,
      message: String(requestError?.message || "留言删除失败"),
    };
    if (props.guarded && requestError?.status === 403) void loadComments({ preserve: true });
  } finally {
    if (sequence === deleteSequence) deletingId.value = null;
  }
  if (sequence === deleteSequence) {
    if (activeSearch.value && deleteError.value === null) await loadComments();
    await positionPopover();
  }
}

function confirmDeleteFromDialog() {
  const comment = comments.value.find((item) => item.id === deleteConfirmId.value && item.canDelete);
  if (comment) void confirmDelete(comment);
  else {
    deleteConfirmId.value = null;
    deleteError.value = null;
  }
}

function applyWorkflowResponse(response) {
  invalidateCommentReads();
  comments.value = mergeProductComments(comments.value, [response.item]);
  applyTargetState(response);
}

async function acceptComment(comment) {
  if (!comment?.canAccept || workflowBusy.value || loading.value || loadingEarlier.value || submitting.value || deletingId.value !== null) return;
  const activeTargetKey = targetKey.value;
  const sequence = ++workflowSequence;
  acceptingId.value = comment.id;
  workflowError.value = null;
  try {
    const response = await commentApi.value.accept(comment.id);
    if (sequence !== workflowSequence || !props.open || targetKey.value !== activeTargetKey) return;
    applyWorkflowResponse(response);
  } catch (requestError) {
    if (sequence === workflowSequence && props.open && targetKey.value === activeTargetKey) {
      const conflict = requestError?.code === "PRODUCT_COMMENT_ALREADY_ACCEPTED";
      const refreshed = conflict ? await loadComments({ preserve: true }) : false;
      if (sequence !== workflowSequence || !props.open || targetKey.value !== activeTargetKey) return;
      workflowError.value = {
        id: comment.id,
        action: conflict ? "refresh" : "accept",
        message: conflict
          ? `${String(requestError?.message || "该留言已由其他人受理")}${refreshed ? "，已刷新最新状态。" : "，请稍后重试刷新。"}`
          : String(requestError?.message || "留言受理失败"),
      };
      if (props.guarded && requestError?.status === 403) void loadComments({ preserve: true });
    }
  } finally {
    if (sequence === workflowSequence) acceptingId.value = null;
  }
  void positionPopover();
}

async function acknowledgeComment(comment, event) {
  if (!comment.canAcknowledge || mutationBusy.value || loading.value || loadingEarlier.value) return;
  const trigger = event.currentTarget;
  const bubble = trigger.closest("[data-product-comment-bubble]");
  const sequence = ++workflowSequence;
  const isCurrent = () => sequence === workflowSequence && props.open;
  acknowledgingId.value = comment.id;
  workflowError.value = null;
  try {
    const response = await commentApi.value.acknowledge(comment.id);
    if (!isCurrent()) return;
    applyWorkflowResponse(response);
  } catch (requestError) {
    if (!isCurrent()) return;
    workflowError.value = { id: comment.id, action: "acknowledge",
      message: String(requestError?.message || "标记已知晓失败") };
    if ([403, 409].includes(requestError?.status) || requestError?.code === "PROJECT_COMMENT_NOT_FOUND") {
      void loadComments({ preserve: true });
    }
  } finally {
    if (isCurrent()) acknowledgingId.value = null;
  }
  await nextTick();
  if (!isCurrent()) return;
  if (document.activeElement === trigger || document.activeElement === document.body) {
    const selector = workflowError.value ? "[data-project-comment-acknowledge]" : "[data-project-comment-delete]";
    bubble?.querySelector(selector)?.focus({ preventScroll: true });
  }
  void positionPopover();
}

async function completeComment(comment) {
  if (!comment?.canComplete || workflowBusy.value || loading.value || loadingEarlier.value || submitting.value || deletingId.value !== null) return;
  const activeTargetKey = targetKey.value;
  const sequence = ++workflowSequence;
  completingId.value = comment.id;
  workflowError.value = null;
  try {
    const response = await commentApi.value.complete(comment.id);
    if (sequence !== workflowSequence || !props.open || targetKey.value !== activeTargetKey) return;
    invalidateCommentReads();
    comments.value = comments.value.filter((item) => item.id !== comment.id);
    applyTargetState(response);
    if (activeSearch.value) await loadComments();
  } catch (requestError) {
    if (sequence === workflowSequence && props.open && targetKey.value === activeTargetKey) {
      workflowError.value = {
        id: comment.id,
        action: "complete",
        message: String(requestError?.message || "确认完成失败"),
      };
      if (props.guarded && requestError?.status === 403) void loadComments({ preserve: true });
    }
  } finally {
    if (sequence === workflowSequence) completingId.value = null;
  }
  void positionPopover();
}

function closeDeleteMenu({ restoreFocus = false } = {}) {
  const trigger = deleteMenuTrigger;
  deleteMenu.value = null;
  deleteMenuTrigger = null;
  if (restoreFocus && trigger?.isConnected) {
    void nextTick(() => trigger.focus?.({ preventScroll: true }));
  }
}

async function openDeleteMenu(comment, event) {
  if (!comment.canDelete) return;
  event.preventDefault();
  event.stopPropagation();
  if (
    submitting.value
    || loading.value
    || loadingEarlier.value
    || workflowBusy.value
    || deletingId.value !== null
  ) return;

  const triggerRect = event.currentTarget.getBoundingClientRect();
  const hasPointerPosition = event.type === "contextmenu" && (event.clientX !== 0 || event.clientY !== 0);
  deleteMenuTrigger = event.currentTarget;
  deleteConfirmId.value = null;
  deleteError.value = null;
  workflowError.value = null;
  deleteMenu.value = {
    commentId: comment.id,
    left: hasPointerPosition ? event.clientX : (comment.isOwn ? triggerRect.right : triggerRect.left),
    top: hasPointerPosition ? event.clientY : triggerRect.bottom,
  };
  await nextTick();
  const menu = deleteMenuRef.value;
  if (!menu || deleteMenu.value?.commentId !== comment.id) return;
  const menuRect = menu.getBoundingClientRect();
  deleteMenu.value = {
    ...deleteMenu.value,
    left: Math.min(
      Math.max(POPOVER_MARGIN, deleteMenu.value.left),
      Math.max(POPOVER_MARGIN, window.innerWidth - menuRect.width - POPOVER_MARGIN),
    ),
    top: Math.min(
      Math.max(POPOVER_MARGIN, deleteMenu.value.top),
      Math.max(POPOVER_MARGIN, window.innerHeight - menuRect.height - POPOVER_MARGIN),
    ),
  };
  await nextTick();
  menu.querySelector("[role='menuitem']")?.focus?.({ preventScroll: true });
}

function handleBubbleKeydown(comment, event) {
  if (event.key === "ContextMenu" || (event.key === "F10" && event.shiftKey)) {
    void openDeleteMenu(comment, event);
  }
}

function beginDelete(comment) {
  if (!comment.canDelete || mutationBusy.value || loading.value || loadingEarlier.value) return;
  deleteConfirmId.value = comment.id;
  deleteError.value = null;
}

function beginDeleteFromMenu() {
  const comment = comments.value.find((item) => item.id === deleteMenu.value?.commentId);
  if (!comment) {
    closeDeleteMenu();
    return;
  }
  const trigger = deleteMenuTrigger;
  closeDeleteMenu();
  trigger?.focus?.({ preventScroll: true });
  beginDelete(comment);
}

function cancelDelete(comment) {
  deleteConfirmId.value = null;
  deleteError.value = null;
  return;

}

function requestClose() {
  if (props.guarded && (mutationBusy.value || props.suspended || leaveConfirmOpen.value)) return;
  if (deleteConfirmId.value !== null) return;
  closeDeleteMenu();
  deleteConfirmId.value = null;
  deleteError.value = null;
  workflowError.value = null;
  saveDraft();
  emit("close");
}

function requestLeave(action) {
  if (!props.open || !props.guarded) return false;
  if (mutationBusy.value || deleteConfirmId.value !== null || leaveConfirmOpen.value) return true;
  closeDeleteMenu();
  if (!draft.value.trim()) { requestClose(); return false; }
  pendingLeave = action; leaveConfirmOpen.value = true; return true;
}
function discardAndLeave() {
  const action = pendingLeave; pendingLeave = null; leaveConfirmOpen.value = false;
  draft.value = ""; saveDraft(); requestClose(); action?.();
}
function beforeUnload(event) {
  if (props.guarded && props.open && (draft.value.trim() || mutationBusy.value)) { event.preventDefault(); event.returnValue = ""; }
}
watch(() => props.open && Boolean(draft.value.trim()), value => emit("dirty-change", Boolean(value)));
watch(mutationBusy, value => emit("busy-change", value));

function handleDocumentPointerdown(event) {
  if (deleteConfirmId.value !== null) return;
  if (!props.open || deleteMenuRef.value?.contains(event.target)) return;
  if (deleteMenu.value) closeDeleteMenu();
}

function handleDocumentKeydown(event) {
  if (props.guarded && props.open && !props.suspended && !leaveConfirmOpen.value && deleteConfirmId.value === null && event.key === "Escape" && !deleteMenu.value) {
    event.preventDefault(); event.stopImmediatePropagation(); requestClose(); return;
  }
  if (!props.open || event.key !== "Escape" || !deleteMenu.value) return;
  if (deleteConfirmId.value !== null) return;
  event.preventDefault();
  event.stopPropagation();
  closeDeleteMenu({ restoreFocus: true });
}

function handleWindowResize() {
  closeDeleteMenu();
  void nextTick(resizeDesktopComposer);
  void positionPopover();
}

watch(draft, resizeDesktopComposer, { flush: "post" });

function resetCommentSearch() {
  invalidateCommentReads();
  comments.value = [];
  loadedPages.value = 1;
  totalPages.value = 1;
  matchedServerTotal.value = 0;
  closeDeleteMenu();
  if (props.open && targetKey.value) void loadComments({ followLatest: true });
}

function viewAllComments() {
  showingAllComments.value = true;
  resetCommentSearch();
  nextTick(() => popoverRef.value?.querySelector("[data-product-comment-close]")?.focus());
}

watch(() => props.searchQuery, () => {
  showingAllComments.value = false;
  resetCommentSearch();
});

watch([() => props.open, targetKey, () => props.draftIdentity], async ([open, key, identity], [wasOpen, previousKey, previousIdentity] = []) => {
  if (!open || !key || !identity) {
    pendingLeave = null; leaveConfirmOpen.value = false;
    if (wasOpen) saveDraft();
    popoverResizeObserver?.disconnect();
    closeDeleteMenu();
    deleteConfirmId.value = null;
    deleteError.value = null;
    deleteSequence += 1;
    deletingId.value = null;
    submitSequence += 1;
    submitting.value = false;
    workflowError.value = null;
    workflowSequence += 1;
    acceptingId.value = null;
    completingId.value = null;
    acknowledgingId.value = null;
    invalidateCommentReads();
    positionSequence += 1;
    desktopPlacement = null;
    dragPointer = null;
    return;
  }
  if (!wasOpen || key !== previousKey || identity !== previousIdentity) {
    canComment.value = !props.guarded;
    invalidateCommentReads();
    workflowSequence += 1;
    acceptingId.value = null;
    completingId.value = null;
    acknowledgingId.value = null;
    saveDraft();
    closeDeleteMenu();
    deleteConfirmId.value = null;
    deleteError.value = null;
    deleteSequence += 1;
    deletingId.value = null;
    submitSequence += 1;
    submitting.value = false;
    draftOwner = { identity, key };
    comments.value = [];
    showingAllComments.value = false;
    matchedServerTotal.value = 0;
    loadedPages.value = 1;
    totalPages.value = 1;
    knownServerTotal.value = Math.max(0, Number(props.commentCount) || 0);
    knownServerRevision.value = String(props.commentRevision || "");
    workflowError.value = null;
    draft.value = drafts.load(identity, key);
    desktopPlacement = null;
  }
  await positionPopover();
  if (!props.open || targetKey.value !== key || props.draftIdentity !== identity) return;
  resizeDesktopComposer();
  observePopoverResize();
  const focusTarget = props.focusComposer
    ? (desktopTextareaRef.value)
    : popoverRef.value?.querySelector?.("[data-product-comment-close]");
  focusTarget?.focus?.({ preventScroll: true });
  await loadComments({
    preserve: wasOpen && key === previousKey,
    followLatest: !wasOpen || key !== previousKey,
  });
});

watch([() => props.commentCount, () => props.commentRevision], ([count, revision]) => {
  if (
    !props.open
    || loading.value
    || submitting.value || workflowBusy.value || deletingId.value !== null
    || (
      Number(count) === knownServerTotal.value
      && String(revision || "") === knownServerRevision.value
    )
  ) return;
  void loadComments({
    preserve: true,
  });
});

onMounted(() => {
  if (typeof ResizeObserver !== "undefined") {
    popoverResizeObserver = new ResizeObserver(() => void positionPopover());
    observePopoverResize();
  }
  document.addEventListener("pointerdown", handleDocumentPointerdown, true);
  document.addEventListener("keydown", handleDocumentKeydown, true);
  window.addEventListener("resize", handleWindowResize);
  window.addEventListener("beforeunload", beforeUnload);
});
onBeforeUnmount(() => {
  saveDraft();
  submitSequence += 1;
  deleteSequence += 1;
  workflowSequence += 1;
  requestSequence += 1;
  popoverResizeObserver?.disconnect();
  document.removeEventListener("pointerdown", handleDocumentPointerdown, true);
  document.removeEventListener("keydown", handleDocumentKeydown, true);
  window.removeEventListener("resize", handleWindowResize);
  window.removeEventListener("beforeunload", beforeUnload);
});
defineExpose({ requestLeave, hasPendingChanges: () => Boolean(props.open && (mutationBusy.value || draft.value.trim() || deleteConfirmId.value !== null)) });
</script>

<template>
  <Teleport to="body">
    <DevManagementLayerTransition kind="popover">
      <section
      v-if="open && target"
      ref="popoverRef"
      class="product-comment-popover"
      :class="{ 'has-content-filter': contentFilterEnabled }"
      role="dialog"
      aria-modal="false"
      :aria-labelledby="titleId"
      :style="{
        left: `${position.left}px`,
        top: `${position.top}px`,
        maxHeight: `${position.maxHeight}px`,
      }"
      data-product-comment-popover
      :inert="guarded && (suspended || leaveConfirmOpen || deleteConfirmId !== null)"
      @pointerdown.stop
    >
      <header
        class="product-comment-head"
        :class="{ 'is-draggable': true }"
        :role="'group'"
        tabindex="0"
        title="拖动留言框，方向键移动位置"
        :aria-label="`移动${title}框，使用方向键调整位置`"
        @pointerdown="startDrag"
        @pointermove="dragPopover"
        @pointerup="endDrag"
        @pointercancel="endDrag"
        @keydown="moveWithKeyboard"
      >
        <div>
          <MessageCircle :size="15" aria-hidden="true" />
          <h3 :id="titleId">{{ title }}</h3>
          <span>{{ activeSearch ? `匹配 ${matchedServerTotal} / 全部 ${knownServerTotal} 条` : `${knownServerTotal} 条` }}</span>
        </div>
        <div class="product-comment-head-actions">
          <button type="button" data-product-comment-close title="关闭留言" :aria-label="`关闭${title}`" :disabled="guarded && mutationBusy" @pointerdown.stop @click="requestClose">
            <X :size="16" aria-hidden="true" />
          </button>
        </div>
      </header>
      <p v-if="subjectName" class="product-comment-subject" :title="subjectName">{{ subjectName }}</p>

      <div ref="messageScrollerRef" class="product-comment-body" aria-live="polite">
        <div v-if="activeSearch" class="product-comment-search-state" role="status">
          <span>正在筛选：{{ activeSearch }}</span>
          <button type="button" :disabled="loading || submitting || workflowBusy || deletingId !== null" data-ai-action="requirement.product-comments.view-all" @click="viewAllComments">查看全部留言</button>
        </div>
        <button v-if="hasEarlier" type="button" class="product-comment-earlier" :disabled="loadingEarlier || workflowBusy" @click="loadEarlier">
          {{ loadingEarlier ? "正在加载..." : "加载更早留言" }}
        </button>
        <p v-if="loading && !comments.length" class="product-comment-state" role="status">正在加载留言...</p>
        <p v-else-if="!comments.length && !error" class="product-comment-state">{{ activeSearch ? '没有匹配的留言' : '暂无留言' }}</p>
        <ol v-else class="product-comment-list" :aria-label="`${title}列表`">
          <li
            v-for="comment in comments"
            :key="comment.id"
            class="product-comment-item"
            :class="{ 'is-own': comment.isOwn }"
          >
            <article
              class="product-comment-bubble"
              data-product-comment-bubble
              :data-comment-id="comment.id"
              :tabindex="comment.canDelete ? 0 : undefined"
              :title="comment.canDelete ? '右键打开留言操作' : undefined"
              :aria-haspopup="comment.canDelete ? 'menu' : undefined"
              :aria-controls="comment.canDelete ? deleteMenuId : undefined"
              :aria-expanded="comment.canDelete ? deleteMenu?.commentId === comment.id : undefined"
              :aria-keyshortcuts="comment.canDelete ? 'Shift+F10' : undefined"
              @contextmenu="openDeleteMenu(comment, $event)"
              @keydown="handleBubbleKeydown(comment, $event)"
            >
              <div class="product-comment-meta">
                <strong :title="comment.authorName">{{ comment.authorName }}</strong>
                <time :datetime="comment.createdAt">{{ formatTime(comment.createdAt) }}</time>
              </div>
              <p class="product-comment-content">{{ comment.content }}</p>
              <div class="product-comment-workflow" aria-live="polite">
                <div v-if="comment.acceptors.length" class="product-comment-accepted">
                  <span>{{ comment.acceptors.length }} 人已受理</span>
                  <ul :aria-label="`${comment.authorName}的留言受理人列表`">
                    <li v-for="(acceptor, index) in comment.acceptors" :key="`${acceptor.userId}-${acceptor.acceptedAt}-${index}`">
                      <strong>{{ acceptor.name }}</strong>
                      <time v-if="acceptor.acceptedAt" :datetime="acceptor.acceptedAt">{{ formatTime(acceptor.acceptedAt) }}</time>
                      <span v-else>受理时间未知</span>
                    </li>
                  </ul>
                </div>
                <p v-if="comment.isOwn && !comment.acceptors.length && !(projectWorkflow && (comment.canComplete || comment.acknowledgedAt))"
                  class="product-comment-pending">{{ pendingLabel }}</p>
                <p v-else-if="comment.acceptedByMe" class="product-comment-pending">你已受理</p>
                <button
                  v-else-if="comment.canAccept"
                  type="button"
                  class="product-comment-accept"
                  :disabled="workflowBusy || deletingId !== null"
                  :aria-label="`受理${comment.authorName}的留言`"
                  @click="acceptComment(comment)"
                >{{ acceptingId === comment.id ? "受理中..." : "受理留言" }}</button>
                <p v-else-if="!comment.isOwn && !comment.acceptors.length && !(projectWorkflow && comment.acknowledgedAt)"
                  class="product-comment-pending">等待受理</p>
                <template v-if="projectWorkflow">
                  <p v-if="comment.acknowledgedAt" class="product-comment-pending">
                    {{ comment.isOwn ? "已知晓" : "留言者已知晓" }}
                    <time :datetime="comment.acknowledgedAt">{{ formatTime(comment.acknowledgedAt) }}</time>
                  </p>
                  <p v-else-if="comment.canComplete && !comment.canAcknowledge"
                    class="product-comment-pending">当前服务暂不支持标记已知晓。</p>
                  <div v-if="comment.canDelete && (comment.canComplete || (comment.isOwn && comment.acknowledgedAt))"
                    class="product-comment-project-actions">
                    <button v-if="comment.canAcknowledge" type="button" class="product-comment-accept"
                      :disabled="mutationBusy || loading || loadingEarlier" data-project-comment-acknowledge
                      @click="acknowledgeComment(comment, $event)">{{ acknowledgingId === comment.id ? "保存中..." : "已知晓" }}</button>
                    <button type="button" class="product-comment-complete" data-project-comment-delete
                      :disabled="mutationBusy || loading || loadingEarlier" :aria-label="`删除${comment.authorName}的留言`"
                      @click="beginDelete(comment)">删除</button>
                  </div>
                </template>
                <template v-else>
                  <button
                    v-if="comment.canComplete"
                    type="button"
                    class="product-comment-complete"
                    :disabled="workflowBusy || deletingId !== null"
                    :aria-label="`确认完成并删除${comment.authorName}的留言`"
                    @click="completeComment(comment)"
                  >{{ completingId === comment.id ? "正在完成..." : "确认完成并删除" }}</button>
                </template>
                <div v-if="workflowError?.id === comment.id" class="product-comment-workflow-error" role="alert">
                  <span>{{ workflowError.message }}</span>
                  <button
                    v-if="workflowError.action === 'accept'"
                    type="button"
                    :disabled="workflowBusy"
                    @click="acceptComment(comment)"
                  >重试受理</button>
                  <button
                    v-else-if="workflowError.action === 'complete'"
                    type="button"
                    :disabled="workflowBusy"
                    @click="completeComment(comment)"
                  >重试完成</button>
                  <button v-else-if="workflowError.action === 'acknowledge' && comment.canAcknowledge"
                    type="button" :disabled="mutationBusy || loading || loadingEarlier"
                    @click="acknowledgeComment(comment, $event)">重试标记已知晓</button>
                </div>
              </div>

            </article>
          </li>
        </ol>
        <div v-if="error" class="product-comment-error" role="alert">
          <span>{{ error }}</span>
          <button v-if="!submitting && deletingId === null" type="button" :disabled="loading" @click="loadComments({ preserve: true })">重试</button>
        </div>
      </div>

      <form class="product-comment-composer" @submit.prevent="submitComment">
        <div  class="product-comment-compose-field">
          <textarea
            :id="`${titleId}-input`"
            ref="desktopTextareaRef"
            v-model="draft"
            rows="1"
            aria-label="留言内容"
            maxlength="2000"
            placeholder="输入留言，最多 2000 字"
            :disabled="guarded && (!canComment || mutationBusy)"
            @input="saveDraft"
            @keydown="handleDesktopComposerKeydown"
          ></textarea>
          <button
            type="submit"
            :disabled="!canComment || submitting || loading || loadingEarlier || workflowBusy || deletingId !== null || !draft.trim()"
            :aria-label="submitting ? '发送中' : '发送留言'"
            :title="submitting ? '发送中' : '发送留言'"
            :aria-busy="submitting"
          ><Send :size="16" aria-hidden="true" /></button>
        </div>
      </form>
      </section>
    </DevManagementLayerTransition>

    <DevManagementLayerTransition kind="popover">
      <div
      v-if="open && deleteMenu"
      :id="deleteMenuId"
      ref="deleteMenuRef"
      class="product-comment-context-menu"
      role="menu"
      aria-label="留言操作"
      :style="{ left: `${deleteMenu.left}px`, top: `${deleteMenu.top}px` }"
      data-product-comment-context-menu
      @pointerdown.stop
      @contextmenu.prevent
      @keydown="event => { if (['ArrowUp', 'ArrowDown', 'Home', 'End'].includes(event.key)) { event.preventDefault(); deleteMenuRef?.querySelector('[role=menuitem]')?.focus(); } }"
    >
      <button type="button" role="menuitem" @click="beginDeleteFromMenu">
        <Trash2 :size="14" aria-hidden="true" />删除留言
      </button>
      </div>
    </DevManagementLayerTransition>
    <UnsavedChangesDialog
      :open="open && leaveConfirmOpen" :z-index="2700" @cancel="leaveConfirmOpen = false; pendingLeave = null" @confirm="discardAndLeave"
    />
    <UnsavedChangesDialog
      :open="open && deleteConfirmId !== null"
      title="删除留言"
      message="确认删除这条留言？"
      :error-message="deleteError?.id === deleteConfirmId ? deleteError.message : ''"
      cancel-text="取消"
      confirm-text="确认删除"
      confirm-tone="danger"
      appearance="dev-management"
      :busy="deletingId !== null"
      :z-index="2700"
      fallback-focus-selector="[data-product-comment-close]"
      @cancel="cancelDelete"
      @confirm="confirmDeleteFromDialog"
    />
  </Teleport>
</template>

<style scoped>
.product-comment-popover {
  --comment-bubble-background: #eaf4ff;
  --comment-bubble-border: #b8cee6;
  position: fixed;
  z-index: 2500;
  display: flex;
  width: min(412px, calc(100vw - 16px));
  height: min(574px, calc(100vh - 16px));
  max-height: min(574px, calc(100vh - 16px));
  flex-direction: column;
  overflow: hidden;
  border: 1px solid #c7ced8;
  border-radius: 7px;
  background: #fff;
  color: #263244;
  box-shadow: 0 14px 34px rgb(15 23 42 / 20%);
  font-family: "Helvetica Neue", Arial, sans-serif;
}
.product-comment-head { display: flex; min-height: 43px; flex: 0 0 auto; align-items: center; justify-content: space-between; border-bottom: 1px solid #e1e5ea; padding: 0 8px 0 12px; }
.product-comment-head > div { display: flex; min-width: 0; align-items: center; gap: 7px; }
.product-comment-head .product-comment-head-actions { flex: 0 0 auto; gap: 2px; }
.product-comment-head.is-draggable { cursor: grab; touch-action: none; user-select: none; }
.product-comment-head.is-draggable:active { cursor: grabbing; }
.product-comment-head.is-draggable:focus-visible { outline: 2px solid #60a5fa; outline-offset: -2px; }
.product-comment-head h3 { margin: 0; font-size: 13px; line-height: 18px; }
.product-comment-subject { flex: 0 0 auto; margin: 0; padding: 8px 12px; border-bottom: 1px solid var(--mj-border, #e2e8f0); color: var(--mj-muted, #64748b); font-size: 12px; overflow-wrap: anywhere; max-height: 68px; overflow-y: auto; }
.product-comment-head span { color: #697587; font-size: 10px; font-weight: 700; }
.product-comment-head button { display: grid; width: 30px; height: 30px; place-items: center; border: 0; border-radius: 4px; background: transparent; color: #697587; cursor: pointer; }
.product-comment-head button:hover, .product-comment-head button:focus-visible { background: #eef2ff; color: #002fa7; outline: 0; }
.product-comment-body { min-height: 0; flex: 1 1 auto; overflow-y: auto; overscroll-behavior: contain; padding: 0 12px; }
.product-comment-search-state { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 8px 0; color: #64748b; font-size: 12px; }
.product-comment-search-state > span { min-width: 0; overflow-wrap: anywhere; }
.product-comment-search-state > button { flex-shrink: 0; border: 1px solid #cfd8e3; border-radius: 7px; background: #fff; padding: 5px 8px; color: #2563eb; cursor: pointer; }
.product-comment-search-state > button:disabled { cursor: not-allowed; opacity: .58; }
/* Page-level comments stay below the toolbar's teleported filter menus. */
.product-comment-popover.has-content-filter { z-index: var(--dev-management-layer-page-popover, 80); }
.product-comment-state { margin: 26px 0; color: #758194; font-size: 12px; text-align: center; }
.product-comment-earlier { display: block; min-height: 30px; margin: 8px auto 2px; border: 0; background: transparent; color: #315da8; font-size: 11px; font-weight: 700; cursor: pointer; }
.product-comment-list { display: flex; flex-direction: column; gap: 12px; margin: 0; padding: 10px 4px 14px; list-style: none; }
.product-comment-item { display: flex; width: 100%; justify-content: flex-start; }
.product-comment-item.is-own { justify-content: flex-end; }
.product-comment-bubble { position: relative; max-width: 84%; border: 1px solid var(--comment-bubble-border); border-radius: 7px; background: var(--comment-bubble-background); padding: 8px 10px 10px; }
.product-comment-bubble::after { position: absolute; bottom: -5px; width: 9px; height: 9px; border-right: 1px solid var(--comment-bubble-border); border-bottom: 1px solid var(--comment-bubble-border); background: var(--comment-bubble-background); content: ""; transform: rotate(45deg); }
.product-comment-item:not(.is-own) .product-comment-bubble::after { left: 13px; }
.product-comment-item.is-own .product-comment-bubble::after { right: 13px; }
.product-comment-bubble:focus-visible { outline: 2px solid #002fa7; outline-offset: 2px; }
.product-comment-meta { display: flex; min-width: 0; align-items: center; gap: 6px; }
.product-comment-item.is-own .product-comment-meta { justify-content: flex-end; text-align: right; }
.product-comment-meta strong { min-width: 0; overflow: hidden; font-size: 11px; line-height: 16px; text-overflow: ellipsis; white-space: nowrap; }
.product-comment-meta time { color: #7b8696; font-size: 9px; white-space: nowrap; }
.product-comment-content { margin: 5px 0 0; color: #314257; font-size: 12px; line-height: 18px; overflow-wrap: anywhere; white-space: pre-wrap; }
.product-comment-workflow { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: 8px; border-top: 1px solid rgb(49 93 168 / 16%); padding-top: 7px; }
.product-comment-item.is-own .product-comment-workflow { justify-content: flex-end; text-align: right; }
.product-comment-pending { margin: 0; color: #697587; font-size: 10px; font-weight: 700; }
.product-comment-project-actions { display: inline-flex; gap: inherit; }
.product-comment-accepted { display: grid; width: 100%; min-width: 0; gap: 4px; color: #52647a; font-size: 10px; line-height: 15px; }
.product-comment-accepted > span { font-weight: 750; }
.product-comment-accepted ul { display: grid; min-width: 0; gap: 3px; margin: 0; padding: 0; list-style: none; }
.product-comment-accepted li { display: flex; min-width: 0; align-items: baseline; justify-content: space-between; gap: 8px; }
.product-comment-item.is-own .product-comment-accepted { text-align: right; }
.product-comment-accepted strong { min-width: 0; color: #294f87; overflow-wrap: anywhere; }
.product-comment-accepted time, .product-comment-accepted li > span { flex: 0 0 auto; color: #7b8696; font-size: 9px; white-space: nowrap; }
.product-comment-accept, .product-comment-complete, .product-comment-workflow-error button { min-height: 28px; border-radius: 4px; background: #fff; padding: 0 9px; font-size: 10px; font-weight: 750; cursor: pointer; }
.product-comment-accept { border: 1px solid #315da8; color: #244f95; }
.product-comment-complete { border: 1px solid #b34b62; color: #9a2945; }
.product-comment-accept:hover, .product-comment-accept:focus-visible { background: #f0f5ff; outline: 2px solid rgb(49 93 168 / 14%); outline-offset: 1px; }
.product-comment-complete:hover, .product-comment-complete:focus-visible { background: #fff2f6; outline: 2px solid rgb(199 37 93 / 14%); outline-offset: 1px; }
.product-comment-workflow button:disabled { opacity: .55; cursor: not-allowed; }
.product-comment-workflow-error { display: flex; min-width: 100%; align-items: center; justify-content: flex-end; gap: 7px; color: #9a2b38; font-size: 10px; line-height: 15px; text-align: left; }
.product-comment-workflow-error span { min-width: 0; flex: 1; overflow-wrap: anywhere; }
.product-comment-workflow-error button { flex: 0 0 auto; border: 1px solid #c65b67; color: #9f2634; }
.product-comment-delete-confirm { display: flex; min-height: 31px; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: 6px; margin-top: 8px; border-top: 1px solid rgb(143 38 50 / 20%); padding-top: 7px; color: #8f2632; font-size: 10px; }
.product-comment-delete-confirm span { min-width: 100%; }
.product-comment-delete-confirm button, .product-comment-error button { min-height: 26px; border: 1px solid #ccd3dc; border-radius: 4px; background: #fff; padding: 0 8px; color: #49566a; font-size: 10px; cursor: pointer; }
.product-comment-delete-confirm button:first-of-type { border-color: #c65b67; color: #9f2634; }
.product-comment-delete-error { margin: 7px 0 0; color: #9a2b38; font-size: 10px; line-height: 15px; overflow-wrap: anywhere; }
.product-comment-error { display: flex; align-items: center; gap: 8px; border-top: 1px solid #f0cbd0; padding: 8px 0; color: #9a2b38; font-size: 10px; }
.product-comment-error span { min-width: 0; flex: 1; overflow-wrap: anywhere; }
.product-comment-composer { display: flex; flex: 0 0 auto; flex-direction: column; padding: 9px 12px 10px; }
.product-comment-composer input, .product-comment-composer textarea { width: 100%; border: 1px solid #cbd2dc; border-radius: 5px; background: #fff; padding: 7px 8px; color: #263244; font: inherit; font-size: 12px; line-height: 18px; }
.product-comment-compose-field { position: relative; min-height: 40px; }
.product-comment-composer .product-comment-compose-field textarea { display: block; height: 40px; min-height: 40px; max-height: 106px; overflow-y: auto; border-radius: 20px; padding: 10px 46px 4px 12px; resize: none; }
.product-comment-composer textarea { min-height: 66px; resize: vertical; }
.product-comment-composer input:focus, .product-comment-composer textarea:focus { border-color: #315da8; outline: 2px solid rgb(49 93 168 / 15%); }
.product-comment-composer button[type="submit"] { display: inline-flex; min-height: 30px; align-items: center; gap: 5px; border: 1px solid #002fa7; border-radius: 4px; background: #002fa7; padding: 0 11px; color: #fff; font-size: 11px; font-weight: 750; cursor: pointer; }
.product-comment-composer .product-comment-compose-field button[type="submit"] { position: absolute; right: 4px; bottom: 4px; display: grid; width: 32px; height: 32px; min-height: 32px; place-items: center; border-radius: 50%; padding: 0; }
.product-comment-compose-field button[type="submit"]:focus-visible { outline: 3px solid rgb(96 165 250 / 45%); outline-offset: 1px; }
.product-comment-composer button:disabled, .product-comment-earlier:disabled { opacity: .55; cursor: not-allowed; }
.product-comment-context-menu { position: fixed; z-index: 2600; min-width: 132px; border: 1px solid #c7ced8; border-radius: 5px; background: #fff; padding: 4px; box-shadow: 0 9px 22px rgb(15 23 42 / 18%); font-family: "Helvetica Neue", Arial, sans-serif; }
.product-comment-context-menu button { display: flex; width: 100%; min-height: 32px; align-items: center; gap: 7px; border: 0; border-radius: 3px; background: transparent; padding: 0 8px; color: #9f2634; font-size: 11px; font-weight: 700; cursor: pointer; }
.product-comment-context-menu button:hover, .product-comment-context-menu button:focus-visible { background: #fff2f6; outline: 2px solid rgb(199 37 93 / 14%); }
</style>
