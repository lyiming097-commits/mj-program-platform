<script setup>
import { ref } from 'vue'
import { Upload } from 'lucide-vue-next'

const props = defineProps({
  accept: { type: String, default: '' },
  multiple: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
  rejectInvalidBatch: { type: Boolean, default: false },
})

const emit = defineEmits(['files', 'rejected'])
const inputRef = ref(null)
const dragging = ref(false)

function accepts(file) {
  if (!props.accept) return true
  const name = String(file?.name || '').toLowerCase()
  const type = String(file?.type || '').toLowerCase()
  return props.accept.split(',').some(raw => {
    const token = raw.trim().toLowerCase()
    if (!token) return false
    if (token.endsWith('/*')) return type.startsWith(token.slice(0, -1))
    if (token.startsWith('.')) return name.endsWith(token)
    return type === token
  })
}

function emitFiles(list) {
  if (props.disabled) return
  const files = Array.from(list || []).filter(file => (
    typeof File === 'undefined' || file instanceof File
  ) && accepts(file))
  const rejected = Array.from(list || []).filter(file => !files.includes(file))
  if (rejected.length) {
    emit('rejected', rejected)
    if (props.rejectInvalidBatch) return
  }
  if (!files.length) return
  emit('files', props.multiple ? files : files.slice(0, 1))
}

function openPicker() {
  if (!props.disabled) inputRef.value?.click()
}

function onInput(event) {
  emitFiles(event.target.files)
  event.target.value = ''
}

function onDrop(event) {
  dragging.value = false
  emitFiles(event.dataTransfer?.files)
}

function onPaste(event) {
  const clipboard = event.clipboardData
  const files = clipboard?.files?.length
    ? clipboard.files
    : Array.from(clipboard?.items || [])
      .filter(item => item.kind === 'file')
      .map(item => item.getAsFile())
      .filter(Boolean)
  if (files?.length) {
    event.preventDefault()
    emitFiles(files)
  }
}
</script>

<template>
  <div
    class="file-drop-zone"
    role="button"
    :aria-disabled="disabled"
    :class="{ 'is-dragging': dragging, 'is-disabled': disabled }"
    tabindex="0"
    @click="openPicker"
    @keydown.enter.prevent="openPicker"
    @keydown.space.prevent="openPicker"
    @dragenter.prevent="dragging = true"
    @dragover.prevent="dragging = true"
    @dragleave.prevent="dragging = false"
    @drop.prevent.stop="onDrop"
    @paste.stop="onPaste"
  >
    <input ref="inputRef" type="file" class="file-drop-input" :accept="accept" :multiple="multiple" :disabled="disabled" @change="onInput" />
    <slot>
      <Upload :size="22" />
      <strong>选择文件</strong>
      <small>支持点击、拖拽或粘贴</small>
    </slot>
  </div>
</template>

<style scoped>
.file-drop-zone {
  position: relative;
  display: flex;
  min-width: 0;
  min-height: 72px;
  align-items: center;
  justify-content: center;
  gap: 8px;
  border: 1px dashed #bfdbfe;
  border-radius: 8px;
  background: #f8fbff;
  color: #2563eb;
  cursor: pointer;
  outline: none;
  transition: border-color .16s, background .16s, box-shadow .16s;
}

.file-drop-zone:hover,
.file-drop-zone:focus-visible,
.file-drop-zone.is-dragging {
  border-color: #2563eb;
  background: #eff6ff;
  box-shadow: 0 0 0 3px rgba(37, 99, 235, .1);
}

.file-drop-zone.is-disabled {
  cursor: not-allowed;
  opacity: .55;
}

.file-drop-zone strong { font-size: 13px; font-weight: 800; }
.file-drop-zone small { color: #64748b; font-size: 11px; }
.file-drop-input { display: none; }
</style>
