<script setup>
import { computed, onBeforeUnmount, ref } from 'vue';
import PeopleMultiSelect from './PeopleMultiSelect.vue';
import { schoolApi } from './api';
const props = defineProps({ projectId: String, modelValue: { type: Array, default: () => [] }, people: { type: Array, default: () => [] }, inputId: String, disabled: Boolean, invalid: Boolean, menuZIndex: { type: Number, default: 1300 } });
const emit = defineEmits(['update:modelValue']);
const employees = ref([]), loading = ref(false), error = ref('');
let timer, sequence = 0; const keyword = ref('');
const key = person => person.platform_user_id ? `platform:${person.platform_user_id}` : `local:${person.id}`;
const choices = computed(() => {
  const people = new Map([...props.people.filter(p => p.active && !p.platform_user_id), ...props.modelValue].map(p => [key(p), p]));
  employees.value.forEach(p => people.set(`platform:${p.userId}`, { platform_user_id: p.userId, name: p.rawName || p.name, department: p.departmentName || p.departmentPath || '', active: true }));
  return [...people.values()].map(p => ({ value: key(p), label: p.name + (p.active === false ? '（已停用）' : ''), description: p.department || (p.platform_user_id ? '平台人员' : '本系统管理员'), person: p }));
});
const visible = computed(() => choices.value.filter(p => !keyword.value || (!p.person.platform_user_id && (p.person.name || '').includes(keyword.value)) || employees.value.some(e => `platform:${e.userId}` === p.value)));
// Selected options stay available for chip labels even while searching remotely.
function select(keys) { emit('update:modelValue', keys.map(value => choices.value.find(p => p.value === value)?.person).filter(Boolean)); }
function search(q) {
  keyword.value = q; clearTimeout(timer); const current = ++sequence; loading.value = true; employees.value = [];
  timer = setTimeout(async () => {
    try { const data = await schoolApi.list('directory/employees/', { q, ...(props.projectId ? { project: props.projectId } : {}) }); if (sequence === current) { employees.value = data.items; error.value = ''; } }
    catch (reason) { if (sequence === current) { error.value = reason.message; employees.value = []; } }
    finally { if (sequence === current) loading.value = false; }
  }, q ? 250 : 0);
}
onBeforeUnmount(() => { clearTimeout(timer); sequence++; });
</script>
<template>
  <PeopleMultiSelect :menu-z-index="menuZIndex" :model-value="modelValue.map(key)" :options="choices" :visible-values="visible.map(p => p.value)" remote :loading="loading" :disabled="disabled" :invalid="invalid" :input-id="inputId" aria-label="负责人" @search="search" @update:model-value="select" />
  <p v-if="error" class="prototype-field-error" role="alert">{{ error }}<button type="button" class="prototype-text-button" @click="search(keyword)">重试</button></p>
</template>
