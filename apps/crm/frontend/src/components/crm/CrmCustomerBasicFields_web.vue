<script setup>
import { computed } from 'vue';
import CrmCustomerRegistryFields from './CrmCustomerRegistryFields_web.vue';
import CrmCustomerAddressFields from './CrmCustomerAddressFields.vue';
import CrmInfoCompleteness from './CrmInfoCompleteness_web.vue';
import { customerBasicCompleteness } from './customer-completeness_web.js';

const props = defineProps({
  selectedCustomer: { type: Object, required: true },
  form: { type: Object, required: true },
  editing: Boolean,
  disabled: Boolean,
  isCreatingCustomer: Boolean,
  nameHintsVisible: Boolean,
  customerFieldErrors: { type: Set, default: () => new Set() },
  customerCategoryLevel1Options: { type: Array, default: () => [] },
  customerCategoryLevel2Options: { type: Array, default: () => [] },
});
const emit = defineEmits(['category-level1', 'category-level2']);
const basicCompleteness = computed(() => customerBasicCompleteness(props.editing ? props.form : props.selectedCustomer));
function selectCustomerCategoryLevel1(value) { if (!props.disabled) emit('category-level1', value); }
function selectCustomerCategoryLevel2(value) { if (!props.disabled) emit('category-level2', value); }
</script>

<template>
<section :inert="disabled || undefined" aria-label="客户基础字段" class="min-w-0 rounded-lg border border-slate-200 bg-white p-3">
  <div class="mb-2 flex justify-end">
    <CrmInfoCompleteness label="基础信息" :value="basicCompleteness" />
  </div>
  <CrmCustomerRegistryFields class="mb-4" badges-in-header :model-value="editing ? form.registryProfile : selectedCustomer.registryProfile" :saved-profile="selectedCustomer.registryProfile" :show-errors="customerFieldErrors.has('registryProfile')" :editing="editing" :identity-locked="selectedCustomer.businessInfoLocked" :name-hints-visible="nameHintsVisible" :customer-id="isCreatingCustomer ? '' : selectedCustomer.id" :name="editing ? form.name : selectedCustomer.name" :saved-name="selectedCustomer.name" @update:name="form.name = $event" @update:model-value="form.registryProfile = $event">
  <template #name-hints>
      <slot name="name-hints" />
  </template>
</CrmCustomerRegistryFields>
<div class="grid grid-cols-2 gap-x-6 gap-y-3">
  <div data-customer-field="categoryLevel1Id" class="border-b py-2" :class="customerFieldErrors.has('categoryLevel1Id') ? 'border-red-200' : 'border-gray-50'">
    <p class="mb-0.5 text-xs" :class="customerFieldErrors.has('categoryLevel1Id') ? 'text-red-500' : 'text-slate-500'">客户一级分类 <span class="text-red-500">*</span></p>
    <div v-if="editing" class="mt-1 flex min-h-[32px] flex-wrap gap-1.5">
      <button
        v-for="option in customerCategoryLevel1Options"
        :key="option.value"
        type="button"
        class="inline-flex items-center rounded-md border px-2.5 py-1 text-xs transition-all"
        :class="form.categoryLevel1Id === option.value ? 'border-blue-300 bg-blue-50 text-blue-700' : customerFieldErrors.has('categoryLevel1Id') ? 'border-red-200 bg-red-50 text-red-600 hover:border-red-300' : 'border-gray-200 bg-gray-50 text-gray-600 hover:border-gray-300'"
        @click="selectCustomerCategoryLevel1(option.value)"
      >
        {{ option.label }}
      </button>
      <span v-if="!customerCategoryLevel1Options.length" class="text-sm text-gray-400">暂无分类</span>
    </div>
    <p v-else class="text-sm text-gray-800">{{ selectedCustomer.categoryLevel1 || '-' }}</p>
  </div>
  <div data-customer-field="categoryLevel2Id" class="border-b py-2" :class="customerFieldErrors.has('categoryLevel2Id') ? 'border-red-200' : 'border-gray-50'">
    <p class="mb-0.5 text-xs" :class="customerFieldErrors.has('categoryLevel2Id') ? 'text-red-500' : 'text-slate-500'">客户二级分类 <span class="text-red-500">*</span></p>
    <div v-if="editing" class="mt-1 flex min-h-[32px] flex-wrap gap-1.5">
      <button
        v-for="option in customerCategoryLevel2Options"
        :key="option.value"
        type="button"
        class="inline-flex items-center rounded-md border px-2.5 py-1 text-xs transition-all"
        :class="form.categoryLevel2Id === option.value ? 'border-blue-300 bg-blue-50 text-blue-700' : customerFieldErrors.has('categoryLevel2Id') ? 'border-red-200 bg-red-50 text-red-600 hover:border-red-300' : 'border-gray-200 bg-gray-50 text-gray-600 hover:border-gray-300'"
        @click="selectCustomerCategoryLevel2(option.value)"
      >
        {{ option.label }}
      </button>
      <span v-if="!form.categoryLevel1Id" class="text-sm text-gray-400">请先选择一级分类</span>
      <span v-else-if="!customerCategoryLevel2Options.length" class="text-sm text-gray-400">暂无二级分类</span>
    </div>
    <p v-else class="text-sm text-gray-800">{{ selectedCustomer.categoryLevel2 || '-' }}</p>
  </div>
  <CrmCustomerAddressFields class="col-span-2" :form="form" :customer="selectedCustomer" :editing="editing" :disabled="disabled" :errors="customerFieldErrors" />
  <div class="col-span-2 border-b border-gray-50 py-2">
    <p class="mb-0.5 text-xs text-slate-500">详细地址</p>
    <input v-if="editing" v-model="form.address" aria-label="详细地址" class="w-full rounded-md border border-gray-200 bg-white px-2 py-1 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" />
    <p v-else class="text-sm text-gray-800">{{ selectedCustomer.address }}</p>
  </div>
</div>
</section>
</template>
