function editorSelection(editor) {
  const selection = editor?.ownerDocument?.defaultView?.getSelection?.();
  if (!selection?.rangeCount) return null;
  const range = selection.getRangeAt(0);
  const ancestor = range.commonAncestorContainer;
  return ancestor === editor || editor.contains(ancestor) ? { selection, range } : null;
}

function rangeTextLength(editor, container, offset) {
  const range = editor.ownerDocument.createRange();
  range.selectNodeContents(editor);
  try {
    range.setEnd(container, offset);
  } catch {
    return null;
  }
  return range.toString().length;
}

function editorTextLength(editor) {
  const range = editor.ownerDocument.createRange();
  range.selectNodeContents(editor);
  return range.toString().length;
}

function pointAtTextOffset(editor, requestedOffset) {
  const documentRef = editor.ownerDocument;
  const nodeFilter = documentRef.defaultView?.NodeFilter || globalThis.NodeFilter;
  const walker = nodeFilter
    ? documentRef.createTreeWalker(editor, nodeFilter.SHOW_TEXT)
    : null;
  let remaining = Math.max(0, Number(requestedOffset) || 0);
  let node = walker?.nextNode?.();
  while (node) {
    const length = node.data?.length || 0;
    if (remaining <= length) return { container: node, offset: remaining };
    remaining -= length;
    node = walker.nextNode();
  }
  return { container: editor, offset: editor.childNodes.length };
}

export function captureRichTextSelection(editor) {
  const active = editorSelection(editor);
  if (!active) return null;
  const { range } = active;
  const start = rangeTextLength(editor, range.startContainer, range.startOffset);
  const end = rangeTextLength(editor, range.endContainer, range.endOffset);
  if (start == null || end == null) return null;
  const total = editorTextLength(editor);
  return {
    start,
    end,
    collapsed: range.collapsed,
    atEnd: range.collapsed && end >= total,
  };
}

export function placeRichTextCaretAtEnd(editor, { focus = true } = {}) {
  if (!editor?.ownerDocument) return false;
  if (focus) editor.focus?.({ preventScroll: true });
  const selection = editor.ownerDocument.defaultView?.getSelection?.();
  if (!selection) return false;
  const range = editor.ownerDocument.createRange();
  range.selectNodeContents(editor);
  range.collapse(false);
  selection.removeAllRanges();
  selection.addRange(range);
  return true;
}

export function restoreRichTextSelection(editor, snapshot) {
  if (!editor?.ownerDocument || !snapshot) return false;
  if (snapshot.atEnd) return placeRichTextCaretAtEnd(editor, { focus: false });
  const selection = editor.ownerDocument.defaultView?.getSelection?.();
  if (!selection) return false;
  const start = pointAtTextOffset(editor, snapshot.start);
  const end = pointAtTextOffset(editor, snapshot.end);
  const range = editor.ownerDocument.createRange();
  try {
    range.setStart(start.container, start.offset);
    range.setEnd(end.container, end.offset);
  } catch {
    return placeRichTextCaretAtEnd(editor, { focus: false });
  }
  selection.removeAllRanges();
  selection.addRange(range);
  return true;
}

export function syncRichTextEditorHtml(editor, html, { preserveSelection = false } = {}) {
  if (!editor) return false;
  const nextHtml = String(html || "");
  if (editor.innerHTML === nextHtml) return false;
  const snapshot = preserveSelection ? captureRichTextSelection(editor) : null;
  editor.innerHTML = nextHtml;
  if (snapshot) restoreRichTextSelection(editor, snapshot);
  return true;
}

export function insertRichTextHtmlAtSelection(editor, html) {
  if (!editor?.ownerDocument || !html) return false;
  let active = editorSelection(editor);
  if (!active) {
    placeRichTextCaretAtEnd(editor);
    active = editorSelection(editor);
  }
  if (!active) return false;
  const template = editor.ownerDocument.createElement("template");
  template.innerHTML = String(html);
  const fragment = template.content;
  const lastNode = fragment.lastChild;
  if (!lastNode) return false;
  active.range.deleteContents();
  active.range.insertNode(fragment);
  active.range.setStartAfter(lastNode);
  active.range.collapse(true);
  active.selection.removeAllRanges();
  active.selection.addRange(active.range);
  return true;
}
