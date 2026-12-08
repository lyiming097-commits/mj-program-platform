<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Building2, ChevronDown, LoaderCircle, Plus, Search, ShieldCheck, UserMinus, UserRound, X } from '@lucide/vue'
import { matchesDirectorySearchKeyword } from '@platform-ui/directory-search.js'
import CenteredApprovalDialog from './CenteredApprovalDialog.vue'
import { flattenPermissionDepartments, permissionSources } from './permission-settings'
import type { PermissionDepartment, PermissionEmployee, PermissionRule } from './permission-settings'

const props = defineProps<{
  items: PermissionRule[]; departments: PermissionDepartment[]; employees: PermissionEmployee[];
  loading: boolean; busy: boolean; ready: boolean; dirty: boolean; conflict: boolean; error: string; notice: string;
}>()
const emit = defineEmits<{ 'update:items': [PermissionRule[]]; save: []; reload: [] }>()
const picker = ref<'department' | 'employee' | ''>('')
const keyword = ref('')
const expanded = ref<string[]>([])
const disabled = computed(() => props.busy || props.loading || !props.ready)
const rules = computed(() => props.items.filter(rule => rule.permission === 'admin'))
const departments = computed(() => flattenPermissionDepartments(props.departments))
const departmentSources = computed(() => rules.value.filter(rule => ['department', 'departmentSub'].includes(rule.scopeType)))
const employeeSources = computed(() => rules.value.filter(rule => rule.scopeType === 'employee'))
const excluded = computed(() => rules.value.filter(rule => rule.scopeType === 'excludedEmployee'))
const groups = computed(() => [
  { id: 'department' as const, name: '部门', icon: Building2, rows: departmentSources.value },
  { id: 'employee' as const, name: '人员', icon: UserRound, rows: employeeSources.value },
])
const members = computed(() => props.employees.flatMap(employee => {
  if (excluded.value.some(rule => rule.targetId === employee.userId)) return []
  const sources = permissionSources(employee, rules.value, departments.value)
  return sources.length ? [{ ...employee, sourceText: sources.map(rule => rule.scopeType === 'employee' ? '直接授权' : `${sourceName(rule)}${rule.scopeType === 'departmentSub' ? '（含下级）' : ''}`).join(' / ') }] : []
}))
function sourceName(rule: PermissionRule) {
  return (['department', 'departmentSub'].includes(rule.scopeType)
    ? departments.value.find(item => item.id === rule.targetId)?.name
    : props.employees.find(item => item.userId === rule.targetId)?.name) || rule.targetName || rule.targetId
}
function departmentText(employee: PermissionEmployee) { return employee.departments.map(dept => dept.name || dept.deptId).join(' / ') || '未分配部门' }
function departmentMatches(dept: PermissionDepartment) {
  return matchesDirectorySearchKeyword(keyword.value, { names: dept.name, ids: dept.id, pinyin: dept.pinyin, pinyinInitials: dept.pinyinInitials })
}
const visibleDepartments = computed(() => departments.value.filter(dept => {
  if (keyword.value.trim()) return departmentMatches(dept) || departments.value.some(child => child.ancestors.includes(dept.id) && departmentMatches(child))
  return dept.ancestors.every(id => expanded.value.includes(id))
}))
const visibleEmployees = computed(() => props.employees.filter(person => matchesDirectorySearchKeyword(keyword.value, {
  names: [person.name, ...person.departments.map(dept => dept.name || '')], ids: person.userId, pinyin: person.pinyin, pinyinInitials: person.pinyinInitials,
})))
function inherited(dept: typeof departments.value[number]) { return departmentSources.value.some(rule => rule.scopeType === 'departmentSub' && dept.ancestors.includes(rule.targetId)) }
function departmentSelected(id: string) { return departmentSources.value.some(rule => rule.targetId === id) }
function includesChildren(id: string) { return departmentSources.value.some(rule => rule.targetId === id && rule.scopeType === 'departmentSub') }
function personSelected(id: string) { return employeeSources.value.some(rule => rule.targetId === id) }
function commit(items: PermissionRule[]) { if (!disabled.value) emit('update:items', items) }
function removeRule(rule: PermissionRule) { commit(props.items.filter(item => item !== rule)) }
function toggleDepartment(dept: PermissionDepartment, includeChildren?: boolean) {
  const remaining = props.items.filter(rule => !(rule.permission === 'admin' && ['department', 'departmentSub'].includes(rule.scopeType) && rule.targetId === dept.id))
  if (includeChildren !== undefined || !departmentSelected(dept.id)) remaining.push({ permission: 'admin', scopeType: includeChildren ? 'departmentSub' : 'department', targetId: dept.id, targetName: dept.name })
  commit(remaining)
}
function togglePerson(person: PermissionEmployee) {
  if (personSelected(person.userId)) return commit(props.items.filter(rule => !(rule.permission === 'admin' && rule.scopeType === 'employee' && rule.targetId === person.userId)))
  commit([...props.items.filter(rule => !(rule.permission === 'admin' && rule.scopeType === 'excludedEmployee' && rule.targetId === person.userId)), { permission: 'admin', scopeType: 'employee', targetId: person.userId, targetName: person.name }])
}
function exclude(person: PermissionEmployee) {
  commit([...props.items, { permission: 'admin', scopeType: 'excludedEmployee', targetId: person.userId, targetName: person.name }])
}
function openPicker(scope: 'department' | 'employee') {
  if (disabled.value) return
  keyword.value = ''
  expanded.value = departments.value.map(dept => dept.id)
  picker.value = scope
}
function toggleExpanded(id: string) { expanded.value = expanded.value.includes(id) ? expanded.value.filter(value => value !== id) : [...expanded.value, id] }
watch(disabled, value => { if (value) picker.value = '' })
</script>

