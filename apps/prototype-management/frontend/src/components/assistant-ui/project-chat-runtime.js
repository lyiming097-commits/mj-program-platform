import { MessageNotSentError } from '@assistant-ui/core';
import { AssistantRuntimeImpl, ExternalStoreRuntimeCore } from '@assistant-ui/core/internal';
import { RuntimeAdapter } from '@assistant-ui/core/store';
import { AuiConfig } from '@assistant-ui/vue';
import { computed, onScopeDispose, watch, watchEffect } from 'vue';
import { ACTIVE_RUNS, buildPhaseLabel, buildStepAction, buildStepStatus, discussionPhaseLabel } from '../../composables/project-edit-session.js';
import { useBuildReplyPlayback } from '../../composables/build-reply-playback.js';
import { PROPOSAL_ACCEPT } from '../../ui/proposal-composer.js';

const suggestions = {
  blank: [{ title: '梳理项目需求', prompt: '梳理项目需求' }, { title: '设计页面结构', prompt: '设计页面结构' }],
  existing: [{ title: '调整页面布局', prompt: '调整页面布局' }, { title: '修改交互细节', prompt: '修改交互细节' }],
};

function referenceAttachment(row) {
  return { id: String(row.id), type: 'file', name: row.name, contentType: row.file?.type || undefined, content: [] };
}

const complete = attachment => ({ ...attachment, status: { type: 'complete' } });
const textPart = text => ({ type: 'text', text });
const toolPart = (id, name) => ({ type: 'tool-call', toolCallId: id, toolName: name, args: {}, argsText: '', providerExecuted: true });
const stopped = { type: 'incomplete', reason: 'cancelled' };
const done = { type: 'complete', reason: 'stop' };
const convertMessage = message => message;

function questionPart(run, controls) {
  const question = run.question;
  const questions = question.questions.map(entry => ({
    id: entry.id, header: entry.header, prompt: entry.question,
    options: entry.options?.map(({ label, description }, index) => ({ id: String(index), label, description })),
    allowFreeform: !entry.options?.length || entry.isOther,
  }));
  const result = question.status === 'answered' ? {
    approved: true,
    answers: Object.fromEntries(Object.entries(question.answers || {}).map(([id, answer]) => [id, { text: answer.answers?.[0] }])),
  } : question.status === 'open' ? {} : { resolution: question.status === 'timed_out' ? 'expired' : 'cancelled' };
  return {
    ...toolPart(question.id, 'Codex 需要确认'),
    approval: { id: question.id, display: 'questions', questions, ...result },
    ...(question.status !== 'open' && { result: null }),
    artifact: {
      expiresAt: question.expires_at,
      blocked: !controls?.enabled,
      pending: controls?.pending,
      error: controls?.error,
    },
  };
}

function toChatMessage(message, controls, displayedReply = message.text) {
  const { id, role, run } = message;
  if (role === 'user') {
    const attachments = message.files.map(row => complete(referenceAttachment(row)));
    const context = [
      message.annotations?.length && `标注 ${message.annotations.length} 条`,
      message.feedback?.length && `引用提议：${message.feedback.map(item => item.title).join('、')}`,
    ].filter(Boolean);
    const text = [message.text, context.join(' · ')].filter(Boolean).join('\n\n');
    return { id, role, attachments, content: text ? [textPart(text)] : [],
      metadata: { custom: { annotations: (message.annotations || []).map((row, index) => ({
        id: row.id, title: `标注 ${index + 1} · ${row.preview_anchor?.target?.text || row.preview_anchor?.text || '原型标注'}`,
        description: row.description,
      })) } },
    };
  }

  const running = ACTIVE_RUNS.has(run.status);
  const steps = run.steps || [];
  const content = [];
  if (running || steps.length) {
    const phase = (run.mode === 'discuss' ? discussionPhaseLabel[run.status] : '') || buildPhaseLabel[run.status];
    content.push({
      ...toolPart(`${run.id}:steps`, steps.length ? `执行步骤（${steps.length}）` : phase),
      isPreliminary: running,
      artifact: { phase: running ? phase : '' },
      result: steps.length ? steps.map(step => `${buildStepAction[step.action]} · ${buildStepStatus[step.status]}`).join('\n') : null,
    });
  }
  if (displayedReply) content.push(textPart(displayedReply));
  if (run.question) content.push(questionPart(run, controls));
  if (run.plan?.text && run.plan.text.trim() !== message.text?.trim()) {
    content.push(textPart(`**执行方案**\n\n${run.plan.text}`));
  }
  if (!running && run.status === 'succeeded' && run.mode !== 'discuss' && !run.artifact) {
    content.push(textPart('没有文件变更。'));
  }
  if (run.status === 'cancelled') content.push(textPart('已停止'));
  const status = run.question?.status === 'open' ? { type: 'requires-action', reason: 'interrupt' }
    : running || displayedReply !== message.text ? { type: 'running' } : run.status === 'cancelled' ? stopped
    : run.error ? { type: 'incomplete', reason: 'error', error: run.error } : done;
  return { id, role, content, status };
}

