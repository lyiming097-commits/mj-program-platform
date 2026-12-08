<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import PeopleMultiSelect from './PeopleMultiSelect.vue';
import { internalApi } from './api';
const props = defineProps({ projectId: String, modelValue: { type: Array, default: () => [] }, inputId: String, disabled: Boolean, invalid: Boolean, describedBy: { type: String, default: 'internal-project-visibility-help school-error-visible_platform_user_ids' } });
const emit = defineEmits(['update:modelValue']);
const picker = ref(null);
const found = ref([]), cache = ref([]), keyword = ref(''), loading = ref(false), error = ref(''), offset = ref(0), total = ref(0);
let timer, sequence = 0;
const choices = computed(() => [...new Map([...props.modelValue, ...cache.value].map(person => [person.platform_user_id, person])).values()].map(person => ({ value: person.platform_user_id, label: person.name + (person.active === false ? '（已停用）' : ''), description: person.platform_user_id, person })));
function select(ids) { emit('update:modelValue', ids.map(id => choices.value.find(option => option.value === id)?.person).filter(Boolean)); }
async function fetchPeople(q, start, current) {
  try {
    const data = await internalApi.list('directory/employees/', { q, offset: start, ...(props.projectId ? { project: props.projectId } : {}) });
    if (current !== sequence) return;
    const people = data.items.map(person => ({ platform_user_id: person.userId, name: person.rawName || person.name, active: true }));
    found.value = start ? [...found.value, ...people] : people;
    cache.value = [...new Map([...cache.value, ...people].map(person => [person.platform_user_id, person])).values()];
    total.value = data.total; offset.value = start + 100;
  } catch (reason) { if (current === sequence) error.value = reason.message; }
  finally { if (current === sequence) loading.value = false; }
}
function search(q) {
  if (props.disabled) return;
  keyword.value = q; clearTimeout(timer); const current = ++sequence;
  loading.value = true; error.value = ''; found.value = []; offset.value = 0;
  timer = setTimeout(() => fetchPeople(q, 0, current), q ? 300 : 0);
}
function retry() { picker.value?.focusSearch(keyword.value); }
function more() { if (props.disabled || loading.value) return; picker.value?.focusSearch(keyword.value, false); loading.value = true; error.value = ''; void fetchPeople(keyword.value, offset.value, ++sequence); }
watch(() => props.disabled, value => { if (value) { sequence++; clearTimeout(timer); loading.value = false; } });
onBeforeUnmount(() => { sequence++; clearTimeout(timer); });
</script>
<template>
  <PeopleMultiSelect ref="picker" :model-value="modelValue.map(person => person.platform_user_id)" :options="choices" :visible-values="found.map(person => person.platform_user_id)" :input-id="inputId" aria-label="指定人员" :required="false" :described-by="describedBy" remote :loading="loading" :disabled="disabled" :invalid="invalid" @search="search" @update:model-value="select">
    <template #status><p v-if="error" class="prototype-field-error" role="alert">{{ error }} <button type="button" class="prototype-text-button" :disabled="disabled || loading" @click="retry">重试</button></p><button v-else-if="offset < total" type="button" :disabled="disabled || loading" @click="more">{{ loading ? '加载中…' : '加载更多人员' }}</button></template>
  </PeopleMultiSelect>
</template>