<template>
  <section class="permission-desktop" aria-label="权限设置" :aria-busy="busy || loading">
    <header class="permission-heading">
      <div><h2>权限分配</h2><p role="status">{{ busy ? '正在保存…' : dirty ? '有未保存的修改' : notice || '按部门和人员配置总管理员权限' }}</p></div>
      <button type="button" class="permission-primary" :disabled="disabled || !dirty || conflict" @click="emit('save')"><LoaderCircle v-if="busy" class="permission-spinner" :size="16" />{{ busy ? '保存中…' : notice && !dirty ? '已保存' : '保存权限' }}</button>
    </header>
    <div v-if="error" class="permission-feedback" role="alert"><span>{{ error }}</span><button type="button" :disabled="busy || loading" @click="emit('reload')">重新加载</button></div>
    <p v-if="loading" class="permission-empty" role="status"><LoaderCircle class="permission-spinner" :size="18" />正在加载权限…</p>
    <div v-else-if="ready" class="permission-body" :inert="busy ? true : undefined">
      <div class="permission-grid">
        <aside class="permission-column">
          <header><h3>权限选择</h3></header>
          <div class="permission-role">
            <div><ShieldCheck :size="16" /><strong>总管理员</strong><span class="permission-count">{{ members.length }} 人</span></div>
            <p>负责审批流程和权限管理。</p><small>配置来源 {{ departmentSources.length + employeeSources.length }}</small>
          </div>
        </aside>
        <section class="permission-column">
          <header><h3>人员配置</h3><p>总管理员</p></header>
          <div class="permission-sources-scroll">
            <section v-for="group in groups" :key="group.id" class="permission-source-group">
              <header><h4><component :is="group.icon" :size="16" />{{ group.name }}</h4><button type="button" class="permission-primary" :aria-label="`添加${group.name}管理员`" :disabled="disabled" @click="openPicker(group.id)"><Plus :size="14" />添加</button></header>
              <div class="permission-chips">
                <span v-for="rule in group.rows" :key="`${rule.scopeType}:${rule.targetId}`" class="permission-chip">
                  <span :title="sourceName(rule)">{{ sourceName(rule) }}</span><small v-if="rule.scopeType === 'departmentSub'" class="permission-sub-badge">含下级</small>
                  <button type="button" :aria-label="`移除${sourceName(rule)}`" :disabled="disabled" @click="removeRule(rule)"><X :size="14" /></button>
                </span>
                <p v-if="!group.rows.length" class="permission-muted">未添加{{ group.name }}</p>
              </div>
            </section>
            <section v-if="excluded.length" class="permission-source-group">
              <header><h4>已排除人员</h4><span class="permission-count">{{ excluded.length }} 人</span></header>
              <div class="permission-chips"><span v-for="rule in excluded" :key="rule.targetId" class="permission-chip is-excluded"><span>{{ sourceName(rule) }}</span><button type="button" :aria-label="`恢复${sourceName(rule)}`" :disabled="disabled" @click="removeRule(rule)">恢复</button></span></div>
            </section>
          </div>
        </section>
        <section class="permission-column permission-effective-column">
          <header><div><h3><UserRound :size="16" />具体人员</h3><p>总管理员</p></div><span class="permission-count">{{ members.length }} 人</span></header>
          <div class="permission-table-scroll" tabindex="0" role="region" aria-label="总管理员具体人员列表">
            <table><caption class="sr-only">总管理员具体人员</caption><colgroup><col class="permission-name-col" /><col /><col /><col class="permission-action-col" /></colgroup>
              <thead><tr><th scope="col">姓名</th><th scope="col">所在部门</th><th scope="col">权限来源</th><th scope="col">操作</th></tr></thead>
              <tbody><tr v-for="person in members" :key="person.userId"><td><div class="permission-person"><span class="permission-avatar" aria-hidden="true">{{ person.name.slice(0, 1) }}</span><div><strong>{{ person.name }}</strong><small :title="person.userId">{{ person.userId }}</small></div></div></td><td><span :title="departmentText(person)">{{ departmentText(person) }}</span></td><td><span :title="person.sourceText">{{ person.sourceText }}</span></td><td><button type="button" class="permission-text-action" :aria-label="`排除${person.name}`" :disabled="disabled" @click="exclude(person)"><UserMinus :size="14" />排除</button></td></tr>
              <tr v-if="!members.length"><td colspan="4" class="permission-table-empty">暂无人员</td></tr></tbody>
            </table>
          </div>
        </section>
      </div>
    </div>
  </section>

  <CenteredApprovalDialog v-if="picker" :label="picker === 'department' ? '添加部门' : '添加人员'" wide @close="picker = ''">
    <section class="permission-picker">
      <header><h2>{{ picker === 'department' ? '添加部门' : '添加人员' }}</h2><button type="button" aria-label="关闭选择" @click="picker = ''"><X :size="20" /></button></header>
      <label class="permission-search"><Search :size="16" /><input v-model="keyword" autofocus :aria-label="picker === 'department' ? '搜索部门' : '搜索人员'" :placeholder="picker === 'department' ? '搜索部门名称、编号或拼音' : '搜索姓名、账号或拼音'" /></label>
      <div v-if="picker === 'department'" class="permission-picker-list">
        <div class="permission-department-head"><span>部门</span><span>包含子部门</span></div>
        <div v-for="dept in visibleDepartments" :key="dept.id" class="permission-department-option">
          <div :style="{ '--department-depth': dept.ancestors.length }"><button v-if="dept.children?.length" type="button" class="permission-expand" :aria-label="`${expanded.includes(dept.id) ? '收起' : '展开'}${dept.name}`" :aria-expanded="Boolean(keyword.trim()) || expanded.includes(dept.id)" @click="toggleExpanded(dept.id)"><ChevronDown :size="16" :class="{ collapsed: !keyword.trim() && !expanded.includes(dept.id) }" /></button><span v-else class="permission-expand-spacer" /><label><input type="checkbox" :aria-label="`${dept.name}部门`" :checked="departmentSelected(dept.id) || inherited(dept)" :disabled="disabled || inherited(dept)" @change="toggleDepartment(dept)" /><span>{{ dept.name }}</span></label></div>
          <label><input type="checkbox" :aria-label="`${dept.name}包含子部门`" :checked="includesChildren(dept.id) || inherited(dept)" :disabled="disabled || inherited(dept)" @change="toggleDepartment(dept, ($event.target as HTMLInputElement).checked)" />包含</label>
        </div>
        <p v-if="!visibleDepartments.length" class="permission-table-empty">无匹配部门</p>
      </div>
      <div v-else class="permission-picker-list">
        <label v-for="person in visibleEmployees" :key="person.userId" class="permission-employee-option"><input type="checkbox" :aria-label="`${person.name}（${person.userId}）`" :checked="personSelected(person.userId)" :disabled="disabled" @change="togglePerson(person)" /><span><strong>{{ person.name }}</strong><small>{{ person.userId }}</small></span><span :title="departmentText(person)">{{ departmentText(person) }}</span></label>
        <p v-if="!visibleEmployees.length" class="permission-table-empty">无匹配人员</p>
      </div>
      <footer><span>选择后点击“保存权限”生效</span><button type="button" class="permission-primary" @click="picker = ''">完成</button></footer>
    </section>
  </CenteredApprovalDialog>
