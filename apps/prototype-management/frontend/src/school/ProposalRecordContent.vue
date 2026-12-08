<script setup>
import { computed, onBeforeUnmount, watch } from 'vue';
import { PlatformImagePreviewDialog } from '@platform-ui';
import { isProposalImage, useProposalImages } from './proposal-images';
import { proposalImageBlob, fileMeta } from './api';
import ProposalRichContent from './ProposalRichContent.vue';
import ProposalImages from './ProposalImages.vue';
import PrototypeFileLinks from '@/components/PrototypeFileLinks.vue';
const props = defineProps({ record: { type: Object, required: true }, internal: Boolean, recycled: Boolean });
const emit = defineEmits(['preview', 'download', 'preview-open-change']);
const images = useProposalImages(() => ({ html: props.record.content_snapshot?.detail_html || props.record.body_html || '', attachments: props.record.attachments || [] }),
  (file, signal, onProgress) => proposalImageBlob(props.internal ? { ...file, internal_project: true } : file, signal, props.recycled, onProgress));
const files = computed(() => images.state.files.filter(file => !isProposalImage(file)).map(file => fileMeta(props.internal ? { ...file, internal_project: true } : file, props.recycled)));
watch(() => !!images.state.source, value => emit('preview-open-change', value));
onBeforeUnmount(() => emit('preview-open-change', false));
</script>
<template>
  <template v-if="record.content_snapshot"><p class="proposal-record-text">{{ record.body }}</p><p><strong>修改前内容：{{ record.content_snapshot.title }}</strong></p></template>
  <ProposalRichContent v-if="record.body_html || record.content_snapshot" class="school-rich-text" :images="images"/>
  <p v-else class="proposal-record-text">{{ record.body }}</p>
  <ProposalImages :images="images" @download="emit('download', $event)"/>
  <PrototypeFileLinks v-if="files.length" :files="files" @preview="emit('preview', $event)" @download="emit('download', $event)"/>
  <PlatformImagePreviewDialog :open="Boolean(images.state.source)" :source="images.state.source" @close="images.close"/>
</template>
