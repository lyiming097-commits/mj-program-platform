<script>
import { defineComponent, h } from 'vue';
import OpportunityAttachment from './OpportunityAttachment.vue';
const allowedTags = new Set(['p', 'br', 'strong', 'b', 'em', 'i', 'u', 's', 'ul', 'ol', 'li', 'blockquote', 'div', 'span', 'figure', 'figcaption', 'h3', 'h4', 'table', 'thead', 'tbody', 'tr', 'th', 'td']);
const blockedTags = new Set(['script', 'style', 'iframe', 'object', 'embed', 'link', 'meta', 'svg', 'math']);
export default defineComponent({
  props: { value: { default: '' }, opportunityId: String },
  setup(props) {
    function renderNode(node, key) {
      if (node.nodeType === 3) return node.textContent;
      if (node.nodeType !== 1) return null;
      const tag = node.tagName.toLowerCase();
      if (blockedTags.has(tag)) return null;
      if (node.getAttribute('data-contract-info-file') === '1') {
        return h(OpportunityAttachment, { key, opportunityId: props.opportunityId, preview: tag === 'img', file: { id: node.getAttribute('data-contract-file-id'), name: node.getAttribute('data-contract-file-name') || node.textContent } });
      }
      const children = [...node.childNodes].map((child, index) => renderNode(child, `${key}-${index}`));
      if (tag === 'a') {
        try {
          const url = new URL(node.getAttribute('href') || '', window.location.origin);
          if (['https:', 'http:'].includes(url.protocol)) return h('a', { key, href: url.href, target: '_blank', rel: 'noopener noreferrer' }, children);
        } catch { /* Invalid links remain readable text. */ }
      }
      return allowedTags.has(tag) ? h(tag, { key }, children) : children;
    }
    return () => {
      const value = String(props.value || '');
      if (!value) return h('span', '—');
      const doc = new DOMParser().parseFromString(value, 'text/html');
      return h('div', { class: 'opportunity-rich-record' }, [...doc.body.childNodes].map((node, index) => renderNode(node, index)));
    };
  },
});
</script>
<style scoped>
.opportunity-rich-record { white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.6; }
.opportunity-rich-record :deep(ul) { list-style: disc; padding-left: 24px; }
.opportunity-rich-record :deep(ol) { list-style: decimal; padding-left: 24px; }
.opportunity-rich-record :deep(a) { color: #2563eb; text-decoration: underline; }
.opportunity-rich-record :deep(td), .opportunity-rich-record :deep(th) { border: 1px solid #e2e8f0; padding: 4px 8px; }
</style>
