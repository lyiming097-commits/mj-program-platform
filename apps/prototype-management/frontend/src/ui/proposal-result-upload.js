import DOMPurify from 'dompurify';
import { inlineImageBlob } from './inline-image.js';

export function resultHasContent(html) {
  const doc = document.createElement('div'); doc.innerHTML = DOMPurify.sanitize(html);
  return !!(doc.textContent.trim() || doc.querySelector('img'));
}

export async function proposalResultForm(html, files) {
  const doc = document.createElement('div'); doc.innerHTML = DOMPurify.sanitize(html);
  if (!resultHasContent(html)) throw new Error('请填写处理结果。');
  if (doc.textContent.trim().length > 4000) throw new Error('处理结果文字不能超过 4000 字。');
  const inline = [];
  for (const image of doc.querySelectorAll('img')) {
    const source = image.getAttribute('src') || '';
    if (!/^data:image\/(png|jpeg|gif|webp);base64,/i.test(source)) throw new Error('正文图片无效，请重新粘贴上传。');
    const blob = inlineImageBlob(source);
    if (!blob.size || blob.size > 40 * 1048576) throw new Error('正文图片应为非空图片，单张不超过 40 MB。');
    image.removeAttribute('src'); image.setAttribute('data-upload-index', String(inline.length));
    inline.push(new File([blob], `处理结果截图-${inline.length + 1}.${blob.type.split('/')[1]}`, { type: blob.type }));
  }
  if (files.length + inline.length > 20) throw new Error('处理结果附件与正文图片合计最多 20 个。');
  if (files.some(file => !file.size || file.size > 500 * 1048576)) throw new Error('附件应为非空文件，单文件不超过 500 MB。');
  const form = new FormData(); form.append('payload', JSON.stringify({ body_html: doc.innerHTML }));
  files.forEach(file => form.append('files', file, file.name));
  inline.forEach(file => form.append('inline_files', file, file.name));
  return form;
}
