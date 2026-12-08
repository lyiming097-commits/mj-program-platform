<script setup>
import { computed } from "vue";
import { ChevronDown, ChevronUp, Package, Plus, Trash2, X } from "@lucide/vue";

const props = defineProps({
  modelValue: {
    type: Array,
    default: () => [],
  },
  readonly: {
    type: Boolean,
    default: false,
  },
  busy: {
    type: Boolean,
    default: false,
  },
  selectedModeOnly: Boolean,
});

const emit = defineEmits([
  "update:modelValue",
  "request-product-selection",
  "open-product",
]);

function text(value) {
  return String(value ?? "").trim();
}

function quantityText(value) {
  const valueText = text(value);
  return valueText || "1";
}

function quantityInputText(value) {
  return value === null || value === undefined ? "1" : text(value);
}

function selectionType(value) {
  return ["single", "single_select", "单选"].includes(text(value).toLowerCase())
    ? "single"
    : "multiple";
}

function requiredValue(value) {
  if (value === true || value === 1) return true;
  return ["true", "1", "yes", "y", "是", "必选"].includes(text(value).toLowerCase());
}

function cloneGroups() {
  return (Array.isArray(props.modelValue) ? props.modelValue : []).map((group, groupIndex) => ({
    ...group,
    name: text(group?.name || group?.groupName),
    selectionType: selectionType(group?.selectionType || group?.selectionMode || group?.chooseType),
    required: requiredValue(group?.required ?? group?.isRequired),
    sortOrder: Number.isFinite(Number(group?.sortOrder)) ? Number(group.sortOrder) : groupIndex,
    items: (Array.isArray(group?.items) ? group.items : []).map((item, itemIndex) => ({
      ...item,
      productId: text(item?.productId || item?.optionProductId || item?.id),
      quantity: quantityInputText(item?.quantity),
      sortOrder: Number.isFinite(Number(item?.sortOrder)) ? Number(item.sortOrder) : itemIndex,
    })),
  }));
}

const groups = computed(() => cloneGroups());

function updateGroups(nextGroups) {
  emit("update:modelValue", nextGroups);
}

function addGroup() {
  const groups = cloneGroups();
  groups.push({
    name: "",
    selectionType: "multiple",
    required: false,
    sortOrder: groups.length,
    items: [],
  });
  updateGroups(groups);
}

function removeGroup(groupIndex) {
  const groups = cloneGroups().filter((_, index) => index !== groupIndex);
  groups.forEach((group, index) => { group.sortOrder = index; });
  updateGroups(groups);
}

function moveGroup(groupIndex, direction) {
  if (props.readonly || props.busy) return;
  const nextGroups = cloneGroups();
  const targetIndex = groupIndex + direction;
  if (!nextGroups[groupIndex] || targetIndex < 0 || targetIndex >= nextGroups.length) return;
  const [group] = nextGroups.splice(groupIndex, 1);
  nextGroups.splice(targetIndex, 0, group);
  nextGroups.forEach((item, index) => { item.sortOrder = index; });
  updateGroups(nextGroups);
}

function updateGroup(groupIndex, patch) {
  const groups = cloneGroups();
  if (!groups[groupIndex]) return;
  groups[groupIndex] = { ...groups[groupIndex], ...patch };
  updateGroups(groups);
}

function updateItemQuantity(groupIndex, itemIndex, value) {
  const groups = cloneGroups();
  const group = groups[groupIndex];
  if (!group?.items?.[itemIndex]) return;
  group.items[itemIndex].quantity = value;
  updateGroups(groups);
}

function removeItem(groupIndex, itemIndex) {
  const groups = cloneGroups();
  const group = groups[groupIndex];
  if (!group) return;
  group.items = group.items.filter((_, index) => index !== itemIndex);
  group.items.forEach((item, index) => { item.sortOrder = index; });
  updateGroups(groups);
}

function requestProductSelection(groupIndex) {
  emit("request-product-selection", { groupIndex });
}

function optionProduct(item) {
  return item?.product && typeof item.product === "object" ? item.product : item;
}

function productName(item) {
  const product = optionProduct(item);
  return text(product?.name || product?.shortName || product?.productId || product?.id) || "未命名产品";
}

