import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue';

// Adapters normalize wire casing at the application boundary.
export function useSchoolSharing(props, emit, adapter) {
  const item = ref(null), availableSchools = ref([]), loading = ref(true), busy = ref(false), error = ref(''), conflict = ref(false);
  const draft = reactive({ schools: [], versions: [] });
  const baseline = ref('');
  let generation = 0, controller;
  const signature = () => JSON.stringify([[...draft.schools].sort(), [...draft.versions].sort()]);
  const dirty = computed(() => !!baseline.value && baseline.value !== signature());
  const selected = computed(() => item.value?.sharing || { schools: [], versions: [] });
  const schools = computed(() => [...new Map([...availableSchools.value, ...selected.value.schools].map(s => [s.id, s])).values()]);
  const versions = computed(() => item.value?.versions || []);
  const changes = computed(() => {
    const oldSchools = selected.value.schools.map(s => s.id), oldVersions = selected.value.versions.map(v => v.id);
    return [
      ['新增学校', draft.schools.filter(id => !oldSchools.includes(id)).map(id => schools.value.find(s => s.id === id)?.name || id)],
      ['撤销学校', oldSchools.filter(id => !draft.schools.includes(id)).map(id => schools.value.find(s => s.id === id)?.name || id)],
      ['新增开放版本', draft.versions.filter(id => !oldVersions.includes(id)).map(id => versions.value.find(v => v.id === id)?.label || id)],
      ['撤销开放版本', oldVersions.filter(id => !draft.versions.includes(id) || !draft.schools.length).map(id => versions.value.find(v => v.id === id)?.label || id)],
    ].filter(([, values]) => values.length);
  });
  const blocked = computed(() => busy.value || loading.value || conflict.value || !item.value?.sharing.canManage || props.suspended);
  function discard() {
    draft.schools = selected.value.schools.map(s => s.id);
    draft.versions = selected.value.versions.map(v => v.id);
    baseline.value = signature();
  }
  async function load() {
    const request = ++generation, identity = props.identityKey;
    controller?.abort(); controller = new AbortController();
    loading.value = true; error.value = '';
    try {
      const data = await adapter.load(props.projectId, controller.signal);
      if (request !== generation || identity !== props.identityKey) return;
      item.value = data.project; availableSchools.value = data.schools;
      discard(); conflict.value = false;
    } catch (reason) {
      if (request === generation && reason.name !== 'AbortError') error.value = reason.message;
    } finally { if (request === generation) loading.value = false; }
  }
  async function save() {
    if (blocked.value || !dirty.value) return;
    error.value = '';
    if (draft.schools.length && !draft.versions.length) {
      error.value = '请至少选择一个已发布版本。'; return;
    }
    const addsSchools = draft.schools.some(id => !selected.value.schools.some(s => s.id === id));
    const addsVersions = draft.schools.length && draft.versions.some(id => !selected.value.versions.some(v => v.id === id));
    if (item.value.setupState !== 'ready' && (addsSchools || addsVersions)) {
      error.value = '请先完成内部可见范围配置，再新增学校或扩大开放版本。当前仍可撤销或缩小开放范围。'; return;
    }
    if (draft.schools.some(id => schools.value.find(s => s.id === id)?.active === false)) {
      error.value = '所选学校已停用，请移除后重新保存。'; return;
    }
    const request = generation, identity = props.identityKey;
    busy.value = true;
    try {
      await adapter.save(props.projectId, {
        revision: item.value.sharing.revision, school_ids: [...draft.schools],
        versions: draft.schools.length ? draft.versions.map(id => ({ id, revision: versions.value.find(v => v.id === id).revision })) : [],
      });
      if (request !== generation || identity !== props.identityKey) return;
      baseline.value = signature(); busy.value = false; emit('saved');
    } catch (reason) {
      if (request !== generation) return;
      error.value = reason.message; conflict.value = (reason.code || reason.status) === 409;
    } finally { if (request === generation) busy.value = false; }
  }
  watch(dirty, v => emit('dirty-change', v), { flush: 'sync' });
  watch(busy, v => emit('busy-change', v), { flush: 'sync' });
  watch(() => props.projectId, load, { immediate: true });
  watch(() => props.identityKey, () => { generation++; controller?.abort(); discard(); busy.value = false; emit('close'); });
  onBeforeUnmount(() => { generation++; controller?.abort(); emit('busy-change', false); emit('dirty-change', false); });
  return { item, schools, versions, loading, busy, error, conflict, draft, dirty, blocked, changes, save, reload: load, discard };
}
