<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import PeopleMultiSelect from '../PeopleMultiSelect.vue';
import type { Member, Person, Service } from './contracts';
const props = defineProps<{ modelValue: Member[]; service: Service; inputId: string; disabled?: boolean; invalid?: boolean }>();
const emit = defineEmits<{ 'update:modelValue': [Member[]]; 'permission-lost': [] }>();
const candidates = ref<Person[]>([]), loading = ref(false), error = ref(''), keyword = ref('');
let controller: AbortController | undefined, timer: ReturnType<typeof setTimeout> | undefined, generation = 0;
const choices = computed(() => [...new Map([...props.modelValue.map(p => ({ id: p.userId, name: p.name, active: p.active })), ...candidates.value].map(p => [p.id, p])).values()]);
const options = computed(() => choices.value.map(p => ({ value: p.id, label: p.name + (p.active ? '' : '（已停用）') })));
function select(ids: string[]) {
  if (props.disabled) return;
  emit('update:modelValue', ids.map(id => choices.value.find(p => p.id === id)).filter((p): p is Person => !!p).map(p => ({ userId: p.id, name: p.name, active: p.active })));
}
function search(query: string) {
  keyword.value = query; clearTimeout(timer); controller?.abort();
  const token = ++generation; candidates.value = []; error.value = '';
  if (props.disabled) { loading.value = false; return; }
  loading.value = true;
  timer = setTimeout(async () => {
    const request = controller = new AbortController();
    try {
      const result = await props.service.members(request.signal, query.trim());
      if (token === generation && !request.signal.aborted) candidates.value = (result.candidates || []).filter(p => p.active);
    } catch (cause) {
      if (token !== generation || request.signal.aborted) return;
      error.value = (cause as Error).message;
      const failure = cause as { status?: number; code?: number | string };
      if ([401, 403, 404].includes(Number(failure.status || failure.code))) emit('permission-lost');
    } finally { if (token === generation) loading.value = false; }
  }, query ? 250 : 0);
}
function stop() { generation++; clearTimeout(timer); controller?.abort(); loading.value = false; candidates.value = []; }
watch(() => props.disabled, value => { if (value) stop(); });
onBeforeUnmount(stop);
</script>
<template>
  <PeopleMultiSelect :input-id="inputId" :model-value="modelValue.map(p => p.userId)" :options="options" :visible-values="candidates.map(p => p.id)" aria-label="协作者" :required="false" remote :loading="loading" :disabled="disabled" :invalid="invalid" :described-by="error ? `${inputId}-error` : undefined" placeholder="搜索并选择协作者，可多选" @search="search" @update:model-value="select">
    <template #status><p v-if="error" :id="`${inputId}-error`" role="alert" class="collaborator-field-error">{{ error }} <button type="button" :disabled="disabled || loading" @click="search(keyword)">重试搜索</button></p></template>
  </PeopleMultiSelect>
</template>
<style scoped>
.collaborator-field-error { color:var(--mj-danger,#dc2626); font-size:12px; margin:6px 0 0; }
.collaborator-field-error button { color:var(--mj-primary,#2563eb); border:0; background:transparent; font:inherit; cursor:pointer; }
</style>
