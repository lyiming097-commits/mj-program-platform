<!-- Adapted from platform-ui/PlatformRichTextEditor.vue for this App's attachment limits. -->
<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";
import {
  Bold,
  ClipboardPaste,
  Italic,
  Link2,
  List,
  ListOrdered,
  Redo2,
  Underline as UnderlineIcon,
  Undo2,
} from "@lucide/vue";
import { PlatformImagePreviewDialog } from "@platform-ui";
import { preparePastedImage, sanitizeRichHtml } from "./platform-rich-text.js";

const props = defineProps({
  modelValue: { type: String, default: "" },
  editorId: { type: String, default: "" },
  showToolbar: { type: Boolean, default: true },
  showPasteButton: { type: Boolean, default: true },
  disabled: { type: Boolean, default: false },
  invalid: { type: Boolean, default: false },
  required: { type: Boolean, default: false },
  placeholder: { type: String, default: "请输入详情" },
  ariaLabel: { type: String, default: "详情" },
  ariaDescribedby: { type: String, default: "" },
  compact: { type: Boolean, default: false },
});

const emit = defineEmits(["blur", "update:modelValue", "preview-open-change"]);
const rootRef = ref(null);
const editorRef = ref(null);
const linkPopoverRef = ref(null);
const linkInputRef = ref(null);
const activeCommands = ref(new Set());
const linkPopoverOpen = ref(false);
const linkUrl = ref("https://");
const linkError = ref("");
const pasteError = ref("");
const previewSource = ref("");
watch(previewSource, value => emit("preview-open-change", Boolean(value)));
const instanceId = useId();
const resolvedEditorId = props.editorId || `${instanceId}-platform-rich-editor`;
const linkInputId = `${instanceId}-rich-link`;
const linkErrorId = `${instanceId}-rich-link-error`;
let savedLinkRange = null;
let pendingExternalSync = null;
let previewTrigger = null;
let imageObserver = null;

const tools = [
  { command: "bold", label: "加粗", icon: Bold },
  { command: "italic", label: "斜体", icon: Italic },
  { command: "underline", label: "下划线", icon: UnderlineIcon },
  { separator: true },
  { command: "insertUnorderedList", label: "无序列表", icon: List },
  { command: "insertOrderedList", label: "有序列表", icon: ListOrdered },
  { command: "createLink", label: "插入链接", icon: Link2 },
  { separator: true },
  { command: "undo", label: "撤销", icon: Undo2 },
  { command: "redo", label: "重做", icon: Redo2 },
];

function syncEditor(value = props.modelValue) {
  const editor = editorRef.value;
  if (!editor) return;
  const next = sanitizeRichHtml(value);
  const current = editor.innerHTML;
  const interactionActive = rootRef.value?.contains(document.activeElement);
  if (interactionActive) {
    if (String(value || "") === current || next === sanitizeRichHtml(current)) return;
    pendingExternalSync = { html: next, baseline: current };
    return;
  }
  pendingExternalSync = null;
  if (editor.innerHTML !== next) editor.innerHTML = next;
}

function emitContent({ sanitize = false, localChange = false } = {}) {
  const editor = editorRef.value;
  if (!editor) return;
  if (localChange) pendingExternalSync = null;
  const value = sanitize ? sanitizeRichHtml(editor.innerHTML) : editor.innerHTML;
  if (sanitize && editor.innerHTML !== value) editor.innerHTML = value;
  emit("update:modelValue", value);
}

function updateActiveCommands() {
  if (!editorRef.value?.contains(document.activeElement)) {
    activeCommands.value = new Set();
    return;
  }
  const next = new Set();
  ["bold", "italic", "underline", "insertUnorderedList", "insertOrderedList"].forEach((command) => {
    try {
      if (document.queryCommandState(command)) next.add(command);
    } catch {
      // Browser editing support varies; inactive is the safe fallback.
    }
  });
  activeCommands.value = next;
}

async function openLinkPopover() {
  const selection = window.getSelection();
  if (!selection || selection.isCollapsed || !editorRef.value?.contains(selection.anchorNode)) return;
  savedLinkRange = selection.getRangeAt(0).cloneRange();
  linkUrl.value = "https://";
  linkError.value = "";
  linkPopoverOpen.value = true;
  await nextTick();
  linkInputRef.value?.focus?.();
  linkInputRef.value?.select?.();
}

