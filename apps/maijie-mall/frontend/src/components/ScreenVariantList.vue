<script setup>
import { computed } from 'vue'
import { screenVariants } from '../utils/screenVariants'

const props = defineProps({
  product: { type: Object, required: true },
  actionLabel: { type: String, default: '选择' },
})
const emit = defineEmits(['select'])
const variants = computed(() => screenVariants(props.product))
const formatPrice = value => value.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
</script>

<template>
  <ul v-if="variants.length" class="screen-variant-list" :aria-label="`${product.name}可选屏幕型号`" @click.stop>
    <li v-for="variant in variants" :key="variant.product.id" class="screen-variant-row">
      <div class="screen-variant-identity">
        <strong>{{ variant.label }}</strong>
        <span class="screen-variant-model">{{ variant.model }}</span>
      </div>
      <div class="screen-variant-price">
        <small>{{ variant.priceLabel }}</small>
        <span>{{ variant.price === null ? '暂无标价' : `¥${formatPrice(variant.price)}` }}</span>
      </div>
      <el-button size="small" type="primary" plain :aria-label="`${actionLabel}：${variant.label} ${variant.model}`" @click="emit('select', variant.product)">
        {{ actionLabel }}
      </el-button>
    </li>
  </ul>
</template>

<style scoped>
.screen-variant-list { display: none; }
@media (min-width: 768px) {
  .screen-variant-list {
    container: screen-variants / inline-size;
    display: grid;
    gap: 8px;
    list-style: none;
    margin: 8px 0;
    padding: 0;
    min-width: 0;
  }
  .screen-variant-row {
    display: flex;
    align-items: center;
    gap: 8px;
    padding-top: 8px;
    border-top: 1px solid var(--el-border-color-lighter);
    min-width: 0;
  }
  .screen-variant-identity { display: grid; gap: 4px; flex: 1; min-width: 0; }
  .screen-variant-identity strong { font-size: 13px; color: var(--el-text-color-primary); }
  .screen-variant-model { font-size: 12px; color: var(--el-text-color-regular); overflow-wrap: anywhere; }
  .screen-variant-price { display: grid; gap: 4px; text-align: right; font-variant-numeric: tabular-nums; }
  .screen-variant-price small { font-size: 12px; color: var(--el-text-color-secondary); }
  .screen-variant-price span { font-size: 13px; font-weight: 600; color: var(--el-color-danger); }
  @container screen-variants (max-width: 240px) {
    .screen-variant-row { display: grid; grid-template-columns: minmax(0, 1fr) auto; }
    .screen-variant-identity { grid-column: 1 / -1; }
    .screen-variant-price { text-align: left; }
  }
}
</style>
