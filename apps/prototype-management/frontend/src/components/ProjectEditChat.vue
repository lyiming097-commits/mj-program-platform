<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import { AuiProvider, ThreadListPrimitiveNew } from '@assistant-ui/vue';
import { AlertDialogContent, AlertDialogDescription, AlertDialogOverlay, AlertDialogPortal, AlertDialogRoot,
  AlertDialogTitle, AlertDialogCancel, DialogContent, DialogDescription, DialogOverlay, DialogPortal, DialogRoot, DialogTitle,
  PopoverContent, PopoverRoot, PopoverTrigger } from 'reka-ui';
import { ChevronDown, Plus } from '@lucide/vue';
import Thread from './assistant-ui/thread.vue';
import ThreadList from './assistant-ui/thread-list.vue';
import ModelSelector from './assistant-ui/model-selector.vue';
import ProjectEditCommandDetails from './ProjectEditCommandDetails.vue';
import ProjectEditContext from './ProjectEditContext.vue';
import ProjectEditProposals from './ProjectEditProposals.vue';
import { useProjectChatRuntime } from './assistant-ui/project-chat-runtime.js';
import { buildPhaseLabel, discussionPhaseLabel, supplementStatus } from '../composables/project-edit-session.js';

const props = defineProps({
  active: Boolean, disabled: Boolean, pendingComment: Boolean, session: { type: Object, required: true },
  actions: { type: Object, required: true },
  proposalContext: Object, readProposals: Function, identityKey: String,
});
const emit = defineEmits(['session-change', 'session-dialog', 'locate-annotation', 'edit-annotation', 'reselect-annotation', 'remove-annotation', 'open-proposal-details', 'open-feedback']);
const { state, currentId, availability, connectionError, currentSourceKey, discussionEnabled, annotationTargeting, feedbackVersionId, modelOptions, modelChoice } = props.session;
const { composing, pending, ready, canChange, canSend, canSupplement, sendingAllowed, canSendFeedback, canRetryFeedback } = props.actions;
const root = ref(null), thread = ref(null), list = ref(null);
const modelSelector = ref(null);
const listOpen = ref(false), dialog = ref(null), nameDraft = ref(''), dialogError = ref('');
const proposals = ref(null), processingId = ref('');
const proposalContext = computed(() => props.proposalContext && {
  ...props.proposalContext, versionId: feedbackVersionId.value,
});
let generation = 0;
let returnToComposer = false;
let returnCommandFocus = false;
let dialogTrigger;

const stopLabel = computed(() => state.value.run?.mode === 'discuss' ? '停止讨论' : '停止构建');
const inPlanMode = computed(() => state.value.mode === 'discuss');
const placeholder = computed(() => {
  if (state.value.busy) return canSupplement.value ? '补充当前构建的要求…' : '输入后续修改要求…';
  if (inPlanMode.value) return '描述需求，先讨论修改方案…';
  return '描述原型修改要求…';
});
const notice = computed(() => {
  if (availability.value === 'loading') return '正在连接在线构建…';
  if (availability.value !== 'ready') return connectionError.value;
  if (inPlanMode.value && !discussionEnabled.value) {
    return '当前服务暂未启用讨论。可输入 /plan 退出计划模式。';
  }
  if (!annotationTargeting.value) return '当前服务支持描述修改需求及添加参考文件，元素标注等待服务更新。';
  return '';
});
const locked = computed(() => props.disabled || !props.active || !!dialog.value || pending.value);
const contextOnly = computed(() => (props.pendingComment || state.value.annotations.length || state.value.feedbackIds.length)
  && !state.value.draft.trim() && !state.value.files.length);
const currentRun = computed(() => state.value.run);
const currentSave = props.session.currentSave;
const currentSupplement = computed(() => currentRun.value?.controls?.filter(item => item.action === 'steer').at(-1));
const savePending = computed(() => ['queued', 'working'].includes(currentSave.value?.status));
const saveFailed = computed(() => ['failed', 'reconcile'].includes(currentSave.value?.status));
const canConfirmPlan = computed(() => inPlanMode.value && !state.value.feedbackSubmission && discussionEnabled.value
  && currentRun.value?.mode === 'discuss' && currentRun.value.status === 'succeeded' && !!currentRun.value.plan);
