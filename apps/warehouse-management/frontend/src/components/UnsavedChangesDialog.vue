<script setup>
import WarehouseConfirmDialog from "@/components/common/WarehouseConfirmDialog.vue";

defineProps({
  open: { type: Boolean, default: false },
  title: { type: String, default: "是否放弃修改" },
  message: {
    type: String,
    default: "当前页面的修改尚未保存，离开后本次修改不会保留。",
  },
  cancelText: { type: String, default: "继续编辑" },
  confirmText: { type: String, default: "确认放弃" },
  busy: { type: Boolean, default: false },
  error: { type: String, default: "" },
  fallbackFocusSelector: { type: String, default: "" },
});

const emit = defineEmits(["cancel", "confirm"]);
</script>

<template>
  <WarehouseConfirmDialog
    :open="open"
    :title="title"
    :message="message"
    tone="danger"
    :cancel-text="cancelText"
    :confirm-text="confirmText"
    :busy="busy"
    :error="error"
    :fallback-focus-selector="fallbackFocusSelector"
    @cancel="emit('cancel')"
    @confirm="emit('confirm')"
  />
</template>