export function useProjectChatRuntime(session, actions, { active, disabled, changeSession, stop, sent }) {
  const { state, currentId, sourceSessions } = session;
  const threads = computed(() => sourceSessions.value.map(({ id, name, createdAt }) => ({
    id, title: name, status: 'regular', lastMessageAt: new Date(createdAt),
  })));
  const canAnswer = computed(() => active() && !disabled() && session.discussionEnabled.value
    && actions.sendingAllowed.value && !actions.pending.value && !state.value.stopPending && state.value.run?.status !== 'cancelling');
  const canAttach = computed(() => active() && !disabled() && actions.ready.value);
  const inputDisabled = computed(() => !active() || disabled() || state.value.loading);
  const replyPlayback = useBuildReplyPlayback(session, active);
  const converted = new WeakMap();
  const messages = computed(() => {
    const item = state.value;
    const controls = {
      enabled: canAnswer.value,
      pending: item.controlRequest?.action === 'answer',
      error: item.answerError,
    };
    const displayed = replyPlayback.value;
    return item.messages.map(message => {
      if (message.run && message.run.id === displayed?.runId && message.text !== displayed.text) {
        return toChatMessage(message, controls, displayed.text);
      }
      if (message.run?.question && message.run.id === item.run?.id) return toChatMessage(message, controls);
      let view = converted.get(message);
      if (!view) {
        view = toChatMessage(message, null);
        converted.set(message, view);
      }
      return view;
    });
  });
  let incoming;
  const attachments = {
    accept: PROPOSAL_ACCEPT,
    add({ file }) {
      const item = state.value;
      if (!canAttach.value) throw new Error('当前无法添加参考文件。');
      if (!incoming || incoming.item !== item) {
        const batch = { item, files: [] };
        batch.ready = Promise.resolve().then(() => {
          if (incoming === batch) incoming = undefined;
          if (item !== state.value || !canAttach.value) throw new Error('当前会话已变化，请重新选择文件。');
          const rows = session.addFiles(batch.files);
          if (!rows.length) throw new Error(item.error || '无法添加参考文件。');
          return rows;
        });
        incoming = batch;
      }
      const batch = incoming;
      const index = batch.files.push(file) - 1;
      return batch.ready.then(rows => {
        const row = rows[index];
        return { ...referenceAttachment(row), file, status: { type: 'requires-action', reason: 'composer-send' } };
      });
    },
    // The project sends the original File in the existing multipart request.
    send: async attachment => complete(attachment),
    remove: async () => {},
  };

  async function onNew(message) {
    const item = state.value;
    const text = message.content.filter(part => part.type === 'text').map(part => part.text).join('');
    if (!await actions.send(text)) throw new MessageNotSentError();
    if (item === state.value && active()) sent();
  }

  async function answer({ approvalId, answers }) {
    const item = state.value;
    const run = item.run;
    const question = run?.question;
    if (!canAnswer.value || item.controlRequest || question?.id !== approvalId || question.status !== 'open') {
      throw new Error('当前问题已关闭或正在提交。');
    }
    const payload = Object.create(null);
    for (const entry of question.questions) {
      const row = answers?.[entry.id];
      const option = (entry.options || []).find((_, index) => row?.optionIds?.[0] === String(index));
      const value = option?.label || ((!entry.options?.length || entry.isOther) && row?.text?.trim());
      if (!value || Array.from(value).length > 2000) throw new Error('请为每个问题提供一个不超过 2,000 字的答案。');
      payload[entry.id] = { answers: [value] };
    }
    if (!await session.answerQuestion(run, payload)) throw new Error(item.answerError || '答案未送达，请查看问题状态。');
  }

  const read = () => ({
    messages: messages.value,
    convertMessage,
    isRunning: state.value.busy,
    isLoading: state.value.loading,
    isDisabled: inputDisabled.value,
    isSendDisabled: !actions.canSend.value,
    suggestions: currentId.value && session.currentSourceKey.value === 'new' ? suggestions.blank : suggestions.existing,
    onNew,
    onCancel: stop,
    onRespondToToolApproval: canAnswer.value ? answer : undefined,
    adapters: {
      attachments,
      threadList: {
        threadId: currentId.value,
        isLoading: session.availability.value === 'loading',
        threads: threads.value,
        onSwitchToThread: changeSession,
        onSwitchToNewThread: () => changeSession(),
        onRename: (id, title) => session.rename(id, title),
        onDelete: id => session.remove(id),
      },
    },
  });

  const core = new ExternalStoreRuntimeCore(read());
  const runtime = new AssistantRuntimeImpl(core);
  const composer = runtime.thread.composer;
  const config = AuiConfig({ threads: RuntimeAdapter(runtime) });
  watchEffect(() => core.setAdapter(read()), { flush: 'sync' });

  const unsubscribe = composer.unstable_on('textChange', ({ text, origin }) => {
    // A send clears the library's input optimistically. Keep the project draft
    // until the existing API acknowledges it, including when a request needs reconciliation.
    if (origin === 'user' || origin === 'external' || origin === 'return') state.value.draft = text;
  });
  onScopeDispose(unsubscribe);
  let restoredId = currentId.value;
  let restoreFiles = false;
  watch([currentId, inputDisabled], ([id, blocked]) => {
    const item = state.value;
    if (id !== restoredId) {
      restoredId = id;
      restoreFiles = true;
      if (composer.getState().text !== item.draft) composer.setText(item.draft);
    }
    // Switching threads replaces the composer. It rejects attachment adds while the session is loading.
    if (!blocked && restoreFiles) {
      restoreFiles = false;
      restoreAttachments();
    }
  }, { flush: 'post' });
  watch(() => state.value.draft, draft => {
    if (currentId.value !== restoredId || composer.getState().submission) return;
    if (composer.getState().text !== draft) composer.setText(draft);
  }, { flush: 'post' });
  watch(() => state.value.files.map(row => row.id), ids => {
    // A send from the workspace panel can consume attachments while the composer stays mounted.
    const remaining = new Set(ids);
    const current = composer.getState().attachments;
    for (let index = current.length - 1; index >= 0; index--) {
      if (!remaining.has(current[index].id)) void composer.getAttachmentByIndex(index).remove();
    }
  }, { flush: 'post' });

  async function removeReference(id) {
    const item = state.value;
    const index = composer.getState().attachments.findIndex(row => row.id === id);
    if (!canAttach.value || index < 0) return;
    await composer.getAttachmentByIndex(index).remove();
    if (item === state.value) session.removeFile(id);
    return index;
  }

  function restoreAttachments() {
    const current = new Set(composer.getState().attachments.map(row => row.id));
    for (const row of state.value.files) {
      if (!current.has(row.id)) void composer.addAttachment(referenceAttachment(row));
    }
  }

  return { config, runtime, canAttach, removeReference };
}