const canRetry = computed(() => !state.value.feedbackSubmission && ['failed', 'cancelled'].includes(currentRun.value?.status)
  && (currentRun.value.mode !== 'discuss' || discussionEnabled.value)
  && (!currentRun.value.annotation_results?.length || currentRun.value.annotation_results.some(
    row => !['reselect_required', 'source_unmapped', 'deferred'].includes(row.status))));

const commandsEnabled = computed(() => !locked.value && !listOpen.value && availability.value === 'ready');
const commandScope = computed(() => JSON.stringify([currentId.value, currentSourceKey.value]));
const commands = computed(() => {
  const blocked = !canChange.value ? '当前会话暂不可切换或编辑。' : undefined;
  const planUnavailable = !inPlanMode.value && !discussionEnabled.value ? '当前服务尚未启用讨论。'
    : !ready.value || (!inPlanMode.value && !sendingAllowed.value) ? '当前无法切换计划模式。' : undefined;
  const inProposal = currentSourceKey.value.startsWith('proposal:');
  return [
    { name: 'new', label: '新建会话', unavailable: blocked },
    { name: 'resume', label: '恢复会话', unavailable: blocked },
    { name: 'rename', label: '重命名会话', unavailable: blocked },
    { name: 'plan', label: inPlanMode.value ? '退出计划模式' : '进入计划模式', unavailable: planUnavailable },
    { name: 'diff', label: '查看方案累计变更', unavailable: !inProposal ? '当前暂无修改方案。' : undefined },
    { name: 'status', label: '查看编辑会话状态' },
  ];
});
const commandStatus = computed(() => {
  const run = currentRun.value;
  const source = props.session.sourceOptions.value.find(option => option.key === currentSourceKey.value);
  const phase = (run?.mode === 'discuss' ? discussionPhaseLabel[run.status] : '') || buildPhaseLabel[run?.status];
  const save = currentSave.value;
  const saveLabel = { queued: '等待保存', working: '正在保存并更新预览', reconcile: '提交结果待核对', failed: '保存失败', succeeded: '已保存' };
  return [
    { label: '编辑来源', value: source?.name || '尚未选择编辑来源' },
    { label: '会话', value: state.value.name },
    { label: '执行方式', value: inPlanMode.value ? '计划模式' : '直接执行' },
    { label: '任务状态', value: phase || '暂无运行记录' },
    { label: '方案保存', value: saveLabel[save?.status] || '暂无保存记录' },
  ];
});

