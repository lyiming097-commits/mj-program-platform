import { computed, ref } from 'vue';

export function useProjectEditActions(session, { active, disabled, overlay, commentBusy, stashComment }) {
  const pending = ref(false);
  const composing = ref(false);
  let generation = 0;

  const available = computed(() => active() && !disabled() && !pending.value && !composing.value && !commentBusy());
  const idle = computed(() => active() && !disabled() && !pending.value && !composing.value
    && !session.state.value.loading && !session.state.value.busy);
  const ready = computed(() => idle.value && !commentBusy());
  const canChange = computed(() => ready.value && !session.sourceBusy.value);
  const sendingAllowed = computed(() => session.availability.value === 'ready'
    && session.sourceEditable.value && !session.sourceBlocked.value);
  const modeAllowed = computed(() => session.state.value.mode === 'build' || session.discussionEnabled.value);
  const canSendFeedback = computed(() => idle.value && !overlay() && sendingAllowed.value
    && !!session.feedbackVersionId.value && !session.state.value.feedbackSubmission);
  const canRetryFeedback = computed(() => idle.value && !overlay() && session.availability.value === 'ready'
    && !!session.state.value.feedbackSubmission);
  const canSend = computed(() => idle.value && !overlay() && sendingAllowed.value && modeAllowed.value
    && !session.state.value.feedbackSubmission);
  const canSupplement = computed(() => available.value && !overlay() && sendingAllowed.value && session.discussionEnabled.value
    && session.state.value.busy && session.state.value.run?.steer_enabled
    && session.state.value.run.status !== 'cancelling' && !session.state.value.stopPending);

  async function act(action, { stash = false, duringRun = false, finishComment = false } = {}) {
    if (!(duringRun ? available.value : finishComment ? idle.value : ready.value)) return false;
    const item = session.state.value;
    const token = generation;
    pending.value = true;
    try {
      if (stash) {
        try {
          if (!await stashComment()) return false;
        } catch {
          if (token === generation && item === session.state.value) item.error = '标注暂存失败，内容已保留，请重试。';
          return false;
        }
      }
      if (token !== generation || item !== session.state.value || !active() || disabled()) return false;
      return await action(item, () => token === generation && item === session.state.value && active());
    } finally {
      if (token === generation) pending.value = false;
    }
  }

  async function send(draft = session.state.value.draft) {
    if (!canSend.value) return false;
    return act(async (item, current) => {
      try {
        return await session.send(draft);
      } catch (error) {
        if (current()) {
          session.reportError(error);
          item.recheck = Number(error.status || error.code) === 409 && !!item.remoteId;
        }
        return false;
      }
    }, { stash: true, finishComment: true });
  }

  async function sendFeedback(proposal) {
    if (!(proposal ? canSendFeedback.value : canRetryFeedback.value)) return false;
    return act(async (item, current) => {
      try {
        return await session.sendFeedback(proposal);
      } catch (error) {
        if (current()) {
          session.reportError(error);
          item.recheck = Number(error.status || error.code) === 409 && !!item.remoteId;
        }
        throw error;
      }
    }, { stash: true, finishComment: true });
  }

  function reset() {
    generation++;
    pending.value = composing.value = false;
  }

  return { composing, pending, ready, canChange, sendingAllowed, modeAllowed, canSend, canSupplement,
    canSendFeedback, canRetryFeedback, act, send, sendFeedback, reset };
}
