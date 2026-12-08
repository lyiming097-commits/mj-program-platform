<template>
  <el-dialog
    :model-value="modelValue"
    :title="`${category?.name || '系列'} · 介绍视频`"
    width="min(1080px, calc(100vw - 32px))"
    class="category-video-dialog"
    data-testid="category-video-dialog"
    append-to-body
    destroy-on-close
    @update:model-value="emit('update:modelValue', $event)"
  >
    <div v-if="videos.length" class="category-video-layout">
      <nav class="category-video-list" aria-label="系列介绍视频列表">
        <button
          v-for="(video, index) in videos"
          :key="`${index}-${video.url}`"
          type="button"
          class="category-video-item"
          :class="{ selected: selectedIndex === index }"
          :aria-pressed="selectedIndex === index"
          :aria-label="`播放 ${video.title}`"
          @click="selectVideo(index)"
        >
          <span class="category-video-item-heading">
            <SquarePlay :size="16" aria-hidden="true" />
            <strong>{{ video.title }}</strong>
          </span>
          <span v-if="video.body" class="category-video-item-body">{{ video.body }}</span>
        </button>
      </nav>
      <section class="category-video-player" aria-label="视频播放区域">
        <div class="category-video-player-heading">
          <h3>{{ activeVideo.title }}</h3>
          <span>{{ selectedIndex + 1 }} / {{ videos.length }}</span>
        </div>
        <video
          v-if="modelValue && !videoError"
          :key="playbackKey"
          ref="videoRef"
          :data-playback-key="playbackKey"
          :src="activeVideo.url"
          :aria-label="activeVideo.title"
          class="category-video-screen"
          controls
          playsinline
          preload="metadata"
          @ended="handleEnded"
          @error="handleError"
        ></video>
        <div v-else-if="videoError" class="category-video-message" role="alert">
          <SquarePlay :size="28" aria-hidden="true" />
          <p>视频暂时无法播放，请重试或选择其他视频。</p>
          <el-button @click="selectVideo(selectedIndex)">重新播放</el-button>
        </div>
        <div class="category-video-player-footer" aria-live="polite">
          <p v-if="needsPlayGesture">点击播放开始观看。</p>
          <p v-else-if="playlistEnded">全部视频已播放完。</p>
          <p v-else>播放结束后自动播放下一个视频。</p>
          <el-button v-if="needsPlayGesture" type="primary" @click="playSelected">开始播放</el-button>
        </div>
      </section>
    </div>
    <div v-else class="category-video-message" role="status">
      <SquarePlay :size="28" aria-hidden="true" />
      <p>暂无介绍视频</p>
    </div>
  </el-dialog>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { SquarePlay } from '@lucide/vue'
import { categoryIntroductionVideos } from '../utils/categoryIntroductionVideos.js'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  category: { type: Object, default: null },
})
const emit = defineEmits(['update:modelValue'])
const videos = computed(() => categoryIntroductionVideos(props.category))
const selectedIndex = ref(0)
const playbackRevision = ref(0)
const videoRef = ref(null)
const videoError = ref(false)
const needsPlayGesture = ref(false)
const playlistEnded = ref(false)
const activeVideo = computed(() => videos.value[selectedIndex.value] || videos.value[0])
const playbackKey = computed(() => `${selectedIndex.value}-${playbackRevision.value}-${activeVideo.value?.url || ''}`)

function pauseVideo() {
  videoRef.value?.pause()
}

async function playSelected() {
  const key = playbackKey.value
  await nextTick()
  if (!props.modelValue || key !== playbackKey.value || !videoRef.value) return
  try {
    await videoRef.value.play()
    if (props.modelValue && key === playbackKey.value) needsPlayGesture.value = false
  } catch (error) {
    if (!props.modelValue || key !== playbackKey.value) return
    if (error?.name === 'NotAllowedError') needsPlayGesture.value = true
    else if (error?.name !== 'AbortError') videoError.value = true
  }
}

function selectVideo(index) {
  if (index < 0 || index >= videos.value.length) return
  pauseVideo()
  videoError.value = false
  needsPlayGesture.value = false
  playlistEnded.value = false
  selectedIndex.value = index
  playbackRevision.value += 1
}

