<script setup lang="ts">
import {
  AuiIf,
  ComposerPrimitiveAddAttachment,
  ComposerPrimitiveAttachmentDropzone,
  ComposerPrimitiveAttachments,
  ComposerPrimitiveCancel,
  ComposerPrimitiveSend,
  SuggestionPrimitiveDescription,
  SuggestionPrimitiveTitle,
  SuggestionPrimitiveTrigger,
  ThreadPrimitiveMessages,
  ThreadPrimitiveScrollToBottom,
  ThreadPrimitiveSuggestions,
  ThreadPrimitiveViewport,
  useAui,
  useAuiEvent,
  useAuiState,
} from "@assistant-ui/vue";
import { nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";
import type {} from "@assistant-ui/core/store";
import {
  ArrowDownIcon,
  ArrowUpIcon,
  PaperclipIcon,
  SquareIcon,
} from "@lucide/vue";
import Message from "./message.vue";
import ReferenceAttachment from "./reference-attachment.vue";
import ComposerCommandInput from "./composer-command-input.vue";

const props = defineProps<{
  active: boolean;
  blocked: boolean;
  canAttach: boolean;
  canSend: boolean;
  sendContext: boolean;
  stopDisabled: boolean;
  stopLabel: string;
  creating: boolean;
  placeholder: string;
  notice?: string;
  error?: string;
  busy?: boolean;
  commands: { name: string; label: string; unavailable?: string }[];
  commandsEnabled: boolean;
  commandScope: string;
}>();
const emit = defineEmits<{
  composition: [value: boolean]; remove: [id: string]; attachmentError: [message: string]; sendContext: [];
  command: [name: string, draft: string, remaining: string];
}>();
const root = ref<HTMLElement>();
const aui = useAui();
const inputDisabled = useAuiState(state => state.thread.isDisabled);
const running = useAuiState(state => state.thread.isRunning);
const id = useId();
const input = () => root.value?.querySelector<HTMLTextAreaElement>("textarea[name=input]");
const viewport = ref<InstanceType<typeof ThreadPrimitiveViewport>>();
const composerCard = ref<InstanceType<typeof ComposerPrimitiveAttachmentDropzone>>();
const commandInput = ref<InstanceType<typeof ComposerCommandInput>>();
const commandsOpen = ref(false);
let focusPending = false;
let stopFocusPending = false;
function focus() {
  focusPending = true;
  const field = input();
  if (!field || field.disabled || !field.getClientRects().length || field.closest("[inert]")) return false;
  field.focus({ preventScroll: true });
  focusPending = document.activeElement !== field;
  return document.activeElement === field;
}
function focusStop() {
  if (!props.active) return;
  const button = root.value?.querySelector<HTMLButtonElement>("[data-edit-stop]:enabled");
  button?.focus({ preventScroll: true });
  stopFocusPending = !button || document.activeElement !== button;
}
watch([inputDisabled, () => props.active], ([disabled, active]) => {
  if (!active) focusPending = false;
  else if (focusPending && !disabled) focus();
}, { flush: "post" });
watch([running, () => props.stopDisabled, () => props.active], ([isRunning, disabled, active]) => {
  if (!active || !isRunning) stopFocusPending = false;
  else if (stopFocusPending && !disabled) focusStop();
}, { flush: "post" });
function blockSend(event: KeyboardEvent) {
  if (event.defaultPrevented || event.key !== "Enter" || event.shiftKey || event.isComposing || event.keyCode === 229) return;
  if (event.repeat || event.ctrlKey || event.metaKey || event.altKey || props.blocked) event.preventDefault();
  else if (props.sendContext) {
    event.preventDefault();
    emit("sendContext");
  }
}
function paste(event: ClipboardEvent) {
  const files = Array.from(event.clipboardData?.files ?? []);
  if (!files.length) return;
  event.preventDefault();
  if (props.canAttach) for (const file of files) void aui.composer.addAttachment(file).catch(() => {});
}
useAuiEvent("composer.attachmentAddError", ({ reason, message }) =>
  emit("attachmentError", reason === "not-accepted" ? "不支持该参考文件类型。" : message));

async function resize() {
  await nextTick();
  const field = input();
  if (!field || !props.active) return;
  field.style.height = "auto";
  field.style.height = `${field.scrollHeight}px`;
}
useAuiEvent("composer.textChange", resize);
let observer: ResizeObserver | undefined;
onMounted(() => {
  let width = 0;
  observer = new ResizeObserver(([entry]) => {
    if (entry.contentRect.width === width) return;
    width = entry.contentRect.width;
    void resize();
  });
  if (root.value) observer.observe(root.value);
});
onBeforeUnmount(() => observer?.disconnect());
watch(() => props.active, active => { if (active) void resize(); });
defineExpose({ focus, focusStop, dismissCommands: () => commandInput.value?.dismiss() });
</script>

<template>
  <div ref="root" class="bg-background flex min-h-0 min-w-0 flex-1 text-foreground">
    <div class="flex min-h-0 min-w-0 flex-1 flex-col">
      <ThreadPrimitiveViewport ref="viewport"
        class="relative flex min-h-0 flex-1 flex-col overflow-x-auto overflow-y-scroll"
        :auto-scroll="active" role="log" aria-label="编辑对话记录" aria-live="polite"
        aria-relevant="additions text" tabindex="0"
      >
        <div class="mx-auto flex w-full max-w-2xl flex-1 flex-col px-4 pt-12">
          <AuiIf :condition="(s) => s.thread.isLoading">
            <p role="status" class="text-muted-foreground text-sm">正在读取会话…</p>
          </AuiIf>
          <AuiIf :condition="(s) => s.thread.isEmpty">
            <div
              class="flex flex-1 flex-col items-center justify-center gap-6 pb-24"
            >
              <h2 class="text-2xl font-semibold">{{ creating ? "想创建什么样的原型？" : "想如何修改这个原型？" }}</h2>
              <div
                class="flex flex-wrap items-center justify-center gap-2 px-4"
              >
                <ThreadPrimitiveSuggestions>
                  <SuggestionPrimitiveTrigger
                    :disabled="blocked" @click="focus"
                    class="text-foreground hover:bg-muted border-border/60 flex h-auto flex-col items-start gap-0.5 rounded-2xl border px-3.5 py-2 text-sm transition-colors"
                  >
                    <span class="font-medium"
                      ><SuggestionPrimitiveTitle
                    /></span>
                    <span class="text-muted-foreground text-xs">
                      <SuggestionPrimitiveDescription />
                    </span>
                  </SuggestionPrimitiveTrigger>
                </ThreadPrimitiveSuggestions>
              </div>
            </div>
          </AuiIf>
          <ol class="mb-4 flex min-w-0 flex-col gap-y-6 empty:hidden" role="list">
            <ThreadPrimitiveMessages>
              <Message />
            </ThreadPrimitiveMessages>
          </ol>
          <AuiIf :condition="(s) => !s.thread.isEmpty">
            <ThreadPrimitiveScrollToBottom behavior="smooth"
              class="border-border/60 bg-background sticky bottom-2 z-10 mx-auto rounded-full border p-2 shadow-sm transition-[opacity,visibility] disabled:invisible disabled:opacity-0"
              aria-label="回到最新输出" title="回到最新输出" @click="viewport?.$el.focus({ preventScroll: true })"
            >
              <ArrowDownIcon class="size-4" aria-hidden="true" />
            </ThreadPrimitiveScrollToBottom>
          </AuiIf>
        </div>
      </ThreadPrimitiveViewport>
      <div class="mx-auto w-full max-w-2xl shrink-0 px-4 pb-4">
        <ComposerPrimitiveAttachmentDropzone ref="composerCard"
          data-aui-composer
          class="border-border/60 focus-within:border-border data-[dragging=true]:border-primary data-[dragging=true]:bg-primary/5 flex w-full flex-col gap-2 rounded-2xl border p-2.5 shadow-[0_4px_16px_-8px_rgba(0,0,0,0.08),0_1px_2px_rgba(0,0,0,0.04)] transition-[border-color,box-shadow] focus-within:shadow-[0_6px_24px_-8px_rgba(0,0,0,0.12),0_1px_2px_rgba(0,0,0,0.05)]"
        >
          <div class="flex max-h-32 flex-wrap gap-2 overflow-auto empty:hidden">
            <ComposerPrimitiveAttachments>
              <ReferenceAttachment :disabled="!canAttach" @remove="emit('remove', $event)" />
            </ComposerPrimitiveAttachments>
          </div>
          <slot name="context" />
          <ComposerCommandInput
            ref="commandInput" :anchor="composerCard?.$el" :commands="commands" :enabled="commandsEnabled && !inputDisabled" :scope="commandScope"
            @open-change="commandsOpen = $event" @execute="(name, draft, remaining) => emit('command', name, draft, remaining)"
            class="caret-primary placeholder:text-muted-foreground/80 max-h-32 min-h-10 w-full resize-none bg-transparent px-2.5 py-1 text-base outline-none"
            :placeholder="placeholder" rows="1" data-aui-input
            aria-label="描述原型修改要求"
            :aria-invalid="!!error" :aria-describedby="error ? id + '-error' : notice ? id + '-notice' : undefined"
            @paste="paste" @keydown="blockSend" @compositionstart="emit('composition', true)"
            @compositionend="emit('composition', false)"
          />
          <div class="flex items-center justify-between">
            <div class="flex min-w-0 items-center gap-1">
              <AuiIf :condition="(s) => s.thread.capabilities.attachments">
                <ComposerPrimitiveAddAttachment
                  class="text-muted-foreground hover:text-foreground flex size-7 items-center justify-center rounded-full transition-colors disabled:opacity-50"
                  aria-label="添加参考文件" title="添加参考文件" :disabled="!canAttach"
                >
                  <PaperclipIcon class="size-4" />
                </ComposerPrimitiveAddAttachment>
              </AuiIf>
              <slot name="composer-extra" />
            </div>
            <div class="flex items-center gap-1.5">
              <slot name="actions" />
              <AuiIf :condition="(s) => !s.thread.isRunning">
                <button v-if="sendContext" type="button"
                  class="bg-primary text-primary-foreground flex size-7 items-center justify-center rounded-full disabled:opacity-50"
                  aria-label="发送给 AI" title="发送给 AI" data-edit-send
                  :disabled="!canSend || commandsOpen" :aria-busy="busy" @click="emit('sendContext')">
                  <ArrowUpIcon class="size-4.5" />
                </button>
                <ComposerPrimitiveSend
                  v-else
                  class="bg-primary text-primary-foreground flex size-7 items-center justify-center rounded-full transition-opacity disabled:opacity-50"
                  aria-label="发送给 AI" title="发送给 AI" data-edit-send
                  :disabled="!canSend || commandsOpen" :aria-busy="busy"
                >
                  <ArrowUpIcon class="size-4.5" />
                </ComposerPrimitiveSend>
              </AuiIf>
              <AuiIf :condition="(s) => s.thread.isRunning">
                <ComposerPrimitiveCancel
                  class="bg-primary text-primary-foreground flex size-7 items-center justify-center rounded-full"
                  :aria-label="stopLabel" :title="stopLabel" :disabled="stopDisabled" data-edit-stop
                  @keydown.enter="event => { if (event.repeat) event.preventDefault(); }"
                >
                  <SquareIcon class="size-3.5 fill-current" />
                </ComposerPrimitiveCancel>
              </AuiIf>
            </div>
          </div>
        </ComposerPrimitiveAttachmentDropzone>
        <p v-if="error" :id="id + '-error'" role="alert" class="text-destructive mt-2 break-words text-sm">{{ error }}</p>
        <p v-if="notice" :id="id + '-notice'" role="status" class="text-muted-foreground mt-2 break-words text-xs">{{ notice }}</p>
        <slot name="status" />
      </div>
    </div>
  </div>
</template>