function closeLinkPopover({ restoreSelection = true } = {}) {
  if (!linkPopoverOpen.value && !savedLinkRange) return;
  const range = savedLinkRange;
  savedLinkRange = null;
  linkPopoverOpen.value = false;
  linkError.value = "";
  if (restoreSelection && range && editorRef.value && !props.disabled) {
    editorRef.value.focus();
    try {
      const selection = window.getSelection();
      selection?.removeAllRanges();
      selection?.addRange(range);
    } catch {
      // The selected nodes may have been replaced by an external model update.
    }
  }
}

function insertLink() {
  const normalized = String(linkUrl.value || "").trim();
  if (!/^(https?:|mailto:|tel:|\/|#)/i.test(normalized)) {
    linkError.value = "请输入有效的链接地址";
    return;
  }
  if (!savedLinkRange || !editorRef.value) {
    closeLinkPopover({ restoreSelection: false });
    return;
  }
  const range = savedLinkRange;
  closeLinkPopover({ restoreSelection: false });
  editorRef.value.focus();
  const selection = window.getSelection();
  try {
    selection?.removeAllRanges();
    selection?.addRange(range);
  } catch {
    return;
  }
  document.execCommand("createLink", false, normalized);
  emitContent({ localChange: true });
  updateActiveCommands();
}

function runCommand(command) {
  if (props.disabled || !editorRef.value) return;
  editorRef.value.focus();
  if (command === "createLink") {
    openLinkPopover();
    return;
  }
  document.execCommand(command, false, null);
  emitContent({ localChange: true });
  updateActiveCommands();
}

function focus() {
  if (!props.disabled) editorRef.value?.focus?.();
}

function decorateImages() {
  editorRef.value?.querySelectorAll?.("img").forEach((image) => {
    image.tabIndex = 0;
    image.contentEditable = "false";
    image.setAttribute("role", "button");
    image.setAttribute("aria-label", "查看图片原图");
    image.setAttribute("title", "点击查看大图");
  });
}

function openImagePreview(image) {
  const source = String(image?.getAttribute?.("src") || "").trim();
  if (!source) return;
  previewTrigger = image;
  previewSource.value = source;
}

function imageFromEvent(event) {
  const image = event.target?.closest?.("img");
  return image && editorRef.value?.contains(image) ? image : null;
}

function handleEditorClick(event) {
  const image = imageFromEvent(event);
  if (image) openImagePreview(image);
}

function handleEditorKeydown(event) {
  if (!["Enter", " "].includes(event.key)) return;
  const image = imageFromEvent(event);
  if (!image) return;
  event.preventDefault();
  event.stopPropagation();
  openImagePreview(image);
}

function closeImagePreview() {
  const source = previewSource.value;
  previewSource.value = "";
  const focusTarget = previewTrigger;
  previewTrigger = null;
  nextTick(() => {
    const matchingImage = [...(editorRef.value?.querySelectorAll?.("img") || [])]
      .find((image) => image.getAttribute("src") === source);
    const target = focusTarget?.isConnected ? focusTarget : matchingImage || editorRef.value;
    if (target?.isConnected) target.focus?.({ preventScroll: true });
  });
}

function settleEditorAfterInteraction() {
  const editor = editorRef.value;
  if (!editor) return;
  const pending = pendingExternalSync;
  pendingExternalSync = null;
  if (pending && editor.innerHTML === pending.baseline) {
    if (editor.innerHTML !== pending.html) editor.innerHTML = pending.html;
  } else {
    emitContent({ sanitize: true });
  }
}

function handleRootFocusOut(event) {
  if (rootRef.value?.contains(event.relatedTarget)) return;
  if (linkPopoverOpen.value) closeLinkPopover({ restoreSelection: false });
  settleEditorAfterInteraction();
  emit("blur");
  window.setTimeout(updateActiveCommands, 0);
}

function handleLinkPopoverFocusOut(event) {
  if (!linkPopoverRef.value?.contains(event.relatedTarget)) closeLinkPopover({ restoreSelection: false });
}

function handleDocumentPointerDown(event) {
  if (linkPopoverOpen.value && !linkPopoverRef.value?.contains(event.target)) closeLinkPopover({ restoreSelection: false });
}

function insertImageAtRange(dataUrl, range) {
  const editor = editorRef.value;
  if (!editor || !range) return;
  editor.focus();
  const selection = window.getSelection();
  try {
    selection?.removeAllRanges();
    selection?.addRange(range);
    range.deleteContents();
    const image = document.createElement("img");
    image.src = dataUrl;
    image.alt = "";
    image.loading = "lazy";
    range.insertNode(image);
    const spacer = document.createTextNode("\u00a0");
    image.after(spacer);
    range.setStartAfter(spacer);
    range.collapse(true);
    selection?.removeAllRanges();
    selection?.addRange(range);
  } catch {
    pasteError.value = "图片插入失败，请重试";
    return;
  }
  emitContent({ localChange: true });
}

function currentEditorRange({ createAtEnd = false } = {}) {
  const selection = window.getSelection();
  if (selection && selection.rangeCount && editorRef.value?.contains(selection.anchorNode)) {
    return selection.getRangeAt(0).cloneRange();
  }
  if (!createAtEnd || !editorRef.value) return null;
  const range = document.createRange();
  range.selectNodeContents(editorRef.value);
  range.collapse(false);
  return range;
}

function insertTextAtRange(text, range) {
  const editor = editorRef.value;
  if (!editor || !range || !text) return false;
  editor.focus();
  const selection = window.getSelection();
  try {
    selection?.removeAllRanges();
    selection?.addRange(range);
  } catch {
    return false;
  }
  const inserted = document.execCommand("insertText", false, text);
  if (!inserted) {
    range.deleteContents();
    const textNode = document.createTextNode(text);
    range.insertNode(textNode);
    range.setStartAfter(textNode);
    range.collapse(true);
    selection?.removeAllRanges();
    selection?.addRange(range);
  }
  emitContent({ localChange: true });
  return true;
}

async function pasteFromClipboard() {
  if (props.disabled || !editorRef.value) return;
  pasteError.value = "";
  const range = currentEditorRange({ createAtEnd: true });
  if (!range) {
    pasteError.value = "请先点击详情编辑区，再粘贴内容";
    focus();
    return;
  }
  try {
    if (navigator.clipboard?.read) {
      const clipboardItems = await navigator.clipboard.read();
      for (const item of clipboardItems) {
        const imageType = (item.types || []).find((type) => String(type).toLowerCase().startsWith("image/"));
        if (imageType) {
          const file = await item.getType(imageType);
          const dataUrl = await preparePastedImage(file);
          insertImageAtRange(dataUrl, range);
          return;
        }
      }
      for (const item of clipboardItems) {
        if ((item.types || []).includes("text/plain")) {
          const blob = await item.getType("text/plain");
          const text = await blob.text();
          if (text) insertTextAtRange(text, range);
          else pasteError.value = "剪贴板没有可粘贴内容";
          return;
        }
      }
      pasteError.value = "剪贴板没有可粘贴内容";
      return;
    }
    if (navigator.clipboard?.readText) {
      const text = await navigator.clipboard.readText();
      if (text) insertTextAtRange(text, range);
      else pasteError.value = "剪贴板没有可粘贴内容";
      return;
    }
    pasteError.value = "当前浏览器不支持按钮粘贴，请使用 Ctrl+V";
  } catch {
    pasteError.value = "请使用 Ctrl+V 或允许剪贴板权限后重试";
    focus();
  }
}

async function handlePaste(event) {
  const imageItem = [...(event.clipboardData?.items || [])]
    .find((item) => item.kind === "file" && String(item.type || "").toLowerCase().startsWith("image/"));
  if (imageItem) {
    event.preventDefault();
    pasteError.value = "";
    const range = currentEditorRange();
    if (!range) {
      pasteError.value = "请先点击详情编辑区，再粘贴图片";
      return;
    }
    try {
      const dataUrl = await preparePastedImage(imageItem.getAsFile());
      insertImageAtRange(dataUrl, range);
    } catch (error) {
      pasteError.value = error instanceof Error ? error.message : "图片处理失败，请重试";
    }
    return;
  }
  event.preventDefault();
  pasteError.value = "";
  const text = event.clipboardData?.getData("text/plain") || "";
  insertTextAtRange(text, currentEditorRange({ createAtEnd: true }));
}

function handleDrop(event) {
  event.preventDefault();
  const text = event.dataTransfer?.getData("text/plain") || "";
  if (text) document.execCommand("insertText", false, text);
  emitContent({ localChange: true });
}

watch(() => props.modelValue, (value) => syncEditor(value));
watch(() => props.disabled, (disabled) => {
  if (disabled && linkPopoverOpen.value) closeLinkPopover({ restoreSelection: false });
});

onMounted(async () => {
  await nextTick();
  syncEditor();
  decorateImages();
  if (typeof MutationObserver !== "undefined" && editorRef.value) {
    imageObserver = new MutationObserver(decorateImages);
    imageObserver.observe(editorRef.value, { childList: true, subtree: true });
  }
  document.addEventListener("pointerdown", handleDocumentPointerDown, true);
  document.addEventListener("selectionchange", updateActiveCommands);
});

onBeforeUnmount(() => {
  imageObserver?.disconnect();
  imageObserver = null;
  document.removeEventListener("pointerdown", handleDocumentPointerDown, true);
  document.removeEventListener("selectionchange", updateActiveCommands);
});

defineExpose({ focus, paste: pasteFromClipboard, insertText: text => insertTextAtRange(text, currentEditorRange({ createAtEnd: true })) });
</script>

<template>
  <div ref="rootRef" class="platform-rich-editor" :class="invalid ? 'is-invalid' : ''" @click="handleEditorClick" @focusout="handleRootFocusOut" @keydown="handleEditorKeydown">
    <div v-if="showToolbar || showPasteButton" class="platform-rich-editor-toolbar" role="toolbar" :aria-label="`${ariaLabel}工具栏`">
      <template v-if="showToolbar">
        <template v-for="(tool, index) in tools" :key="tool.command || `separator-${index}`">
          <span v-if="tool.separator" class="platform-rich-editor-separator" aria-hidden="true" />
          <button
            v-else
            type="button"
            class="platform-rich-editor-tool"
            :class="activeCommands.has(tool.command) ? 'is-active' : ''"
            :title="tool.label"
            :aria-label="tool.label"
            :aria-pressed="activeCommands.has(tool.command)"
            :disabled="disabled"
            @mousedown.prevent
            @click="runCommand(tool.command)"
          >
            <component :is="tool.icon" :size="16" aria-hidden="true" />
          </button>
        </template>
        <span v-if="showPasteButton" class="platform-rich-editor-separator" aria-hidden="true" />
      </template>
      <button
        v-if="showPasteButton"
        type="button"
        class="platform-rich-editor-tool platform-rich-editor-paste-tool"
        title="粘贴"
        aria-label="粘贴"
        :disabled="disabled"
        @mousedown.prevent
        @click="pasteFromClipboard"
      >
        <ClipboardPaste :size="16" aria-hidden="true" />
        <span>粘贴</span>
      </button>
      <p v-if="pasteError" class="platform-rich-editor-paste-error" role="alert">{{ pasteError }}</p>
      <div
        v-if="linkPopoverOpen"
        ref="linkPopoverRef"
        class="platform-rich-editor-link-popover"
        @mousedown.stop
        @focusout="handleLinkPopoverFocusOut"
        @keydown.esc.prevent.stop="closeLinkPopover()"
      >
        <label :for="linkInputId">链接地址</label>
        <input
          :id="linkInputId"
          ref="linkInputRef"
          v-model="linkUrl"
          type="text"
          inputmode="url"
          placeholder="https://example.com"
          :aria-invalid="linkError ? 'true' : undefined"
          :aria-describedby="linkError ? linkErrorId : undefined"
          @input="linkError = ''"
          @keydown.enter.prevent.stop="insertLink"
        />
        <p v-if="linkError" :id="linkErrorId">{{ linkError }}</p>
        <div class="platform-rich-editor-link-actions">
          <button type="button" @click="closeLinkPopover()">取消</button>
          <button type="button" @click="insertLink">插入</button>
        </div>
      </div>
    </div>
    <div
      :id="resolvedEditorId"
      ref="editorRef"
      class="platform-rich-editor-content"
      :class="[compact ? 'is-compact' : '', disabled ? 'is-disabled' : '']"
      :contenteditable="disabled ? 'false' : 'true'"
      :data-placeholder="placeholder"
      role="textbox"
      aria-multiline="true"
      :aria-label="ariaLabel"
      :aria-invalid="invalid ? 'true' : undefined"
      :aria-required="required ? 'true' : undefined"
      :aria-describedby="ariaDescribedby || undefined"
      @input="emitContent({ localChange: true })"
      @paste="handlePaste"
      @drop="handleDrop"
      @dragover.prevent
      @keyup="updateActiveCommands"
      @mouseup="updateActiveCommands"
    />
    <PlatformImagePreviewDialog
      :open="Boolean(previewSource)"
      :source="previewSource"
      @close="closeImagePreview"
    />
  </div>
</template>

<style scoped>
.platform-rich-editor {
  overflow: hidden;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  background: #fff;
  transition: border-color 0.14s ease, box-shadow 0.14s ease;
}

.platform-rich-editor:focus-within {
  border-color: #60a5fa;
  box-shadow: 0 0 0 3px rgba(147, 197, 253, 0.35);
}

.platform-rich-editor.is-invalid {
  border-color: #f87171;
  box-shadow: 0 0 0 3px rgba(252, 165, 165, 0.22);
}

.platform-rich-editor-toolbar {
  position: relative;
  display: flex;
  min-height: 44px;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  border-bottom: 1px solid #f1f5f9;
  background: #f8fafc;
  padding: 6px 8px;
}

.platform-rich-editor-tool {
  display: inline-flex;
  height: 32px;
  width: 32px;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: #64748b;
  cursor: pointer;
}

.platform-rich-editor-tool:hover,
.platform-rich-editor-tool:focus-visible {
  background: #fff;
  color: #2563eb;
}

.platform-rich-editor-tool.is-active {
  background: #eff6ff;
  color: #1d4ed8;
  box-shadow: inset 0 0 0 1px #dbeafe;
}

.platform-rich-editor-tool:disabled {
  cursor: not-allowed;
  opacity: 0.55;
}

.platform-rich-editor-paste-tool {
  width: auto;
  gap: 6px;
  padding: 0 10px;
  font-size: 12px;
  font-weight: 650;
}

.platform-rich-editor-separator {
  height: 20px;
  width: 1px;
  margin: 0 4px;
  background: #e2e8f0;
}

.platform-rich-editor-paste-error {
  flex-basis: 100%;
  margin: 2px 0 0;
  color: #dc2626;
  font-size: 12px;
}

.platform-rich-editor-link-popover {
  position: absolute;
  top: calc(100% + 6px);
  left: 8px;
  z-index: 20;
  width: min(360px, calc(var(--prototype-desktop-width) - 48px));
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
  padding: 12px;
  box-shadow: 0 18px 40px rgba(15, 23, 42, 0.16);
}

.platform-rich-editor-link-popover label {
  display: block;
  color: #475569;
  font-size: 12px;
  font-weight: 650;
}

.platform-rich-editor-link-popover input {
  box-sizing: border-box;
  width: 100%;
  height: 36px;
  margin-top: 6px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  padding: 0 10px;
  color: #0f172a;
  font: inherit;
  font-size: 13px;
  outline: 0;
}

.platform-rich-editor-link-popover input:focus {
  border-color: #60a5fa;
  box-shadow: 0 0 0 3px rgba(147, 197, 253, 0.35);
}

.platform-rich-editor-link-popover p {
  margin: 6px 0 0;
  color: #dc2626;
  font-size: 12px;
}

.platform-rich-editor-link-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 12px;
}