function productShortName(item) {
  const product = optionProduct(item);
  return text(product?.shortName || product?.name || product?.productId || product?.id) || "未命名产品";
}

function productModel(item) {
  const product = optionProduct(item);
  return text(product?.model);
}

function productCode(item) {
  const product = optionProduct(item);
  return text(product?.kingdeeCode || product?.code);
}

function productImage(item) {
  const product = optionProduct(item);
  return text(product?.imageThumb || product?.imagePreview || product?.imageData);
}

function productTone(item) {
  const product = optionProduct(item);
  return product?.imageTone || "#eef4ff";
}

function openProduct(item) {
  const product = optionProduct(item);
  if (!text(product?.productId || product?.id)) return;
  emit("open-product", product);
}
</script>

<template>
  <div class="space-y-3" data-optional-groups>
    <div
      v-for="(group, groupIndex) in groups"
      :key="group.id || `optional-group-${groupIndex}`"
      class="overflow-hidden rounded-md border border-slate-200 bg-white"
    >
      <div class="flex flex-wrap items-center gap-2 border-b border-slate-100 bg-slate-50 px-3 py-2.5">
        <input
          v-if="!readonly"
          :value="group.name"
          class="h-8 min-w-[150px] flex-1 rounded-md border border-slate-200 bg-white px-2.5 text-sm font-semibold text-slate-800 outline-none transition focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
          placeholder="请输入选配组名称"
          maxlength="128"
          @input="updateGroup(groupIndex, { name: $event.target.value })"
        />
        <span v-else class="min-w-0 flex-1 truncate text-sm font-bold text-slate-900">{{ group.name || '未命名选配组' }}</span>

        <span
          v-if="readonly && selectedModeOnly"
          class="shrink-0 rounded border px-2 py-0.5 text-xs font-semibold"
          :class="group.selectionType === 'single' ? 'border-blue-100 bg-blue-50 text-blue-700' : 'border-violet-100 bg-violet-50 text-violet-700'"
        >{{ group.selectionType === 'single' ? '单选' : '多选' }}</span>
        <div v-else class="inline-flex shrink-0 rounded-md border border-slate-200 bg-white p-0.5">
          <button
            v-for="mode in [{ value: 'single', label: '单选' }, { value: 'multiple', label: '多选' }]"
            :key="mode.value"
            type="button"
            class="h-7 rounded px-2.5 text-xs font-semibold transition-colors"
            :class="group.selectionType === mode.value ? 'bg-blue-600 text-white' : 'text-slate-500 hover:bg-slate-100'"
            :disabled="readonly"
            @click="updateGroup(groupIndex, { selectionType: mode.value })"
          >
            {{ mode.label }}
          </button>
        </div>

        <label v-if="!readonly" class="inline-flex h-8 shrink-0 cursor-pointer items-center gap-1.5 rounded-md border border-slate-200 bg-white px-2.5 text-xs font-semibold text-slate-600">
          <input
            type="checkbox"
            class="h-3.5 w-3.5 accent-blue-600"
            :checked="group.required"
            @change="updateGroup(groupIndex, { required: $event.target.checked })"
          />
          必选
        </label>
        <span v-else class="rounded-full border border-slate-200 bg-white px-2 py-1 text-[11px] font-semibold text-slate-500">{{ group.required ? '必选' : '非必选' }}</span>

        <div v-if="!readonly" class="inline-flex shrink-0 items-center overflow-hidden rounded-md border border-slate-200 bg-white" role="group" aria-label="选配组排序">
          <button
            type="button"
            class="inline-flex h-8 w-8 items-center justify-center text-slate-500 transition-colors hover:bg-blue-50 hover:text-blue-600 disabled:cursor-not-allowed disabled:text-slate-300 disabled:hover:bg-white"
            aria-label="上移选配组"
            title="上移选配组"
            :disabled="busy || groupIndex === 0"
            @click="moveGroup(groupIndex, -1)"
          >
            <ChevronUp class="h-4 w-4" />
          </button>
          <button
            type="button"
            class="inline-flex h-8 w-8 items-center justify-center border-l border-slate-200 text-slate-500 transition-colors hover:bg-blue-50 hover:text-blue-600 disabled:cursor-not-allowed disabled:text-slate-300 disabled:hover:bg-white"
            aria-label="下移选配组"
            title="下移选配组"
            :disabled="busy || groupIndex === groups.length - 1"
            @click="moveGroup(groupIndex, 1)"
          >
            <ChevronDown class="h-4 w-4" />
          </button>
        </div>

        <button
          v-if="!readonly"
          type="button"
          class="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-slate-400 transition-colors hover:bg-red-50 hover:text-red-600"
          aria-label="删除选配组"
          title="删除选配组"
          @click="removeGroup(groupIndex)"
        >
          <Trash2 class="h-4 w-4" />
        </button>
      </div>

      <div class="space-y-2 p-3">
        <div
          v-for="(item, itemIndex) in group.items"
          :key="item.itemId || `${groupIndex}-${item.productId || item.id}-${itemIndex}`"
          class="flex min-w-0 items-center gap-2 rounded-md border border-slate-100 bg-slate-50/70 p-2"
        >
          <button
            type="button"
            class="flex min-w-0 flex-1 items-center gap-2 text-left"
            :title="[productName(item), productModel(item), productCode(item)].filter(Boolean).join(' · ')"
            @click.stop="openProduct(item)"
          >
            <span class="flex h-9 w-9 shrink-0 items-center justify-center overflow-hidden rounded-md border border-slate-200" :style="{ background: productTone(item) }">
              <img v-if="productImage(item)" :src="productImage(item)" alt="" class="h-full w-full object-contain" />
              <Package v-else class="h-4 w-4 text-blue-500" />
            </span>
            <span class="min-w-0 flex-1">
              <span class="block truncate text-sm font-semibold text-slate-800">{{ productShortName(item) }}</span>
              <span class="mt-0.5 block truncate text-xs text-slate-400">
                {{ [productName(item), productModel(item), productCode(item)].filter(Boolean).join(' · ') || item.productId || '-' }}
              </span>
            </span>
          </button>

          <label class="flex shrink-0 items-center gap-1.5 text-xs font-semibold text-slate-500">
            <span>数量</span>
            <input
              v-if="!readonly"
              :value="quantityInputText(item.quantity)"
              type="number"
              min="0.0001"
              step="0.0001"
              class="h-8 w-20 rounded-md border border-slate-200 bg-white px-2 text-center text-sm font-semibold text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
              @input="updateItemQuantity(groupIndex, itemIndex, $event.target.value)"
            />
            <span v-else class="min-w-[3rem] text-center text-sm font-semibold tabular-nums text-slate-700">{{ quantityText(item.quantity) }}</span>
          </label>
          <button
            v-if="!readonly"
            type="button"
            class="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-slate-400 transition-colors hover:bg-red-50 hover:text-red-600"
            aria-label="移除选配产品"
            title="移除选配产品"
            @click.stop="removeItem(groupIndex, itemIndex)"
          >
            <X class="h-3.5 w-3.5" />
          </button>
        </div>

        <div v-if="!group.items.length" class="py-4 text-center text-xs font-medium text-slate-400">暂无选配产品</div>
        <button
          v-if="!readonly"
          type="button"
          class="inline-flex h-8 items-center gap-1.5 rounded-md border border-blue-200 bg-blue-50 px-3 text-xs font-semibold text-blue-700 transition-colors hover:border-blue-300 hover:bg-blue-100"
          @click="requestProductSelection(groupIndex)"
        >
          <Plus class="h-3.5 w-3.5" />选择产品
        </button>
      </div>
    </div>

    <div v-if="readonly && !groups.length" class="py-4 text-center text-sm font-medium text-slate-400">暂无选配组</div>
    <button
      v-if="!readonly"
      type="button"
      class="inline-flex h-9 items-center gap-1.5 rounded-md bg-blue-600 px-3.5 text-xs font-semibold text-white transition-colors hover:bg-blue-700"
      @click="addGroup"
    >
      <Plus class="h-3.5 w-3.5" />新增选配组
    </button>
  </div>
</template>
