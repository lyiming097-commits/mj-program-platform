<script setup>
import { computed, shallowRef, watch } from "vue";
import { attachmentUrl } from "@/features/competitiveApi";
import { firstSubmissionImage } from "@/features/submissionCover";

const props = defineProps({
  submission: { type: Object, default: null },
  loading: { type: String, default: "lazy" },
});
const image = computed(() => firstSubmissionImage(props.submission));
const source = computed(() => image.value && props.submission?.id
  ? attachmentUrl(props.submission.id, image.value.id)
  : "");
const failed = shallowRef(false);
watch(source, () => { failed.value = false; });
</script>

<template>
  <span class="submission-cover">
    <img v-if="source && !failed" :src="source" :alt="`竞品图片：${image.name || '附件'}`" :loading="loading" decoding="async" @error="failed = true" />
    <slot v-else />
  </span>
</template>

<style scoped>
.submission-cover { position: relative; display: grid; overflow: hidden; place-items: center; }
.submission-cover img { position: absolute; inset: 0; display: block; width: 100%; height: 100%; object-fit: cover; }
</style>
