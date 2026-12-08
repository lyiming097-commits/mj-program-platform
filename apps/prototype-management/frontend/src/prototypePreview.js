import { captureVisibleScene } from './ui/annotation-scene-capture.js';
import { installElementPicker } from './ui/preview-element-picker.js';
import { deferSrcdocFrame } from './ui/preview-srcdoc.js';
import { parse } from 'parse5';
import { installPreviewRuntime } from './ui/preview-browser-runtime.js';
import { installPreviewPublicData } from './ui/preview-public-data.js';

// UUID channels also work on the LAN HTTP origin, where randomUUID is unavailable.
export function createPreviewChannel() {
  if (typeof globalThis.crypto.randomUUID === "function") return globalThis.crypto.randomUUID();
  const bytes = globalThis.crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = [...bytes].map(byte => byte.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

export function canPreviewHtml(file) {
  return /\.html?$/i.test(file?.name || "");
}

// No same-origin access or business networking is granted. Resource origins
// come from explicit HTTPS references; relative assets cannot hit platform URLs.
const assetHosts = 'https://cdn.tailwindcss.com https://cdn.jsdelivr.net https://unpkg.com https://cdnjs.cloudflare.com';
export const previewPolicy = [
  "default-src 'none'",
  `script-src 'unsafe-inline' 'unsafe-eval' data: blob: ${assetHosts}`,
  `style-src 'unsafe-inline' data: blob: ${assetHosts} https://fonts.googleapis.com`,
  'img-src data: blob: https:', 'font-src data: blob: https:', 'media-src data: blob: https:',
  'worker-src data: blob:', 'connect-src data: blob:', 'frame-src data: blob:',
  "object-src 'none'", "form-action 'none'", "base-uri 'none'",
].join('; ');

export function decodeHtml(bytes) {
  const view = new Uint8Array(bytes.buffer || bytes, bytes.byteOffset || 0, bytes.byteLength);
  const decode = (encoding, fatal = true) => new TextDecoder(encoding, { fatal }).decode(view);
  try {
    if (view[0] === 0xef && view[1] === 0xbb && view[2] === 0xbf) return decode('utf-8');
    if (view[0] === 0xff && view[1] === 0xfe) return decode('utf-16le');
    if (view[0] === 0xfe && view[1] === 0xff) return decode('utf-16be');
    const prefix = new TextDecoder().decode(view.slice(0, 4096));
    const charset = prefix.match(/<meta\b[^>]*charset\s*=\s*["']?\s*([a-z\d_-]+)/i)?.[1];
    if (charset) {
      // An unknown declaration can still contain valid UTF-8. A known but
      // corrupt encoding must never silently replace Chinese script identifiers.
      try { new TextDecoder(charset); } catch { return decode('utf-8'); }
      return decode(charset);
    }
    try { return decode('utf-8'); } catch { return decode('gb18030'); }
  } catch {
    throw new Error('HTML 文件编码无法识别或内容已损坏，请使用 UTF-8 编码重新保存后上传');
  }
}

function inlineScript(code) { return code.replace(/<\/script/gi, '<\\/script') + '\n'; }
function attribute(value) { return value.replaceAll('&', '&amp;').replaceAll('"', '&quot;').replaceAll('<', '&lt;'); }
function scriptUrl(code) {
  const bytes = new TextEncoder().encode(code);
  let binary = '';
  for (let i = 0; i < bytes.length; i += 32768) binary += String.fromCharCode(...bytes.subarray(i, i + 32768));
  return 'data:text/javascript;base64,' + btoa(binary);
}
function vendorName(src) {
  src = src.trim();
  let url;
  try { url = new URL(src.startsWith('//') ? 'https:' + src : src); } catch { return; }
  if (url.protocol !== 'https:') return;
  const path = url.hostname + url.pathname;
  if (/^(unpkg\.com\/|cdn\.jsdelivr\.net\/npm\/)lucide@0\.468\.0\/dist\/umd\/lucide(?:\.min)?\.js$/.test(path)) return 'lucide';
  if (/^(unpkg\.com\/|cdn\.jsdelivr\.net\/npm\/)xlsx@0\.18\.5\/dist\/xlsx\.full(?:\.min)?\.js$/.test(path)) return 'xlsx';
}

export function previewPolicyFor(html, applicationOrigin = globalThis.location?.origin) {
  const origins = new Set([...assetHosts.split(' '), 'https://fonts.gstatic.com']);
  for (const match of html.matchAll(/(?:https:\/\/|(?<=[\s"'(=])\/\/)[^\s<>"'`\\)]+/gi)) {
    try {
      const origin = new URL((match[0].startsWith('//') ? 'https:' : '') + match[0].replaceAll('&amp;', '&')).origin;
      if (origin !== applicationOrigin && /^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/i.test(new URL(origin).hostname)) origins.add(origin);
    } catch { /* A malformed reference remains blocked by the preview policy. */ }
  }
  const publicOrigins = [...origins].join(' ');
  return previewPolicy
    .replace('img-src data: blob: https:', `img-src data: blob: ${publicOrigins}`)
    .replace('font-src data: blob: https:', `font-src data: blob: ${publicOrigins}`)
    .replace('media-src data: blob: https:', `media-src data: blob: ${publicOrigins}`);
}

export function buildPreviewDocument(html, channel, { storageRuntime = '', vendorScripts = {}, applicationOrigin = globalThis.location?.origin, publicData = false } = {}) {
  const vendors = Object.fromEntries(Object.entries(vendorScripts).map(([key, code]) => [key, scriptUrl(code)]));
  // Pure parsing, with no DOM insertion or network side effects in the host.
  // Source offsets retain uploaded formatting, raw script text and execution order.
  const document = parse(html, { sourceCodeLocationInfo: true });
  const edits = [], fragmentRefreshes = [];
  const visit = node => {
    const loc = node.sourceCodeLocation;
    const attrs = Object.fromEntries((node.attrs || []).map(attr => [attr.name, attr.value]));
    deferSrcdocFrame(node, edits);
    if (loc && (node.tagName === 'base' || (node.tagName === 'meta' && /^(content-security-policy(?:-report-only)?|refresh)$/i.test(attrs['http-equiv'] || '')))) {
      edits.push([loc.startOffset, loc.endOffset, '']);
      if (/^refresh$/i.test(attrs['http-equiv'] || '')) {
        const refresh = attrs.content?.match(/^\s*(\d+(?:\.\d+)?)\s*;\s*url\s*=\s*["']?(#[^"']*)["']?\s*$/i);
        if (refresh) fragmentRefreshes.push({ delay: Math.min(Number(refresh[1]) * 1000, 2147483647), hash: refresh[2].trim() });
        else fragmentRefreshes.push({ blocked: true });
      }
      return;
    }
    if (node.tagName === 'script' && loc?.attrs?.src) {
      const vendor = vendors[vendorName(attrs.src)];
      if (vendor) {
        const src = loc.attrs.src;
        edits.push([src.startOffset, src.endOffset, `src="${attribute(vendor)}"`]);
        for (const name of ['integrity', 'crossorigin']) {
          const attr = loc.attrs[name];
          if (attr) edits.push([attr.startOffset, attr.endOffset, '']);
        }
      }
    }
    for (const child of node.childNodes || []) visit(child);
    if (node.content) visit(node.content);
  };
  visit(document);
  let content = html;
  for (const [start, end, text] of edits.sort((a, b) => b[0] - a[0])) content = content.slice(0, start) + text + content.slice(end);
  const policy = previewPolicyFor(html, applicationOrigin);
  const bridge = `(${installPreviewRuntime.toString()})(${JSON.stringify({ channel, vendors, fragmentRefreshes })}, (config)=>(${installElementPicker.toString()})(config,${captureVisibleScene.toString()}), ${publicData ? installPreviewPublicData.toString() : 'null'});`;
  const prefix = `<meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${attribute(policy)}"><meta name="referrer" content="no-referrer"><script>${inlineScript(bridge)}</script><script>${inlineScript(storageRuntime)}</script>`;
  return `<!doctype html><html><head>${prefix}${content}`;
}
