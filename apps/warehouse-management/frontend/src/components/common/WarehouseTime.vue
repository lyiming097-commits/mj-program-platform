<script setup>
import { computed } from "vue";
import { formatDate, formatDateTime, formatDateTimeSeconds } from "@/utils/dateTime.js";

const props = defineProps({
  value: { type: String, default: "" },
  precision: { type: String, default: "minute", validator: value => ["date", "minute", "second"].includes(value) },
  empty: { type: String, default: "—" },
});
const full = computed(() => formatDateTimeSeconds(props.value));
const display = computed(() => {
  const formatted = ({ date: formatDate, minute: formatDateTime, second: formatDateTimeSeconds })[props.precision](props.value);
  return formatted === "—" && !props.value?.trim() ? props.empty : formatted;
});
const title = computed(() => full.value.includes(":") ? `${full.value}（北京时间）` : undefined);
</script>

<template>
  <time :datetime="full === '—' ? undefined : value" :title="title">{{ display }}</time>
</template>
