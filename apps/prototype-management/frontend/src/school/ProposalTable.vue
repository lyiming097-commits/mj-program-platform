<script setup>
import PeopleSummary from './PeopleSummary.vue';
import { computed, ref, watch } from 'vue';
import ProposalTypeBadge from '../components/ProposalTypeBadge.vue';
import { proposalTypeOptions } from '../ui/proposal-types.js';
import { proposalVersionFilter, proposalRowVersionLabel } from '../ui/proposal-version-filter.js';
import SchoolFilterSelect from './SchoolFilterSelect.vue';
import { useTablePan } from './useTablePan';
import { openRecordFromRow } from './record-navigation';
import { label, proposalStatuses, proposalTime as time } from './api';
import './proposals.css';
const tablePan = useTablePan();
const props = defineProps({ items: { type: Array, default: () => [] }, loading: Boolean, error: String, page: { type: Number, default: 1 }, projectOnly: Boolean, filters: { type: Object, default: () => ({}) }, schools: { type: Array, default: () => [] }, projects: { type: Array, default: () => [] }, people: { type: Array, default: () => [] }, owners: { type: Array, default: () => [] }, selected: String, versions: Array, versionFilter: String, versionFilterDisabled: Boolean });
const emit = defineEmits(['open', 'retry', 'filter', 'version-filter-change']);
const selectedVersion = computed(() => proposalVersionFilter(props.versions, props.versionFilter));
const search = ref('');
watch(() => props.filters.q, value => search.value = value || '', { immediate: true });
const columns = computed(() => [
  { key: 'sequence', label: '序号', width: 48 }, { key: 'title', label: '标题', width: 250 },
  { key: 'proposal_type', label: '提议类型', width: 130 },
  ...(props.versions ? [{ key: 'version', label: '版本', width: 180 }] : []),
  ...(!props.projectOnly ? [{ key: 'school', label: '学校', width: 170 }, { key: 'project', label: '所属项目', width: 170 }] : []),
  { key: 'status', label: '提议阶段', width: 135 },
  { key: 'creator', label: '发起人', width: 150 }, { key: 'assignee', label: '负责人', width: 150 },
  { key: 'created', label: '发起时间', width: 170 }, { key: 'expected', label: '期望完成时间', width: 180 }, { key: 'actions', label: '操作', width: 80 },
]);
</script>
<template>
  <div v-on="tablePan" class="prototype-table-scroll proposal-scroll" tabindex="0" role="region" :aria-label="projectOnly ? '项目提议表格，可横向滚动' : '校方提议表格，可横向滚动'" :aria-busy="loading" @keydown.left.self.prevent="$event.currentTarget.scrollLeft -= 100" @keydown.right.self.prevent="$event.currentTarget.scrollLeft += 100">
    <table class="proposal-ui-table" :class="{ 'is-project': projectOnly }" :style="{ minWidth: `${columns.reduce((sum, col) => sum + col.width, 0)}px`, '--proposal-sequence-width': `${columns[0].width}px` }">
      <caption class="sr-only">{{ projectOnly ? '当前项目提议列表' : '校方提议列表' }}</caption><colgroup><col v-for="column in columns" :key="column.key" :style="{ width: column.key === 'title' ? undefined : `${column.width}px` }" /></colgroup>
      <thead><tr><th v-for="column in columns" :key="column.key" scope="col">{{ column.label }}</th></tr><tr class="proposal-filter-row"><td v-for="column in columns" :key="column.key">
        <input v-if="column.key === 'title'" v-model="search" type="search" class="proposal-text-filter" :class="{ 'is-active': !!search.trim() }" aria-label="搜索提议" placeholder="搜索标题或详情" @keydown.enter.prevent="emit('filter', 'q', search)" @change="emit('filter', 'q', search)" />
        <SchoolFilterSelect v-else-if="column.key === 'proposal_type'" :model-value="filters.proposal_type || ''" :options="proposalTypeOptions" aria-label="提议类型筛选" placeholder="全部类型" @update:model-value="emit('filter', 'proposal_type', $event === 'all' ? '' : $event)"/>
          <SchoolFilterSelect v-else-if="column.key === 'version'" :model-value="selectedVersion.value" :options="selectedVersion.options" aria-label="提议版本筛选" placeholder="暂无已发布版本" :disabled="versionFilterDisabled || !selectedVersion.options.length" :menu-z-index="180" @update:model-value="emit('version-filter-change', $event || 'all')"/>
          <SchoolFilterSelect v-else-if="column.key === 'school'" :model-value="filters.school || ''" :options="schools.map(item => ({ value: item.id, label: `${item.name}${item.username ? ` (${item.username})` : ''}${item.active === false ? '（已停用）' : ''}` }))" aria-label="提议学校筛选" placeholder="全部学校" @update:model-value="emit('filter', 'school', $event)" />
        <SchoolFilterSelect v-else-if="column.key === 'project'" :model-value="filters.project || ''" :options="projects.map(item => ({ value: item.id, label: `${item.name}${item.username ? ` (${item.username})` : ''}${item.active === false ? '（已停用）' : ''}` }))" aria-label="提议项目筛选" placeholder="全部项目" @update:model-value="emit('filter', 'project', $event)" />
        <SchoolFilterSelect v-else-if="column.key === 'status'" :model-value="filters.status || ''" :options="proposalStatuses" aria-label="提议状态筛选" placeholder="全部阶段" @update:model-value="emit('filter', 'status', $event)" />
        <SchoolFilterSelect v-else-if="column.key === 'creator' && !projectOnly" :model-value="filters.creator || ''" :options="people.map(item => ({ value: item.id, label: `${item.name}${item.username ? ` (${item.username})` : ''}${item.active === false ? '（已停用）' : ''}` }))" aria-label="发起人筛选" placeholder="全部发起人" @update:model-value="emit('filter', 'creator', $event)" />
        <SchoolFilterSelect v-else-if="column.key === 'assignee' && !projectOnly" :model-value="filters.assignee || ''" :options="owners.map(item => ({ value: item.id, label: `${item.name}${item.username ? ` (${item.username})` : ''}${item.active === false ? '（已停用）' : ''}` }))" aria-label="负责人筛选" placeholder="全部负责人" @update:model-value="emit('filter', 'assignee', $event)" />
      </td></tr></thead><tbody>
        <tr v-if="loading"><td :colspan="columns.length" class="proposal-table-state" role="status">正在加载提议…</td></tr>
        <tr v-else-if="$slots['version-state']"><td :colspan="columns.length" class="proposal-table-state"><slot name="version-state"/></td></tr>
        <tr v-else-if="error"><td :colspan="columns.length" class="proposal-table-state"><p class="prototype-error" role="alert">{{ error }}</p><button type="button" class="prototype-button" @click="emit('retry')">重试</button></td></tr>
        <tr v-else-if="!items.length"><td :colspan="columns.length" class="proposal-table-state">暂无符合条件的提议</td></tr>
        <tr v-for="(item, index) in loading || error ? [] : items" :key="item.id" :data-proposal-id="item.id" :class="{ 'is-selected': selected === item.id }" @click="openRecordFromRow($event, () => emit('open', item.id))">
          <td>{{ (page - 1) * 20 + index + 1 }}</td><td><button type="button" class="prototype-record-name proposal-record-link" :title="item.title" @click="emit('open', item.id)"><span class="proposal-title-text">{{ item.title }}</span></button></td>
          <td><ProposalTypeBadge :type="item.proposal_type"/></td>
          <td v-if="versions"><span class="proposal-cell" :title="proposalRowVersionLabel(item, versions)">{{ proposalRowVersionLabel(item, versions) }}</span></td>
          <td v-if="!projectOnly"><span class="proposal-cell" :title="item.school_name">{{ item.school_name }}</span></td><td v-if="!projectOnly"><span class="proposal-cell" :title="item.project_name">{{ item.project_name }}</span></td>
          <td><span class="proposal-badge" :class="item.status">{{ label(item.status, proposalStatuses) }}</span></td>
          <td><span class="proposal-cell" :title="item.creator_name">{{ item.creator_name }}</span></td><td><PeopleSummary :people="item.assignees" :fallback="item.assignee_name" @open="emit('open', item.id)"/></td><td class="proposal-time-cell">{{ time(item.created_at) }}</td><td class="proposal-time-cell">{{ item.expected_date || '—' }}</td><td><button type="button" class="prototype-text-button proposal-view-button" @click="emit('open', item.id)">查看</button></td>
        </tr>
      </tbody>
    </table>
    <slot name="more"/>
  </div>
</template>
