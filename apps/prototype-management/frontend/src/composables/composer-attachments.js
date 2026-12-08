import { computed, onBeforeUnmount, shallowReactive, watch } from 'vue';

const POSTER_WIDTH = 160, POSTER_HEIGHT = 128, POSTER_TIMEOUT = 8000;
const MAX_POSTER_JOBS = 2;

function attachmentKind(file) {
  if (/^image\//i.test(file.type) || /\.(png|jpe?g|gif|webp)$/i.test(file.name)) return 'image';
  if (/^video\//i.test(file.type) || /\.(mp4|webm|mov)$/i.test(file.name)) return 'video';
  return 'file';
}

// Decode only a first frame. No playback, upload, or attachment task is involved.
function videoPoster(url, signal) {
  return new Promise((resolve, reject) => {
    const video = document.createElement('video');
    let settled = false;
    function release() {
      video.removeEventListener('loadeddata', loaded);
      video.removeEventListener('error', failed);
      video.pause();
      video.removeAttribute('src');
      video.load();
    }
    function finish(error, blob) {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      signal.removeEventListener('abort', aborted);
      release();
      if (error) reject(error); else resolve(blob);
    }
    function failed() { finish(new Error('无法读取视频首帧')); }
    function aborted() { finish(new DOMException('缩略图已取消', 'AbortError')); }
    function loaded() {
      try {
        if (!video.videoWidth || !video.videoHeight) return failed();
        const scale = Math.min(POSTER_WIDTH / video.videoWidth, POSTER_HEIGHT / video.videoHeight, 1);
        const canvas = document.createElement('canvas');
        canvas.width = Math.max(1, Math.round(video.videoWidth * scale));
        canvas.height = Math.max(1, Math.round(video.videoHeight * scale));
        const context = canvas.getContext('2d');
        if (!context) return failed();
        context.drawImage(video, 0, 0, canvas.width, canvas.height);
        release();
        canvas.toBlob(blob => {
          if (signal.aborted) aborted();
          else if (!blob) failed();
          else finish(null, blob);
        }, 'image/png');
      } catch { failed(); }
    }
    const timer = setTimeout(failed, POSTER_TIMEOUT);
    if (signal.aborted) { aborted(); return; }
    signal.addEventListener('abort', aborted, { once: true });
    video.muted = true;
    video.playsInline = true;
    video.preload = 'auto';
    video.addEventListener('loadeddata', loaded);
    video.addEventListener('error', failed);
    video.src = url;
    video.load();
  });
}

export function useComposerAttachments(source) {
  const records = new Map(), queue = [];
  let active = 0, disposed = false;
  function pump() {
    while (!disposed && active < MAX_POSTER_JOBS && queue.length) {
      const record = queue.shift();
      if (record.controller.signal.aborted) continue;
      active++;
      videoPoster(record.card.url, record.controller.signal).then(blob => {
        if (!disposed && !record.controller.signal.aborted) record.card.thumbnail = URL.createObjectURL(blob);
      }).catch(() => {
        if (!disposed && !record.controller.signal.aborted) record.card.failed = true;
      }).finally(() => { active--; pump(); });
    }
  }
  function release(record) {
    record.controller.abort();
    if (record.card.thumbnail && record.card.thumbnail !== record.card.url) URL.revokeObjectURL(record.card.thumbnail);
    if (record.card.url) URL.revokeObjectURL(record.card.url);
  }
  watch(source, files => {
    for (const [file, record] of records) {
      if (!files.includes(file)) { release(record); records.delete(file); }
    }
    for (const file of files) {
      if (records.has(file)) continue;
      const kind = attachmentKind(file), url = kind === 'file' ? '' : URL.createObjectURL(file);
      const card = shallowReactive({ file, kind, url, thumbnail: kind === 'image' ? url : '', failed: false });
      const record = { card, controller: new AbortController() };
      records.set(file, record);
      if (kind === 'video') queue.push(record);
    }
    pump();
  }, { immediate: true, flush: 'sync' });
  const cards = computed(() => source().map(file => records.get(file)?.card).filter(Boolean));
  onBeforeUnmount(() => {
    disposed = true;
    queue.length = 0;
    for (const record of records.values()) release(record);
    records.clear();
  });
  return cards;
}
