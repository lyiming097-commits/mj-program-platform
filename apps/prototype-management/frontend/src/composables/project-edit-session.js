import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue';
import { proposalFileError } from '../ui/proposal-composer.js';
import { buildApi } from '../services/prototype-build.js';

const DEFAULT_NAME = '新会话';
export const ACTIVE_RUNS = new Set(['queued', 'preparing', 'generating', 'building', 'cancelling']);
const ACTIVE_DELIVERIES = new Set(['queued', 'working']);
const POLL_INTERVAL = 1250;
const MAX_STREAM_BACKOFF = 15000;
const STREAM_TIMEOUT = 15000;

export const buildPhaseLabel = {
  queued: '等待构建', preparing: '正在准备基准和参考资料', generating: 'Codex 正在修改原型',
  building: '正在校验并构建预览', cancelling: '正在停止', cancelled: '已停止',
  succeeded: '已完成', failed: '构建失败',
};
export const discussionPhaseLabel = {
  queued: '等待讨论', preparing: '正在准备讨论资料', generating: 'Codex 正在分析需求', failed: '讨论未完成',
};
const pendingControls = new Set(['pending', 'sending']);
export const supplementStatus = {
  pending: '等待送达', sending: '正在送达', accepted: '已送达',
  rejected: '补充未被接收', closed: '当前构建已停止接收补充', unconfirmed: '无法确认是否送达',
};
export const buildStepAction = { read: '读取文件', search: '搜索工作区', edit: '修改文件', command: '执行命令' };
export const buildStepStatus = { running: '进行中', completed: '已完成', failed: '失败', stopped: '已停止' };

const statusCode = error => Number(error.status || error.code);
const isDenied = error => [401, 403, 404].includes(statusCode(error));
const canReadRun = item => item?.busy && item.run && !item.loading && !item.stopPending;
const sameArtifact = (left, right) => !!left && !!right && left.id === right.id && left.digest === right.digest;
const hasDraft = item => item.draft.trim() || item.files.length || item.annotations.length || item.feedbackIds.length || !!item.feedbackSubmission;

