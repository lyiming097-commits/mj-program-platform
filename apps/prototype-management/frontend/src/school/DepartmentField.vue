<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import PeopleMultiSelect from './PeopleMultiSelect.vue';
import { internalApi } from './api';
const props = defineProps({ projectId: String, modelValue: { type: [String, Array], default: () => [] }, selectedDepartments: { type: Array, default: () => [] }, inputId: String, describedBy: { type: String, default: '' }, disabled: Boolean, invalid: Boolean, compact: Boolean, required: { type: Boolean, default: true }, label: { type: String, default: '归属部门' }, placeholder: { type: String, default: '搜索部门，可多选' } });
const emit = defineEmits(['update:modelValue']);
const rows = ref([]), loading = ref(false), error = ref('');
let generation = 0;
const selected = computed(() => Array.isArray(props.modelValue) ? props.modelValue : props.modelValue.split(',').filter(Boolean));
const options = computed(() => {
  const found = new Map(props.selectedDepartments.map(row => [row.id, row]));
  rows.value.forEach(row => found.set(row.id, row));
  selected.value.forEach(id => { if (!found.has(id)) found.set(id, { id, name: `未知部门（${id}）` }); });
  const values = [...found.values()], counts = new Map();
  values.forEach(row => counts.set(row.name, (counts.get(row.name) || 0) + 1));
  return values.map(row => ({ value: row.id, label: counts.get(row.name) > 1 ? `${row.name}（${row.id}）` : row.name, pinyin: row.pinyin, pinyinInitials: row.pinyin_initials }));
});
function change(values) { emit('update:modelValue', props.compact ? values.join(',') : values); }
async function load() {
  const current = ++generation; loading.value = true; error.value = ''; const found = []; let revision;
  try { for (let offset = 0; ; offset += 100) { const data = await internalApi.list('directory/departments/', { offset, ...(props.projectId ? { project: props.projectId } : {}) }); if (current !== generation) return; if (offset && data.org_revision !== revision) throw new Error('组织架构已更新，请重试加载部门。'); revision = data.org_revision; found.push(...data.items); if (offset + 100 >= data.total || !data.items.length) break; } if (current === generation) rows.value = found; }
  catch (reason) { if (current === generation) { rows.value = []; error.value = reason.message; } }
  finally { if (current === generation) loading.value = false; }
}
onMounted(load); onBeforeUnmount(() => generation++);
</script>
<template><div><PeopleMultiSelect directory-search :model-value="selected" :options="options" :input-id="inputId" :described-by="describedBy" :aria-label="label" :placeholder="placeholder" :compact="compact" :required="required && !compact" unit="个部门" loading-text="正在加载部门…" empty-text="没有匹配的部门，请更换关键词。" :disabled="disabled || loading || !!error" :loading="loading" :invalid="invalid" @update:model-value="change"/><p v-if="error" class="prototype-error" role="alert">{{ error }} <button type="button" class="prototype-text-button" :disabled="disabled || loading" @click="load">重试</button></p></div></template>
