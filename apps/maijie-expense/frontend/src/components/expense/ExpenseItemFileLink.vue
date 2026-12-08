<script setup>
import { computed } from 'vue';
import { FileText } from '@lucide/vue';
import { Paperclip } from 'lucide-vue-next';

const props = defineProps({
  item: { type: Object, required: true },
  index: { type: Number, required: true },
  kind: { type: String, required: true },
});
const emit = defineEmits(['preview']);
const receipts = computed(() => props.kind === 'receipts');
const label = computed(() => receipts.value ? '电子发票' : '附件');
const files = computed(() => receipts.value ? props.item.receiptFiles || []
  : [...(props.item.routeFiles || []), ...(props.item.supplementFiles || [])]);
function preview() {
  if (!files.value.length) return;
  emit('preview', { title: `${props.item.category} · ${label.value}`, files: files.value, selectedFile: files.value[0] });
}
</script>

<template>
  <button v-if="files.length" type="button" class="expense-review-file-link" aria-haspopup="dialog"
    :aria-label="`查看第${index + 1}条费用的${label}${receipts ? `，共${files.length}份` : ''}`"
    @click.stop="preview" @keydown.stop>
    <FileText v-if="receipts" class="size-3.5" aria-hidden="true" /><Paperclip v-else class="size-3.5" aria-hidden="true" />
    <template v-if="receipts">查看（{{ files.length }}）</template><template v-else>{{ files.length }} 个</template>
  </button>
  <span v-else class="text-xs text-slate-500">无</span>
</template>

<style scoped>
.expense-review-file-link { display: inline-flex; align-items: center; gap: 4px; white-space: nowrap; color: #2563eb; font-size: 12px; font-weight: 600; }
.expense-review-file-link:hover { text-decoration: underline; }
</style>
