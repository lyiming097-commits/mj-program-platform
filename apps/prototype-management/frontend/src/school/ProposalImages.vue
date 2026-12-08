<script setup>
import { Download } from '@lucide/vue';
defineProps({ images: { type: Object, required: true } });
defineEmits(['download']);
</script>
<template>
  <div v-if="images.state.gallery.length" class="proposal-image-gallery" aria-label="提议截图">
    <div v-for="file in images.state.gallery" :key="file.id" class="proposal-image-card">
      <button type="button" class="proposal-image-button" :class="{ 'proposal-image-placeholder': images.state.entries[file.id]?.status !== 'ready' }"
        :data-proposal-image-key="`gallery-${file.id}`" :title="`${file.name} · 点击查看大图`"
        :aria-label="`${images.state.entries[file.id]?.status === 'error' ? '重试图片' : '预览图片'}：${file.name}`"
        :disabled="images.state.entries[file.id]?.status === 'loading'" :aria-busy="images.state.entries[file.id]?.status === 'loading'"
        @click="images.state.entries[file.id]?.status === 'error' ? images.retry(file.id) : images.open(file.id, $event.currentTarget)">
        <img v-if="images.state.entries[file.id]?.status === 'ready'" :src="images.state.entries[file.id].url" :alt="file.name" @error="images.failed(file.id)" />
        <span v-else-if="images.state.entries[file.id]?.status === 'error'">{{ images.state.entries[file.id].error }}，点击重试</span>
        <span v-else>图片加载中…</span>
      </button>
      <div class="proposal-image-caption"><span :title="file.name">{{ file.name }}</span><button type="button" class="proposal-image-download" :aria-label="`下载 ${file.name}`" :title="`下载 ${file.name}`" @click="$emit('download', file)"><Download :size="14" aria-hidden="true" /></button></div>
    </div>
  </div>
</template>
