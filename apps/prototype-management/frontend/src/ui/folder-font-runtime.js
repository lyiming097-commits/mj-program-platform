// Serialized into the opaque prototype frame. Only the parent's checked resource
// broker supplies font bytes; no application URLs or credentials are exposed.
export function installFolderFonts({ request, notice }) {
  const nativeLoad = document.fonts.load.bind(document.fonts), nativeCheck = document.fonts.check.bind(document.fonts);
  const readyGetter = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(document.fonts), 'ready').get;
  const records = new Map(), active = new Set(), fontUrls = new Set(), matches = new Map();
  let timer, stopped = false, started = false, dirty = true, scanPromise;
  const canonical = value => value.trim().replace(/^(['"])(.*)\1$/, '$2').toLowerCase();
  const families = value => (String(value).match(/"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|[^,]+/g) || []).map(canonical);
  function discover() {
    const style = getComputedStyle(document.documentElement);
    for (let i = 0; i < style.length; i++) {
      const name = style[i]; if (!name.startsWith('--mj-folder-font-')) continue;
      const value = style.getPropertyValue(name).trim().replace(/^(['"])(.*)\1$/, '$2');
      if (records.has(name) && records.get(name).value === value) continue;
      try {
        const data = JSON.parse(decodeURIComponent(value));
        if (typeof data.family !== 'string' || !Array.isArray(data.sources)) continue;
        const probe = new FontFace(JSON.stringify(data.family), 'local("__folder_font_validation__")', data.descriptors);
        if (probe.status === 'error') continue;
        records.set(name, { ...data, value, status: 'unloaded' });
        matches.clear();
      } catch { /* A prototype's unrelated custom properties are not font data. */ }
    }
  }
  function covers(record, text) {
    const range = record.descriptors.unicodeRange;
    if (!range || text == null) return true;
    const ranges = range.split(',').map(value => {
      const match = value.trim().match(/^U\+([0-9a-f?]+)(?:-([0-9a-f]+))?$/i);
      if (!match) return [0, 0x10ffff];
      return [parseInt(match[1].replaceAll('?', '0'), 16), parseInt((match[2] || match[1]).replaceAll('?', 'f'), 16)];
    });
    return [...text].some(char => ranges.some(([low, high]) => char.codePointAt(0) >= low && char.codePointAt(0) <= high));
  }
  function weightRange(value = '400') {
    const numbers = value.replace(/normal/g, '400').replace(/bold/g, '700').split(/\s+/).map(Number);
    return [numbers[0] || 400, numbers[1] || numbers[0] || 400];
  }
  function rank(range, target) {
    const weight = Math.max(range[0], Math.min(range[1], target));
    if (weight === target) return 0;
    if (target >= 400 && target <= 500) return weight >= target && weight <= 500 ? weight - target : weight < target ? 1000 + target - weight : 2000 + weight - target;
    return target < 400 ? weight < target ? target - weight : 1000 + weight - target : weight > target ? weight - target : 1000 + target - weight;
  }
  function matching(style, text) {
    const hasSubsets = [...records.values()].some(record => record.descriptors.unicodeRange);
    const key = JSON.stringify([style.fontFamily, style.fontWeight, style.fontStyle, hasSubsets ? text : '']);
    if (matches.has(key)) return matches.get(key);
    const result = [];
    for (const family of families(style.fontFamily)) {
      let group = [...records.values()].filter(record => canonical(record.family) === family && covers(record, text));
      if (!group.length) continue;
      const wantedStyle = style.fontStyle || 'normal';
      const exactStyle = group.filter(record => (record.descriptors.style || 'normal') === wantedStyle);
      if (exactStyle.length) group = exactStyle;
      else {
        const normal = group.filter(record => (record.descriptors.style || 'normal') === 'normal');
        if (normal.length) group = normal;
      }
      // Unusual stretch/variable descriptors are loaded conservatively. Ordinary
      // weights use CSS Fonts' 400/500 fallback order, not simple nearest weight.
      const target = Number(style.fontWeight) || (style.fontWeight === 'bold' ? 700 : 400);
      // Match unicode subsets separately so one weight's CJK subset cannot hide
      // another weight needed as the fallback for Latin/digits.
      const subsets = text == null ? [group] : group.some(record => record.descriptors.unicodeRange)
        ? [...new Set(text)].map(char => group.filter(record => covers(record, char))) : [group];
      for (const subset of subsets) {
        const best = Math.min(...subset.map(record => rank(weightRange(record.descriptors.weight), target)));
        result.push(...subset.filter(record => text == null || rank(weightRange(record.descriptors.weight), target) === best));
      }
    }
    const resultSet = [...new Set(result)];
    if (matches.size >= 1000) matches.clear();
    matches.set(key, resultSet); return resultSet;
  }
  function load(record) {
    if (record.promise) return record.promise;
    record.status = 'loading';
    const job = (async () => {
      let failure;
      for (const source of record.sources) {
        let fontUrl;
        try {
          let fontSource;
          if (source.local) fontSource = 'local(' + JSON.stringify(source.local) + ')';
          else {
            const result = await request('read', { url: source.url });
            if (stopped) throw new DOMException('预览已关闭', 'AbortError');
            fontUrl = URL.createObjectURL(new Blob([result.bytes], { type: result.mime || 'application/octet-stream' })); fontUrls.add(fontUrl);
            fontSource = 'url(' + JSON.stringify(fontUrl) + ')';
          }
          if (stopped) throw new DOMException('预览已关闭', 'AbortError');
          // A URL source lets the browser decode large fonts asynchronously.
          // Binary FontFace construction can synchronously block the main thread.
          const face = await new FontFace(JSON.stringify(record.family), fontSource, record.descriptors).load();
          if (stopped) throw new DOMException('预览已关闭', 'AbortError');
          document.fonts.add(face); record.face = face; record.status = 'loaded'; return face;
        } catch (error) { if (fontUrl) { URL.revokeObjectURL(fontUrl); fontUrls.delete(fontUrl); } failure = error; if (stopped) throw error; }
      }
      record.status = 'error'; throw new Error('原型字体读取失败：' + record.family + '（' + (record.descriptors.weight || '400') + '），' + (failure?.message || '没有可用字体来源'));
    })();
    record.promise = job; active.add(job);
    job.then(() => active.delete(job), () => active.delete(job)); return job;
  }
  async function scan() {
    if (stopped) return;
    discover(); if (!records.size) return;
    const wanted = new Set();
    const use = (style, text) => { if (text == null || text) for (const record of matching(style, text)) wanted.add(record); };
    for (const element of document.querySelectorAll('body,body *')) {
      if (!element.getClientRects().length) continue;
      const style = getComputedStyle(element);
      if (style.visibility !== 'visible' || style.display === 'none') continue;
      const text = [...element.childNodes].filter(node => node.nodeType === 3).map(node => node.nodeValue).join('');
      use(style, text.trim() ? text : '');
      if (element instanceof HTMLInputElement || element instanceof HTMLTextAreaElement) use(style, element.value || element.placeholder || ' ');
      if (element instanceof HTMLSelectElement) use(style, element.selectedOptions[0]?.text || ' ');
      for (const pseudo of ['::before', '::after']) {
        const computed = getComputedStyle(element, pseudo), content = computed.content;
        if (content && !['none', 'normal', '""', "''"].includes(content)) use(computed, /\b(?:counter|attr)\(/.test(content) ? null : content);
      }
    }
    await Promise.all([...wanted].map(load));
  }
  function scanIfNeeded() {
    if (scanPromise) return scanPromise;
    if (!dirty || stopped) return Promise.resolve();
    dirty = false;
    scanPromise = scan().finally(() => { scanPromise = null; });
    return scanPromise;
  }
  function schedule() {
    dirty = true;
    if (timer || stopped || !started) return;
    timer = setTimeout(() => { timer = null; void scanIfNeeded().catch(notice); }, 32);
  }
  const observer = new MutationObserver(schedule);
  observer.observe(document, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ['class', 'style', 'hidden', 'value'] });
  document.addEventListener('load', schedule, true);
  document.addEventListener('input', schedule, true);
  document.addEventListener('change', schedule, true);
  addEventListener('resize', schedule);
  document.addEventListener('pointerover', schedule, true);
  document.addEventListener('focusin', schedule, true);
  document.fonts.load = async (font, text = ' ') => {
    discover();
    const element = document.createElement('span'); element.style.font = font;
    if (element.style.font) await Promise.all(matching(element.style, text).map(load));
    return nativeLoad(font, text);
  };
  document.fonts.check = (font, text = ' ') => {
    discover(); const element = document.createElement('span'); element.style.font = font;
    return !matching(element.style, text).some(record => record.status !== 'loaded') && nativeCheck(font, text);
  };
  async function ready(waitDom = false) {
    if (waitDom && document.readyState === 'loading') await new Promise(resolve => document.addEventListener('DOMContentLoaded', resolve, { once: true }));
    // Flush MutationObserver records before deciding whether any new text/style
    // needs a scan. Concurrent consumers join one scan instead of repeating it.
    await Promise.resolve();
    started = true;
    for (let round = 0; round < 8 && !stopped; round++) {
      const before = [...records.values()].filter(record => record.status === 'loaded').length;
      await scanIfNeeded(); await Promise.all([...active]); await readyGetter.call(document.fonts);
      const loadedNewFont = before !== [...records.values()].filter(record => record.status === 'loaded').length;
      if (loadedNewFont) await new Promise(resolve => requestAnimationFrame(resolve));
      // Live clocks/animations can mutate throughout native layout. They must
      // not keep fonts.ready waiting for repeated scans of already loaded faces.
      // Newly loaded faces still get another pass for font-dependent layout;
      // later DOM changes are handled by the scheduled demand scan.
      if (!active.size && (!dirty || !loadedNewFont)) break;
    }
  }
  // Explicit Font Loading API consumers wait for the same original-font work.
  try { Object.defineProperty(document.fonts, 'ready', { configurable: true, get: () => ready().then(() => document.fonts) }); } catch {}
  addEventListener('pagehide', () => { stopped = true; clearTimeout(timer); observer.disconnect(); fontUrls.forEach(URL.revokeObjectURL); fontUrls.clear(); }, { once: true });
  return { ready };
}