.platform-rich-editor-link-actions button {
  height: 32px;
  border-radius: 6px;
  padding: 0 12px;
  cursor: pointer;
  font: inherit;
  font-size: 12px;
  font-weight: 650;
}

.platform-rich-editor-link-actions button:first-child {
  border: 1px solid #e2e8f0;
  background: #fff;
  color: #475569;
}

.platform-rich-editor-link-actions button:last-child {
  border: 1px solid #2563eb;
  background: #2563eb;
  color: #fff;
}

.platform-rich-editor-content {
  min-height: 260px;
  max-height: 52vh;
  overflow-y: auto;
  overflow-wrap: anywhere;
  padding: 12px 16px;
  color: #334155;
  font-size: 14px;
  line-height: 1.75;
  outline: 0;
  word-break: break-word;
}

.platform-rich-editor-content.is-compact {
  min-height: 180px;
  max-height: 40vh;
}

.platform-rich-editor-content.is-disabled {
  cursor: not-allowed;
  background: #f8fafc;
}

.platform-rich-editor-content:empty::before {
  color: #94a3b8;
  content: attr(data-placeholder);
  pointer-events: none;
}

.platform-rich-editor-content :deep(p),
.platform-rich-editor-content :deep(div) {
  margin: 0 0 0.75rem;
}

.platform-rich-editor-content :deep(p:last-child),
.platform-rich-editor-content :deep(div:last-child) {
  margin-bottom: 0;
}

.platform-rich-editor-content :deep(ul),
.platform-rich-editor-content :deep(ol) {
  margin: 0.5rem 0 0.75rem;
  padding-left: 1.5rem;
}

.platform-rich-editor-content :deep(ul) { list-style: disc; }
.platform-rich-editor-content :deep(ol) { list-style: decimal; }
.platform-rich-editor-content :deep(li) { margin: 0.2rem 0; }

.platform-rich-editor-content :deep(a) {
  color: #2563eb;
  text-decoration: underline;
  text-underline-offset: 2px;
}

.platform-rich-editor-content :deep(img) {
  display: inline-block;
  width: 4.5rem;
  height: 4.5rem;
  max-width: 100%;
  aspect-ratio: 1 / 1;
  margin: 0 0.375rem 0 0;
  border: 1px solid #e2e8f0;
  border-radius: 4px;
  background: #f8fafc;
  cursor: zoom-in;
  object-fit: cover;
  vertical-align: text-bottom;
}

.platform-rich-editor-content :deep(img:focus-visible) {
  outline: 2px solid #2563eb;
  outline-offset: 2px;
}

</style>
