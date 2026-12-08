<script setup lang="ts">
import { AttachmentPrimitiveName, AttachmentPrimitiveRemove, AttachmentPrimitiveThumb, useAuiState } from "@assistant-ui/vue";
import { XIcon } from "@lucide/vue";

defineProps<{ disabled: boolean }>();
const emit = defineEmits<{ remove: [id: string] }>();
const id = useAuiState(state => state.attachment.id);
const name = useAuiState(state => state.attachment.name);
</script>

<template>
  <div class="border-border/60 bg-muted/40 flex max-w-full min-w-0 items-center gap-2 rounded-lg border px-2 py-1 text-xs" :title="name">
    <AttachmentPrimitiveThumb class="bg-muted text-muted-foreground rounded px-1.5 py-0.5 font-mono text-[10px] uppercase" />
    <span class="max-w-40 truncate"><AttachmentPrimitiveName /></span>
    <AttachmentPrimitiveRemove class="text-muted-foreground hover:text-foreground rounded p-0.5" :data-edit-remove="id"
      :aria-label="`移除参考附件：${name}`" :disabled="disabled" @click.prevent="emit('remove', id)">
      <XIcon class="size-3" aria-hidden="true" />
    </AttachmentPrimitiveRemove>
  </div>
</template>
