<script setup>
import AppConfirmDialog from "./AppConfirmDialog.vue";

defineProps({
  open: { type: Boolean, default: false },
  mobile: { type: Boolean, default: false },
  description: {
    type: String,
    default: "当前填写的内容尚未提交，退出后将不会保留。",
  },
});

const emit = defineEmits(["cancel", "confirm"]);
</script>

<template>
  <AppConfirmDialog
    :open="open"
    title="放弃未提交内容？"
    :description="description"
    confirm-label="放弃退出"
    cancel-label="继续编辑"
    danger
    :mobile="mobile"
    @cancel="emit('cancel')"
    @confirm="emit('confirm')"
  />
</template>
