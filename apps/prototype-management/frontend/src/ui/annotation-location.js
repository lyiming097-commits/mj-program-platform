export const validLocationRect = rect => !!rect && ['x', 'y', 'width', 'height'].every(key => Number.isFinite(rect[key]) && Math.abs(rect[key]) < 1e7) && rect.width > 0 && rect.height > 0;

export function intersectLocation(a, b) {
  if (!validLocationRect(a) || !validLocationRect(b)) return null;
  const x = Math.max(a.x, b.x), y = Math.max(a.y, b.y);
  const right = Math.min(a.x + a.width, b.x + b.width), bottom = Math.min(a.y + a.height, b.y + b.height);
  return right > x && bottom > y ? { x, y, width: right - x, height: bottom - y } : null;
}

export function locationClip(surface) {
  if (!surface?.isConnected) return null;
  let clip = { x: 0, y: 0, width: innerWidth, height: innerHeight };
  for (let node = surface.parentElement; node && node !== document.body && node !== document.documentElement && clip; node = node.parentElement) {
    const style = getComputedStyle(node), r = node.getBoundingClientRect();
    const x = /(auto|scroll|hidden|clip)/.test(style.overflowX), y = /(auto|scroll|hidden|clip)/.test(style.overflowY);
    if (x || y) clip = intersectLocation(clip, { x: x ? r.x : clip.x, y: y ? r.y : clip.y, width: x ? r.width : clip.width, height: y ? r.height : clip.height });
    if (style.position === 'fixed') break;
  }
  return clip;
}

export function locationText(record = {}) {
  const source = record.detailHtml ?? record.detail_html ?? '';
  const template = document.createElement('template');
  template.innerHTML = String(source);
  const doc = template.content;
  doc.querySelectorAll('script,style,template,iframe,object').forEach(node => node.remove());
  doc.querySelectorAll('br').forEach(node => node.replaceWith('\n'));
  doc.querySelectorAll('p,div,li,h1,h2,h3,h4,h5,h6,blockquote,tr').forEach(node => node.append('\n'));
  return (doc.textContent || '').replace(/\u00a0/g, ' ').replace(/[ \t]+\n/g, '\n').trim() || String(record.title || '标注提议');
}
