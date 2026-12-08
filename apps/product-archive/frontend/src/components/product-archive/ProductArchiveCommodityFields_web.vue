<script>
import { computed } from "vue";
import { Check, Package, X } from "@lucide/vue";
import { useProductArchiveWorkspaceContext } from "./ProductArchiveWorkspaceContext_web";

function text(value) {
  return String(value ?? "").trim();
}

export default {
  name: "ProductArchiveCommodityFields",
  components: { Check, Package, X },
  props: {
    product: {
      type: Object,
      default: null,
    },
    productDomain: {
      type: String,
      default: "",
    },
    editing: {
      type: Boolean,
      default: false,
    },
    summaryOnly: {
      type: Boolean,
      default: false,
    },
  },
  setup(props) {
    const context = useProductArchiveWorkspaceContext();
    const productDomain = computed(() => text(props.product?.productDomain || props.productDomain));
    const visible = computed(() => Boolean(
      props.product
      && (props.product.commodityId || props.product.commodity?.id)
      && context.productFieldVisible("commodityInfo", productDomain.value),
    ));
    const canEdit = computed(() => Boolean(
      visible.value
      && props.editing
      && context.productFieldEditable("commodityInfo", productDomain.value),
    ));
    const fields = computed(() => (
      Array.isArray(props.product?.commodityFields)
        ? props.product.commodityFields.filter(field => {
          if (!field) return false;
          if (field.enabled !== false) return true;
          // Keep a disabled field visible when this product already has a
          // value, so historical product data remains readable.
          const key = fieldKey(field);
          return Boolean(text(values()[key]) || text(field.valueOptionKey));
        })
        : []
    ));

    function fieldKey(field) {
      return text(field?.key) || String(field?.id || "");
    }

    function values() {
      return props.product?.commodityValues && typeof props.product.commodityValues === "object"
        ? props.product.commodityValues
        : {};
    }

    function currentOptionKey(field) {
      const key = fieldKey(field);
      return text(values()[key]) || text(field?.valueOptionKey);
    }

    function currentOption(field) {
      const currentKey = currentOptionKey(field);
      return (Array.isArray(field?.options) ? field.options : []).find(option => (
        text(option?.key) === currentKey || String(option?.id || "") === currentKey
      )) || null;
    }

    function selectOption(field, option) {
      if (!canEdit.value || !option || option.enabled === false) return;
      const key = fieldKey(field);
      if (!key) return;
      if (!props.product.commodityValues || typeof props.product.commodityValues !== "object") {
        props.product.commodityValues = {};
      }
      props.product.commodityValues[key] = text(option.key) || String(option.id || "");
    }

    return {
      ...context,
      visible,
      canEdit,
      fields,
      currentOption,
      currentOptionKey,
      selectOption,
      text,
      Package,
      Check,
      X,
    };
  },
};
</script>

<template>
  <div v-if="visible" class="space-y-3">
    <div class="flex flex-wrap items-center gap-2 rounded-md border border-blue-100 bg-blue-50/60 px-3 py-2.5">
      <Package class="h-4 w-4 shrink-0 text-blue-600" />
      <span class="text-xs font-semibold text-slate-500">所属商品</span>
      <span class="font-semibold text-blue-700">{{ product.commodity?.shortName || product.commodity?.name || '-' }}</span>
      <span v-if="product.commodity?.shortName && product.commodity?.name && product.commodity.shortName !== product.commodity.name" class="text-xs text-slate-500">{{ product.commodity.name }}</span>
      <span v-if="!summaryOnly" class="ml-auto text-[11px] text-slate-400">商品归属请在商品管理中调整</span>
    </div>

    <div v-if="!summaryOnly && fields.length" class="grid grid-cols-1 gap-3 sm:grid-cols-2">
      <div
        v-for="field in fields"
        :key="`${field.id || field.key}-commodity-field`"
        class="min-w-0 rounded-md border border-slate-200 bg-white p-3"
        :class="currentOption(field) ? 'border-slate-200' : (field.required ? 'border-amber-300 bg-amber-50/30' : 'border-slate-200')"
      >
        <div class="mb-2 flex items-center justify-between gap-2">
          <div class="min-w-0 truncate text-xs font-semibold text-slate-600" :title="field.name">
            {{ field.name }}
            <span v-if="field.required" class="ml-0.5 text-red-500">*</span>
          </div>
          <span v-if="currentOption(field) && currentOption(field).enabled === false" class="shrink-0 rounded border border-slate-200 bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold text-slate-400">已停用</span>
        </div>

        <div v-if="editing" class="flex flex-wrap gap-1.5">
          <button
            v-for="option in field.options || []"
            :key="`${field.id || field.key}-${option.id || option.key}`"
            type="button"
            class="inline-flex min-h-7 max-w-full items-center gap-1 rounded-md border px-2.5 py-1 text-xs font-semibold transition-colors disabled:cursor-not-allowed"
            :class="currentOptionKey(field) === (text(option.key) || String(option.id || '')) ? 'border-blue-600 bg-blue-600 text-white' : (option.enabled === false ? 'border-slate-200 bg-slate-100 text-slate-400' : 'border-slate-200 bg-white text-slate-600 hover:border-blue-300 hover:bg-blue-50 hover:text-blue-700')"
            :disabled="!canEdit || option.enabled === false"
            @click="selectOption(field, option)"
          >
            <Check v-if="currentOptionKey(field) === (text(option.key) || String(option.id || ''))" class="h-3 w-3 shrink-0" />
            <span class="truncate">{{ option.label }}</span>
          </button>
          <span v-if="!(field.options || []).length" class="text-xs text-slate-400">暂无可选值</span>
        </div>
        <div v-else class="min-h-7 text-sm font-semibold text-slate-800">
          {{ currentOption(field)?.label || '-' }}
        </div>
      </div>
    </div>
    <div v-else-if="!summaryOnly" class="rounded-md border border-dashed border-slate-200 px-3 py-5 text-center text-sm text-slate-400">暂无商品属性</div>
  </div>
</template>
