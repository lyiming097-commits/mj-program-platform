<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
defineProps({
  items: { type: Array, default: () => [] },
  note: { type: String, default: '' },
});

const emit = defineEmits(['update:note']);

const quantity = item => formatDecimal(item.quantity, '—', { grouped: true });
</script>

<template>
  <div class="pm-dispatch-confirmation-body">
    <section class="pm-dispatch-review" aria-label="下推采购明细">
      <div class="pm-dispatch-review-heading">
        <div><span>本次下推</span><strong>{{ items.length }} 条明细</strong></div>
        <span v-if="items.length > 1" class="pm-dispatch-review-hint">逐项核对采购数量与供应商</span>
      </div>
      <ul v-if="items.length" class="pm-dispatch-review-list">
        <li v-for="item in items" :key="item.id" class="pm-dispatch-review-item">
          <div class="pm-dispatch-item-title">
            <strong>{{ item.name || '未填写物料名称' }}</strong>
            <span>采购单号：{{ item.number || item.id }}</span>
          </div>
          <dl class="pm-dispatch-item-facts">
            <div><dt>采购数量</dt><dd>{{ quantity(item) }}</dd></div>
            <div><dt>要求到货</dt><dd>{{ item.due || '—' }}</dd></div>
            <div><dt>供应商</dt><dd>{{ item.supplier || '未指定' }}</dd></div>
            <div><dt>采购负责人</dt><dd>{{ item.buyer || '—' }}</dd></div>
          </dl>
        </li>
      </ul>
      <p v-else class="pm-dispatch-empty" role="alert">所选采购明细暂未加载，请关闭弹窗并刷新后重试。</p>
    </section>

    <label class="pm-dispatch-note">
      <span><strong>下推备注</strong><small>选填，随采购明细一并传给仓库</small></span>
      <textarea v-validation-field="{ key: 'note', value: note }"
        :value="note"
        rows="2"
        placeholder="填写需要仓库同步的说明"
        @input="emit('update:note', $event.target.value)"
      />
    </label>
  </div>
</template>

<style scoped>
  :global(.pm-dialog.pm-warehouse-dispatch-dialog) {
    width: min(760px, calc(100vw - 48px));
    max-height: min(680px, calc(100dvh - 48px));
  }
:global(.pm-dialog.pm-warehouse-dispatch-dialog .pm-dialog-header) {
    flex-shrink: 0;
    padding: 14px 18px;
  }
.pm-dispatch-confirmation-body {
  display: grid;
  flex: 1 1 auto;
  min-height: 0;
  gap: 16px;
  padding: 16px 20px 20px;
  overflow-y: auto;
}
.pm-dispatch-review {
  overflow: hidden;
  border: 1px solid var(--mj-border);
  border-radius: 8px;
  background: var(--mj-surface, #fff);
}
.pm-dispatch-review-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 14px;
  background: var(--mj-workspace);
  border-bottom: 1px solid var(--mj-border);
}
.pm-dispatch-review-heading > div {
  display: flex;
  align-items: baseline;
  gap: 10px;
}
.pm-dispatch-review-heading > div > span, .pm-dispatch-review-hint {
  color: var(--mj-muted);
  font-size: 12px;
}
.pm-dispatch-review-heading strong {
  color: var(--mj-text);
  font-size: 13px;
}
.pm-dispatch-review-list {
  max-height: min(38dvh, 360px);
  margin: 0;
  padding: 0;
  overflow: auto;
  list-style: none;
}
.pm-dispatch-review-item {
  padding: 14px;
}
.pm-dispatch-review-item + .pm-dispatch-review-item {
  border-top: 1px solid var(--mj-border);
}
.pm-dispatch-item-title {
  display: flex;
  min-width: 0;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
}
.pm-dispatch-item-title strong {
  min-width: 0;
  overflow-wrap: anywhere;
  color: var(--mj-text);
  font-size: 14px;
  font-weight: 600;
}
.pm-dispatch-item-title span {
  flex: 0 1 auto;
  overflow-wrap: anywhere;
  color: var(--mj-muted);
  font-size: 12px;
  text-align: right;
  font-variant-numeric: tabular-nums;
}
.pm-dispatch-item-facts {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin: 12px 0 0;
}
.pm-dispatch-item-facts > div {
  min-width: 0;
}
.pm-dispatch-item-facts dt {
  margin-bottom: 4px;
  color: var(--mj-muted);
  font-size: 12px;
}
.pm-dispatch-item-facts dd {
  margin: 0;
  overflow-wrap: anywhere;
  color: var(--mj-body);
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}
.pm-dispatch-empty {
  margin: 0;
  padding: 16px;
  color: var(--mj-danger, #dc2626);
  font-size: 13px;
}
.pm-dispatch-note {
  display: grid;
  gap: 8px;
  color: var(--mj-body);
}
.pm-dispatch-note > span {
  display: flex;
  align-items: baseline;
  gap: 10px;
}
.pm-dispatch-note strong {
  font-size: 13px;
  font-weight: 600;
}
.pm-dispatch-note small {
  color: var(--mj-muted);
  font-size: 12px;
}
.pm-dispatch-note textarea {
  width: 100%;
  box-sizing: border-box;
  min-height: 64px;
  resize: vertical;
  border: 1px solid var(--mj-border);
  border-radius: 6px;
  padding: 9px 10px;
  background: var(--mj-surface, #fff);
  color: var(--mj-body);
  font: inherit;
}
.pm-dispatch-note textarea:focus-visible {
  outline: 2px solid var(--mj-primary);
  outline-offset: 1px;
}
</style>