function isCurrentVideo(event) {
  return props.modelValue && event.target.dataset.playbackKey === playbackKey.value
}

function handleEnded(event) {
  if (!isCurrentVideo(event)) return
  if (selectedIndex.value + 1 < videos.value.length) selectVideo(selectedIndex.value + 1)
  else playlistEnded.value = true
}

function handleError(event) {
  if (isCurrentVideo(event)) {
    pauseVideo()
    videoError.value = true
    needsPlayGesture.value = false
  }
}

watch(() => props.modelValue, visible => {
  pauseVideo()
  if (visible) selectVideo(0)
})
watch(videos, () => {
  pauseVideo()
  if (props.modelValue) selectVideo(0)
})
watch([() => props.modelValue, playbackKey], ([visible]) => {
  if (visible) playSelected()
})
onBeforeUnmount(pauseVideo)
</script>

<style scoped>
:global(.category-video-dialog.el-dialog) {
  --series-video-list-width: 300px;
  --series-video-panel-height: min(60vh, 540px);
  padding: 0;
  border-radius: 12px;
}
:global(.category-video-dialog .el-dialog__header) {
  margin: 0;
  padding: 16px 48px 16px 20px;
  border-bottom: 1px solid var(--el-border-color);
}
:global(.category-video-dialog .el-dialog__body) { padding: 0; }
.category-video-layout {
  display: grid;
  grid-template-columns: var(--series-video-list-width) minmax(0, 1fr);
  min-height: 0;
}
.category-video-list {
  height: var(--series-video-panel-height);
  overflow-y: auto;
  padding: 12px;
  border-right: 1px solid var(--el-border-color);
  background: var(--el-fill-color-light);
}
.category-video-item {
  display: flex;
  width: 100%;
  flex-direction: column;
  align-items: stretch;
  gap: 8px;
  padding: 12px;
  border: 1px solid transparent;
  border-radius: var(--el-border-radius-base);
  color: var(--el-text-color-regular);
  background: transparent;
  text-align: left;
  overflow-wrap: anywhere;
}
.category-video-item + .category-video-item { margin-top: 6px; }
.category-video-item:hover { background: var(--el-color-primary-light-9); }
.category-video-item.selected {
  border-color: var(--el-color-primary-light-5);
  background: var(--el-color-primary-light-9);
}
.category-video-item-heading { display: flex; align-items: flex-start; gap: 8px; }
.category-video-item-heading svg { flex: 0 0 auto; margin-top: 2px; }
.category-video-item-heading strong { font-size: 14px; font-weight: 500; line-height: 1.5; }
.category-video-item-body { color: var(--el-text-color-secondary); font-size: 13px; line-height: 1.6; white-space: pre-wrap; }
.category-video-player { min-width: 0; padding: 16px; }
.category-video-player-heading { display: flex; align-items: flex-start; gap: 12px; margin-bottom: 12px; }
.category-video-player-heading h3 { flex: 1; min-width: 0; margin: 0; color: var(--el-text-color-primary); font-size: 16px; font-weight: 500; overflow-wrap: anywhere; }
.category-video-player-heading > span { flex-shrink: 0; color: var(--el-text-color-secondary); font-size: 12px; line-height: 24px; }
.category-video-screen { display: block; width: 100%; max-height: calc(var(--series-video-panel-height) - 110px); aspect-ratio: 16 / 9; background: #000; }
.category-video-message { display: flex; min-height: 220px; flex-direction: column; align-items: center; justify-content: center; gap: 12px; padding: 20px; color: var(--el-text-color-secondary); font-size: 14px; }
.category-video-message p { margin: 0; }
.category-video-player-footer { display: flex; min-height: 36px; align-items: center; justify-content: space-between; gap: 12px; margin-top: 12px; }
.category-video-player-footer p { margin: 0; color: var(--el-text-color-secondary); font-size: 12px; }
@media (max-width: 1024px) {
  :global(.category-video-dialog.el-dialog) { --series-video-list-width: 240px; }
}
@media (max-width: 640px) {
  .category-video-layout { grid-template-columns: minmax(0, 1fr); }
  .category-video-list { height: auto; max-height: 220px; border-right: 0; border-bottom: 1px solid var(--el-border-color); }
}
</style>
