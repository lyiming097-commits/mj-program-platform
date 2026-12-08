import { pasteTextBranches, selectedRoots, textDocumentDepth, textTreeIndex } from "./textMindMap.js";

const MAX_BYTES = 8 * 1024 * 1024;
const bytes = (value) => new TextEncoder().encode(value).length;

export function textOutline(document, ids) {
  const { byId, children } = textTreeIndex(document);
  const stack = selectedRoots(document, ids, { includeRoot: true }).reverse().map((id) => [id, 0]);
  const lines = [];
  while (stack.length) {
    const [id, depth] = stack.pop();
    const title = byId.get(id).text.replace(/\r\n?|\n|\u2028|\u2029/g, " ");
    lines.push(`${"\t".repeat(depth)}${title}`);
    stack.push(...[...(children.get(id) || [])].reverse().map((child) => [child, depth + 1]));
  }
  return lines.join("\n");
}

export function parseTextOutline(value) {
  const text = String(value ?? "").replace(/^\uFEFF/, "");
  if (text.includes("\0")) throw new Error("粘贴内容包含无效字符");
  if (bytes(text) > MAX_BYTES) throw new Error("粘贴内容过大，请分批粘贴");
  const nodes = [], roots = [], stack = [];
  for (const line of text.split(/\r\n?|\n|\u2028|\u2029/)) {
    if (!line.trim()) continue;
    const [, whitespace, body] = /^([ \t]*)(.*)$/.exec(line);
    const indent = [...whitespace].reduce((sum, char) => sum + (char === "\t" ? 2 : 1), 0);
    // Strip exactly one list marker; numbers and punctuation in titles stay literal.
    const title = body.replace(/^[-+*](?:[ \t]|$)/, "");
    while (stack.length && stack.at(-1).indent >= indent) stack.pop();
    if (stack.length > 128 || nodes.length >= 10000) throw new Error("粘贴内容超过节点或层级上限，请拆分后粘贴");
    const id = String(nodes.length), parentId = stack.at(-1)?.id ?? "";
    nodes.push({ id, parentId, text: title });
    if (!stack.length) roots.push(id);
    stack.push({ id, indent });
  }
  if (!nodes.length) throw new Error("剪贴板中没有可粘贴的文本");
  return { schemaVersion: 1, roots, nodes };
}

// Both clipboard representations describe the same tree. Rich editors consume
// real lists; plain editors receive only titles and one Tab per level.
export function htmlOutline(document, ids) {
  const { byId, children } = textTreeIndex(document);
  const roots = selectedRoots(document, ids, { includeRoot: true });
  const listStart = (depth) => `<ul style="list-style-type:${depth === 0 ? "disc" : depth === 1 ? "circle" : "square"};padding-left:2em;margin:0">`;
  const escape = (text) => text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  const output = [listStart(0)], stack = ["</ul>", ...[...roots].reverse().map((id) => ({ id, depth: 0 }))];
  while (stack.length) {
    const item = stack.pop();
    if (typeof item === "string") { output.push(item); continue; }
    const title = byId.get(item.id).text.replace(/\r\n?|\n|\u2028|\u2029/g, " ");
    output.push(`<li>${escape(title)}`);
    stack.push("</li>");
    const descendants = children.get(item.id) || [];
    if (descendants.length) {
      output.push(listStart(item.depth + 1));
      stack.push("</ul>", ...[...descendants].reverse().map((id) => ({ id, depth: item.depth + 1 })));
    }
  }
  return output.join("");
}

