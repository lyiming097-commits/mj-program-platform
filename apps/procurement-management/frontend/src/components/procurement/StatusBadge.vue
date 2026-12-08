<script setup>
import { tone } from "../../domain/constants.js";
defineProps({ value: { type: String, default: "" } });
</script>
<template>
  <span class="pm-badge" :class="`pm-badge-${tone(value)}`">{{
    value || "—"
  }}</span>
</template>
