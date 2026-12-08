<script setup>
import { computed } from "vue";

import { statusTone } from "@/utils/formatters.js";

const props = defineProps({ status: { type: String, default: "-" } });
const tone = computed(() => statusTone(props.status));
</script>

<template>
  <span class="wm-status-badge" :data-tone="tone">{{ status }}</span>
</template>
