<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, onUpdated, ref, useId, watch } from "vue";
import { pickerContains } from "@platform-ui/picker-dom.js";
import { useProcurementToast } from "../../composables/useProcurementToast.js";

const props = defineProps({
  disabled: { type: Boolean, default: false },
  reason: { type: String, default: "" },
  label: { type: String, default: "" },
  region: { type: Boolean, default: false },
  as: { type: String, default: "" },
  explanationRole: { type: String, default: "button" },
  tabindex: { type: Number, default: 0 },
});

const emit = defineEmits(["blocked"]);
const root = ref(null);
const toast = useProcurementToast();
const inferredLabel = ref("");
const descriptionId = `procurement-disabled-${useId()}`;
const description = computed(() => String(props.reason || "").trim() || "当前操作暂不可用，请先完成前置步骤。");
let labelledControl, generatedLabel = "";

function restoreControlLabel() {
  if (labelledControl?.getAttribute("aria-label") === generatedLabel) labelledControl.removeAttribute("aria-label");
  labelledControl = undefined;
  generatedLabel = "";
}

function preserveFieldLabel(control, fieldLabel) {
  // A focusable explanation inside a native <label> must not become part of the input's name.
  if (labelledControl !== control || !props.disabled || !fieldLabel) restoreControlLabel();
  if (!props.disabled || !fieldLabel || !control?.matches("input, select, textarea")) return;
  if (control.hasAttribute("aria-label") && control !== labelledControl) return;
  if (control === labelledControl && control.getAttribute("aria-label") !== generatedLabel) {
    labelledControl = undefined;
    generatedLabel = "";
    return;
  }
  control.setAttribute("aria-label", fieldLabel);
  labelledControl = control;
  generatedLabel = fieldLabel;
}

function readLabel() {
  const control = root.value?.querySelector("button, input, select, textarea, [role=combobox]");
  const field = root.value?.closest("label");
  const fieldLabel = field?.querySelector(":scope > span:not(.pm-disabled-hint):not(.pm-required):not(.pm-validation-required)")?.textContent?.replace(/\*/g, '').trim()
    || [...(field?.childNodes || [])].find(node => node.nodeType === Node.TEXT_NODE && node.textContent.trim())?.textContent?.trim();
  preserveFieldLabel(control, fieldLabel);
  if (props.label) return;
  inferredLabel.value = control?.getAttribute("aria-label") || control?.textContent?.trim() || control?.getAttribute("title") || fieldLabel || "当前操作";
}

function layer(element) {
  let value = 0;
  for (let node = element; node; node = node.parentElement) {
    value = Math.max(value, Number.parseInt(getComputedStyle(node).zIndex, 10) || 0);
  }
  return value;
}

function ownsInteraction() {
  if (!root.value || root.value.closest('[inert]')) return false;
  const dialogs = [...document.querySelectorAll('[aria-modal="true"]')]
    .filter(dialog => dialog.getClientRects().length)
    .reverse()
    .sort((a, b) => layer(b) - layer(a));
  return !dialogs.length || pickerContains(dialogs[0], root.value);
}

function blocked(event) {
  if (!props.disabled) return;
  if (event.type === "keydown" && (event.target !== root.value || event.repeat || !["Enter", " "].includes(event.key))) return;
  event.preventDefault();
  event.stopPropagation();
  if (!ownsInteraction()) return;
  toast.warning(description.value, { duration: 4200 });
  emit("blocked", { reason: description.value, label: props.label || inferredLabel.value });
}

// Keep keyboard focus on the explanation when a focused operation becomes disabled.
watch(() => props.disabled, async disabled => {
  const focused = document.activeElement;
  const inside = root.value?.contains(focused);
  await nextTick();
  if (disabled && inside && ownsInteraction()) root.value?.focus();
  else if (!disabled && focused === root.value) {
    root.value?.querySelector('button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex="0"]')?.focus();
  }
}, { flush: "pre" });
onMounted(readLabel);
onUpdated(readLabel);
onBeforeUnmount(restoreControlLabel);
</script>

<template>
  <component
    :is="as || (region ? 'div' : 'span')"
    ref="root"
    class="pm-disabled-hint"
    :class="{ 'is-disabled': disabled, 'pm-disabled-region': region, 'pm-disabled-host': Boolean(as) }"
    :role="disabled ? explanationRole : undefined"
    :tabindex="disabled ? tabindex : undefined"
    :aria-label="disabled ? `${label || inferredLabel}：不可操作说明` : undefined"
    :aria-describedby="disabled ? descriptionId : undefined"
    :title="disabled ? description : undefined"
    @click.capture="blocked"
    @keydown.capture="blocked"
  >
    <component :is="region ? 'div' : 'span'" class="pm-disabled-hint-content" :inert="disabled && region ? true : undefined"><slot /></component>
    <span v-if="disabled" :id="descriptionId" class="pm-sr-only pm-disabled-hint-description">{{ description }}</span>
  </component>
</template>

<style>
.pm-disabled-hint:not(.pm-disabled-host), .pm-disabled-hint-content { display: contents; }
.pm-disabled-hint.is-disabled {
  position: relative;
  min-width: 0;
  border-radius: 6px;
  cursor: not-allowed;
}
.pm-disabled-hint.is-disabled:not(.pm-disabled-host) {
  display: inline-flex;
  align-items: center;
  vertical-align: middle;
}
.pm-disabled-hint.is-disabled > .pm-disabled-hint-content, .pm-disabled-hint.is-disabled > .pm-disabled-hint-content > * { pointer-events: none; }
.pm-disabled-hint.is-disabled:focus-visible {
  outline: 2px solid var(--mj-focus-border, #60a5fa);
  outline-offset: 2px;
}
.pm-disabled-region.is-disabled:not(.pm-disabled-host) { display: block; width: 100%; }
.pm-disabled-hint-description { top: 0; left: 0; }
.pm-disabled-hint.is-disabled:has(> .pm-disabled-hint-content > button) { min-width: min-content; }
.pm-disabled-hint.is-disabled:has(> .pm-disabled-hint-content > [role="menuitem"]) { display: flex; width: 100%; }
.pm-disabled-hint.is-disabled > .pm-disabled-hint-content > :is(input:not([type="checkbox"]):not([type="radio"]):not(.pm-sr-only), select, textarea, .platform-search-select, .pm-metric, .pm-timeline-node) { width: 100%; }
</style>
