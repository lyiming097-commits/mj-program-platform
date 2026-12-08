import assert from "node:assert/strict";
import test from "node:test";

import {
  requirementRichTextForEditor,
  requirementRichTextHtml,
  requirementRichTextSummary,
  sanitizeRequirementRichText,
} from "./requirement-rich-text.js";
import { requirementCardDescription } from "./requirement-card-content.js";

test("legacy requirement text stays text in the editor and is not rewritten before editing", () => {
  const legacy = "  Keep <legacy> text & spacing\nnext line  ";
  assert.equal(requirementRichTextForEditor(legacy), "  Keep &lt;legacy&gt; text &amp; spacing<br>next line  ");
  assert.equal(sanitizeRequirementRichText(legacy), legacy);
  assert.equal(requirementRichTextHtml(legacy), "  Keep &lt;legacy&gt; text &amp; spacing<br>next line  ");
});

test("rich requirement values pass through the shared sanitizer at editor, save and detail boundaries", () => {
  const stored = "<p><strong>重点</strong><img src=\"data:image/png;base64,YQ==\"></p>";
  const sanitizer = (value) => value.replace("<script>unsafe</script>", "");
  const unsafe = "<p>安全<script>unsafe</script></p>";

  assert.equal(requirementRichTextForEditor(stored, sanitizer), stored);
  assert.equal(sanitizeRequirementRichText(unsafe, sanitizer), "<p>安全</p>");
  assert.equal(requirementRichTextHtml(unsafe, sanitizer), "<p>安全</p>");
});

test("requirement summaries are plain text and represent embedded images readably", () => {
  const summary = requirementRichTextSummary("<p><strong>重点</strong> 项目</p><img src=\"data:image/png;base64,YQ==\">");
  assert.equal(summary, "重点 项目 [图片]");
  assert.doesNotMatch(summary, /<\/?(?:p|strong|img)/iu);
  assert.equal(requirementCardDescription({ description: "<p>纯文本摘要</p><img src=\"x\">" }), "纯文本摘要 [图片]");
});
