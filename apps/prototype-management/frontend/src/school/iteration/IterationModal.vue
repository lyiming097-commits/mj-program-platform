<script setup lang="ts">
import { attachmentTaskContains, attachmentTaskTab } from "../../ui/attachment-task-focus.js";
import { nextTick, onBeforeUnmount, onMounted, ref, useId } from "vue";
import { X } from "@lucide/vue";
import { PlatformDetailDrawer } from "@platform-ui";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
const props = defineProps<{
  title: string;
  busy?: boolean;
  dirty?: boolean;
  wide?: boolean;
  drawer?: boolean;
  suspended?: boolean;
  initialFocus?: () => HTMLElement | null;
  returnFocus?: HTMLElement;
}>();
const emit = defineEmits<{ close: [] }>();
const panel = ref<HTMLElement | null>(null),
  confirming = ref(false),
  id = useId();
let trigger: HTMLElement | null = null;
let discardAction: (() => void) | undefined;
const fields = () =>
  [
    ...(panel.value?.querySelectorAll<HTMLElement>(
      'button:not(:disabled),input:not(:disabled),textarea:not(:disabled),select:not(:disabled),[tabindex="0"]',
    ) || []),
  ].filter((el) => el.getClientRects().length && !el.closest("[inert]"));
function leave(action: () => void) {
  if (props.busy || props.suspended) return;
  if (!props.dirty) {
    action();
    return;
  }
  discardAction = action;
  confirming.value = true;
  nextTick(focusInitial);
}
function close() {
  if (props.busy || props.suspended) return;
  if (confirming.value) continueEditing();
  else leave(() => emit('close'));
}
function focusInitial() {
  const target = !confirming.value && props.initialFocus?.();
  (target || fields()[0] || panel.value)?.focus({ preventScroll: true });
}
function continueEditing() {
  confirming.value = false;
  discardAction = undefined;
  void nextTick(focusInitial);
}
function discard() {
  const action = discardAction;
  discardAction = undefined;
  confirming.value = false;
  action?.();
}
defineExpose({ leave });
function key(event: KeyboardEvent) {
  if (props.suspended || event.defaultPrevented || attachmentTaskTab(event, panel.value) || (event.key === "Escape" && (event.target as Element)?.closest?.('[data-testid="attachment-task-panel"]'))) return;
  if (event.key === "Escape") {
    if (props.initialFocus && (event.target as Element)?.closest?.('[role="combobox"][aria-expanded="true"]')) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    close();
  } else if (event.key === "Tab") {
    const f = fields(),
      first = f[0],
      last = f.at(-1);
    if (!first) {
      event.preventDefault();
      panel.value?.focus();
    } else if (
      !panel.value?.contains(document.activeElement) ||
      (event.shiftKey && document.activeElement === first) ||
      (!event.shiftKey && document.activeElement === last)
    ) {
      event.preventDefault();
      (event.shiftKey ? last : first)?.focus();
    }
    event.stopImmediatePropagation();
  }
}
function focus(event: FocusEvent) {
  if (
    !props.suspended &&
    event.target instanceof Node &&
    !panel.value?.contains(event.target) &&
    !attachmentTaskContains(panel.value, event.target)
  )
    fields()[0]?.focus();
}
onMounted(async () => {
  trigger =
    props.returnFocus || (document.activeElement instanceof HTMLElement
      ? document.activeElement
      : null);
  window.addEventListener("keydown", key, true);
  document.addEventListener("focusin", focus, true);
  await nextTick();
  focusInitial();
});
onBeforeUnmount(() => {
  window.removeEventListener("keydown", key, true);
  document.removeEventListener("focusin", focus, true);
  nextTick(() => {
    if (trigger?.isConnected && !trigger.closest("[inert]"))
      trigger.focus({ preventScroll: true });
  });
});
</script>
<template>
  <PlatformDetailDrawer
    v-if="drawer"
    open
    class="iteration-detail-root"
    :labelled-by="id"
    :suspended="suspended"
    :close-on-escape="false"
    :close-on-backdrop="!busy"
    @close="close"
    ><section
      ref="panel"
      :data-attachment-confirming="confirming ? 'true' : undefined"
      class="iteration-modal"
      :class="{
        'iteration-modal-wide': wide,
        'iteration-modal-drawer': drawer,
      }"
      :role="drawer ? undefined : 'dialog'"
      :aria-modal="drawer ? undefined : true"
      :aria-labelledby="id"
      tabindex="-1"
    >
      <template v-if="confirming"
        ><header><h2 :id="id">是否放弃修改</h2></header>
        <div class="iteration-modal-body">
          <p>尚未保存的内容和待上传文件将被丢弃。</p>
        </div>
        <footer>
          <button type="button" class="iw-button" @click="continueEditing">
            继续编辑</button
          ><button
            type="button"
            class="iw-button danger"
            @click="discard"
          >
            确认放弃
          </button>
        </footer></template
      ><template v-else
        ><header>
          <h2 :id="id">{{ title }}</h2>
          <button
            type="button"
            class="iw-icon"
            aria-label="关闭"
            :disabled="busy"
            @click="close"
          >
            <X :size="18" />
          </button>
        </header>
        <div class="iteration-modal-body"><slot /></div>
        <footer>
          <slot name="footer" :close="close"
            ><button
              type="button"
              class="iw-button"
              :disabled="busy"
              @click="close"
            >
              关闭
            </button></slot
          >
        </footer></template
      >
    </section></PlatformDetailDrawer
  ><Teleport v-else to="body"
    ><div
      class="iteration-modal-backdrop"
      v-backdrop-dismiss="close"
      :inert="suspended || undefined"
    >
      <section
        ref="panel"
      :data-attachment-confirming="confirming ? 'true' : undefined"
        class="iteration-modal"
        :class="{
          'iteration-modal-wide': wide,
          'iteration-modal-drawer': drawer,
        }"
        :role="drawer ? undefined : 'dialog'"
        :aria-modal="drawer ? undefined : true"
        :aria-labelledby="id"
        tabindex="-1"
      >
        <template v-if="confirming"
          ><header><h2 :id="id">是否放弃修改</h2></header>
          <div class="iteration-modal-body">
            <p>尚未保存的内容和待上传文件将被丢弃。</p>
          </div>
          <footer>
            <button type="button" class="iw-button" @click="continueEditing">
              继续编辑</button
            ><button
              type="button"
              class="iw-button danger"
                @click="discard"
            >
              确认放弃
            </button>
          </footer></template
        ><template v-else
          ><header>
            <h2 :id="id">{{ title }}</h2>
            <button
              type="button"
              class="iw-icon"
              aria-label="关闭"
              :disabled="busy"
              @click="close"
            >
              <X :size="18" />
            </button>
          </header>
          <div class="iteration-modal-body"><slot /></div>
          <footer>
            <slot name="footer" :close="close"
              ><button
                type="button"
                class="iw-button"
                :disabled="busy"
                @click="close"
              >
                关闭
              </button></slot
            >
          </footer></template
        >
      </section>
    </div></Teleport
  >
