<script setup>
import { computed } from "vue";
import { formatDateTime } from "@/utils/formatters";
const props = defineProps({ changes: { type: Object, default: null }, entries: { type: Array, default: null }, author: { type: String, default: "" } });
const records = computed(() => props.entries || (props.changes?.fields?.length ? [{ key: "single", changes: props.changes }] : []));
</script>
<template>
  <details v-if="records.length" class="mt-2 text-xs text-slate-600" :aria-label="author ? `${author}的修改内容` : undefined">
    <summary class="cursor-pointer">查看修改内容</summary>
    <ul class="mt-2 space-y-3">
      <li v-for="record in records" :key="record.key" class="break-words">
        <p v-if="record.label"><strong>{{ record.label }}</strong><time v-if="record.time" :datetime="record.time" class="block text-slate-500">{{ formatDateTime(record.time) }}</time></p>
        <ul v-if="record.changes?.fields?.length" class="mt-2 space-y-2">
          <li v-for="(change, index) in record.changes.fields" :key="`${change.field}-${index}`" class="break-words">
            <strong>{{ change.label }}</strong>
            <p class="whitespace-pre-wrap">原：{{ change.before }}</p>
            <p class="whitespace-pre-wrap">现：{{ change.after }}</p>
          </li>
        </ul>
        <p v-else-if="record.text" class="whitespace-pre-wrap">{{ record.text }}</p>
      </li>
    </ul>
  </details>
</template>
