import { onScopeDispose, shallowRef, watch } from 'vue';
import { ACTIVE_RUNS } from './project-edit-session.js';

const MAX_PAINTS_PER_BATCH = 120;
const MIN_PAINT_INTERVAL = 16;
const graphemes = typeof Intl.Segmenter === 'function' ? new Intl.Segmenter(undefined, { granularity: 'grapheme' }) : null;

export function useBuildReplyPlayback(session, active) {
  const displayed = shallowRef(null);
  const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const currentRun = () => session.state.value?.run;
  const stopPending = () => !!session.state.value?.stopPending;
  const canAnimate = () => active() && !stopPending() && !motion.matches && document.visibilityState === 'visible';
  let frame = null;
  let pending = [];
  let cursor = 0;
  let charactersPerPaint = 1;
  let lastPaint = -Infinity;

  function clearFrame() {
    if (frame !== null) cancelAnimationFrame(frame);
    frame = null;
    pending = [];
    cursor = 0;
    lastPaint = -Infinity;
  }

  function settle(run) {
    clearFrame();
    const text = run?.reply || '';
    if (!run) displayed.value = null;
    else if (displayed.value?.runId !== run.id || displayed.value.text !== text) displayed.value = { runId: run.id, text };
  }

  function paint(timestamp) {
    frame = null;
    const run = currentRun();
    const visible = displayed.value;
    if (!canAnimate() || !visible || visible.runId !== run?.id) {
      settle(run);
      return;
    }
    if (timestamp - lastPaint >= MIN_PAINT_INTERVAL) {
      const end = Math.min(pending.length, cursor + (visible.text ? charactersPerPaint : 1));
      displayed.value = { runId: run.id, text: visible.text + pending.slice(cursor, end).join('') };
      cursor = end;
      lastPaint = timestamp;
    }
    if (cursor < pending.length) frame = requestAnimationFrame(paint);
    else clearFrame();
  }

  watch([session.currentId, currentRun, stopPending, active], ([id, run], [previousId, previous]) => {
    if (!canAnimate() || !run || id !== previousId || run.id !== previous?.id
        || ['cancelling', 'cancelled', 'failed'].includes(run.status)) {
      settle(run);
      return;
    }
    const text = run.reply || '';
    const previousText = previous.reply || '';
    if (text === previousText) return;
    const visible = displayed.value?.text || '';
    if (!text.startsWith(previousText) || !text.startsWith(visible)
        || (!ACTIVE_RUNS.has(previous.status) && !ACTIVE_RUNS.has(run.status))) {
      settle(run);
      return;
    }

    // Include the still-hidden suffix in case a new fragment completes a grapheme.
    const suffix = text.slice(visible.length);
    if (!suffix) return;
    pending = graphemes ? Array.from(graphemes.segment(suffix), part => part.segment) : Array.from(suffix);
    cursor = 0;
    // Short fragments advance a character at a time. Catch up on large bursts.
    charactersPerPaint = Math.ceil(pending.length / MAX_PAINTS_PER_BATCH);
    if (frame === null) frame = requestAnimationFrame(paint);
  }, { immediate: true });

  function preferenceChanged() {
    if (!canAnimate()) settle(currentRun());
  }
  document.addEventListener('visibilitychange', preferenceChanged);
  motion.addEventListener('change', preferenceChanged);
  onScopeDispose(() => {
    clearFrame();
    document.removeEventListener('visibilitychange', preferenceChanged);
    motion.removeEventListener('change', preferenceChanged);
  });
  return displayed;
}
