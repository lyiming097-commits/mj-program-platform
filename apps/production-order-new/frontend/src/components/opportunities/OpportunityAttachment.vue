<script setup>
import { onBeforeUnmount, ref, watch } from 'vue';
import { apiFetchRaw } from '@/api';
import { endpoint } from './opportunityDisplay';
const props = defineProps({ opportunityId: String, file: { type: Object, required: true }, preview: Boolean });
const url = ref(''), error = ref(''), loading = ref(false);
let sequence = 0;
function clear() { ++sequence; if (url.value) URL.revokeObjectURL(url.value); url.value = ''; }
async function load() {
  if (!props.file.id || loading.value) return;
  const current = ++sequence;
  loading.value = true; error.value = '';
  try {
    const response = await apiFetchRaw(`${endpoint}/${encodeURIComponent(props.opportunityId)}/contract-attachments/${encodeURIComponent(props.file.id)}`, { method: 'GET' });
    const blob = await response.blob();
    if (current === sequence) url.value = URL.createObjectURL(blob);
  } catch (reason) { if (current === sequence) error.value = reason.message || '附件读取失败'; }
  finally { if (current === sequence) loading.value = false; }
}
async function download() {
  if (!url.value) await load();
  if (!url.value) return;
  const link = document.createElement('a'); link.href = url.value; link.download = props.file.name || '附件'; link.click();
}
watch(() => [props.opportunityId, props.file.id], () => { clear(); loading.value = false; error.value = ''; if (props.preview) load(); }, { immediate: true });
onBeforeUnmount(clear);
</script>
<template>
  <span class="opportunity-attachment">
    <img v-if="preview && url" :src="url" :alt="file.name || '记录图片'" />
    <button type="button" :disabled="loading || !file.id" @click="download">{{ loading ? '正在读取附件…' : file.name || '下载附件' }}</button>
    <span v-if="error" role="alert">{{ error }}<button type="button" @click="download">重试附件</button></span>
  </span>
</template>
<style scoped>
.opportunity-attachment { display: inline-flex; flex-direction: column; align-items: flex-start; gap: 6px; max-width: 100%; }
img { max-width: 100%; max-height: 320px; object-fit: contain; border-radius: 6px; border: 1px solid #e2e8f0; }
button { color: #2563eb; text-align: left; text-decoration: underline; overflow-wrap: anywhere; }
[role="alert"] { color: #b91c1c; font-size: 12px; }
</style>
