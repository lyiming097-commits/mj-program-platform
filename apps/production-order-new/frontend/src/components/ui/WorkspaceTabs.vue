<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";

const props = defineProps({
  modelValue: { type: [String, Number], required: true },
  tabs: { type: Array, default: () => [] },
  ariaLabel: { type: String, required: true },
  urlKey: { type: String, default: "" },
  urlDefault: { type: [String, Number], default: null },
  syncUrl: { type: Boolean, default: true },
  inline: { type: Boolean, default: false },
  variant: { type: String, default: "primary" },
});

const emit = defineEmits(["update:modelValue"]);
const tablistRef = ref(null);
const tabRefs = new Map();
const ready = ref(false);

const resolvedUrlKey = computed(() => {
  const explicit = String(props.urlKey || "").trim();
  if (explicit) return explicit.replace(/[^a-zA-Z0-9_-]/g, "-").toLowerCase();
  const slug = String(props.ariaLabel || "")
    .trim()
    .toLocaleLowerCase("zh-CN")
    .replace(/[^\p{L}\p{N}]+/gu, "-")
    .replace(/^-+|-+$/g, "");
  return slug ? `tab-${slug}` : "tab";
});

const enabledTabs = computed(() => props.tabs.filter((tab) => !tab.disabled));
const selectedTab = computed(() => props.tabs.find((tab) => String(tab.id) === String(props.modelValue)) || enabledTabs.value[0]);
const defaultUrlValue = computed(() => (
  props.urlDefault === null || props.urlDefault === undefined
    ? enabledTabs.value[0]?.id
    : props.urlDefault
));

function setTabRef(id, element) {
  const key = String(id);
  if (element) tabRefs.set(key, element);
  else tabRefs.delete(key);
}

function validUrlValue() {
  if (!props.syncUrl || typeof window === "undefined") return null;
  const value = new URLSearchParams(window.location.search).get(resolvedUrlKey.value);
  return value && enabledTabs.value.some((tab) => String(tab.id) === value) ? value : null;
}

function hasUrlValue() {
  if (!props.syncUrl || typeof window === "undefined") return false;
  return new URLSearchParams(window.location.search).has(resolvedUrlKey.value);
}

function syncUrl(value) {
  if (!props.syncUrl || !ready.value || typeof window === "undefined") return;
  const url = new URL(window.location.href);
  const normalized = String(value ?? "");
  const defaultId = defaultUrlValue.value;
  if (!normalized || String(defaultId ?? "") === normalized) url.searchParams.delete(resolvedUrlKey.value);
  else url.searchParams.set(resolvedUrlKey.value, normalized);
  const next = `${url.pathname}${url.search}${url.hash}`;
  const current = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  if (next !== current) window.history.replaceState(null, "", next);
}

function restoreFromUrl() {
  const value = validUrlValue();
  if (value !== null) {
    if (String(props.modelValue) !== value) emit("update:modelValue", value);
    return;
  }
  // Preserve the component's declared default when the URL omits this state;
  // an explicitly invalid value, however, must resolve to a shareable tab.
  if (!hasUrlValue()) return;
  const fallback = enabledTabs.value[0];
  if (fallback) {
    if (String(props.modelValue) !== String(fallback.id)) emit("update:modelValue", fallback.id);
    syncUrl(fallback.id);
  }
}

function focusTab(tab) {
  if (!tab) return;
  nextTick(() => {
    const element = tabRefs.get(String(tab.id));
    const tablist = tablistRef.value;
    if (!element || !tablist) return;
    element.focus({ preventScroll: true });
    const tablistRect = tablist.getBoundingClientRect();
    const elementRect = element.getBoundingClientRect();
    if (elementRect.left < tablistRect.left) {
      tablist.scrollLeft -= tablistRect.left - elementRect.left + 8;
    } else if (elementRect.right > tablistRect.right) {
      tablist.scrollLeft += elementRect.right - tablistRect.right + 8;
    }
  });
}

function selectTab(tab, { focus = false } = {}) {
  if (!tab || tab.disabled) return;
  emit("update:modelValue", tab.id);
  syncUrl(tab.id);
  if (focus) focusTab(tab);
}

function handleKeydown(event, currentTab) {
  const direction = ["ArrowRight", "ArrowDown"].includes(event.key)
    ? 1
    : ["ArrowLeft", "ArrowUp"].includes(event.key)
      ? -1
      : 0;
  if (!enabledTabs.value.length) return;
  let targetIndex = -1;
  if (event.key === "Home") targetIndex = 0;
  else if (event.key === "End") targetIndex = enabledTabs.value.length - 1;
  else if (direction) {
    const currentIndex = enabledTabs.value.findIndex((tab) => String(tab.id) === String(currentTab.id));
    const safeIndex = currentIndex >= 0 ? currentIndex : 0;
    targetIndex = (safeIndex + direction + enabledTabs.value.length) % enabledTabs.value.length;
  }
  if (targetIndex < 0) return;
  event.preventDefault();
  selectTab(enabledTabs.value[targetIndex], { focus: true });
}

watch(() => props.modelValue, (value) => syncUrl(value));
watch(() => props.tabs, restoreFromUrl, { deep: true });

onMounted(() => {
  ready.value = true;
  restoreFromUrl();
  window.addEventListener("popstate", restoreFromUrl);
  window.addEventListener("hashchange", restoreFromUrl);
});

onBeforeUnmount(() => {
  window.removeEventListener("popstate", restoreFromUrl);
  window.removeEventListener("hashchange", restoreFromUrl);
  tabRefs.clear();
});
</script>

<template>
  <!--
    The host is rendered by the workspace shell in the same patch as the
    page.  Deferring target resolution until that shell is mounted prevents
    Vue from trying to insert/remove the teleported tab rail against a target
    that is not yet attached to document.body during the first render.
  -->
  <Teleport to="#production-order-tabs-host" defer :disabled="inline">
    <nav
      ref="tablistRef"
      class="production-order-workspace-tabs"
      :class="{ 'is-secondary': variant === 'secondary' }"
      role="tablist"
      aria-orientation="horizontal"
      :aria-label="ariaLabel"
      :data-tab-scope="resolvedUrlKey"
    >
      <button
        v-for="tab in tabs"
        :key="tab.id"
        :ref="(element) => setTabRef(tab.id, element)"
        type="button"
        role="tab"
        :aria-selected="String(modelValue) === String(tab.id)"
        :aria-disabled="tab.disabled || undefined"
        :aria-label="tab.label"
        :aria-controls="tab.controls || undefined"
        :tabindex="String(modelValue) === String(tab.id) ? 0 : -1"
        :disabled="tab.disabled"
        :data-tab-id="String(tab.id)"
        data-ai-action="production-order.workspace-tab.select"
        :class="{ active: String(modelValue) === String(tab.id) }"
        @click="selectTab(tab)"
        @keydown="handleKeydown($event, tab)"
      >
        <span>{{ tab.label }}</span>
        <strong v-if="tab.count !== undefined && tab.count !== null">{{ tab.count }}</strong>
      </button>
      <span class="sr-only" aria-live="polite">当前选中：{{ selectedTab?.label || "" }}</span>
    </nav>
  </Teleport>
</template>
