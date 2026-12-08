import assert from "node:assert/strict";
import test from "node:test";
import { htmlOutline, parseTextOutline, pasteTextOutline, textOutline, writeOutlineClipboard } from "./textMindMapClipboard.js";
import { notepadOutline, sampleMarkdownOutline, sampleOutline } from "../tests/fixtures/text-outline.js";

const blank = { schemaVersion: 1, rootId: "r", nodes: [{ id: "r", parentId: "", text: "根" }] };

test("rich clipboard uses actual nested lists with a bullet on the selected root", async () => {
  const text = "0\n\t1\n\t\t1.2\n\t\t\t1.1.1\n\t2";
  const pasted = pasteTextOutline(blank, text, "r");
  const html = '<ul style="list-style-type:disc;padding-left:2em;margin:0"><li>0<ul style="list-style-type:circle;padding-left:2em;margin:0"><li>1<ul style="list-style-type:square;padding-left:2em;margin:0"><li>1.2<ul style="list-style-type:square;padding-left:2em;margin:0"><li>1.1.1</li></ul></li></ul></li><li>2</li></ul></li></ul>';
  assert.equal(htmlOutline(pasted.document, pasted.ids), html);
  const data = new Map();
  let prevented = false;
  await writeOutlineClipboard(text, { html, event: { clipboardData: { setData: (type, value) => data.set(type, value) }, preventDefault: () => { prevented = true; } } });
  assert.equal(data.get("text/plain"), text);
  assert.equal(data.get("text/html"), html);
  assert.equal(prevented, true);
});

test("rich clipboard preserves separate roots and empty nodes, and escapes node titles", () => {
  const pasted = pasteTextOutline(blank, '- <img src="x" onerror="alert(1)"> & 文字\n  - \n- 第二枝', "r");
  assert.equal(htmlOutline(pasted.document, pasted.ids),
    '<ul style="list-style-type:disc;padding-left:2em;margin:0"><li>&lt;img src="x" onerror="alert(1)"&gt; &amp; 文字<ul style="list-style-type:circle;padding-left:2em;margin:0"><li></li></ul></li><li>第二枝</li></ul>');
});

test("the supplied outline preserves literal titles and every parent, in either direction", () => {
  const result = pasteTextOutline(blank, sampleOutline, "r");
  const parentText = new Map(result.document.nodes.map((node) => [node.id, node.text]));
  assert.deepEqual(result.document.nodes.slice(1).map((node) => [node.text, parentText.get(node.parentId)]), [
    ["0", "根"], ["1", "0"], ["1.1", "1"], ["1.2", "1"], ["1.1.1", "1.2"],
    ["2", "0"], ["2.1", "2"], ["2.2", "2"], ["2.2.1", "2.2"], ["2.2.1.1", "2.2.1"],
    ["10", "2.2.1.1"], ["11", "10"], ["12", "11"], ["13", "12"], ["14", "13"],
    ["2.2.2", "2.2"], ["2.3", "2"],
  ]);
  assert.equal(textOutline(result.document, result.ids), sampleOutline);
  const legacy = pasteTextOutline(blank, sampleMarkdownOutline, "r");
  assert.equal(textOutline(legacy.document, legacy.ids), sampleOutline, "old Markdown remains importable, but export uses Tabs");
  assert.equal(blank.nodes.length, 1);
});

test("the user's Notepad text round-trips with literal Tabs and correct branch parents", () => {
  const result = pasteTextOutline(blank, notepadOutline, "r");
  assert.equal(textOutline(result.document, result.ids), notepadOutline);
  const titles = new Map(result.document.nodes.map((node) => [node.id, node.text]));
  assert.deepEqual(result.document.nodes.slice(1).map((node) => [node.text, titles.get(node.parentId)]), [
    ["1.1", "根"], ["1.2", "根"], ["1.1.1", "1.2"], ["2.1", "根"], ["2.2", "根"],
    ["2.2.1", "2.2"], ["2.2.1.1", "2.2.1"], ["10", "2.2.1.1"], ["11", "10"],
    ["12", "11"], ["1322", "12"], ["14", "1322"], ["2.2.2", "2.2"], ["2.3", "根"],
  ]);
});

test("multi-selection follows document branch order and does not repeat selected descendants", () => {
  const { document } = pasteTextOutline(blank, sampleOutline, "r");
  const id = (text) => document.nodes.find((node) => node.text === text).id;
  assert.equal(textOutline(document, [id("2.1"), id("1.1.1"), id("1.2")]), "1.2\n\t1.1.1\n2.1");
});

test("plain lines, tabs, CRLF, blank nodes and literal HTML are text, never executable markup", () => {
  const result = pasteTextOutline(blank, "\uFEFF  - 分支\r\n\t\t- <img onerror=alert(1)>\r\n\r\n  - \r\n  普通文字\n  1. 编号标题", "r");
  assert.equal(textOutline(result.document, result.ids), "分支\n\t<img onerror=alert(1)>\n\n普通文字\n1. 编号标题");
  const nested = pasteTextOutline({ ...blank, nodes: [...blank.nodes, { id: "left", text: "左侧", parentId: "r", side: "left" }], schemaVersion: 2 }, "- 子\n  - 孙", "left");
  assert.equal(nested.document.nodes.at(-2).parentId, "left");
  assert.equal(nested.document.schemaVersion, 2);
});

test("copy flattens title line breaks but preserves empty nodes and list-like titles", () => {
  const document = { ...blank, nodes: [...blank.nodes, { id: "a", parentId: "r", text: "第一行\r\n第二行" }, { id: "b", parentId: "a", text: "- 标题" }, { id: "c", parentId: "r", text: "" }] };
  const text = textOutline(document, ["r"]);
  assert.equal(text, "根\n\t第一行 第二行\n\t\t- 标题\n\t");
  assert.match(htmlOutline(document, ["r"]), /<li>- 标题<\/li>/);
});

test("invalid or excessive paste fails atomically before modifying the map", () => {
  assert.throws(() => parseTextOutline(" \r\n\t"), /没有/);
  assert.throws(() => parseTextOutline("a\0b"), /无效字符/);
  assert.throws(() => parseTextOutline("字".repeat(3 * 1024 * 1024)), /过大/);
  assert.throws(() => pasteTextOutline(blank, Array(10000).fill("- a").join("\n"), "r"), /10000/);
  assert.throws(() => pasteTextOutline(blank, Array.from({ length: 129 }, (_, i) => `${"  ".repeat(i)}- a`).join("\n"), "r"), /128/);
  assert.throws(() => pasteTextOutline(blank, "- a", "missing"), /目标不存在/);
  assert.equal(blank.nodes.length, 1);
});