</template>

<style scoped>
/* Match starter-app's permission workbench; tokens stay local to this surface. */
.permission-desktop, .permission-picker {
  --permission-primary: #2563eb; --permission-primary-hover: #1d4ed8; --permission-selected: #eff6ff;
  --permission-border: #e2e8f0; --permission-divider: #f1f5f9; --permission-surface: #fff; --permission-soft: #f8fafc;
  --permission-text: #0f172a; --permission-body: #475569; --permission-muted: #64748b; --permission-danger: #dc2626;
  --permission-radius: 8px; --permission-control: 36px; --permission-gap: 12px; --permission-caption: 12px;
  color: var(--permission-text); background: var(--permission-surface); font: 14px/1.5 Inter, system-ui, 'PingFang SC', 'Microsoft YaHei', sans-serif;
}
.permission-desktop { display: flex; flex: 1; min-width: 0; min-height: 0; flex-direction: column; overflow: hidden; container-type: inline-size; border: 1px solid var(--permission-border); border-radius: var(--permission-radius); }
.permission-desktop h2, .permission-picker h2 { margin: 0; font-size: 16px; font-weight: 700; }
.permission-desktop h3, .permission-desktop h4 { display: flex; align-items: center; gap: 8px; margin: 0; font-size: 14px; font-weight: 700; }
.permission-desktop p { margin: 4px 0 0; }
.permission-desktop button, .permission-picker button { display: inline-flex; flex: none; align-items: center; justify-content: center; gap: 6px; min-height: var(--permission-control); padding: 0 12px; border: 1px solid var(--permission-border); border-radius: var(--permission-radius); background: var(--permission-surface); color: var(--permission-body); font-size: var(--permission-caption); font-weight: 600; }
.permission-desktop button:hover, .permission-picker button:hover { background: var(--permission-soft); }
.permission-desktop button.permission-primary, .permission-picker button.permission-primary { border-color: var(--permission-primary); background: var(--permission-primary); color: white; }
.permission-desktop button.permission-primary:hover, .permission-picker button.permission-primary:hover { background: var(--permission-primary-hover); }
.permission-desktop button:disabled, .permission-picker button:disabled { cursor: not-allowed; }
.permission-heading { display: flex; flex: none; align-items: center; justify-content: space-between; gap: var(--permission-gap); padding: 12px 20px; border-bottom: 1px solid var(--permission-divider); }
.permission-heading p, .permission-column > header p { color: var(--permission-muted); font-size: var(--permission-caption); }
.permission-feedback { display: flex; flex: none; align-items: center; justify-content: space-between; gap: var(--permission-gap); padding: 12px 16px; background: #fff1f2; color: #be123c; }
.permission-empty { display: flex; flex: 1; align-items: center; justify-content: center; gap: 8px; color: var(--permission-muted); }
.permission-body { min-height: 0; flex: 1; overflow: auto; }
.permission-grid { display: grid; height: 100%; grid-template-columns: 200px minmax(260px, .8fr) minmax(460px, 1.2fr); }
.permission-column { display: flex; flex-direction: column; min-width: 0; min-height: 0; border-right: 1px solid var(--permission-border); }
.permission-column:last-child { border-right: 0; }
.permission-column > header { display: flex; flex: none; align-items: center; justify-content: space-between; padding: 12px 16px; border-bottom: 1px solid var(--permission-divider); }
.permission-column:nth-child(2) > header { display: block; }
.permission-role { margin: var(--permission-gap); padding: var(--permission-gap); border: 1px solid #93c5fd; border-radius: var(--permission-radius); background: var(--permission-selected); }
.permission-role > div { display: flex; align-items: center; gap: 6px; color: var(--permission-primary); }
.permission-role strong { white-space: nowrap; }
.permission-role p, .permission-role small { display: block; margin-top: 8px; color: var(--permission-muted); font-size: var(--permission-caption); }
.permission-count { flex: none; padding: 2px 6px; border-radius: 4px; background: var(--permission-divider); color: var(--permission-muted); font-size: var(--permission-caption); white-space: nowrap; }
.permission-role .permission-count { margin-left: auto; background: white; }
.permission-sources-scroll { min-height: 0; flex: 1; overflow: auto; }
.permission-source-group { border-bottom: 1px solid var(--permission-divider); }
.permission-source-group > header { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 10px 12px; background: var(--permission-soft); }
.permission-chips { display: flex; flex-wrap: wrap; align-content: flex-start; gap: 8px; min-height: 74px; padding: var(--permission-gap); }
.permission-chip { display: inline-flex; max-width: 100%; align-items: center; gap: 6px; padding: 2px 4px 2px 10px; border: 1px solid var(--permission-border); border-radius: 6px; background: var(--permission-soft); color: var(--permission-body); font-size: var(--permission-caption); }
.permission-chip > span { min-width: 0; overflow-wrap: anywhere; }
.permission-chip button { min-width: 28px; padding: 0 4px; border: 0; background: transparent; }
.permission-chip.is-excluded > span { text-decoration: line-through; color: var(--permission-muted); }
.permission-chip.is-excluded button { color: var(--permission-primary); }
.permission-sub-badge { flex: none; padding: 1px 4px; border: 1px solid #fcd34d; border-radius: 3px; background: #fef3c7; color: #b45309; font-size: var(--permission-caption); }
.permission-muted { color: var(--permission-muted); }
.permission-table-scroll { flex: 1; min-height: 0; overflow: auto; }
.permission-table-scroll table { width: 100%; table-layout: fixed; border-collapse: collapse; }
.permission-name-col { width: 35%; }
.permission-action-col { width: 82px; }
.permission-table-scroll th { position: sticky; top: 0; z-index: 1; padding: 9px 12px; background: var(--permission-soft); color: var(--permission-muted); font-size: var(--permission-caption); text-align: left; border-bottom: 1px solid var(--permission-border); }
.permission-table-scroll td { padding: 8px 12px; border-bottom: 1px solid var(--permission-divider); color: var(--permission-body); font-size: var(--permission-caption); }
.permission-table-scroll tbody tr:nth-child(even) { background: var(--permission-soft); }
.permission-table-scroll tbody tr:hover { background: var(--permission-selected); }
.permission-table-scroll td > span { display: block; overflow-wrap: anywhere; }
.permission-person { display: flex; align-items: center; gap: 8px; min-width: 0; }
.permission-avatar { display: grid; flex: none; place-items: center; width: 28px; height: 28px; border-radius: 6px; background: var(--permission-selected); color: var(--permission-primary); font-weight: 700; }
.permission-person > div { min-width: 0; }
.permission-person strong { display: block; color: var(--permission-text); font-size: 14px; overflow-wrap: anywhere; }
.permission-person small { display: block; overflow: hidden; text-overflow: ellipsis; color: var(--permission-muted); font-size: var(--permission-caption); }
.permission-desktop .permission-text-action { padding: 0 4px; border: 0; background: transparent; color: var(--permission-muted); }
.permission-desktop .permission-text-action:hover { color: var(--permission-danger); }
.permission-table-empty { padding: 40px 12px !important; text-align: center; color: var(--permission-muted); }
.permission-picker { display: flex; flex-direction: column; height: min(640px, calc(100dvh - 32px)); overflow: hidden; border-radius: 12px; }
.permission-picker > header, .permission-picker > footer { display: flex; flex: none; align-items: center; justify-content: space-between; gap: var(--permission-gap); padding: 12px 16px; }
.permission-picker > header { border-bottom: 1px solid var(--permission-border); }
.permission-picker > header button { padding: 0 8px; border: 0; }
.permission-picker > footer { border-top: 1px solid var(--permission-border); font-size: var(--permission-caption); color: var(--permission-muted); }
.permission-search { display: flex; flex: none; align-items: center; gap: 8px; margin: 12px 16px; padding: 0 12px; border: 1px solid var(--permission-border); border-radius: var(--permission-radius); color: var(--permission-muted); }
.permission-search input { width: 100%; min-width: 0; height: 40px; border: 0; background: transparent; color: var(--permission-text); }
.permission-picker-list { flex: 1; min-height: 0; margin: 0 16px 12px; overflow: auto; border: 1px solid var(--permission-border); border-radius: var(--permission-radius); }
.permission-picker-list input[type=checkbox] { width: 16px; height: 16px; flex: none; accent-color: var(--permission-primary); }
.permission-department-head, .permission-department-option { display: grid; grid-template-columns: minmax(0, 1fr) 132px; align-items: center; gap: 8px; padding: 8px 12px; border-bottom: 1px solid var(--permission-divider); }
.permission-department-head { position: sticky; top: 0; z-index: 1; background: var(--permission-soft); color: var(--permission-muted); font-size: var(--permission-caption); }
.permission-department-option > div { display: flex; align-items: center; min-width: 0; padding-left: calc(var(--department-depth) * 18px); }
.permission-department-option label { display: flex; align-items: center; gap: 8px; min-height: var(--permission-control); cursor: pointer; }
.permission-department-option > div label { flex: 1; min-width: 0; }
.permission-department-option label span { overflow-wrap: anywhere; }
.permission-department-option > label { justify-content: center; color: var(--permission-muted); font-size: var(--permission-caption); }
.permission-picker .permission-expand, .permission-expand-spacer { width: 28px; flex: none; padding: 0; border: 0; background: transparent; }
.permission-expand .collapsed { transform: rotate(-90deg); }
.permission-employee-option { display: flex; align-items: center; gap: 12px; min-height: 52px; padding: 8px 12px; border-bottom: 1px solid var(--permission-divider); cursor: pointer; }
.permission-employee-option > span { min-width: 0; }
.permission-employee-option strong, .permission-employee-option small { display: block; overflow-wrap: anywhere; }
.permission-employee-option small { color: var(--permission-muted); font-size: var(--permission-caption); }
.permission-employee-option > span:last-child { margin-left: auto; color: var(--permission-muted); font-size: var(--permission-caption); overflow-wrap: anywhere; }
.permission-employee-option:hover, .permission-department-option:hover { background: var(--permission-selected); }
.permission-spinner { animation: permission-spin 1s linear infinite; }
@keyframes permission-spin { to { transform: rotate(360deg); } }
@media (prefers-reduced-motion: reduce) { .permission-spinner { animation: none; } }
@container (max-width: 959px) {
  .permission-grid { height: auto; grid-template-columns: minmax(0, 1fr); }
  .permission-column { border-right: 0; border-bottom: 1px solid var(--permission-border); }
  .permission-effective-column { min-height: 260px; }
  .permission-table-scroll { max-height: 440px; flex: auto; }
}
</style>
