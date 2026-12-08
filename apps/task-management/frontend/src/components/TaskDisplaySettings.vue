<script setup>
import { nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { X } from "@lucide/vue";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";

const props = defineProps({
  open: Boolean,
  id: { type: String, default: "" },
  viewName: { type: String, default: "" },
  scopeLabel: { type: String, default: "" },
  footerHint: { type: String, default: "自动保存，仅对自己生效" },
  returnFocus: { type: Object, default: null },
  sections: { type: Array, default: () => [] },
  busy: Boolean,
  covered: Boolean,
});
const emit = defineEmits(["close"]);
const dialog = ref(null);
const content = ref(null);
const activeSection = ref("");
const titleId = `task-display-settings-${useId()}`;
let disposed = false;

const sectionId = id => `${titleId}-${id}`;
function close() { if (!props.busy && !props.covered) emit("close"); }
function syncSection() {
  if (!content.value) return;
  const viewport = content.value;
  const top = viewport.getBoundingClientRect().top + parseFloat(getComputedStyle(viewport).scrollPaddingTop);
  const sections = [...viewport.querySelectorAll('[data-settings-section]')];
  const current = sections.filter(section => section.getBoundingClientRect().top <= top + 1).at(-1);
  const atBottom = viewport.scrollHeight > viewport.clientHeight + 1
    && viewport.scrollTop + viewport.clientHeight >= viewport.scrollHeight - 1;
  activeSection.value = (atBottom ? sections.at(-1) : current || sections[0])?.dataset.settingsSection || "";
}
function locateSection(id) {
  const target = document.getElementById(sectionId(id));
  if (!target || !content.value) return;
  activeSection.value = id;
  const viewport = content.value;
  const top = viewport.scrollTop + target.getBoundingClientRect().top - viewport.getBoundingClientRect().top
    - parseFloat(getComputedStyle(viewport).scrollPaddingTop);
  viewport.scrollTo({ top, behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth' });
  target.focus({ preventScroll: true });
}
function handleKeydown(event) {
  if (!props.open || props.covered) return;
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    close();
    return;
  }
  if (event.key !== "Tab" || !dialog.value) return;
  const controls = [...dialog.value.querySelectorAll('button, input, select, textarea, a[href], [tabindex="0"]')]
    .filter(element => !element.matches(":disabled") && element.getClientRects().length);
  const active = document.activeElement;
  if (!controls.length) {
    event.preventDefault();
    dialog.value.focus();
  } else if (event.shiftKey && (active === dialog.value || active === controls[0] || !dialog.value.contains(active))) {
    event.preventDefault();
    controls.at(-1).focus();
  } else if (!event.shiftKey && (active === dialog.value || active === controls.at(-1) || !dialog.value.contains(active))) {
    event.preventDefault();
    controls[0].focus();
  }
}
watch(() => props.open, async (open, previouslyOpen) => {
  await nextTick();
  if (disposed || open !== props.open) return;
  if (open) {
    activeSection.value = props.sections[0]?.id || "";
    window.addEventListener('keydown', handleKeydown, true);
    dialog.value?.focus({ preventScroll: true });
  } else {
    window.removeEventListener('keydown', handleKeydown, true);
    if (previouslyOpen && props.returnFocus?.isConnected) props.returnFocus.focus({ preventScroll: true });
  }
}, { immediate: true });
onBeforeUnmount(() => { disposed = true; window.removeEventListener('keydown', handleKeydown, true); });
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="task-display-settings-backdrop" :inert="covered" :aria-hidden="covered ? 'true' : undefined"
      v-backdrop-dismiss="close" @keydown.stop>
      <section :id="id" ref="dialog" class="task-display-settings-panel" role="dialog" tabindex="-1"
        :aria-modal="covered ? undefined : 'true'" :aria-labelledby="titleId" :aria-busy="busy"
        data-ai-surface="task.mindmap.display-settings">
        <header>
          <div>
            <h2 :id="titleId">设置</h2>
            <p class="task-display-settings-scope">{{ scopeLabel || `${viewName} · 仅当前视图` }}</p>
          </div>
          <button type="button" class="task-display-settings-close" aria-label="关闭设置" :disabled="busy" @click="close"><X :size="18" aria-hidden="true" /></button>
        </header>
        <div class="task-display-settings-body">
          <nav class="task-display-settings-nav" aria-label="设置分区">
            <a v-for="section in sections" :key="section.id" :href="`#${sectionId(section.id)}`"
              :aria-current="activeSection === section.id ? 'location' : undefined"
              @click.prevent="locateSection(section.id)">{{ section.label }}</a>
          </nav>
          <div ref="content" class="task-display-settings-content" @scroll.passive="syncSection">
            <section v-for="section in sections" :id="sectionId(section.id)" :key="section.id"
              class="task-display-settings-section" :data-settings-section="section.id" tabindex="-1"
              :aria-labelledby="`${sectionId(section.id)}-title`">
              <h3 :id="`${sectionId(section.id)}-title`">{{ section.label }}</h3>
              <slot :name="section.id" />
            </section>
          </div>
        </div>
        <footer>
          <span role="status">{{ busy ? '正在保存…' : footerHint }}</span>
          <button type="button" class="task-display-settings-done" :disabled="busy" @click="close">完成</button>
        </footer>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.task-display-settings-backdrop {
  --display-settings-width: 960px;
  --display-settings-height: 720px;
  --display-settings-nav-width: 168px;
  --display-settings-gap: 16px;
  --display-settings-content-gap: 24px;
  position: fixed; inset: 0; z-index: 170; display: flex; align-items: center; justify-content: center;
  padding: var(--display-settings-gap); background: rgb(15 23 42 / 40%);
  color: var(--task-text, #0f172a); font: inherit;
}
.task-display-settings-panel { display: flex; flex-direction: column; width: min(var(--display-settings-width), 100%); height: min(var(--display-settings-height), 100%); min-height: 0; overflow: hidden; border: 1px solid var(--task-border, #e2e8f0); border-radius: 12px; background: var(--task-surface, #fff); box-shadow: 0 20px 40px rgb(15 23 42 / 16%); outline: none; }
header, footer { display: flex; flex: none; align-items: center; justify-content: space-between; gap: var(--display-settings-gap); padding: 12px var(--display-settings-gap); }
header { border-bottom: 1px solid var(--task-border, #e2e8f0); }
h2 { margin: 0; font-size: 16px; font-weight: 600; }
.task-display-settings-scope { margin: 4px 0 0; color: var(--task-muted, #64748b); font-size: 12px; overflow-wrap: anywhere; }
.task-display-settings-body { display: flex; flex: 1; min-height: 0; }
.task-display-settings-nav { display: flex; flex: 0 0 var(--display-settings-nav-width); flex-direction: column; gap: 4px; overflow-y: auto; padding: var(--display-settings-gap) 10px; border-right: 1px solid var(--task-border, #e2e8f0); background: var(--task-surface-soft, #f8fafc); }
.task-display-settings-nav a { display: block; padding: 10px 12px; border-radius: 6px; color: var(--task-body, #475569); text-decoration: none; font-size: 13px; line-height: 20px; }
.task-display-settings-nav a:hover, .task-display-settings-nav a[aria-current] { background: var(--task-primary-soft, #eff6ff); color: var(--task-primary, #2563eb); }
.task-display-settings-nav a[aria-current] { font-weight: 600; }
.task-display-settings-content { flex: 1; min-width: 0; min-height: 0; overflow-y: auto; overscroll-behavior: contain; padding: var(--display-settings-content-gap); scroll-padding-top: var(--display-settings-content-gap); }
.task-display-settings-section { outline: none; }
.task-display-settings-section + .task-display-settings-section { margin-top: var(--display-settings-content-gap); padding-top: var(--display-settings-content-gap); border-top: 1px solid var(--task-border, #e2e8f0); }
h3 { margin: 0 0 12px; font-size: 14px; font-weight: 600; line-height: 22px; }
footer { border-top: 1px solid var(--task-border, #e2e8f0); color: var(--task-muted, #64748b); font-size: 12px; }
.task-display-settings-close { display: inline-flex; align-items: center; justify-content: center; width: 32px; height: 32px; border: 0; border-radius: 8px; background: transparent; color: var(--task-muted, #64748b); cursor: pointer; }
.task-display-settings-close:hover { background: var(--task-primary-soft, #eff6ff); color: var(--task-primary, #2563eb); }
.task-display-settings-done { height: 34px; border: 1px solid var(--task-primary, #2563eb); border-radius: 8px; background: var(--task-primary, #2563eb); color: #fff; padding: 0 18px; font: inherit; cursor: pointer; }
.task-display-settings-done:hover { background: var(--task-primary-hover, #1d4ed8); }
button:disabled { opacity: .45; cursor: default; }
button:focus-visible, a:focus-visible { outline: 2px solid var(--task-primary, #2563eb); outline-offset: 2px; }
</style>
