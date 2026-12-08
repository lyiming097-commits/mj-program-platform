import { sanitizeRichHtml } from '@platform-ui';

const RICH_TEXT_TAG = /<\/?(?:p|div|br|strong|b|em|i|u|a|ul|ol|li|span|img|h[23]|blockquote|pre|code)(?:\s|\/?>)/i;

// Old logs contain plain text. Escape it before placing it in the template editor.
export function worklogRichText(value) {
  const raw = String(value ?? '');
  if (!raw.trim()) return '';
  if (!RICH_TEXT_TAG.test(raw)) {
    return `<p>${raw.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/\n/g, '<br>')}</p>`;
  }
  return sanitizeRichHtml(raw);
}

// The existing phone textarea needs readable text, while its untouched payload
// retains the server HTML so saving another field does not discard formatting.
export function worklogPlainText(value) {
  const raw = String(value ?? '');
  if (!RICH_TEXT_TAG.test(raw)) return raw.trim();
  const template = document.createElement('template');
  template.innerHTML = sanitizeRichHtml(raw);
  const blockTags = new Set(['P', 'DIV', 'H2', 'H3', 'BLOCKQUOTE', 'PRE', 'LI']);
  let plain = '';
  function visit(node) {
    if (node.nodeType === Node.TEXT_NODE) { plain += node.textContent; return; }
    if (node.nodeName === 'BR') { plain += '\n'; return; }
    if (node.nodeName === 'IMG') { plain += '[图片]'; return; }
    const block = blockTags.has(node.nodeName);
    if (block && plain && !plain.endsWith('\n')) plain += '\n';
    node.childNodes.forEach(visit);
    if (block && !plain.endsWith('\n')) plain += '\n';
  }
  visit(template.content);
  return plain.replace(/\u00a0/g, ' ').trim();
}
