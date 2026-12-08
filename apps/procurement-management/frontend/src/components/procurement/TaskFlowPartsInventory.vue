<script setup>
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
defineProps({ ui: Object });
const checked = value => new Date(value).toLocaleString('zh-CN', { hour12: false });
</script>
<template>
  <div class="pm-toolbar" aria-label="实时仓储库存">
    <span v-if="ui.busy" role="status">正在读取仓储实时库存…</span>
    <span v-else-if="ui.inventory" class="pm-muted">仓储全公司库存 · {{ checked(ui.inventory.checkedAt) }}</span>
    <span v-else class="pm-inline-warning">实时库存未就绪，暂不能保存，请查看下方原因。</span>
    <ProcurementDisabledHint :disabled="ui.busy || Boolean(ui.committed)" :reason="ui.busy ? '正在读取或保存，请稍候。' : '执行登记已保存，当前仅可重试上传剩余附件。'"><button class="pm-button" type="button" :disabled="ui.busy || Boolean(ui.committed)" @click="ui.refreshInventory()">刷新库存</button></ProcurementDisabledHint>
  </div>
</template>