export function useProjectEditSession({ context, file, identityKey, canAutoReveal = () => true }) {
  const sessions = ref([]);
  const currentId = ref('');
  const availability = ref('idle');
  const connectionError = ref('');
  const proposals = ref([]), feedbackOptions = ref([]), annotationTargeting = ref(false), discussionEnabled = ref(false);
  const newOutputFormat = ref(null);
  const versions = ref([]), canStartBlank = ref(false);
  const proposalSlot = ref(null);
  const modelOptions = ref(null);
  let sequence = 0;
  let generation = 0;
  let controller = new AbortController();
  let timer;
  let polling = false;
  let disposed = false;
  let subscription;
  let preferredRunId = '';
  let streamRetryAt = 0;
  let streamBackoff = POLL_INTERVAL;
  const sessionReads = new WeakMap();

  const state = computed(() => sessions.value.find(item => item.id === currentId.value));
  const modelChoice = computed(() => state.value?.modelChoice || state.value?.run);
  const dirty = computed(() => sessions.value.some(hasDraft));
  const shownPreview = shallowRef(null);
  const unavailableArtifact = ref('');
  const completedDelivery = ref(null);
  function needsReselect(item, draft) {
    if (draft.reselectReason) return true;
    if (!annotationTargeting.value) return true;
    const artifact = latestArtifactFor(item);
    const latest = artifact?.id === unavailableArtifact.value ? null : artifact;
    if (draft.source?.kind === 'attachment') {
      const attachment = attachmentFor(item);
      const digest = attachment?.source_signature || attachment?.sourceSignature;
      return !!latest || draft.source.id !== attachment?.id || !!digest && draft.source.digest !== digest;
    }
    return latest
      ? draft.source?.kind !== 'artifact' || draft.source.id !== latest.id || draft.source.digest !== latest.digest
      : draft.source?.kind === 'artifact';
  }
  const streamRunId = computed(() => availability.value === 'ready' && canReadRun(state.value) ? state.value.run.id : '');
  watch(streamRunId, trackRuns);
  watch(() => context()?.versionId, () => refreshSources());

  function makeSession(remote = null) {
    return {
      id: remote?.id || `local-${++sequence}`, remoteId: remote?.id || '',
      requestId: remote ? '' : crypto.randomUUID(), revision: remote?.revision || 0,
      name: remote?.name || DEFAULT_NAME, nameDraft: '', createdAt: remote?.created_at || new Date().toISOString(),
      base: remote?.base || null, proposalId: remote?.proposal_id || '', proposalRevision: remote?.proposal_revision ?? null,
      activeRun: remote?.active_run, awaitingAnswer: remote?.awaiting_answer,
      draft: '', files: [], messages: [], annotations: [], feedbackIds: [], markersVisible: true,
      busy: false, sourceRefreshing: false, error: '', answerError: '', loading: false, loaded: false, stopPending: false, recheck: false,
      latestArtifact: null,
      run: null, deliveries: {}, pending: null, feedbackSubmission: null, retryRequest: null,
      mode: savedMode(remote?.id),
      modelChoice: savedModelChoice(remote?.id),
      confirmRequest: null, controlRequest: null, controlNotice: '',
    };
  }

  function create(base = state.value ? baseFor(state.value) : null) {
    const item = makeSession();
    item.base = base;
    // A session started from a proposal is bound on the first request.
    item.proposalId = base?.proposal_id || '';
    sessions.value.unshift(item);
    currentId.value = item.id;
  }
  create();

  function baseFor(item) {
    if (item?.proposalId) return { kind: 'proposal', proposal_id: item.proposalId };
    if (item?.base) return item.base;
    const ctx = context();
    if (!ctx?.versionId) return { kind: 'new' };
    return { kind: 'version', version_id: ctx.versionId, ...(file()?.id ? { attachment_id: file().id } : {}) };
  }

  function sameBase(left, right) {
    return ['kind', 'version_id', 'attachment_id', 'proposal_id'].every(key => (left[key] || '') === (right[key] || ''));
  }

  const sourceKey = base => [base.kind, base.version_id, base.attachment_id, base.proposal_id].filter(Boolean).join(':');
  function displayBase(item) {
    const { current_proposal_id: proposalId, pending_session_id: sessionId } = proposalSlot.value || {};
    return proposalId && sessionId && item?.remoteId === sessionId
      ? { kind: 'proposal', proposal_id: proposalId } : baseFor(item);
  }
  const currentSourceKey = computed(() => sourceKey(displayBase(state.value)));
  const sourceOptions = computed(() => {
    const slot = proposalSlot.value;
    const proposalOptions = proposals.value.map(row => ({
      key: sourceKey({ kind: 'proposal', proposal_id: row.id }), group: '修改方案', name: row.name,
      base: { kind: 'proposal', proposal_id: row.id }, row,
    }));
    if (slot?.current_proposal_id) return proposalOptions;
    const baseOptions = versions.value.flatMap(row => (row.attachments.length ? row.attachments : [null]).map(attachment => {
      const base = { kind: 'version', version_id: row.id, ...(attachment ? { attachment_id: attachment.id } : {}) };
      return { key: sourceKey(base), group: '正式版本', name: [row.label, row.attachments.length > 1 && attachment?.name].filter(Boolean).join(' · '), base };
    }));
    if (canStartBlank.value) baseOptions.push({ key: 'new', group: '空白原型', name: '从空白原型开始', base: { kind: 'new' } });
    return [...proposalOptions, ...baseOptions];
  });
  const currentSource = computed(() => sourceOptions.value.find(option => option.key === currentSourceKey.value));
  const feedbackVersionId = computed(() => currentSource.value?.base.version_id || currentSource.value?.row?.base_version_id || '');
  function latestArtifactFor(item) {
    const proposal = proposals.value.find(row => row.id === displayBase(item).proposal_id);
    if (!proposal?.attachment) return null;
    if (Object.hasOwn(proposal, 'preview_artifact')) return proposal.preview_artifact;
    const artifact = item?.latestArtifact;
    if (!artifact) return null;
    const saved = item.deliveries[artifact.id] || artifact.deliveries?.[0];
    return saved?.status === 'succeeded' && saved.snapshot_commit === proposal.snapshot_commit ? artifact : null;
  }
  const latestArtifact = computed(() => {
    const artifact = latestArtifactFor(state.value);
    return artifact?.id === unavailableArtifact.value ? null : artifact;
  });
  const candidate = computed(() => availability.value === 'ready' && shownPreview.value?.key === currentSourceKey.value
    ? shownPreview.value.artifact : null);
  watch([currentSourceKey, latestArtifact, () => !latestArtifact.value || canAutoReveal()], ([key, artifact, reveal]) => {
    const shown = shownPreview.value;
    if (reveal || key !== shown?.key || !artifact) shownPreview.value = { key, artifact };
  });
  const sourceSessions = computed(() => sessions.value.filter(item => sourceKey(displayBase(item)) === currentSourceKey.value));
  const sourceSelectionLocked = computed(() => !!proposalSlot.value?.creation_pending);
  const sourceEditable = computed(() => {
    const slot = proposalSlot.value;
    if (slot?.creation_pending && !slot.current_proposal_id && state.value.remoteId !== slot.pending_session_id) return false;
    return !!currentSource.value && sourceKey(baseFor(state.value)) === currentSourceKey.value
      && (currentSource.value.row?.editable ?? true);
  });
  const sourceBusy = computed(() => state.value?.sourceRefreshing
    || Object.values(state.value?.deliveries || {}).some(row => ACTIVE_DELIVERIES.has(row.status)));
  const currentSave = computed(() => {
    const { run, deliveries } = state.value;
    return run?.artifact && (deliveries[run.artifact.id] || run.artifact.deliveries?.[0]);
  });
  const sourceBlocked = computed(() => sourceBusy.value || ['failed', 'reconcile'].includes(currentSave.value?.status)
    || !!proposalSlot.value?.creation_pending && !state.value.busy);
  const sourceNotice = computed(() => {
    if (availability.value !== 'ready') return '';
    if (proposalSlot.value?.creation_pending && !proposalSlot.value.current_proposal_id) {
      return '正在创建本项目的修改方案，保存后可继续编辑。';
    }
    if (proposalSlot.value?.current_proposal_id && !currentSource.value) return '请选择本人负责的修改方案。原会话草稿已保留。';
    if (!currentSource.value) return '请选择可构建的正式版本或修改方案。';
    const row = currentSource.value.row;
    if (sourceBusy.value) return '';
    if (row?.edit_blocked_reason) return row.edit_blocked_reason;
    if (row?.preview_status === 'failed') return row.preview_error || '方案预览生成失败。';
    if (row && !row.attachment) return '方案预览尚未就绪。';
    if (row && !row.editable) return '当前方案仅供预览。';
    return '';
  });

  function attachmentFor(item) {
    const base = displayBase(item);
    if (base.kind === 'proposal') {
      return proposals.value.find(option => option.id === base.proposal_id)?.attachment || null;
    }
    return versions.value.find(row => row.id === base.version_id)?.attachments.find(row => row.id === base.attachment_id)
      || (file()?.id === base.attachment_id ? file() : null);
  }

  const sourceAttachment = computed(() => attachmentFor(state.value));
  const sourcePreviewKey = computed(() => {
    const attachment = sourceAttachment.value;
    if (!attachment) return '';
    return [attachment.id, attachment.source_signature || attachment.sourceSignature || ''].join(':');
  });

  async function selectSource(key) {
    const source = sourceOptions.value.find(option => option.key === key);
    if (!source || key === currentSourceKey.value || proposalSlot.value?.creation_pending) return false;
    await openSource(source);
    await refreshSources();
    return key === currentSourceKey.value;
  }

  function preferredSession(base) {
    const matching = sessions.value.filter(item => sameBase(displayBase(item), base));
    let preferredId;
    try { preferredId = sessionStorage.getItem(sourceSessionKey(base)); } catch { /* Optional session preference. */ }
    return matching.find(item => item.awaitingAnswer) || matching.find(item => item.activeRun)
      || matching.find(item => item.remoteId && item.remoteId === preferredId) || matching[0];
  }

  async function openSource(source, item = preferredSession(source.base)) {
    feedbackOptions.value = [];
    if (item) await select(item.id);
    else create(source.base);
    rememberSource();
  }

  async function restoreSlotSource({ preserveDraft = true } = {}) {
    const slot = proposalSlot.value, current = state.value;
    if (!slot || current.busy || current.sourceRefreshing || (preserveDraft && hasDraft(current))) return;
    if (currentSource.value) return;
    const reserved = slot.pending_session_id && sessions.value.find(item => item.remoteId === slot.pending_session_id);
    if (reserved && reserved !== current) {
      await select(reserved.id);
      return;
    }
    if (!sourceOptions.value.length) return;
    await openSource(sourceOptions.value[0]);
  }

  function applyWorkspace(result) {
    const known = new Set(sessions.value.map(item => item.remoteId));
    for (const remote of result.sessions || []) {
      const item = sessions.value.find(row => row.remoteId === remote.id);
      if (!known.has(remote.id)) sessions.value.push(makeSession(remote));
      else if (remote.revision >= item.revision) applySession(item, remote);
    }
    proposals.value = result.proposals || [];
    versions.value = result.versions || [];
    canStartBlank.value = result.can_start_blank === true;
    proposalSlot.value = result.proposal_slot || null;
    feedbackOptions.value = result.feedback || [];
    annotationTargeting.value = result.annotation_targeting === true;
    discussionEnabled.value = result.discussion_enabled === true;
    newOutputFormat.value = result.new_output_format ?? null;
    modelOptions.value = result.model_options?.models?.length ? result.model_options : null;
  }

  function applySession(item, remote) {
    item.base = remote.base || item.base;
    item.revision = remote.revision;
    item.name = remote.name;
    item.proposalId = remote.proposal_id || remote.base?.proposal_id || '';
    item.proposalRevision = remote.proposal_revision ?? null;
    item.activeRun = remote.active_run;
    item.awaitingAnswer = remote.awaiting_answer;
  }

  let sourceRead = 0;
  async function refreshSources({ restore = false } = {}) {
    const ctx = context();
    if (!ctx?.projectId || availability.value !== 'ready') return;
    const epoch = generation, request = ++sourceRead;
    try {
      const source = currentSource.value;
      const versionId = source?.base.version_id || source?.row?.base_version_id || ctx.versionId || versions.value[0]?.id;
      const result = await buildApi.workspace(ctx.projectId, versionId, controller.signal);
      if (epoch === generation && request === sourceRead && result?.enabled) {
        applyWorkspace(result);
        if (restore) await restoreSlotSource();
      }
    } catch (error) {
      if (epoch === generation && request === sourceRead) report(state.value, error);
    }
  }

  function sourceSessionKey(base) {
    return `prototype-build:working-session:${JSON.stringify([
      identityKey(), context()?.projectId, base.kind, base.version_id || '', base.attachment_id || '', base.proposal_id || '',
    ])}`;
  }

  function sourcePreferenceKey() {
    return `prototype-build:source:${JSON.stringify([identityKey(), context()?.projectId, context()?.versionId, file()?.id])}`;
  }

  function modeKey(id) {
    return `prototype-build:mode:${JSON.stringify([identityKey(), context()?.projectId, id])}`;
  }

  function modelKey(id) {
    return `prototype-build:model:${JSON.stringify([identityKey(), context()?.projectId, id])}`;
  }

  function savedModelChoice(id) {
    try {
      return id ? JSON.parse(sessionStorage.getItem(modelKey(id))) : null;
    } catch { return null; }
  }

  function rememberModelChoice(item) {
    if (!item.remoteId || !item.modelChoice) return;
    try {
      sessionStorage.setItem(modelKey(item.remoteId), JSON.stringify(item.modelChoice));
    } catch { /* The current choice remains available in memory. */ }
  }

  function reconcileModelChoice(item, runId) {
    if (!item.modelChoice || item.modelChoice.afterRunId === runId) return;
    item.modelChoice = null;
    if (!item.remoteId) return;
    try { sessionStorage.removeItem(modelKey(item.remoteId)); } catch { /* Optional preference. */ }
  }

  function runModelFields(choice) {
    if (!modelOptions.value || !choice) return {};
    const { model_id, reasoning_effort } = choice;
    if (model_id) return { model_id, reasoning_effort: reasoning_effort ?? null };
    return model_id === null && Object.hasOwn(choice, 'afterRunId') ? { model_id: null } : {};
  }

  function setModelChoice(modelId, effort) {
    const item = state.value;
    if (!item || item.busy || item.loading || !modelOptions.value) return;
    const model = modelOptions.value.models.find(row => row.id === modelId);
    if (modelId !== null && !model) return;
    item.modelChoice = {
      afterRunId: item.run?.id || '',
      model_id: modelId,
      reasoning_effort: model?.reasoning_efforts.includes(effort) ? effort : model?.default_reasoning_effort ?? null,
    };
    rememberModelChoice(item);
  }

  function savedMode(id) {
    try {
      if (id && sessionStorage.getItem(modeKey(id)) === 'discuss') return 'discuss';
    } catch { /* The browser can disable session storage. */ }
    return 'build';
  }

  function rememberMode(item) {
    if (!item.remoteId) return;
    try {
      const key = modeKey(item.remoteId);
      if (item.mode === 'discuss') sessionStorage.setItem(key, item.mode);
      else sessionStorage.removeItem(key);
    } catch { /* In-memory selection remains available. */ }
  }

  function setMode(mode) {
    const item = state.value;
    if (!item || item.busy || item.loading || (mode !== 'build' && (mode !== 'discuss' || !discussionEnabled.value))) return;
    item.mode = mode;
    rememberMode(item);
  }

  function rememberSource() {
    try {
      sessionStorage.setItem(sourcePreferenceKey(), currentSourceKey.value);
    } catch { /* Source selection is still available without browser storage. */ }
  }

  function rememberSourceSession(item, base = baseFor(item)) {
    if (!item.remoteId) return;
    try {
      sessionStorage.setItem(sourceSessionKey(base), item.remoteId);
    } catch { /* Session selection still works when browser storage is unavailable. */ }
  }

  async function connect() {
    const ctx = context();
    if (!ctx?.projectId || ctx.recycled || availability.value === 'loading' || availability.value === 'ready') return;
    const epoch = generation;
    availability.value = 'loading';
    connectionError.value = '';
    try {
      const result = await buildApi.workspace(ctx.projectId, ctx.versionId, controller.signal);
      if (epoch !== generation) return;
      if (!result?.enabled || !Array.isArray(result.versions)) {
        availability.value = 'unavailable';
        connectionError.value = result?.enabled ? '在线构建服务待更新。' : '在线构建暂未启用。';
        return;
      }
      applyWorkspace(result);
      availability.value = 'ready';
      const current = state.value;
      const canRestore = !current.remoteId && !hasDraft(current);
      const reservedId = proposalSlot.value?.pending_session_id;
      const reserved = reservedId && sessions.value.find(item => item.remoteId === reservedId);
      if (canRestore && reserved) {
        const restored = select(reserved.id);
        sessions.value = sessions.value.filter(item => item !== current);
        await restored;
        return;
      }
      if (canRestore) {
        let savedKey;
        try { savedKey = sessionStorage.getItem(sourcePreferenceKey()); } catch { /* Optional preference. */ }
        const source = sourceOptions.value.find(option => option.key === savedKey) || currentSource.value
          || sourceOptions.value.find(option => option.group === '正式版本') || sourceOptions.value[0];
        if (source) {
          current.base = source.base;
          current.proposalId = source.base.proposal_id || '';
        }
      }
      if (canRestore && proposalSlot.value?.creation_pending && !proposalSlot.value.current_proposal_id) return;
      const base = baseFor(current);
      const matching = (result.sessions || []).filter(item => item.base
        && sameBase(item.proposal_id ? { kind: 'proposal', proposal_id: item.proposal_id } : item.base, base));
      let preferredId = null;
      try {
        preferredId = sessionStorage.getItem(sourceSessionKey(base));
      } catch { /* The session can still be restored when browser storage is unavailable. */ }
      const match = matching.find(item => item.awaiting_answer) || matching.find(item => item.active_run)
        || matching.find(item => item.id === preferredId) || matching[0];
      if (canRestore && match) {
        const restored = select(match.id);
        sessions.value = sessions.value.filter(item => item !== current);
        await restored;
      } else if (current.remoteId) {
        await select(current.id, true);
      }
      if (epoch === generation && baseFor(state.value).version_id !== ctx.versionId) await refreshSources();
    } catch (error) {
      if (epoch !== generation) return;
      availability.value = 'unavailable';
      connectionError.value = isDenied(error) ? '当前账号无法使用此项目的在线构建。' : (error.message || '无法连接在线构建，请重试。');
    }
  }

  function setDelivery(item, artifactId, delivery, { submitted = false } = {}) {
    const previous = item.deliveries[artifactId];
    const next = { ...delivery, artifactId };
    item.deliveries[artifactId] = next;
    if (next.status === 'succeeded' && (previous?.id === next.id ? previous.status !== 'succeeded' : submitted)) {
      if (next.proposal_id) {
        item.proposalId = next.proposal_id;
        const artifact = item.messages.find(message => message.run?.artifact?.id === artifactId)?.run.artifact;
        if (artifact) item.latestArtifact = artifact;
        rememberSourceSession(item);
        if (item === state.value) rememberSource();
        item.sourceRefreshing = true;
        void Promise.all([refreshSources(), item.remoteId && refreshSession(item)])
          .finally(() => { item.sourceRefreshing = false; });
      }
      completedDelivery.value = next;
    } else if (next.automatic && next.status === 'failed' && ACTIVE_DELIVERIES.has(previous?.status)) {
      void refreshSources();
    }
  }

  function rememberDelivery(item, artifact, submitted = false) {
    const delivery = artifact?.deliveries?.[0];
    if (!delivery) return;
    const current = item.deliveries[artifact.id];
    if (current?.id === delivery.id) {
      if (current.status === delivery.status) return;
      if (!ACTIVE_DELIVERIES.has(current.status) && ACTIVE_DELIVERIES.has(delivery.status)) return;
    } else if (ACTIVE_DELIVERIES.has(current?.status)) {
      return;
    }
    setDelivery(item, artifact.id, delivery, { submitted });
  }

  function setRun(item, run, { reveal = false, files, fromHistory = false } = {}) {
    if (item.feedbackSubmission && item.feedbackSubmission.payload.request_id === run.request_id) {
      item.feedbackSubmission = null;
      item.error = '';
      item.recheck = false;
    }
    const wasRun = item.messages.find(message => message.id === `${run.id}:user`);
    const entry = { id: `${run.id}:user`, role: 'user', text: run.discussion_id ? '开始执行' : run.text,
      annotations: run.discussion_id ? [] : run.annotations, feedback: run.discussion_id ? [] : run.feedback,
      files: files || wasRun?.files || (run.discussion_id ? [] : (run.reference_names || []).map((name, i) => ({ id: i, name }))) };
    const answer = { id: `${run.id}:assistant`, role: 'assistant', text: run.reply, files: [], run };
    for (const message of [entry, answer]) {
      const index = item.messages.findIndex(existing => existing.id === message.id);
      if (index >= 0) item.messages[index] = message;
      else item.messages.push(message);
    }
    if (!ACTIVE_RUNS.has(run.status) && (reveal || (item.run?.id === run.id && item.busy))) {
      const pending = new Set(item.annotations.map(annotation => annotation.id));
      const sent = new Map((run.annotations || []).map(annotation => [annotation.id, annotation]));
      for (const result of run.annotation_results || []) {
        if (!['reselect_required', 'source_unmapped', 'deferred'].includes(result.status)
            || pending.has(result.id) || !sent.has(result.id) || item.annotations.length >= 20) continue;
        const reason = result.status === 'reselect_required'
          ? { reselectReason: result.reason || '原位置无法确认，请重新选择。' }
          : result.status === 'source_unmapped' ? { mappingReason: result.reason || '未能确认标注的源码位置。' } : {};
        item.annotations.push({ ...sent.get(result.id), ...reason, restoredFromRun: true });
        pending.add(result.id);
      }
    }
    const ended = item === state.value && item.run?.id === run.id && item.busy && !ACTIVE_RUNS.has(run.status);
    item.run = run;
    if (!fromHistory) reconcileModelChoice(item, run.id);
    item.revision = Math.max(item.revision, run.session_revision ?? 0);
    item.name = run.session_name || item.name;
    item.busy = ACTIVE_RUNS.has(run.status);
    reconcileControl(item, run);
    rememberDelivery(item, run.artifact, reveal);
    if (ended && proposalSlot.value) void refreshSources();
  }

  async function select(id, reload = false) {
    const item = sessions.value.find(row => row.id === id);
    if (!item) return false;
    const changed = currentId.value !== id;
    currentId.value = id;
    rememberSourceSession(item);
    if (availability.value !== 'ready' || !item.remoteId || (item.loaded && !reload && !changed)) return true;
    return !!await refreshSession(item);
  }

  async function refreshSession(item, { background = false } = {}) {
    const existing = sessionReads.get(item);
    if (existing?.epoch === generation) return existing.promise;
    const request = { epoch: generation, promise: readSession(item, generation, background) };
    sessionReads.set(item, request);
    try {
      return await request.promise;
    } finally {
      if (sessionReads.get(item) === request) sessionReads.delete(item);
    }
  }

  async function readSession(item, epoch, background) {
    const latestAtRead = item.latestArtifact;
    if (!background) item.loading = true;
    try {
      const remote = await buildApi.session(item.remoteId, controller.signal);
      if (epoch !== generation || !sessions.value.includes(item) || remote.revision < item.revision) return false;
      const latestNow = item.latestArtifact;
      if (latestNow !== latestAtRead && !sameArtifact(remote.latest_artifact, latestNow)) return false;
      applySession(item, remote);
      for (const run of remote.runs) setRun(item, run, { fromHistory: true });
      reconcileModelChoice(item, remote.runs.at(-1)?.id || '');
      const latest = remote.latest_artifact;
      item.latestArtifact = latest?.deliveries?.some(row => row.automatic && row.status !== 'succeeded') ? null : latest;
      rememberDelivery(item, item.latestArtifact);
      if (!background) item.error = '';
      item.loaded = true;
      pollSoon();
      return remote;
    } catch (error) {
      if (epoch === generation && sessions.value.includes(item)) report(item, error);
      return false;
    } finally {
      if (epoch === generation && !background) item.loading = false;
    }
  }

  async function handlePreviewError(artifact, error) {
    const item = state.value;
    if (!sameArtifact(candidate.value, artifact)) return;
    const status = statusCode(error);
    if (status === 401 || status === 403) report(item, error);
    if (status === 404) {
      unavailableArtifact.value = artifact.id;
      await refreshSources();
    }
  }

  function report(item, error) {
    item.error = error.message || '操作失败，请重试。';
    if (error.businessCode === 'proposal_slot_occupied' || error.data?.code === 'proposal_slot_occupied') {
      void refreshSources();
    }
    if (isDenied(error)) {
      cancelRequests();
      for (const session of sessions.value) {
        session.messages = [];
        session.latestArtifact = null;
        session.run = null;
        session.deliveries = {};
        session.busy = session.loading = session.loaded = session.stopPending = false;
        session.controlRequest = session.confirmRequest = null;
        session.feedbackSubmission = null;
        session.controlNotice = session.answerError = '';
      }
      proposals.value = [];
      versions.value = [];
      canStartBlank.value = false;
      proposalSlot.value = null;
      feedbackOptions.value = [];
      discussionEnabled.value = false;
      newOutputFormat.value = null;
      modelOptions.value = null;
      availability.value = 'unavailable';
      connectionError.value = '当前账号无法继续访问在线构建。';
    }
  }

  function abortSubscription() {
    const current = subscription;
    subscription = undefined;
    current?.controller.abort();
  }

  function trackRuns() {
    if (disposed) return;
    const id = streamRunId.value;
    if (id !== preferredRunId) {
      abortSubscription();
      preferredRunId = id;
      streamBackoff = POLL_INTERVAL;
      streamRetryAt = 0;
    }
    if (id && !subscription && Date.now() >= streamRetryAt) {
      subscription = { id, item: state.value, controller: new AbortController() };
      void followRun(subscription);
    }
    pollSoon();
  }

  async function followRun(request) {
    const { id, item, controller: streamController } = request;
    const current = () => subscription === request && streamRunId.value === id && !streamController.signal.aborted;
    const timeout = setTimeout(() => streamController.abort(), STREAM_TIMEOUT);
    let hasSnapshot = false;
    let outcome = '';
    try {
      await buildApi.stream(id, streamController.signal, (type, data) => {
        if (!current()) return false;
        if (type === 'denied') {
          report(item, { status: 403, message: '当前账号无法继续访问在线构建。' });
          return false;
        }
        if (type === 'renew') {
          outcome = 'renew';
          return false;
        }
        if (type !== 'snapshot' && (type !== 'progress' || !hasSnapshot)) return;
        hasSnapshot = true;
        const run = item.run;
        const status = data.status ?? run.status;
        const terminal = !ACTIVE_RUNS.has(status);
        // The detail response carries the final status, error and authorized candidate.
        const patch = {
          status: terminal ? run.status : status,
          steps: data.steps ?? run.steps,
          reply: data.reply ?? (run.reply || '') + (data.reply_delta ?? ''),
          ...Object.fromEntries(['mode', 'plan', 'question', 'steer_enabled', 'controls', 'discussion_id', 'model_id', 'reasoning_effort']
            .filter(key => Object.hasOwn(data, key)).map(key => [key, data[key]])),
        };
        setRun(item, { ...run, ...patch });
        if (terminal) {
          outcome = 'terminal';
          return false;
        }
      });
      if (current() && outcome === 'terminal') {
        const run = await buildApi.run(id, streamController.signal);
        if (current()) setRun(item, run, { reveal: run.status === 'succeeded' });
      }
    } catch (error) {
      // Older APIs return 404 for the stream route. Task detail can verify access.
      if (current() && isDenied(error) && (statusCode(error) !== 404 || outcome === 'terminal')) report(item, error);
    } finally {
      clearTimeout(timeout);
      if (subscription === request) {
        subscription = undefined;
        if (outcome === 'renew' && hasSnapshot) {
          streamBackoff = POLL_INTERVAL;
          streamRetryAt = 0;
        } else {
          streamRetryAt = Date.now() + streamBackoff;
          streamBackoff = Math.min(streamBackoff * 2, MAX_STREAM_BACKOFF);
        }
        trackRuns();
      }
    }
  }

  const runNeedsPoll = item => canReadRun(item) && subscription?.item !== item;

  function pollSoon() {
    if (timer || polling || !sessions.value.some(item => runNeedsPoll(item)
        || Object.values(item.deliveries).some(delivery => ACTIVE_DELIVERIES.has(delivery.status)))) return;
    timer = setTimeout(poll, POLL_INTERVAL);
  }

  async function poll() {
    timer = undefined;
    polling = true;
    const epoch = generation;
    try {
      for (const item of sessions.value) {
        if (epoch !== generation) return;
        if (runNeedsPoll(item)) {
          const requested = item.run;
          const applies = () => epoch === generation && item.run === requested && runNeedsPoll(item);
          try {
            const run = await buildApi.run(requested.id, controller.signal);
            if (applies()) {
              setRun(item, run, { reveal: run.status === 'succeeded' });
              item.error = '';
            }
          } catch (error) {
            if (applies()) report(item, error);
          }
        }
        for (const requested of Object.values(item.deliveries)) {
          if (epoch !== generation) return;
          if (!ACTIVE_DELIVERIES.has(requested.status)) continue;
          const { artifactId } = requested;
          const applies = () => epoch === generation && item.deliveries[artifactId] === requested;
          try {
            const next = await buildApi.delivery(requested.id, controller.signal);
            if (applies()) setDelivery(item, artifactId, next);
          } catch (error) {
            if (applies()) report(item, error);
          }
        }
      }
    } finally {
      polling = false;
      trackRuns();
    }
  }

  async function rename(id, name) {
    const item = sessions.value.find(row => row.id === id);
    if (!item || !name.trim()) return false;
    const epoch = generation;
    if (item.remoteId) {
      try {
        const saved = await buildApi.rename(item.remoteId, { name: name.trim(), revision: item.revision }, controller.signal);
        if (epoch !== generation) return false;
        item.name = saved.name;
        item.revision = saved.revision;
      } catch (error) {
        if (epoch === generation) {
          if (statusCode(error) === 409) await refreshSession(item, { background: true });
          else if (isDenied(error)) report(item, error);
        }
        throw error;
      }
    } else {
      item.name = item.nameDraft = name.trim();
    }
    return true;
  }

  async function remove(id) {
    const item = sessions.value.find(row => row.id === id);
    if (!item) return false;
    const epoch = generation;
    if (item.remoteId) await buildApi.remove(item.remoteId, controller.signal);
    if (epoch !== generation) return false;
    if (item.remoteId) {
      try {
        sessionStorage.removeItem(modeKey(item.remoteId));
        sessionStorage.removeItem(modelKey(item.remoteId));
      } catch { /* Optional preferences. */ }
    }
    const remaining = sourceSessions.value.filter(row => row.id !== id);
    if (currentId.value === id) {
      if (remaining.length) await select(remaining[0].id);
      else create(baseFor(item));
    }
    if (epoch === generation) sessions.value = sessions.value.filter(row => row.id !== id);
    return epoch === generation;
  }

  function addFiles(incoming) {
    const item = state.value;
    if (item.busy) return [];
    const group = [...item.files.map(row => row.file), ...incoming];
    const error = proposalFileError('', group, true) ||
      (group.length > 20 || group.reduce((size, file) => size + file.size, 0) > 20 * 1024 * 1024 ? '每轮参考资料最多 20 个文件及 20 MiB。' : '');
    if (error) { item.error = error; return []; }
    item.error = '';
    const added = incoming.map(file => ({
      id: String(++sequence), name: file.name, file,
    }));
    item.files.push(...added);
    return added;
  }

  function removeFile(id) {
    const item = state.value;
    const index = item.files.findIndex(file => file.id === id);
    if (item.busy || index < 0) return;
    item.files.splice(index, 1);
    item.error = '';
  }

  async function ensureRemoteSession(item, epoch) {
    const remote = await buildApi.create(context().projectId, { ...baseFor(item), request_id: item.requestId }, controller.signal);
    if (epoch !== generation || item !== state.value) return false;
    item.remoteId = remote.id;
    rememberMode(item);
    rememberModelChoice(item);
    applySession(item, remote);
    item.loaded = true;
    if (item.nameDraft) await rename(item.id, item.nameDraft);
    return epoch === generation && item === state.value;
  }

  function acceptRun(item, run, files) {
    item.confirmRequest = null;
    item.controlNotice = '';
    item.recheck = false;
    item.error = '';
    setRun(item, run, { reveal: true, files: files.map(({ id, name }) => ({ id, name })) });
    trackRuns();
  }

  async function sendFeedback(proposal) {
    const item = state.value, epoch = generation;
    const current = () => epoch === generation && item === state.value;
    if (item.busy || availability.value !== 'ready') return false;
    if (proposal) {
      if (item.feedbackSubmission || sourceBlocked.value || !sourceEditable.value || !feedbackVersionId.value
          || proposal.projectId !== context()?.projectId || proposal.versionId !== feedbackVersionId.value) return false;
      if (!proposal.id || !Number.isInteger(proposal.revision)) throw new Error('提议版本信息缺失，请刷新列表后再试。');
      if (!item.remoteId && !await ensureRemoteSession(item, epoch)) return false;
      if (!current() || item.busy || !sourceEditable.value || sourceBlocked.value || proposal.versionId !== feedbackVersionId.value) return false;
      const proposalRevision = currentSource.value?.row?.revision;
      item.feedbackSubmission = {
        title: proposal.title,
        payload: {
          request_id: crypto.randomUUID(), revision: item.revision,
          ...runModelFields(item.modelChoice || item.run),
          ...(proposalRevision ? { proposal_revision: proposalRevision } : {}),
          text: '请按本轮引用的提议修改当前原型。',
          annotations: [], feedback: [{ id: proposal.id, revision: proposal.revision }],
        },
      };
    }
    const submission = item.feedbackSubmission;
    if (!submission) return false;
    try {
      const run = await buildApi.send(item.remoteId, submission.payload, [], controller.signal);
      if (!current()) return false;
      if (!run?.id) throw new Error('未收到构建任务信息，请核对后重试。');
      // A session read may already have reconciled this request while the response was in flight.
      if (item.feedbackSubmission === submission) {
        item.feedbackSubmission = null;
        acceptRun(item, run, []);
      }
      return true;
    } catch (error) {
      if (!current()) return false;
      if (!item.feedbackSubmission) return true;
      const status = statusCode(error);
      if (status >= 400 && status < 500 && status !== 408) {
        item.feedbackSubmission = null;
        throw error;
      }
      const remote = await refreshSession(item, { background: true });
      if (!current()) return false;
      if (remote?.runs?.some(run => run.request_id === submission.payload.request_id)) return true;
      // Preserve the original payload and key until the server confirms or rejects the request.
      throw error;
    }
  }

  async function send(draft = state.value.draft) {
    const item = state.value;
    const text = draft.trim(), mode = item.mode;
    const modelFields = runModelFields(item.modelChoice || item.run);
    const files = item.files.slice();
    if (item.busy || item.feedbackSubmission || sourceBlocked.value || !sourceEditable.value || availability.value !== 'ready' || mode === 'discuss' && !discussionEnabled.value
        || (!text && !files.length && !item.annotations.length && !item.feedbackIds.length)) return false;
    if (Array.from(text).length > 4000 || item.annotations.length > 20) {
      item.error = '每轮最多 4,000 字和 20 条标注。';
      return false;
    }
    const usable = item.annotations.filter(annotation => !needsReselect(item, annotation)
      && (mode === 'discuss' || !annotation.mappingReason));
    if (item.annotations.length && !usable.length) {
      item.error = item.annotations.every(annotation => needsReselect(item, annotation))
        ? '本轮标注均需要重选。请重新选择元素，或移除标注后发送文字和参考资料。'
        : '本轮标注的源码映射仍不明确。可编辑标注后重试。'
          + (discussionEnabled.value ? '也可用 /plan 进入计划模式。' : '');
      return false;
    }
    const epoch = generation;
    const annotations = JSON.parse(JSON.stringify(usable.map(({ mappingReason, restoredFromRun, ...annotation }) => annotation)));
    const feedback = item.feedbackIds.map(id => feedbackOptions.value.find(row => row.id === id));
    if (feedback.some(row => !row)) throw new Error('所选提议已变化，请重新选择。');
    const references = feedback.map(({ id, revision }) => ({ id, revision }));
    if (!item.remoteId && !await ensureRemoteSession(item, epoch)) return false;
    const proposalRevision = currentSource.value?.row?.revision;
    const revisionFields = proposalRevision ? { proposal_revision: proposalRevision } : {};
    const signature = JSON.stringify([mode, text, annotations, files.map(value => value.id), references, revisionFields, modelFields]);
    if (item.pending?.signature !== signature) {
      item.pending = { signature, request_id: crypto.randomUUID(), revision: item.revision };
    }
    const { request_id, revision } = item.pending;
    const submit = mode === 'discuss' ? buildApi.discuss : buildApi.send;
    const run = await submit(item.remoteId, { request_id, revision, ...revisionFields, ...modelFields, text, annotations, feedback: references }, files.map(row => row.file), controller.signal);
    if (epoch !== generation) return false;
    item.pending = null;
    if (item.draft === draft) item.draft = '';
    const fileIds = new Set(files.map(file => file.id));
    item.files = item.files.filter(file => !fileIds.has(file.id));
    const sentIds = new Set(usable.map(annotation => annotation.id));
    item.annotations = item.annotations.filter(annotation => !sentIds.has(annotation.id));
    const sentFeedback = new Set(references.map(({ id }) => id));
    item.feedbackIds = item.feedbackIds.filter(id => !sentFeedback.has(id));
    acceptRun(item, run, files);
    if (mode === 'discuss') rememberSourceSession(item);
    return true;
  }

  async function confirmPlan(run) {
    const item = state.value, epoch = generation;
    if (item.mode !== 'discuss' || item.busy || sourceBlocked.value || !sourceEditable.value || !discussionEnabled.value
        || run.mode !== 'discuss' || run.status !== 'succeeded' || !run.plan
        || item.run?.id !== run.id || item.run.plan?.revision !== run.plan.revision) return false;
    const modelFields = runModelFields(item.modelChoice);
    const signature = JSON.stringify([run.id, run.plan.revision, item.revision, item.proposalRevision, modelFields]);
    if (item.confirmRequest?.signature !== signature) {
      item.confirmRequest = { signature, id: crypto.randomUUID() };
    }
    try {
      const next = await buildApi.confirm(run.id, {
        request_id: item.confirmRequest.id, revision: item.revision, plan_revision: run.plan.revision,
        ...modelFields,
        ...(item.proposalRevision ? { proposal_revision: item.proposalRevision } : {}),
      }, controller.signal);
      if (epoch !== generation) return false;
      item.confirmRequest = null;
      item.recheck = false;
      item.error = item.controlNotice = '';
      item.mode = 'build';
      rememberMode(item);
      setRun(item, next, { reveal: true });
      trackRuns();
      return true;
    } catch (error) {
      if (epoch === generation) {
        report(item, error);
        item.recheck = statusCode(error) === 409;
      }
      return false;
    }
  }

  function reconcileControl(item, run, response) {
    const request = item.controlRequest;
    if (!request || request.runId !== run.id) return;
    const recorded = run.controls?.find(control => control.request_id === request.id);
    const status = recorded && !pendingControls.has(recorded.status) ? recorded.status : response?.status ?? recorded?.status;
    if (status && !pendingControls.has(status)) {
      if (status === 'accepted') {
        if (request.action === 'steer' && item.draft === request.draft) item.draft = '';
        item.controlNotice = '';
      } else if (request.action === 'steer') {
        item.controlNotice = `${supplementStatus[status] || '补充未送达'}，文字已保留在输入框。`;
      } else if (run.question?.status === 'open') {
        item.controlNotice = status === 'unconfirmed' ? '无法确认答案是否送达。' : '答案未送达，请查看问题状态。';
      }
      if (request.action === 'answer') item.answerError = status === 'accepted' ? '' : item.controlNotice;
      item.controlRequest = null;
    } else if (!ACTIVE_RUNS.has(run.status)) {
      if (request.action === 'steer') item.controlNotice = '无法确认补充是否送达，文字已保留在输入框。';
      item.controlRequest = null;
    }
  }

  async function sendControl(item, run, action, payload) {
    const epoch = generation;
    const request = { id: crypto.randomUUID(), runId: run.id, action, draft: item.draft };
    item.controlRequest = request;
    item.controlNotice = '';
    if (action === 'answer') item.answerError = '';
    try {
      const response = await buildApi[action](run.id, { ...payload, request_id: request.id }, controller.signal);
      if (epoch === generation && item.controlRequest?.id === request.id) reconcileControl(item, item.run, response);
    } catch (error) {
      if (epoch !== generation || item.controlRequest?.id !== request.id) return;
      if (isDenied(error)) { report(item, error); return false; }
      const status = statusCode(error);
      if (status >= 400 && status < 500) {
        item.controlRequest = null;
        item.controlNotice = action === 'steer'
          ? `${error.message || '当前构建已停止接收补充'} 文字已保留在输入框。`
          : error.message || '问题已关闭，请查看讨论进度。';
        if (action === 'answer') item.answerError = item.controlNotice;
        return false;
      } else {
        item.controlNotice = action === 'steer' ? '正在核对补充是否送达，文字已保留。' : '正在核对答案是否送达。';
      }
    }
    if (epoch !== generation) return false;
    return action !== 'answer' || !item.answerError;
  }

  function answerQuestion(run, answers) {
    const item = state.value;
    if (!discussionEnabled.value || item.controlRequest || item.run?.id !== run.id
        || item.run.question?.id !== run.question?.id || item.run.question?.status !== 'open') return;
    return sendControl(item, run, 'answer', { question_id: run.question.id, answers });
  }

  function supplement() {
    const item = state.value, run = item.run, text = item.draft.trim();
    if (!discussionEnabled.value || !item.busy || !run?.steer_enabled || item.stopPending
        || run.status === 'cancelling' || !text || item.controlRequest) return;
    if (Array.from(text).length > 4000) {
      item.controlNotice = '每条补充最多 4,000 字。';
      return;
    }
    return sendControl(item, run, 'steer', { text });
  }

  async function stop() {
    const item = state.value;
    if (!item.run || item.stopPending || item.run.status === 'cancelling') return;
    const epoch = generation;
    item.stopPending = true;
    abortSubscription();
    try {
      const run = await buildApi.stop(item.run.id, controller.signal);
      if (epoch === generation) setRun(item, run, { reveal: run.status === 'succeeded' });
    } catch (error) {
      if (epoch === generation) report(item, error);
    } finally {
      if (epoch === generation) item.stopPending = false;
    }
  }

  async function retry(run) {
    const item = state.value, epoch = generation;
    if (item.busy || sourceBlocked.value || !sourceEditable.value) return;
    if (item.retryRequest?.id !== run.id) item.retryRequest = { id: run.id, request_id: crypto.randomUUID(), revision: item.revision };
    const { request_id, revision } = item.retryRequest;
    const proposalRevision = currentSource.value?.row?.revision;
    const next = await buildApi.retry(run.id, { request_id, revision,
      ...(proposalRevision ? { proposal_revision: proposalRevision } : {}),
    }, controller.signal);
    if (epoch !== generation) return;
    item.retryRequest = null;
    item.controlNotice = '';
    const retriedIds = new Set((next.annotations || []).map(annotation => annotation.id));
    item.annotations = item.annotations.filter(annotation => !annotation.restoredFromRun || !retriedIds.has(annotation.id));
    setRun(item, next, { reveal: true });
    trackRuns();
  }

  async function retrySave(row) {
    const item = state.value, epoch = generation;
    try {
      const next = await buildApi.retrySave(row.id, controller.signal);
      if (epoch !== generation) return;
      setDelivery(item, row.artifactId, next);
      item.error = '';
      pollSoon();
    } catch (error) {
      if (epoch === generation) report(item, error);
    }
  }

  async function recheck() {
    const item = state.value;
    await refreshSources();
    await restoreSlotSource({ preserveDraft: true });
    if (item !== state.value || item.remoteId && !await select(item.id, true)) return;
    item.pending = null;
    item.retryRequest = null;
    item.confirmRequest = null;
    item.recheck = false;
  }

  function followLatest() {
    const latest = latestArtifact.value;
    if (canAutoReveal()) shownPreview.value = { key: currentSourceKey.value, artifact: latest };
    return !!latest && sameArtifact(candidate.value, latest);
  }

  function cancelRequests() {
    generation++;
    clearTimeout(timer);
    timer = undefined;
    abortSubscription();
    preferredRunId = '';
    streamRetryAt = 0;
    streamBackoff = POLL_INTERVAL;
    controller.abort();
    controller = new AbortController();
  }

  function reset() {
    cancelRequests();
    availability.value = 'idle';
    completedDelivery.value = shownPreview.value = null;
    unavailableArtifact.value = '';
    connectionError.value = '';
    proposals.value = [];
    versions.value = [];
    canStartBlank.value = false;
    proposalSlot.value = null;
    feedbackOptions.value = [];
    annotationTargeting.value = false;
    discussionEnabled.value = false;
    newOutputFormat.value = null;
    modelOptions.value = null;
    create(null);
    sessions.value = [sessions.value[0]];
  }

  onBeforeUnmount(() => {
    disposed = true;
    newOutputFormat.value = null;
    cancelRequests();
  });
  return { sessions, currentId, state, dirty, candidate, latestArtifact, completedDelivery, annotationTargeting, discussionEnabled,
    availability, connectionError, proposals, feedbackOptions, newOutputFormat, modelOptions, modelChoice, needsReselect: annotation => needsReselect(state.value, annotation),
    sourceOptions, currentSourceKey, sourceSessions, sourceAttachment, sourcePreviewKey, sourceEditable, sourceBusy, sourceBlocked, sourceNotice, sourceSelectionLocked, currentSave,
    feedbackVersionId, sendFeedback, connect, refreshSources, create, select, selectSource, rename, remove, addFiles, removeFile, setMode, setModelChoice, send, confirmPlan, answerQuestion, supplement,
    stop, retry, retrySave, recheck, followLatest, handlePreviewError, reportError: error => report(state.value, error), reset };
}
