<script setup lang="ts">
import { ComposerPrimitiveInput } from '@assistant-ui/vue';
import { PopoverContent, PopoverPortal, PopoverRoot } from 'reka-ui';
import { computed, nextTick, ref, useId, watch } from 'vue';

defineOptions({ inheritAttrs: false });
type Command = { name: string; label: string; unavailable?: string };
const props = defineProps<{ anchor?: HTMLElement; commands: Command[]; enabled: boolean; scope: string }>();
const emit = defineEmits<{ execute: [name: string, draft: string, remaining: string]; 'open-change': [open: boolean] }>();
const composer = ref<InstanceType<typeof ComposerPrimitiveInput>>();
const trigger = ref<{ start: number; query: string }>();
const index = ref(0);
const id = useId();
let composing = false;

const matches = computed(() => {
  const query = trigger.value?.query;
  return query === undefined ? [] : props.commands.filter(command => command.name.includes(query) || command.label.includes(query));
});
const open = computed(() => props.enabled && matches.value.length > 0);
const optionId = (name: string) => `${id}-${name}`;
const selected = computed(() => matches.value[index.value]);
const activeOptionId = computed(() => open.value && selected.value ? optionId(selected.value.name) : undefined);

function dismiss() {
  const wasOpen = open.value;
  trigger.value = undefined;
  return wasOpen;
}

function commandRange(input: HTMLTextAreaElement) {
  const { value, selectionStart: caret, selectionEnd } = input;
  if (caret !== selectionEnd) return;
  const lineStart = caret ? value.lastIndexOf('\n', caret - 1) + 1 : 0;
  const nextLine = value.indexOf('\n', caret);
  const end = nextLine < 0 ? value.length : nextLine;
  const line = value.slice(lineStart, end).trimStart();
  const start = end - line.length;
  if (caret <= start || !/^\/[\p{L}\p{N}_-]*$/u.test(line)) return;
  return { start, end, query: line.slice(1).toLowerCase() };
}

function update(input: HTMLTextAreaElement, canOpen = false) {
  const range = props.enabled ? commandRange(input) : undefined;
  if (!range || !(trigger.value?.start === range.start || canOpen && !range.query)) {
    dismiss();
    return;
  }
  trigger.value = range;
}

function inputChanged(event: Event) {
  const input = event as InputEvent;
  if (composing || input.isComposing) return;
  if (input.inputType === 'insertFromPaste' || input.inputType === 'insertFromDrop') { dismiss(); return; }
  update(event.target as HTMLTextAreaElement, input.inputType === 'insertText' && input.data === '/');
}

function movedCaret(event: Event) {
  if (trigger.value && !composing) update(event.target as HTMLTextAreaElement);
}

function execute(command?: Command) {
  const input = composer.value?.$el as HTMLTextAreaElement | undefined;
  if (!open.value || !input || composing || !command || command.unavailable) return;
  const range = commandRange(input);
  const current = trigger.value;
  if (!range || !current || range.start !== current.start || range.query !== current.query) { dismiss(); return; }
  const draft = input.value;
  dismiss();
  emit('execute', command.name, draft, draft.slice(0, range.start) + draft.slice(range.end));
}

function keydown(event: KeyboardEvent) {
  if (composing || event.isComposing || event.keyCode === 229 || !trigger.value) return;
  if (event.key === 'Tab') { dismiss(); return; }
  if (!open.value || event.shiftKey || event.altKey || event.ctrlKey || event.metaKey) return;
  const last = matches.value.length - 1;
  switch (event.key) {
    case 'ArrowDown': index.value = index.value === last ? 0 : index.value + 1; break;
    case 'ArrowUp': index.value = index.value === 0 ? last : index.value - 1; break;
    case 'Home': index.value = 0; break;
    case 'End': index.value = last; break;
    case 'Enter': if (!event.repeat) execute(selected.value); break;
    case 'Escape': dismiss(); break;
    default: return;
  }
  event.preventDefault();
  event.stopPropagation();
}

watch(() => trigger.value?.query, () => { index.value = 0; }, { flush: 'sync' });
watch(activeOptionId, option => {
  if (option) void nextTick(() => document.getElementById(option)?.scrollIntoView({ block: 'nearest' }));
});
watch(open, value => emit('open-change', value), { flush: 'sync' });
watch([() => props.enabled, () => props.scope], () => { composing = false; dismiss(); }, { flush: 'sync' });
defineExpose({ dismiss });
</script>

<template>
  <PopoverRoot :open="open" @update:open="value => { if (!value) dismiss(); }">
    <ComposerPrimitiveInput
      ref="composer" v-bind="$attrs" :data-composer-popup="open ? '' : undefined"
      :aria-autocomplete="enabled ? 'list' : undefined" :aria-controls="open ? id : undefined"
      :aria-activedescendant="activeOptionId"
      @input="inputChanged" @click="movedCaret" @select="movedCaret" @keydown.capture="keydown"
      @keyup.left="movedCaret" @keyup.right="movedCaret"
      @compositionstart="composing = true" @compositionend="event => { composing = false; movedCaret(event); }"
    />
    <PopoverPortal>
      <PopoverContent as-child :reference="anchor" side="top" align="start" :side-offset="6" :collision-padding="8" hide-when-detached
        data-composer-popup
        @open-auto-focus.prevent @close-auto-focus.prevent @escape-key-down.prevent="dismiss"
        @interact-outside="event => { if (event.detail.originalEvent.target === composer?.$el) event.preventDefault(); }">
        <div :id="id" class="assistant-ui-surface slash-menu rounded-2xl" role="listbox" aria-label="Codex 命令">
          <button v-for="(command, number) in matches" :id="optionId(command.name)" :key="command.name"
            type="button" role="option" tabindex="-1" :aria-selected="index === number" :aria-disabled="!!command.unavailable"
            @pointerdown.prevent @pointermove="index = number" @click="execute(command)">
            <kbd>/{{ command.name }}</kbd><span>{{ command.label }}</span>
            <small v-if="command.unavailable">{{ command.unavailable }}</small>
          </button>
        </div>
      </PopoverContent>
    </PopoverPortal>
  </PopoverRoot>
</template>

<style scoped>
.slash-menu {
  z-index: var(--mj-layer-dialog-menu, 180);
  width: var(--reka-popover-trigger-width);
  max-width: var(--reka-popover-content-available-width);
  max-height: min(20rem, var(--reka-popover-content-available-height));
  overflow: auto;
  overscroll-behavior: contain;
  padding: 4px;
  border: 1px solid var(--mj-border);
  background: var(--mj-surface, white);
  color: var(--mj-text);
  box-shadow: var(--mj-shadow-popover, 0 6px 20px rgb(15 23 42 / 12%));
}
.slash-menu button {
  display: grid;
  grid-template-columns: 5em minmax(0, 1fr);
  width: 100%;
  min-height: 32px;
  gap: 2px 12px;
  align-items: baseline;
  padding: 6px 8px;
  border-radius: var(--mj-control-radius, 6px);
  text-align: start;
  font-size: var(--mj-body-size, 13px);
}
.slash-menu button[aria-selected="true"] { background: var(--mj-primary-soft, #eff6ff); }
.slash-menu kbd { font: inherit; color: var(--mj-primary, #2563eb); }
.slash-menu small { grid-column: 1 / -1; color: var(--mj-muted); font-size: var(--mj-caption-size, 12px); }
.slash-menu button[aria-disabled="true"] { color: var(--mj-muted); }
</style>
