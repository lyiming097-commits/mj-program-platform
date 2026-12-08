<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue';

const props = defineProps({ text: String, versionLabel: String, disabled: Boolean });
const contentId = useId();
const content = ref(null), expanded = ref(false), overflowing = ref(false);
let observer;
function measure() {
  if (!content.value?.clientWidth) return;
  const lineHeight = parseFloat(getComputedStyle(content.value).lineHeight);
  overflowing.value = content.value.scrollHeight > lineHeight * 3 + 1;
}
watch(() => props.text, async () => { expanded.value = false; await nextTick(); measure(); });
onMounted(() => {
  observer = new ResizeObserver(measure);
  observer.observe(content.value);
  measure();
});
onBeforeUnmount(() => observer?.disconnect());
</script>

<template>
  <div class="school-version-notes">
    <p :id="contentId" ref="content" class="school-version-notes-text" :class="{ 'is-collapsed': !expanded }">{{ text || '—' }}</p>
    <button v-if="overflowing" type="button" class="prototype-text-button school-version-notes-toggle"
      :disabled="disabled" :aria-expanded="expanded" :aria-controls="contentId"
      :aria-label="`${expanded ? '收起' : '展开'}${versionLabel}更新日志`" @click="expanded = !expanded">{{ expanded ? '收起' : '展开' }}</button>
  </div>
</template>
