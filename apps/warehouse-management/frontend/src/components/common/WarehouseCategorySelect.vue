<script setup>
import {computed} from 'vue';
import WarehouseSearchSelect from './WarehouseSearchSelect.vue';
import {useMaterialCategories} from '@/composables/useMaterialCategories.js';
import {categoryOptions} from '@/data/materialCategories.js';
const props = defineProps({modelValue:{type:String,default:''}, assignable:Boolean, pending:Boolean, required:Boolean, disabled:Boolean, clearable:{type:Boolean,default:true},
  label:{type:String,default:'物料分类'}, disabledReason:{type:String,default:''}});
const emit = defineEmits(['update:modelValue']);
const {nodes, loading, error, reload} = useMaterialCategories();
const options = computed(() => categoryOptions(nodes.value, props));
</script>
<template>
  <div class="wm-category-select">
    <WarehouseSearchSelect :model-value="modelValue" :options="options" :aria-label="label" :required="required" :clearable="clearable" :disabled="disabled || loading" :disabled-reason="loading ? '正在读取分类，请稍候' : disabledReason" :placeholder="loading ? '正在读取分类…' : assignable ? '选择分类' : '全部分类'" @update:model-value="emit('update:modelValue', $event)" />
    <small v-if="error" role="alert">{{ error }} <button type="button" class="wm-link-button" @click="reload">重试</button></small>
  </div>
</template>
<style scoped>.wm-category-select{min-width:0;width:100%}.wm-category-select small{color:#dc2626}</style>
