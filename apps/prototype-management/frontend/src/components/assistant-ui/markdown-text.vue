<script lang="ts">
import MarkdownIt from "markdown-it";
import DOMPurify from "dompurify";

const md = new MarkdownIt({ html: false, linkify: true, breaks: true });
const validateLink = md.validateLink.bind(md);
md.validateLink = (url) => /^https?:\/\//i.test(url) && validateLink(url);
md.renderer.rules.image = (tokens, index) => md.utils.escapeHtml(tokens[index].content);
md.renderer.rules.link_open = (tokens, index, options, env, renderer) => {
  tokens[index].attrSet("target", "_blank");
  tokens[index].attrSet("rel", "noopener noreferrer");
  return renderer.renderToken(tokens, index, options);
};
</script>

<script setup lang="ts">
import { computed } from "vue";
import { useAuiState } from "@assistant-ui/vue";

const text = useAuiState((s) =>
  s.part.type === "text" || s.part.type === "reasoning" ? s.part.text : "",
);
const streaming = useAuiState(s => s.part.type === "text" && s.part.status.type === "running");
const html = computed(() => DOMPurify.sanitize(md.render(text.value), {
  ALLOWED_TAGS: ["a", "blockquote", "br", "code", "em", "h1", "h2", "h3", "h4", "h5", "h6", "hr",
    "li", "ol", "p", "pre", "s", "strong", "table", "tbody", "td", "th", "thead", "tr", "ul"],
  ALLOWED_ATTR: ["href", "rel", "start", "target", "title"],
  ALLOW_ARIA_ATTR: false,
  ALLOW_DATA_ATTR: false,
  ALLOWED_URI_REGEXP: /^https?:\/\//i,
  ADD_URI_SAFE_ATTR: ["rel", "target"],
}));
</script>

<template>
  <div class="aui-md" :aria-busy="streaming || undefined" v-html="html" />
</template>

<style scoped>
.aui-md :deep(p) {
  margin: 0.5rem 0;
}
.aui-md :deep(p:first-child) {
  margin-top: 0;
}
.aui-md :deep(p:last-child) {
  margin-bottom: 0;
}
.aui-md :deep(h1),
.aui-md :deep(h2),
.aui-md :deep(h3) {
  font-weight: 600;
  margin: 1rem 0 0.5rem;
}
.aui-md :deep(h1) {
  font-size: 1.25rem;
}
.aui-md :deep(h2) {
  font-size: 1.125rem;
}
.aui-md :deep(ul),
.aui-md :deep(ol) {
  margin: 0.5rem 0;
  padding-left: 1.5rem;
}
.aui-md :deep(ul) {
  list-style: disc;
}
.aui-md :deep(ol) {
  list-style: decimal;
}
.aui-md :deep(li) {
  margin: 0.125rem 0;
}
.aui-md :deep(code) {
  background: var(--color-muted);
  border-radius: 0.25rem;
  padding: 0.125rem 0.375rem;
  font-size: 0.875em;
}
.aui-md :deep(pre) {
  background: var(--color-muted);
  border: 1px solid var(--color-border);
  border-radius: 0.75rem;
  padding: 0.75rem 1rem;
  margin: 0.5rem 0;
  overflow-x: auto;
}
.aui-md :deep(pre code) {
  background: transparent;
  padding: 0;
}
.aui-md :deep(a) {
  text-decoration: underline;
  text-underline-offset: 2px;
}
.aui-md :deep(blockquote) {
  border-left: 2px solid var(--color-border);
  padding-left: 0.75rem;
  color: var(--color-muted-foreground);
  margin: 0.5rem 0;
}
</style>