export function parseHtmlOutline(value) {
  if (!value) return null;
  if (value.includes("\0")) throw new Error("粘贴内容包含无效字符");
  if (bytes(value) > MAX_BYTES) throw new Error("粘贴内容过大，请分批粘贴");
  // A detached template stays inert: pasted elements are never mounted or run.
  const template = globalThis.document.createElement("template");
  template.innerHTML = value;
  const ignored = new Set(["SCRIPT", "STYLE", "NOSCRIPT", "TEMPLATE", "IFRAME", "OBJECT", "EMBED"]);
  const scan = (container) => {
    const parts = [], lists = [], pending = [...container.childNodes].reverse();
    while (pending.length) {
      const node = pending.pop();
      if (node.nodeType === 3) { parts.push(node.nodeValue); continue; }
      if (node.nodeType !== 1 || ignored.has(node.tagName)) continue;
      if (node.tagName === "UL" || node.tagName === "OL") { lists.push(node); continue; }
      if (["BR", "P", "DIV"].includes(node.tagName)) parts.push(" ");
      pending.push(...[...node.childNodes].reverse());
    }
    return { title: parts.join("").replace(/\r\n?|\n|\u2028|\u2029/g, " ").trim(), lists };
  };
  const outer = scan(template.content);
  // Do not silently discard paragraphs in a mixed document: use its plain text.
  if (outer.title || !outer.lists.length) return null;
  const items = (lists, parentId, depth) => lists.flatMap((list) => [...list.children]
    .filter((node) => node.tagName === "LI").map((element) => ({ element, parentId, depth })));
  const nodes = [], roots = [], pending = items(outer.lists, "", 0).reverse();
  while (pending.length) {
    const { element, parentId, depth } = pending.pop();
    if (depth > 128 || nodes.length >= 10000) throw new Error("粘贴内容超过节点或层级上限，请拆分后粘贴");
    const { title, lists } = scan(element), id = String(nodes.length);
    nodes.push({ id, parentId, text: title });
    if (!parentId) roots.push(id);
    pending.push(...items(lists, id, depth + 1).reverse());
  }
  return nodes.length ? { schemaVersion: 1, roots, nodes } : null;
}

export function pasteTextOutline(document, value, targetId, { html = "" } = {}) {
  const parsed = parseHtmlOutline(html) || parseTextOutline(value);
  if (document.nodes.length + parsed.nodes.length > 10000) throw new Error("粘贴后超过 10000 个节点，请拆分为多张脑图");
  const result = pasteTextBranches(document, parsed, targetId);
  if (textDocumentDepth(result.document) > 128) throw new Error("粘贴后超过 128 层，请选择更上层节点或拆分脑图");
  // Include the server JSON serializer's separator spaces in this conservative bound.
  if (bytes(JSON.stringify(result.document)) + result.document.nodes.length * 8 + 16 > MAX_BYTES) {
    throw new Error("粘贴后脑图内容过大，请拆分为多张脑图");
  }
  return result;
}

export function readOutlineEvent(event) {
  const html = event.clipboardData.getData("text/html");
  return { text: event.clipboardData.getData("text/plain"), html };
}

export async function readOutlineClipboard() {
  if (navigator.clipboard?.read) {
    const items = await navigator.clipboard.read();
    for (const item of items) {
      if (!item.types.includes("text/plain") && !item.types.includes("text/html")) continue;
      const text = item.types.includes("text/plain") ? await (await item.getType("text/plain")).text() : "";
      const html = item.types.includes("text/html") ? await (await item.getType("text/html")).text() : "";
      return { text, html };
    }
    return { text: "", html: "" };
  }
  if (navigator.clipboard?.readText) return { text: await navigator.clipboard.readText(), html: "" };
  throw new Error("请选中目标节点后按 Ctrl+V（Mac：⌘V）粘贴");
}

export async function writeOutlineClipboard(text, { event, html = "" } = {}) {
  const fill = (clipboard) => {
    clipboard.setData("text/plain", text);
    clipboard.setData("text/html", html);
  };
  if (event?.clipboardData) { fill(event.clipboardData); event.preventDefault(); return; }
  try {
    if (navigator.clipboard?.write && typeof ClipboardItem !== "undefined") {
      await navigator.clipboard.write([new ClipboardItem({
        "text/plain": new Blob([text], { type: "text/plain" }), "text/html": new Blob([html], { type: "text/html" }),
      })]);
      return;
    }
  } catch { /* Embedded browsers may allow the user-initiated copy event only. */ }
  const focused = document.activeElement, input = document.createElement("textarea");
  input.value = text;
  input.style.cssText = "position:fixed;left:-9999px;top:0;opacity:0";
  let copied = false;
  const copy = (copyEvent) => { fill(copyEvent.clipboardData); copyEvent.preventDefault(); copied = true; };
  try {
    document.body.append(input); input.focus(); input.select();
    input.addEventListener("copy", copy);
    if (!document.execCommand("copy") || !copied) throw new Error("无法写入剪贴板，请选中节点后按 Ctrl+C（Mac：⌘C）复制");
  } finally { input.remove(); if (focused?.isConnected) focused.focus({ preventScroll: true }); }
}
