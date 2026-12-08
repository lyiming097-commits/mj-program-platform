import { attachmentTaskContains } from '../ui/attachment-task-focus.js';
import { computed, nextTick, onBeforeUnmount, reactive, watch } from 'vue';
import { attachmentTasks } from '../ui/attachment-tasks.js';
import DOMPurify from 'dompurify';
import { bindBackdropDismiss } from '@platform-ui/backdrop-dismiss.js';

export const isProposalImage = file => /^image\//i.test(file.type || '') || /\.(png|jpe?g|gif|webp|svg)$/i.test(file.name || '');

// One cache per proposal, shared by responsive views and the original-image dialog.
export function useProposalImages(record, fetchBlob) {
  const state = reactive({ html: '', entries: {}, gallery: [], files: [], source: '' });
  let generation = 0, previousFocus = null, focusKey = '', disposed = false;
  let viewportBackdrop = null;
  const requests = new Map();
  const taskOwner = {};
  function dialog() { return [...document.querySelectorAll('.platform-image-preview')].at(-1); }
  function close() { state.source = ''; }
  function keydown(event) {
    if (state.source && event.key === 'Escape' && !event.target.closest?.('[data-testid="attachment-task-panel"]')) { event.preventDefault(); event.stopImmediatePropagation(); close(); }
  }
  function containFocus(event) {
    const panel = dialog();
    if (state.source && panel && !panel.contains(event.target) && !attachmentTaskContains(panel, event.target)) panel.querySelector('button')?.focus({ preventScroll: true });
  }
  function cleanModal() {
    viewportBackdrop?.destroy(); viewportBackdrop = null;
    window.removeEventListener('keydown', keydown, true);
    document.removeEventListener('focusin', containFocus, true);
    document.body.classList.remove('proposal-image-preview-open');
  }
  watch(() => state.source, async source => {
    if (source) {
      document.body.classList.add('proposal-image-preview-open');
      window.addEventListener('keydown', keydown, true);
      document.addEventListener('focusin', containFocus, true);
      await nextTick();
      if (disposed || state.source !== source) return;
      // The shared dialog handles its canvas; include the outer viewport padding
      // using the same completed-pointer-gesture binding as the platform directive.
      const viewport = dialog()?.querySelector('.platform-image-preview-viewport');
      if (viewport) viewportBackdrop = bindBackdropDismiss(viewport, close);
    } else {
      cleanModal();
      const trigger = previousFocus, key = focusKey;
      previousFocus = null; focusKey = '';
      await nextTick();
      if (disposed || state.source) return;
      const target = trigger?.isConnected ? trigger : [...document.querySelectorAll('[data-proposal-image-key]')]
        .find(element => element.dataset.proposalImageKey === key && element.getClientRects().length);
      if (target && !target.closest('[inert]')) target.focus({ preventScroll: true });
    }
  });
  function clear() {
    attachmentTasks.releaseOwner(taskOwner);
    generation++; previousFocus = null; focusKey = ''; close();
    requests.forEach(controller => controller.abort()); requests.clear();
    Object.values(state.entries).forEach(entry => { if (entry.url) URL.revokeObjectURL(entry.url); });
    state.entries = {}; state.gallery = []; state.files = []; state.html = '';
  }
  async function load(id) {
    const entry = state.entries[id];
    if (!entry || requests.has(id)) return;
    const current = generation, controller = new AbortController();
    requests.set(id, controller); entry.status = 'loading'; entry.error = '';
    const operation = attachmentTasks.registerOperation({ owner: taskOwner, cancel: () => controller.abort() });
    try {
      const blob = await fetchBlob(entry.file, controller.signal);
      if (disposed || current !== generation || controller.signal.aborted) return;
      const url = URL.createObjectURL(blob);
      try {
        {
  const image = new Image();
  image.src = url;
  await image.decode();
}
        if (disposed || current !== generation || controller.signal.aborted) { URL.revokeObjectURL(url); return; }
        entry.url = url; entry.status = 'ready';
      } catch (error) { URL.revokeObjectURL(url); throw error; }
    } catch (error) {
      if (current !== generation || controller.signal.aborted) return;
      entry.status = 'error';
      entry.error = (error.status || error.code) === 403 ? '无权查看此图片' : '图片加载失败';
    } finally { operation.release(); if (requests.get(id) === controller) requests.delete(id); }
  }
  function failed(id) {
    const entry = state.entries[id];
    if (!entry || entry.status !== 'ready') return;
    URL.revokeObjectURL(entry.url); entry.url = ''; entry.status = 'error'; entry.error = '图片加载失败';
  }
  function open(id, trigger) {
    const entry = state.entries[id];
    if (entry?.status !== 'ready' || !entry.url) return;
    previousFocus = trigger; focusKey = trigger?.dataset.proposalImageKey || '';
    state.source = entry.url;
  }
  watch(record, data => {
    clear();
    if (!data) return;
    const template = document.createElement('template');
    template.innerHTML = DOMPurify.sanitize(data.html || '', {
      USE_PROFILES: { html: true },
      ADD_ATTR: ['data-attachment-id'], FORBID_ATTR: ['style'],
      FORBID_TAGS: ['style', 'iframe', 'form', 'input', 'button', 'select', 'textarea', 'video', 'audio', 'source'],
    });
    const files = data.attachments || [], allowed = new Map(files.filter(isProposalImage).map(file => [String(file.id), file]));
    const inline = new Set();
    template.content.querySelectorAll('img').forEach(image => {
      const id = image.getAttribute('data-attachment-id');
      if (!id || !allowed.has(id)) { image.remove(); return; }
      inline.add(id);
      // Template contents stay inert until every untrusted image source is removed.
      const marker = document.createElement('span');
      marker.setAttribute('data-proposal-inline-image', id); image.replaceWith(marker);
    });
    state.html = template.innerHTML;
    state.files = files.filter(file => file.kind !== 'inline_image' && !inline.has(String(file.id)));
    state.gallery = state.files.filter(isProposalImage);
    const imageFiles = [...allowed.values()].filter(file => inline.has(String(file.id)) || state.gallery.some(image => image.id === file.id));
    imageFiles.forEach(file => { state.entries[String(file.id)] = { file, status: 'loading', url: '', error: '' }; });
    imageFiles.forEach(file => load(String(file.id)));
  }, { immediate: true });
  const renderedHtml = computed(() => {
    const template = document.createElement('template'); template.innerHTML = state.html;
    template.content.querySelectorAll('[data-proposal-inline-image]').forEach((marker, index) => {
      const id = marker.getAttribute('data-proposal-inline-image'), entry = state.entries[id];
      if (!entry) { marker.remove(); return; }
      marker.className = 'proposal-inline-image';
      const button = document.createElement('button'); button.type = 'button';
      button.className = 'proposal-image-button'; button.dataset.proposalImageId = id;
      button.dataset.proposalImageKey = `inline-${id}-${index}`;
      button.dataset.imageAction = entry.status === 'error' ? 'retry' : 'preview';
      button.setAttribute('title', entry.status === 'ready' ? `${entry.file.name} · 点击查看大图` : entry.file.name);
      button.setAttribute('aria-label', `${entry.status === 'error' ? '重试图片' : '预览图片'}：${entry.file.name}`);
      if (entry.status === 'ready') {
        const image = document.createElement('img'); image.src = entry.url; image.alt = entry.file.name;
        image.dataset.proposalImageId = id; button.append(image);
      } else {
        button.classList.add('proposal-image-placeholder');
        if (entry.status === 'loading') { button.disabled = true; button.textContent = '图片加载中…'; button.setAttribute('aria-busy', 'true'); }
        else button.textContent = `${entry.error}，点击重试`;
      }
      marker.replaceChildren(button);
    });
    return template.innerHTML;
  });
  function handle(event) {
    const button = event.target.closest?.('button[data-proposal-image-id]');
    if (!button || !event.currentTarget.contains(button)) return;
    event.preventDefault();
    const id = button.dataset.proposalImageId;
    if (button.dataset.imageAction === 'retry') load(id); else open(id, button);
  }
  onBeforeUnmount(() => { disposed = true; clear(); cleanModal(); });
  return { state, renderedHtml, open, close, retry: load, failed, handle };
}
