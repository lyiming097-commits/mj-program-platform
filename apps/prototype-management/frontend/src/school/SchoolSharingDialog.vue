<script setup>
import { computed, ref } from 'vue';
import RecordDrawer from './ProjectEntryShell.vue';
import {schoolApi} from './api';
import { useSchoolSharing } from '../ui/school-sharing-state.js';
const props = defineProps({ projectId: String, identityKey: String, suspended: Boolean, abovePreview: Boolean });
const emit = defineEmits(['close', 'saved', 'dirty-change', 'busy-change', 'reload']);
const schoolSearch = ref('');
const { item, schools, versions, loading, busy, error, conflict, draft, dirty, blocked, changes, save, reload, discard } = useSchoolSharing(props, emit, {
  async load(id, signal) {
    const [project, sharing, schools] = await Promise.all([schoolApi.get(`projects/${id}/`,{signal}),schoolApi.get(`projects/${id}/school-sharing/`,{signal}),schoolApi.get('schools/?project=' + encodeURIComponent(id))]);
    return { project: { ...project, setupState:project.setup_state, sharing:{...sharing,canManage:sharing.can_manage}, versions:project.versions.filter(v=>v.status==='published'&&!v.deleted_at).map(v=>({...v,label:v.version_label||`V${v.number}`})) },schools };
  }, save: (id,payload) => schoolApi.put(`projects/${id}/school-sharing/`,payload),
});
const filteredSchools = computed(() => schools.value.filter(s => s.name.toLocaleLowerCase().includes(schoolSearch.value.toLocaleLowerCase())));
function refresh() { emit('reload'); }
defineExpose({discard,reload});
</script>
<template>
  <RecordDrawer title="学校开放" :subtitle="item?.name" :above-preview="abovePreview" :busy="busy" :suspended="suspended" :error="error" @close="emit('close')">
    <p v-if="loading" role="status">正在加载学校开放配置…</p>
    <form v-else-if="item" id="school-sharing-form" class="sharing-form" @submit.prevent="save">
      <p class="prototype-muted">所有开放学校共用所选版本。新版本发布后需管理员明确同步；曾开放的版本内容永久冻结。</p>
      <fieldset :disabled="blocked"><legend>开放学校</legend><input v-model="schoolSearch" type="search" aria-label="搜索开放学校" placeholder="搜索学校"/><div class="sharing-options"><label v-for="school in filteredSchools" :key="school.id"><input v-model="draft.schools" type="checkbox" :value="school.id" :disabled="!school.active && !draft.schools.includes(school.id)"/>{{ school.name }}{{ !school.active ? '（已停用）' : '' }}</label><p v-if="!filteredSchools.length" class="prototype-muted">没有匹配学校</p></div></fieldset>
      <fieldset :disabled="blocked"><legend>学校可见的已发布版本</legend><div class="sharing-options"><label v-for="version in versions" :key="version.id"><input v-model="draft.versions" type="checkbox" :value="version.id"/><span>{{ version.label }} <small>{{ version.notes }}</small></span></label><p v-if="!versions.length" class="prototype-muted">暂无可开放的已发布版本</p></div></fieldset>
      <section v-if="dirty" aria-label="学校开放变更摘要" class="sharing-summary"><h3>本次变更</h3><p v-for="[label, names] in changes" :key="label"><strong>{{ label }}：</strong>{{ names.join('、') }}</p><p v-if="!draft.schools.length">撤销全部学校及当前版本开放，历史冻结与记录保留。</p></section>
    </form>
    <p v-if="error" class="prototype-error" role="alert">{{ error }}</p>
    <button v-if="!loading && error" type="button" class="prototype-button" :disabled="busy" @click="refresh">{{ conflict ? '重新加载并核对' : '重新加载' }}</button>
    <template #footer><button type="button" class="prototype-button" :disabled="busy" @click="emit('close')">取消</button><button type="submit" form="school-sharing-form" class="prototype-button primary" :disabled="blocked || !dirty">{{ busy ? '保存中…' : '确认保存' }}</button></template>
  </RecordDrawer>
</template>
<style scoped>.sharing-form{display:grid;gap:20px}.sharing-form fieldset{margin:0;padding:12px;border:1px solid var(--mj-border);border-radius:6px;min-width:0}.sharing-form legend{font-weight:600}.sharing-options{display:grid;gap:12px;max-height:210px;overflow:auto;margin-top:12px}.sharing-options label{display:flex;align-items:flex-start;gap:8px;overflow-wrap:anywhere}.sharing-options input{flex-shrink:0;width:16px;height:16px;margin-top:3px}.sharing-options small{display:block;color:var(--mj-muted)}.sharing-summary{background:var(--mj-surface-soft,#f8fafc);padding:12px;border-radius:6px}.sharing-summary p{overflow-wrap:anywhere}</style>
