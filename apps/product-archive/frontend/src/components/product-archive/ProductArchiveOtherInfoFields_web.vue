<script>
import { computed } from "vue";
import { useProductArchiveWorkspaceContext } from "./ProductArchiveWorkspaceContext_web";
import {
  normalizeFeePresence,
  PRODUCT_OTHER_INFO_ROWS,
  sanitizeFeeAmountInput,
} from "./productOtherInfo.js";

export default {
  name: "ProductArchiveOtherInfoFields",
  props: {
    product: {
      type: Object,
      required: true,
    },
    editing: {
      type: Boolean,
      default: false,
    },
    isFieldVisible: {
      type: Function,
      default: null,
    },
    isFieldEditable: {
      type: Function,
      default: null,
    },
    fieldOrder: {
      type: Array,
      default: null,
    },
  },
  setup(props) {
    const context = useProductArchiveWorkspaceContext();
    const productDomain = computed(() => String(props.product?.productDomain || "").trim());

    function fieldVisible(key) {
      if (props.isFieldVisible) return Boolean(props.isFieldVisible(key, productDomain.value));
      return context.productFieldVisible(key, productDomain.value);
    }

    function fieldEditable(key) {
      if (props.isFieldEditable) {
        return Boolean(props.editing && props.isFieldEditable(key, productDomain.value));
      }
      return Boolean(props.editing && context.productFieldEditable(key, productDomain.value));
    }

    const fields = computed(() => {
      const visible = PRODUCT_OTHER_INFO_ROWS.flatMap(row => [
        { key: row.presenceKey, row },
        { key: row.amountKey, row },
      ]).filter(field => fieldVisible(field.key));
      if (!props.fieldOrder) return visible;
      const ranks = new Map(props.fieldOrder.map((key, index) => [key, index]));
      return visible.sort((left, right) => (
        (ranks.get(left.key) ?? ranks.size) - (ranks.get(right.key) ?? ranks.size)
      ));
    });

    function feeEnabled(row) {
      const presence = props.product?.[row.presenceKey];
      if (fieldVisible(row.presenceKey) || (presence != null && context.productFieldVisible(row.presenceKey, productDomain.value))) {
        return normalizeFeePresence(presence);
      }
      return String(props.product?.[row.amountKey] ?? "").trim() !== "";
    }

    function selectPresence(row, value) {
      if (!fieldEditable(row.presenceKey)) return;
      props.product[row.presenceKey] = value;
      if (!value) props.product[row.amountKey] = "";
    }

    function updateAmount(row, event) {
      if (!fieldEditable(row.amountKey) || !feeEnabled(row)) return;
      const value = sanitizeFeeAmountInput(event?.target?.value);
      props.product[row.amountKey] = value;
      if (event?.target) event.target.value = value;
    }

    function radioName(row) {
      return `product-${String(props.product?.id || "new")}-${row.presenceKey}`;
    }

    return {
      fieldEditable,
      feeEnabled,
      radioName,
      fields,
      selectPresence,
      updateAmount,
    };
  },
};
</script>

<template>
  <div v-if="fields.length" class="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-4">
    <template v-for="{ key, row } in fields" :key="key">
      <fieldset v-if="key === row.presenceKey" class="field-label min-w-0">
        <legend class="mb-1 text-xs font-bold text-slate-500">{{ row.presenceLabel }}</legend>
        <div class="inline-flex h-[34px] w-full overflow-hidden rounded-md border border-slate-200 bg-slate-50 p-0.5" role="radiogroup" :aria-label="row.presenceLabel">
          <label
            v-for="option in [{ label: '是', value: true }, { label: '否', value: false }]"
            :key="`${row.presenceKey}-${option.label}`"
            class="flex min-w-0 flex-1 items-center justify-center rounded-[4px] text-xs font-semibold transition-colors"
            :class="feeEnabled(row) === option.value ? 'bg-blue-600 text-white shadow-sm' : 'text-slate-500'"
            :aria-disabled="!fieldEditable(row.presenceKey)"
          >
            <input
              class="sr-only"
              type="radio"
              :name="radioName(row)"
              :value="option.value"
              :checked="feeEnabled(row) === option.value"
              :disabled="!fieldEditable(row.presenceKey)"
              @change="selectPresence(row, option.value)"
            />
            <span>{{ option.label }}</span>
          </label>
        </div>
      </fieldset>
      <label v-else class="field-label min-w-0">
        <span>{{ row.amountLabel }}</span>
        <div class="flex h-[34px] min-w-0 items-center overflow-hidden rounded-md border border-slate-200" :class="feeEnabled(row) ? 'bg-white' : 'bg-slate-100'">
          <input
            :value="feeEnabled(row) ? (product[row.amountKey] ?? '') : ''"
            type="text"
            inputmode="decimal"
            autocomplete="off"
            class="h-full min-w-0 flex-1 border-0 bg-transparent px-2 text-sm text-slate-700 outline-none disabled:cursor-not-allowed disabled:text-slate-400"
            :aria-label="row.amountLabel"
            :placeholder="feeEnabled(row) ? '0.00' : '-'"
            :readonly="!fieldEditable(row.amountKey)"
            :disabled="!feeEnabled(row)"
            @input="updateAmount(row, $event)"
          />
          <span class="shrink-0 pr-2.5 text-xs font-semibold text-slate-400">元</span>
        </div>
      </label>
    </template>
  </div>
</template>
