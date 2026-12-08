export const PROPOSAL_ACCEPT = '.png,.jpg,.jpeg,.gif,.webp,.mp4,.webm,.mov,.pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.csv,.txt,.md,.json';
const allowed = /\.(png|jpe?g|gif|webp|mp4|webm|mov|pdf|docx?|xlsx?|pptx?|csv|txt|md|json)$/i;
export const clipboardImages = new WeakSet();
export function proposalText(html) { const el=document.createElement('div'); el.innerHTML=html || ''; el.querySelectorAll('br').forEach(n=>n.replaceWith('\n')); el.querySelectorAll('p,div,li,h2,h3').forEach(n=>n.append('\n')); return el.textContent || ''; }
export function proposalTitle(value, files, plain = false) {
  const text = (plain ? String(value || '') : proposalText(value)).replace(/\s+/gu, ' ').trim();
  const imagesOnly = files.length > 0 && files.every(file => /^image\//i.test(file.type || '') || /\.(png|jpe?g|gif|webp)$/i.test(file.name || ''));
  const fallback = imagesOnly ? '图片提议' : String(files[0]?.name || '').replace(/\s+/gu, ' ').trim() || '附件提议';
  const title = text || (files.length ? fallback : '');
  // Array.from iterates Unicode code points, so a surrogate pair is never split.
  return Array.from(title).slice(0, 20).join('');
}
export function proposalFileError(value, files, plain = false) { const el=document.createElement('div'); if(!plain)el.innerHTML=value || ''; const images=plain ? [] : [...el.querySelectorAll('img')]; if(files.length+images.length>20)return '附件与正文图片合计最多 20 个。'; if(files.some(f=>!allowed.test(f.name)||!f.size||f.size>500*1048576))return '附件类型不支持或大小无效，单附件上限为 500 MiB。'; if(images.some(i=>(i.src?.startsWith('data:') ? Math.floor((i.src.split(',')[1]?.length||0)*3/4) : 0)>40*1048576))return '正文图片不能超过 40 MiB。'; return ''; }
export function plainDetailHtml(value) { const escaped=String(value || '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;'); return escaped ? `<p>${escaped.replace(/\r?\n/g,'<br>')}</p>` : ''; }
