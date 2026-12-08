<script setup>
import { computed, onBeforeUnmount, ref, watch } from "vue";

import { apiGet } from "@/api";

const props = defineProps({
  id: { type: String, default: "help-title-suggestions" },
  keyword: { type: String, default: "" },
});

const SEARCH_DELAY_MS = 250;
const MAX_SUGGESTIONS = 3;
const titles = ref([]);
let searchTimer = null;
let requestSequence = 0;

const suggestionText = computed(() => (
  titles.value.length
    ? `已有相似求助：${titles.value.map((title) => `“${title}”`).join("、")}`
    : ""
));

function normalizeTitles(data) {
  const seen = new Set();
  const normalized = [];
  for (const item of Array.isArray(data?.items) ? data.items : []) {
    const title = String(item?.title || "").trim();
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
    const data = await apiGet("/api/help/items/title-suggestions", { keyword });
    if (sequence === requestSequence) titles.value = normalizeTitles(data);
  } catch {
    if (sequence === requestSequence) titles.value = [];
  }
}

function queueSearch(value) {
  globalThis.clearTimeout(searchTimer);
  searchTimer = null;
  const sequence = ++requestSequence;
  const keyword = String(value || "").trim();
  titles.value = [];
  if (!keyword) return;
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
    class="mt-1.5 text-xs leading-[18px] text-slate-500 [overflow-wrap:anywhere]"
    data-help-title-suggestions
    role="status"
    aria-live="polite"
    aria-atomic="true"
  >
    {{ suggestionText }}
  </p>
</template>