async function perform(action, options) {
  if (locked.value) return false;
  try { return await props.actions.act(action, options); }
  catch (error) {
    props.session.reportError(error);
    if (Number(error.status || error.code) === 409) state.value.recheck = true;
    return false;
  }
}
async function sendContext() {
  if (await props.actions.send()) await focusStop();
}
async function processProposal(row, trigger) {
  if (locked.value || !(row ? canSendFeedback.value : canRetryFeedback.value)) return;
  const token = generation, item = state.value;
  const current = () => token === generation && item === state.value && props.active;
  processingId.value = row?.id || item.feedbackSubmission.payload.feedback[0].id;
  try {
    if (await props.actions.sendFeedback(row) && current()) {
      if (item.busy) await focusStop();
      else await focusInput();
      return;
    }
  } catch (error) {
    if (current() && Number(error.status || error.code) === 409) await proposals.value?.refresh();
  } finally {
    if (token === generation) processingId.value = '';
  }
  if (!current() || document.activeElement !== document.body) return;
  if (item.feedbackSubmission) root.value?.querySelector('[data-retry-proposal-submission]')?.focus({ preventScroll: true });
  else if (row && trigger?.isConnected) await proposals.value?.focusRow(row.id, 'ai-process');
  else await focusInput();
}
async function startPlan() {
  if (!canConfirmPlan.value || !sendingAllowed.value || state.value.recheck) return;
  const run = currentRun.value;
  if (await perform(() => props.session.confirmPlan(run), { stash: true })) {
    if (state.value.busy) await focusStop();
    else await focusInput();
  }
}
async function retryBuild() {
  if (await perform(async () => { await props.session.retry(currentRun.value); return state.value.busy; }, { stash: true })) await focusStop();
}
function supplement() {
  if (canSupplement.value) void perform(() => props.session.supplement(), { duringRun: true });
}
function focus() {
  if (props.active) thread.value?.focus();
}
async function focusInput() { await nextTick(); focus(); }
async function recheck() {
  await props.actions.act(() => props.session.recheck());
  await focusInput();
}
async function focusStop() {
  listOpen.value = false;
  await nextTick();
  if (state.value.busy) thread.value?.focusStop();
}
async function stop() {
  if (!locked.value) {
    await props.session.stop();
    await focusInput();
  }
}
async function changeSession(id, command) {
  if (locked.value || !canChange.value) return;
  const token = generation;
  try {
    const changed = await props.actions.act(async item => {
      if (command && item.draft !== command.draft) return false;
      if (id == null) {
        props.session.create();
        if (command) item.draft = command.remaining;
      } else await props.session.select(id);
      return true;
    }, { stash: true });
    if (changed && token === generation && props.active) {
      emit('session-change');
      closeListForComposer();
    }
  } catch (error) {
    if (token === generation) props.session.reportError(error);
  }
}
const { config, runtime, canAttach, removeReference } = useProjectChatRuntime(props.session, props.actions, {
  active: () => props.active, disabled: () => props.disabled || !!dialog.value,
  changeSession, stop, sent: focusStop,
});
async function removeAttachment(id) {
  const removed = await removeReference(id);
  if (removed === undefined) return;
  await nextTick();
  const buttons = Array.from(root.value?.querySelectorAll('[data-edit-remove]:enabled') ?? [])
    .filter(button => button.dataset.editRemove !== id);
  if (buttons?.length) buttons[Math.min(removed, buttons.length - 1)].focus();
  else focus();
}
function openDialog(type, id, title, command = null) {
  if (locked.value || !canChange.value) return;
  returnCommandFocus = !!command;
  dialogTrigger = root.value?.querySelector('[data-slot="aui_thread-list-item-more"][data-state=open]');
  nameDraft.value = title;
  dialogError.value = '';
  dialog.value = { type, id, title, command };
}
function runCommand(name, draft, remaining) {
  const item = state.value;
  const command = commands.value.find(option => option.name === name);
  if (!commandsEnabled.value || !command || command.unavailable || item.draft !== draft) return;
  switch (name) {
    case 'new':
      void changeSession(undefined, { draft, remaining });
      return;
    case 'resume':
      returnToComposer = true;
      listOpen.value = true;
      break;
    case 'rename':
      openDialog('rename', currentId.value, item.name, { draft, remaining });
      return;
    case 'plan': {
      const mode = inPlanMode.value ? 'build' : 'discuss';
      props.session.setMode(mode);
      if (item.mode !== mode) return;
      break;
    }
    case 'diff':
      emit('open-proposal-details', currentSourceKey.value.slice('proposal:'.length), () => {
        if (item.draft === draft) item.draft = remaining;
      });
      return;
    case 'status':
      returnCommandFocus = true;
      dialog.value = { type: 'status' };
      break;
  }
  item.draft = remaining;
}
function consumeCommand(command) {
  if (command && state.value.draft === command.draft) state.value.draft = command.remaining;
}
function closeDialog() {
  if (!dialog.value || pending.value) return;
  dialog.value = null;
}
async function confirmDialog(event) {
  if (event?.isComposing || event?.keyCode === 229) return;
  const selection = dialog.value;
  const name = nameDraft.value.trim();
  if (!selection || props.disabled || !canChange.value || (selection.type === 'rename' && !name)) return;
  const token = generation, wasCurrent = selection.id === currentId.value;
  dialogError.value = '';
  try {
    const changed = await props.actions.act(async () => {
      const item = runtime.threads.getItemById(selection.id);
      if (selection.type === 'rename') await item.rename(name);
      else await item.delete();
      return true;
    }, { stash: true });
    if (!changed || token !== generation) return;
    consumeCommand(selection.command);
    closeDialog();
    if (selection.type === 'delete' && wasCurrent) {
      emit('session-change');
      closeListForComposer();
    }
  } catch (error) {
    if (token === generation) dialogError.value = error.message || '操作失败，请重试。';
  }
}
function closeListForComposer() {
  if (!listOpen.value) {
    void focusInput();
    return;
  }
  returnToComposer = true;
  listOpen.value = false;
}
function restoreDialogFocus(event) {
  event.preventDefault();
  const fromCommand = returnCommandFocus;
  returnCommandFocus = false;
  if (!dialog.value) void nextTick(() => {
    if (fromCommand || returnToComposer) focus();
    else if (listOpen.value && dialogTrigger?.isConnected) {
      dialogTrigger.focus({ preventScroll: true });
      dialogTrigger = null;
    } else if (listOpen.value) list.value?.focusCurrent();
    else if (props.active) root.value?.querySelector('[data-edit-session-selector]:enabled')?.focus({ preventScroll: true });
  });
}
function restorePopoverFocus(event) {
  if (!returnToComposer && !dialog.value) return;
  event.preventDefault();
  if (returnToComposer) {
    returnToComposer = false;
    void focusInput();
  }
}
function reset() {
  generation++;
  processingId.value = '';
  thread.value?.dismissCommands();
  listOpen.value = false;
  dialog.value = null;
  composing.value = false;
  returnToComposer = false;
  returnCommandFocus = false;
  dialogTrigger = null;
}
function escapeSessionUi() {
  if (!props.active) return false;
  if (modelSelector.value?.dismiss()) return true;
  if (thread.value?.dismissCommands()) return true;
  if (dialog.value) { closeDialog(); return true; }
  if (!listOpen.value) return false;
  if (root.value?.querySelector('[role=menu][data-state=open]')) return false;
  listOpen.value = false;
  return true;
}
function escape() {
  if (escapeSessionUi()) return true;
  if (!props.active || !root.value?.contains(document.activeElement)) return false;
  if (state.value.busy) void stop();
  return true;
}
watch(dialog, value => emit('session-dialog', !!value), { flush: 'sync' });
watch(() => props.active, active => {
  if (!active) { reset(); return; }
  void (availability.value === 'ready' ? props.session.refreshSources({ restore: true }) : props.session.connect());
  void focusInput();
}, { immediate: true });
watch(() => props.disabled, disabled => { if (disabled && !pending.value) reset(); });
watch([commandScope, availability], () => {
  if ((returnCommandFocus && dialog.value) || (availability.value !== 'ready' && returnToComposer)) reset();
});
onBeforeUnmount(reset);
defineExpose({ focus, focusStop, escape, escapeSessionUi, reset, refreshProposals: () => proposals.value?.refresh() });
</script>

