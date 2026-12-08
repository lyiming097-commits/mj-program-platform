// Pure compiled pages: original/compiled bytes and stable resource placeholders.
// No object URLs, document channels, user identity or authorization decisions.
const invalid = () => new Error('原型页面缓存格式无效');

export async function encodeFolderPage(page, resources, pathForUrl) {
  const css = await Promise.all(resources.map(item => item.blob.type === 'text/css' ? item.blob.text() : null));
  let markerPrefix = '__MJ_FOLDER_RESOURCE_';
  while (page.html.includes(markerPrefix) || css.some(text => text?.includes(markerPrefix))) markerPrefix += '_';
  const names = new Map(resources.map((item, index) => [item.key, markerPrefix + index + '__']));
  const replace = value => {
    for (const [key, name] of names) value = value.replaceAll(key, name);
    return value;
  };
  const bodies = [], entries = []; let offset = 0;
  for (let index = 0; index < resources.length; index++) {
    const item = resources[index];
    const body = css[index] != null ? new Blob([replace(css[index])], { type: 'text/css' }) : item.blob;
    const dependencies = item.dependencies.map(key => names.get(key)).filter(Boolean);
    entries.push({ name: names.get(item.key), mime: body.type, offset, size: body.size, dependencies, path: pathForUrl.get(item.key) });
    bodies.push(body); offset += body.size;
  }
  const header = new TextEncoder().encode(JSON.stringify({ version: 1, ...page, markerPrefix, html: replace(page.html), resources: entries }));
  // Very large inline documents still preview normally; skip this optional
  // optimization rather than retaining a snapshot that cannot be decoded.
  if (header.length > 2 * 1048576) return null;
  const size = new Uint8Array(4); new DataView(size.buffer).setUint32(0, header.length, true);
  return new Blob([size, header, ...bodies], { type: 'application/x-folder-compiled-page' });
}

export async function decodeFolderPage(blob, materialize) {
  if (blob.size < 4) throw invalid();
  const length = new DataView(await blob.slice(0, 4).arrayBuffer()).getUint32(0, true);
  if (length > 2 * 1048576 || length + 4 > blob.size) throw invalid();
  const page = JSON.parse(await blob.slice(4, 4 + length).text());
  if (page.version !== 1 || !Array.isArray(page.resources) || typeof page.html !== 'string') throw invalid();
  if (!/^__MJ_FOLDER_RESOURCE_+$/.test(page.markerPrefix)) throw invalid();
  const markers = new RegExp(page.markerPrefix + '\\d+__', 'g');
  const mapping = new Map(), start = 4 + length;
  const replace = text => text.replace(markers, name => {
    if (!mapping.has(name)) throw invalid(); return mapping.get(name);
  });
  // Validate every extent before publishing any cached resource.
  let end = 0;
  for (const resource of page.resources) {
    if (!Number.isSafeInteger(resource.offset) || !Number.isSafeInteger(resource.size) || resource.offset !== end || resource.size < 0 || start + resource.offset + resource.size > blob.size) throw invalid();
    end += resource.size;
  }
  if (start + end !== blob.size) throw invalid();
  for (const resource of page.resources) {
    let content = blob.slice(start + resource.offset, start + resource.offset + resource.size, resource.mime);
    if (resource.mime === 'text/css') content = new Blob([replace(await content.text())], { type: resource.mime });
    const dependencies = resource.dependencies.map(name => { if (!mapping.has(name)) throw invalid(); return mapping.get(name); });
    mapping.set(resource.name, materialize(content, dependencies, resource.path));
  }
  return { ...page, html: replace(page.html) };
}
