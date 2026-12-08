import { onBeforeUnmount, ref, watch } from 'vue';
import { noProposalRecipient } from '../ui/api-errors.js';

// Read context and create capability are separate. APIs remain the authority.
export function usePreviewProposalContext({ file, enabled, identity, attachment, version, project }) {
  const context = ref(null), eligible = ref(false), loading = ref(false), error = ref('');
  let generation = 0, controller;
  function invalidate() {
    generation++; controller?.abort(); controller = null;
    context.value = null; eligible.value = false; loading.value = false; error.value = '';
  }
  async function refresh(options = {}) {
    controller?.abort();
    const current = ++generation, candidate = file();
    if (!enabled() || !candidate || candidate.local) { context.value = null; loading.value = false; return null; }
    controller = new AbortController();
    const signal = controller.signal;
    loading.value = true; error.value = '';
    const valid = () => current === generation && !signal.aborted;
    try {
      const meta = await attachment(candidate.id, signal);
      if (!valid()) return null;
      eligible.value = meta.kind === 'prototype' && meta.ownerType === 'version';
      if (!eligible.value) { context.value = null; return null; }
      const ownedVersion = await version(meta.ownerId, signal);
      if (!valid()) return null;
      const ownedProject = await project(ownedVersion.projectId, signal);
      if (!valid()) return null;
      context.value = {
        projectId: ownedProject.id, versionId: ownedVersion.id, projectType: ownedProject.projectType || 'school',
        projectName: ownedProject.name, versionLabel: ownedVersion.versionLabel || (ownedVersion.number ? `V${ownedVersion.number}` : '草稿'),
        versions: ownedProject.versions || [],
        recycled: !!candidate.recycled,
        lifecycleState: ownedProject.lifecycleState, setupState: ownedProject.setupState,
        canManageProject: ownedProject.canManageProject === true,
        canUseOnlineBuild: (ownedProject.canUseOnlineBuild ?? ownedProject.canManageProject) === true,
        canManageProposalSettings: ownedProject.canManageProposalSettings === true,
        projectRevision: ownedProject.revision,
        proposalEnabled: ownedProject.proposalEnabled,
        submissionError: Array.isArray(ownedProject.proposalRecipients) && !ownedProject.proposalRecipients.length ? noProposalRecipient : '',
        canCreate: !candidate.recycled && ownedVersion.status === 'published' && !ownedVersion.deletedAt
          && ownedVersion.canCreateProposal !== false && ownedProject.canCreateProposal === true
          && !ownedProject.deletedAt,
      };
      return context.value;
    } catch (reason) {
      if (valid()) { if ([401,403,404].includes(Number(reason.code || reason.status))) context.value = null; error.value = reason.message || '无法确认附件所属项目和版本，请重试。'; }
      if(options?.throwOnError)throw reason;
      return null;
    } finally { if (valid()) loading.value = false; }
  }
  watch([() => file()?.id, () => file()?.recycled, () => file()?.internal, enabled, identity], () => {
    invalidate(); void refresh();
  }, { immediate: true, flush: 'sync' });
  onBeforeUnmount(invalidate);
  return { context, eligible, loading, error, refresh };
}