<template>
  <section v-show="active" ref="root" class="assistant-ui-surface project-edit-chat bg-background text-foreground flex h-full min-h-0 min-w-0 flex-col"
    aria-label="项目编辑对话" :inert="!active || !!dialog || undefined"
    @keydown.esc="event => { if (!event.defaultPrevented && !event.target.closest('[data-composer-popup]') && escape()) event.stopPropagation(); }">
    <ProjectEditProposals v-if="proposalContext && readProposals" ref="proposals" :active="active"
      :disabled="disabled || !!dialog" :context="proposalContext" :identity-key="identityKey" :read="readProposals"
      :availability="availability" :process="processProposal"
      :process-disabled="locked || !canSendFeedback" :processing-id="processingId" @open="(id, trigger) => emit('open-feedback', id, trigger)" />
    <AuiProvider :config="config">
      <header data-edit-session-controls class="border-border/60 flex shrink-0 items-center gap-2 border-b px-4 py-2">
        <PopoverRoot v-model:open="listOpen">
          <PopoverTrigger type="button" data-edit-session-selector
              class="hover:bg-muted flex h-8 min-w-0 flex-1 items-center justify-between gap-2 rounded-md px-2.5 text-sm font-medium"
              :title="state.name" :disabled="locked || !canChange">
            <span class="truncate">{{ state.name }}</span><ChevronDown class="size-4 shrink-0" aria-hidden="true" />
          </PopoverTrigger>
          <PopoverContent side="bottom" align="start" :side-offset="6" :collision-padding="8"
            class="bg-popover text-popover-foreground border-border z-[var(--mj-layer-dialog-menu,180)] max-h-[min(24rem,var(--reka-popover-content-available-height))] w-[var(--reka-popover-trigger-width)] min-w-52 overflow-auto rounded-xl border p-1.5 shadow-lg"
            data-composer-popup
            @open-auto-focus.prevent="list?.focusCurrent()" @close-auto-focus="restorePopoverFocus"
            @interact-outside="event => { if (dialog || pending) event.preventDefault(); }">
            <ThreadList ref="list" :disabled="locked || !canChange" @current="listOpen=false"
              @rename="(id, title) => openDialog('rename', id, title)" @remove="(id, title) => openDialog('delete', id, title)" />
          </PopoverContent>
        </PopoverRoot>
        <ThreadListPrimitiveNew class="hover:bg-muted flex h-8 shrink-0 items-center gap-2 rounded-md px-2.5 text-sm"
          :disabled="locked || !canChange" aria-label="新建会话" title="新建会话">
          <Plus class="size-4" aria-hidden="true" /><span>新建会话</span>
        </ThreadListPrimitiveNew>
      </header>
      <Thread ref="thread" :active="active" :blocked="locked || !canSend"
        :creating="currentSourceKey === 'new'" :can-attach="canAttach" :can-send="canSend && !locked" :send-context="!!contextOnly" :stop-label="stopLabel"
        :stop-disabled="locked || state.stopPending || state.run?.status === 'cancelling'" :placeholder="placeholder"
        :notice="notice" :error="state.error" :busy="pending"
        :commands="commands" :commands-enabled="commandsEnabled" :command-scope="commandScope"
        @command="runCommand" @composition="composing=$event" @remove="removeAttachment" @attachment-error="state.error=$event" @send-context="sendContext">
        <template #context>
          <ProjectEditContext :session="session" :disabled="locked || !ready"
            @locate-annotation="(item, trigger) => emit('locate-annotation', item, trigger)"
            @edit-annotation="(item, trigger) => emit('edit-annotation', item, trigger)"
            @reselect-annotation="(item, trigger) => emit('reselect-annotation', item, trigger)"
            @remove-annotation="item => emit('remove-annotation', item)" />
        </template>
        <template #composer-extra>
          <ModelSelector v-if="modelOptions" ref="modelSelector" :options="modelOptions" :choice="modelChoice"
            :scope="commandScope" :disabled="locked || !ready || !sendingAllowed" @change="session.setModelChoice" />
        </template>
        <template #actions>
          <span v-if="inPlanMode" class="text-muted-foreground shrink-0 text-xs" role="status">计划模式</span>
          <button v-if="canSupplement" type="button" class="hover:bg-muted rounded-md px-2 py-1 text-xs disabled:opacity-50"
            :aria-busy="!!state.controlRequest" :disabled="locked || !state.draft.trim() || !!state.controlRequest" @click="supplement">发送补充</button>
        </template>
        <template #status>
          <p v-if="state.feedbackSubmission && !pending" class="text-muted-foreground mt-2 break-words text-xs" role="status">
            「{{ state.feedbackSubmission.title }}」的提交结果待核对。
            <button type="button" data-retry-proposal-submission class="text-primary underline disabled:opacity-50"
              :disabled="locked || !canRetryFeedback" @click="processProposal()">重试提交</button>
          </p>
          <p v-if="state.controlNotice || currentSupplement" class="text-muted-foreground mt-2 break-words text-xs" role="status">
            {{ state.controlNotice || supplementStatus[currentSupplement.status] }}
          </p>
          <p v-if="savePending" class="text-muted-foreground mt-2 text-xs" role="status">正在保存修改方案并更新预览…</p>
          <p v-if="saveFailed" class="text-destructive mt-2 break-words text-sm" role="alert">{{ currentSave.error || '修改方案保存待核对。' }}</p>
          <button v-if="saveFailed" type="button" class="hover:bg-muted mt-2 rounded-md px-2 py-1 text-sm" :disabled="locked || !ready"
            @click="perform(() => session.retrySave(currentSave))">{{ currentSave.status === 'reconcile' ? '核对提交结果' : '重试保存' }}</button>
          <button v-if="canConfirmPlan" type="button" class="bg-primary text-primary-foreground mt-2 rounded-md px-3 py-1.5 text-sm disabled:opacity-50"
            :disabled="locked || !ready || !sendingAllowed || state.recheck" @click="startPlan">执行方案</button>
          <button v-if="canRetry" type="button" class="hover:bg-muted mt-2 rounded-md px-2 py-1 text-sm"
            :disabled="locked || !ready || !sendingAllowed || state.recheck" @click="retryBuild">{{ currentRun.mode === 'discuss' ? '重新讨论' : '重试构建' }}</button>
          <button v-if="state.recheck" type="button" class="hover:bg-muted mt-2 rounded-md px-2 py-1 text-sm"
            :disabled="locked" @click="recheck">重新读取会话</button>
        </template>
      </Thread>
    </AuiProvider>
  </section>

  <ProjectEditCommandDetails :open="dialog?.type === 'status'" :status="commandStatus"
    @close="closeDialog" @close-auto-focus="restoreDialogFocus" />

  <DialogRoot :open="dialog?.type === 'rename'" @update:open="value => { if (!value) closeDialog(); }">
    <DialogPortal>
      <DialogOverlay class="fixed inset-0 z-[var(--mj-layer-confirm,220)] bg-black/40" />
      <DialogContent class="assistant-ui-surface aui-session-dialog bg-background text-foreground fixed left-1/2 top-1/2 z-[calc(var(--mj-layer-confirm,220)+1)] w-[min(400px,calc(100vw-32px))] -translate-x-1/2 -translate-y-1/2 rounded-xl border p-5 shadow-lg"
        @close-auto-focus="restoreDialogFocus" @escape-key-down="event => { if (pending) event.preventDefault(); }"
        @pointer-down-outside.prevent>
        <DialogTitle class="mb-2 text-base font-semibold">重命名会话</DialogTitle>
        <DialogDescription class="sr-only">输入新的会话名称。</DialogDescription>
        <form class="flex flex-col gap-3" @submit.prevent="confirmDialog()">
          <input v-model="nameDraft" type="text" aria-label="会话名称" :disabled="pending" maxlength="100" autocomplete="off"
            class="border-input bg-background w-full rounded-md border px-3 py-2 text-sm" @keydown.enter="event => { if (event.isComposing || event.keyCode === 229) event.preventDefault(); }" />
          <p v-if="dialogError" role="alert" class="text-destructive text-sm">{{ dialogError }}</p>
          <div class="flex justify-end gap-2">
            <button type="button" class="hover:bg-muted rounded-md border px-3 py-1.5 text-sm" :disabled="pending" @click="closeDialog">取消</button>
            <button type="submit" class="bg-primary text-primary-foreground rounded-md px-3 py-1.5 text-sm" :disabled="disabled || !canChange || !nameDraft.trim()">保存</button>
          </div>
        </form>
      </DialogContent>
    </DialogPortal>
  </DialogRoot>

  <AlertDialogRoot :open="dialog?.type === 'delete'" @update:open="value => { if (!value) closeDialog(); }">
    <AlertDialogPortal>
      <AlertDialogOverlay class="fixed inset-0 z-[var(--mj-layer-confirm,220)] bg-black/40" />
      <AlertDialogContent class="assistant-ui-surface aui-session-dialog bg-background text-foreground fixed left-1/2 top-1/2 z-[calc(var(--mj-layer-confirm,220)+1)] w-[min(400px,calc(100vw-32px))] -translate-x-1/2 -translate-y-1/2 rounded-xl border p-5 shadow-lg"
        @close-auto-focus="restoreDialogFocus" @escape-key-down="event => { if (pending) event.preventDefault(); }">
        <AlertDialogTitle class="mb-2 text-base font-semibold">删除会话</AlertDialogTitle>
        <AlertDialogDescription class="text-muted-foreground break-words text-sm">删除「{{ dialog?.title }}」会一并删除该会话的消息、草稿、附件和标注。</AlertDialogDescription>
        <p v-if="dialogError" role="alert" class="text-destructive mt-2 text-sm">{{ dialogError }}</p>
        <div class="mt-4 flex justify-end gap-2">
          <AlertDialogCancel class="hover:bg-muted rounded-md border px-3 py-1.5 text-sm" :disabled="pending">取消</AlertDialogCancel>
          <button type="button" class="bg-destructive rounded-md px-3 py-1.5 text-sm text-white" :disabled="pending" @click="confirmDialog()">删除</button>
        </div>
      </AlertDialogContent>
    </AlertDialogPortal>
  </AlertDialogRoot>
</template>

<style scoped>
/* The menu can still be leaving when its action opens this topmost dialog. */
.aui-session-dialog { pointer-events: auto !important; }
</style>
