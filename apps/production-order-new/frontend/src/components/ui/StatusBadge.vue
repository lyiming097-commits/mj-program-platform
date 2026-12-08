<script setup>
import { computed } from "vue";
import { statusTone } from "@/constants";

const props = defineProps({ status: { type: String, default: "" }, label: { type: String, default: "" } });
const tone = computed(() => statusTone(props.status));
</script>

<template>
  <span class="status-badge" :class="`tone-${tone}`">{{ label || status || "-" }}</span>
</template>