</template>
<style>
.iteration-modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: var(--mj-layer-dialog-menu, 180);
  background: rgb(15 23 42/0.38);
  display: grid;
  place-items: safe center;
  overflow: auto;
  padding: 24px;
}
.iteration-modal {
  display: flex;
  flex-direction: column;
  width: min(600px, var(--prototype-desktop-width));
  max-height: calc(100dvh - 48px);
  background: var(--mj-surface, #fff);
  border: 1px solid var(--mj-border, #e2e8f0);
  border-radius: 10px;
  box-shadow: 0 16px 48px #0f172a30;
  font: 13px/1.6 var(--mj-font, sans-serif);
  color: var(--mj-body, #334155);
}
.iteration-modal-wide {
  width: min(780px, var(--prototype-desktop-width));
}
.iteration-modal > header,
.iteration-modal > footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 14px 20px;
  flex-shrink: 0;
}
.iteration-modal > header {
  border-bottom: 1px solid var(--mj-border, #e2e8f0);
}
.iteration-modal h2 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
}
.iteration-modal > footer {
  justify-content: flex-end;
  border-top: 1px solid var(--mj-border, #e2e8f0);
}
.iteration-modal-body {
  overflow: auto;
  padding: 20px;
  min-height: 0;
}
.iteration-modal label {
  display: grid;
  gap: 6px;
}
.iteration-modal input:not([type="radio"]):not([type="checkbox"]),
.iteration-modal select,
.iteration-modal textarea {
  width: 100%;
  box-sizing: border-box;
  border: 1px solid var(--mj-border, #e2e8f0);
  border-radius: 6px;
  padding: 7px 10px;
  font: inherit;
  background: #fff;
  color: inherit;
}
.iteration-modal fieldset {
  padding: 0;
  border: 0;
  margin: 0;
}
.iteration-modal textarea {
  resize: vertical;
}
.iteration-modal input:focus-visible,
.iteration-modal select:focus-visible,
.iteration-modal textarea:focus-visible {
  outline: 2px solid #bfdbfe;
  border-color: #2563eb;
}
.iteration-modal .iw-error {
  color: var(--mj-danger, #dc2626);
  background: #fff1f2;
  padding: 10px;
  border-radius: 6px;
}
</style>

<style>
.iteration-detail-root {
  z-index: var(--mj-layer-dialog-menu, 180);
}
.iteration-detail-root > .platform-detail-drawer-panel {
  width: min(560px, calc(var(--prototype-desktop-width) - 48px));
  height: 100%;
  background: #fff;
}
.iteration-modal-drawer {
  width: 100%;
  height: 100%;
  max-height: 100%;
  border: 0;
  border-radius: 0;
  box-shadow: none;
}
.iteration-modal-drawer > footer {
  flex-wrap: wrap;
}
.iteration-modal-drawer .iteration-modal-body {
  flex: 1;
}
</style>
