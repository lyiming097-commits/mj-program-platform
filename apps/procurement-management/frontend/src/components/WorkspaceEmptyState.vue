<script setup>
import { Construction } from "@lucide/vue";

defineProps({
  title: { type: String, required: true },
  description: { type: String, default: "暂无记录。" },
  icon: { type: [Object, Function], default: Construction },
});
</script>

<template>
  <section class="procurement-empty-state" aria-live="polite">
    <div class="procurement-empty-state-icon">
      <component :is="icon" aria-hidden="true" />
    </div>
    <p class="procurement-empty-state-kicker">工作区</p>
    <h1>{{ title }}</h1>
    <p>{{ description }}</p>
  </section>
</template>
