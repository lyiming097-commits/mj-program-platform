import { computed, nextTick, onBeforeUnmount, ref, shallowRef, watch } from 'vue';

export function useBuildAnnotationTarget({ session, candidateVisible, basePreview, baseFile = () => null }) {
  const artifactPreview = ref(null), sourcePreview = ref(null);
  const candidatePreview = computed(() => session.candidate.value ? artifactPreview.value : sourcePreview.value);
  const initialViewport = shallowRef(null);
  const selectingLatest = ref(false);
  let selectionRequest;
  const preview = computed(() => candidateVisible.value ? candidatePreview.value : basePreview?.value);
  const candidateKey = computed(() => {
    const artifact = session.candidate.value;
    return artifact ? `${artifact.id}:${artifact.digest}` : '';
  });
  const canSelectCandidate = computed(() => {
    const artifact = session.candidate.value, latest = session.latestArtifact.value;
    return session.annotationTargeting.value && candidateVisible.value && !!artifact
      && artifact.id === latest?.id && artifact.digest === latest.digest;
  });

  const canSelectPreview = computed(() => canSelectCandidate.value || (
    candidateVisible.value && !session.candidate.value && session.sourceAttachment.value?.id
  ));

  watch([session.currentSourceKey, candidateKey, session.sourcePreviewKey],
    ([source, key, attachment], [previousSource, previousKey, previousAttachment]) => {
      if (source === previousSource && key === previousKey && attachment === previousAttachment) return;
      // Only a replacement of the same solution inherits its position.
      const sameProposal = source === previousSource && source.startsWith('proposal:');
      const oldPreview = previousKey ? artifactPreview.value : sourcePreview.value;
      initialViewport.value = sameProposal ? oldPreview?.viewport() || null : null;
    });

  function cancelSelection() {
    if (!selectionRequest) return false;
    selectionRequest.abort();
    selectionRequest = undefined;
    selectingLatest.value = false;
    return true;
  }
  onBeforeUnmount(cancelSelection);

  async function selectLatest(selection, allowed) {
    const artifact = session.latestArtifact.value;
    if (!artifact || selectionRequest || !allowed()) return;
    const sessionId = session.currentId.value;
    const controller = new AbortController();
    const { signal } = controller;
    const valid = () => allowed() && session.currentId.value === sessionId
      && session.latestArtifact.value?.id === artifact.id && session.latestArtifact.value?.digest === artifact.digest;
    const stop = watch(valid, value => { if (!value) cancelSelection(); }, { flush: 'sync' });
    let stopWatchingDraft;
    selectionRequest = controller;
    selectingLatest.value = true;
    try {
      if (selection.selected.value && !await selection.dismiss({ focus: false })) return;
      if (signal.aborted || !valid() || !session.followLatest()) return;
      stopWatchingDraft = watch(canSelectCandidate, value => { if (!value) cancelSelection(); }, { flush: 'sync' });
      await nextTick();
      const target = candidatePreview.value;
      if (signal.aborted || !target || !candidateVisible.value) return;
      if (await target.waitForLoad({ signal }) && !signal.aborted && valid()
          && candidatePreview.value === target && canSelectCandidate.value && target.selectionReady) {
        await target.toggleSelection();
      }
    } catch (error) {
      if (!signal.aborted && valid() && error.name !== 'AbortError') selection.error.value = error.message;
    } finally {
      stop();
      stopWatchingDraft?.();
      if (selectionRequest === controller) cancelSelection();
    }
  }

  function source() {
    if (!session.annotationTargeting.value) return null;
    if (candidateVisible.value && session.candidate.value) {
      const { id, digest } = session.candidate.value;
      return { kind: 'artifact', id, digest };
    }
    const base = baseFile();
    const id = base?.id, digest = base?.sourceSignature || base?.source_signature || preview.value?.sourceSignature?.();
    return id && digest ? { kind: 'attachment', id, digest } : null;
  }

  async function showSource(item) {
    const current = source();
    if (!current || current.id !== item.preview_anchor?.attachmentId
        || item.source?.digest && item.source.digest !== current.digest) {
      throw new Error('标注对应的原型快照已变化，请在当前预览重新选择。');
    }
    await nextTick();
    return item.preview_anchor;
  }

  async function reselect(item, trigger, selection) {
    if (!session.followLatest() && !baseFile()?.id) return false;
    await nextTick();
    return selection.reselectDraft(item, trigger);
  }

  return { artifactPreview, sourcePreview, candidatePreview, candidateKey, initialViewport, preview, canSelectCandidate, canSelectPreview, selectingLatest,
    selectLatest, cancelSelection, source, showSource, reselect };
}
