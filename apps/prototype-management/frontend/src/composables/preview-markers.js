import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue';
import { proposalPage } from '../ui/proposal-feed.js';
import { proposalMarkerAuthor } from '../ui/preview-marker-authors.js';

// Each app owns its adapter. Persisted anchors remain on the server; no local
// copy of proposal data or authorization survives a preview/identity change.
export function usePreviewMarkers({ context, file, identity, enabled, read, detail, locations, metadata, active = () => true, updated = () => {}, invalidated = () => {} }) {
  const visible = ref(true), rows = shallowRef([]), loading = ref(false), error = ref(''), author = ref('');
  let generation = 0, controller, disposed = false, flight, legacy = false;
  let sourceSignature = '';
  const entries = new Map();
  const key = () => {
    const c = context.value;
    return enabled() && identity() && c?.projectId && c?.versionId && file()?.id
      ? JSON.stringify([identity(), c.projectId, c.versionId, c.recycled, file().internal_project, file().id]) : '';
  };
  const authors = computed(() => {
    const people = new Map();
    for (const row of rows.value) {
      const person = people.get(row.author.key) || { ...row.author, count: 0 };
      person.count++; people.set(person.key, person);
    }
    const names = new Map();
    for (const person of people.values()) names.set(person.name, (names.get(person.name) || 0) + 1);
    const duplicates = new Map();
    return [...people.values()].map(person => {
      const index = (duplicates.get(person.name) || 0) + 1; duplicates.set(person.name, index);
      const name = person.name + (names.get(person.name) > 1 ? `（${index}）` : '');
      return { ...person, displayName: name, label: `${name} · ${person.count} 处标注`, value: person.key };
    });
  });
  const allMarkers = computed(() => {
    const names = new Map(authors.value.map(person => [person.key, person.displayName]));
    const counts = new Map();
    return rows.value.map((row, index) => {
      const authorNumber = (counts.get(row.author.key) || 0) + 1;
      counts.set(row.author.key, authorNumber);
      const number = author.value ? authorNumber : index + 1;
      return {
        ...row.anchor, id: `proposal:${row.id}`, proposalId: row.id,
        number, submitted: true, color: row.author.color, authorKey: row.author.key,
        label: `${names.get(row.author.key)} · 查看已发送标注 ${number}：${row.title || '提议'}`,
      };
    });
  });
  // All authors share a global sequence; a selected author has their own sequence.
  const markers = computed(() => allMarkers.value.filter(marker => !author.value || marker.authorKey === author.value));
  function selectAuthor(value) { author.value = authors.value.some(person => person.value === value) ? value : ''; }
  function reveal(proposalId) {
    const marker = allMarkers.value.find(marker => marker.proposalId === proposalId);
    if (author.value && (!marker || marker.authorKey !== author.value)) author.value = '';
    visible.value = true;
  }
  function stop() { generation++; controller?.abort(); controller = null; flight = null; loading.value = false; }
  function clear(preserveAuthor = false) {
    stop(); rows.value = []; entries.clear(); sourceSignature = ''; error.value = '';
    if (!preserveAuthor) author.value = '';
  }
  function remove(id) {
    stop(); entries.delete(id); rows.value = rows.value.filter(row => row.id !== id);
    updated([id]);
  }
  function cached(row) {
    const entry = entries.get(row.id);
    if (!entry || !sourceSignature || row.versionPreviewAvailable === false
      || row.revision != null && row.revision !== entry.revision) return null;
    return { ...entry, sourceSignature };
  }
  function normalize(record) {
    const anchor = record.previewAnchor ?? record.preview_anchor;
    if (typeof record.id !== 'string' || !record.id || anchor?.schema !== 1 || anchor.attachmentId !== file().id
      || !['element', 'region'].includes(anchor.kind)) throw new Error('标注位置数据不完整，请重新加载标注。');
    return { id: record.id, revision: record.revision, title: record.title || '', anchor,
      createdAt: record.createdAt || record.created_at || '', author: proposalMarkerAuthor(record),
      sceneSourceSignature: record.sceneSourceSignature ?? record.scene_source_signature
        ?? record.annotationScene?.sourceSignature ?? record.annotation_scene?.source_signature ?? '' };
  }
  async function legacyRead(c, attachmentId, signal) {
    const found = new Map(), seen = new Set();
    const meta = await metadata(attachmentId, signal);
    for (let page = 1; ; page++) {
      const result = proposalPage(await read({ project: c.projectId, project_type: c.projectType,
        version: c.versionId, project_scope: c.recycled ? 'deleted' : undefined, page }, signal), page);
      signal.throwIfAborted();
      const queue = result.items.filter(row => !seen.has(row.id));
      queue.forEach(row => seen.add(row.id));
      let next = 0;
      const worker = async () => {
        while (!signal.aborted && next < queue.length) {
          const row = queue[next++];
          if ((row.proposalType ?? row.proposal_type) === 'normal') continue;
          let record = row;
          if (!Object.hasOwn(row, 'previewAnchor') && !Object.hasOwn(row, 'preview_anchor')) {
            try { record = await detail(row.id, signal); }
            catch (reason) { if (Number(reason.status || reason.code) === 404) continue; throw reason; }
          }
          signal.throwIfAborted();
          const anchor = record.previewAnchor ?? record.preview_anchor;
          if (anchor?.schema === 1 && anchor.attachmentId === attachmentId
            && ['element', 'region'].includes(anchor.kind)) found.set(row.id, normalize(record));
        }
      };
      await Promise.all([worker(), worker()]);
      if (page >= result.pages) break;
      if (!queue.length) throw new Error('提议列表已变化，标注未能完整读取，请重新加载。');
    }
    return { sourceSignature: meta.sourceSignature ?? meta.source_signature ?? '', rows: [...found.values()] };
  }
  function reload(options = {}) {
    if (options.reset) clear(true);
    else if (options.supersede) stop();
    if (disposed || !key()) return Promise.resolve();
    if (flight) return flight;
    const token = generation, c = { ...context.value }, attachmentId = file().id;
    controller = new AbortController(); const signal = controller.signal;
    const valid = () => !disposed && token === generation && !signal.aborted;
    loading.value = true;
    const work = (async () => {
      try {
        let result;
        if (!legacy) {
          let data;
          try { data = await locations(attachmentId, signal); }
          catch (reason) {
            if (!valid()) return;
            if (![404, 405].includes(Number(reason.status || reason.code))) throw reason;
            // A missing attachment is not evidence that the endpoint is old.
            // The legacy reader rechecks metadata before attempting any fallback.
            legacy = true;
          }
          if (!valid()) return;
          if (data) {
            if (data.attachment_id !== attachmentId || data.project_id !== c.projectId
              || data.version_id !== c.versionId || !data.source_signature || !Array.isArray(data.items))
              throw new Error('标注来源已变化，请重新打开预览。');
            result = { sourceSignature: data.source_signature, rows: data.items.map(normalize) };
            if (new Set(result.rows.map(row => row.id)).size !== result.rows.length)
              throw new Error('标注数据重复，请重新加载标注。');
          }
        }
        result ||= await legacyRead(c, attachmentId, signal);
        if (!valid()) return;
        result.rows.sort((a, b) => a.createdAt.localeCompare(b.createdAt) || a.id.localeCompare(b.id));
        const next = new Map(result.rows.map(row => [row.id, row]));
        const changed = [...entries].filter(([id, row]) => !next.has(id)
          || next.get(id).revision !== row.revision || result.sourceSignature !== sourceSignature).map(([id]) => id);
        entries.clear(); for (const [id, row] of next) entries.set(id, row);
        sourceSignature = result.sourceSignature;
        rows.value = result.rows;
        error.value = '';
        if (author.value && !authors.value.some(person => person.value === author.value)) author.value = '';
        if (changed.length) updated(changed);
      } catch (reason) {
        if (!valid()) return;
        controller.abort();
        const status = Number(reason.status || reason.code);
        if ([401, 403, 404, 409].includes(status)) {
          rows.value = []; entries.clear(); sourceSignature = ''; author.value = '';
          invalidated(reason);
        }
        error.value = reason.message || '标注更新失败，可继续使用已加载的位置或重试。';
      } finally { if (token === generation) { loading.value = false; flight = null; } }
    })();
    flight = work; return work;
  }
  function resume() { if (document.visibilityState === 'visible' && active()) void reload(); }
  // Moving focus between this document and its sandbox iframe is not returning
  // to the browser window. Otherwise a card click would trigger a refresh request.
  let windowWasUnfocused = !document.hasFocus();
  function windowBlur() { if (!document.hasFocus()) windowWasUnfocused = true; }
  function windowFocus() {
    if (windowWasUnfocused) resume();
    windowWasUnfocused = false;
  }
  watch(key, () => { legacy = false; author.value = ''; clear(); visible.value = true; void reload(); }, { immediate: true, flush: 'sync' });
  watch(active, (value, previous) => { if (value && previous === false) resume(); });
  onMounted(() => { window.addEventListener('focus', windowFocus); window.addEventListener('blur', windowBlur); document.addEventListener('visibilitychange', resume); });
  onBeforeUnmount(() => {
    disposed = true; clear(); window.removeEventListener('focus', windowFocus); window.removeEventListener('blur', windowBlur); document.removeEventListener('visibilitychange', resume);
  });
  return { visible, markers, authors, author, selectAuthor, reveal, loading, error, reload, clear, cached, remove };
}
