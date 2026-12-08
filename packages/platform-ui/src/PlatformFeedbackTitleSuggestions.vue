<script setup>
import { computed, onBeforeUnmount, ref, watch } from "vue";

const props = defineProps({
  id: { type: String, default: "platform-feedback-title-suggestions" },
  keyword: { type: String, default: "" },
  request: { type: Function, required: true },
});

const SEARCH_DELAY_MS = 250;
const MAX_SUGGESTIONS = 3;
const titles = ref([]);
let searchTimer = null;
let requestSequence = 0;

const suggestionText = computed(() => (
  titles.value.length
    ? `已有相似提议：${titles.value.map((title) => `“${title}”`).join("、")}`
    : ""
));

function normalizeTitles(data) {
  const seen = new Set();
  const normalized = [];
  const items = Array.isArray(data)
    ? data
    : Array.isArray(data?.items)
    ? data.items
    : Array.isArray(data?.suggestions) ? data.suggestions : [];

  for (const item of items) {
    const title = String(typeof item === "string" ? item : item?.title || "").trim();
    const identity = title.toLocaleLowerCase();
    if (!title || seen.has(identity)) continue;
    seen.add(identity);
    normalized.push(title);
    if (normalized.length >= MAX_SUGGESTIONS) break;
  }
  return normalized;
}

async function searchTitles(keyword, sequence) {
  try {
    const data = await props.request("/api/feedback/items/title-suggestions", { keyword });
    if (sequence !== requestSequence) return;
    titles.value = normalizeTitles(data);
  } catch {
    if (sequence !== requestSequence) return;
    titles.value = [];
  }
}

function queueSearch(value) {
  globalThis.clearTimeout(searchTimer);
  searchTimer = null;
  const sequence = ++requestSequence;
  const keyword = String(value || "").trim();
  titles.value = [];
  if (!keyword) {
    return;
  }

  searchTimer = globalThis.setTimeout(() => {
    searchTimer = null;
    searchTitles(keyword, sequence);
  }, SEARCH_DELAY_MS);
}

watch(() => props.keyword, queueSearch, { immediate: true });

onBeforeUnmount(() => {
  requestSequence += 1;
  globalThis.clearTimeout(searchTimer);
});
</script>

<template>
  <p
    v-show="suggestionText"
    :id="id"
    class="platform-feedback-title-suggestions"
    data-feedback-title-suggestions
    role="status"
    aria-live="polite"
    aria-atomic="true"
  >
    {{ suggestionText }}
  </p>
</template>

<style scoped>
.platform-feedback-title-suggestions {
  margin: 6px 0 0;
  color: #64748b;
  font-size: 12px;
  line-height: 18px;
  overflow-wrap: anywhere;
}
</style>
