<script setup lang="ts">
import { ChevronDown, GitBranch, PencilLine, RefreshCw, Save, Search, X } from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue'
import { PlatformDetailEditPicker, PlatformTableFilterMenu, PlatformUnsavedChangesDialog } from '@platform-ui'
import { matchesDirectorySearchKeyword } from '@platform-ui/directory-search.js'
import { getPersonnelImpact, getWorkflowCategorySettings, listWorkflows, savePersonnelAssignment, listUserDirectory } from './api'
import PersonnelPicker from './PersonnelPicker.vue'
import type { PersonOption } from './personnel-directory'
import PersonnelFlowNodes from './PersonnelFlowNodes.vue'
import ResizableDetailDrawer from './ResizableDetailDrawer.vue'
import type { PersonnelFlow, PersonnelImpact, WorkflowCategorySettings, WorkflowNode, WorkflowSchema } from './types'
import { personnelWorkflowCounts, workflowRows } from './workflow-personnel'

const emit = defineEmits<{ changed: [workflow: WorkflowSchema] }>()
const people = ref<PersonnelImpact['people']>([])
const directoryPeople = ref<PersonOption[]>([])
const directoryById = computed(() => new Map(directoryPeople.value.map(person => [person.username, person])))
const searchPeople = computed(() => people.value.map(person => ({
  ...directoryById.value.get(person.id),
  username: person.id, displayName: person.name,
  department: directoryById.value.get(person.id)?.department || '',
  note: person.active ? undefined : '不在在职目录',
})))
const replacementPeople = computed(() => {
  const ids = new Set(replacements.value.map(person => person.id))
  return searchPeople.value.filter(person => ids.has(person.username))
})
const replacementOptions = computed(() => replacementPeople.value.map(person => ({
  value: person.username,
  label: `${[person.displayName, person.department].filter(Boolean).join(' · ')}（${person.username}）`,
  selectedLabel: person.displayName,
  person,
})))
function matchesReplacement(keyword: string, { person }: { person: PersonOption }) {
  return matchesDirectorySearchKeyword(keyword, {
    names: [person.displayName, person.department, ...(person.departments ?? []).map(dept => dept.name)],
    ids: [person.username, ...(person.departments ?? []).map(dept => dept.deptId)],
    pinyin: [person.pinyin ?? '', ...(person.departments ?? []).map(dept => dept.pinyin ?? '')].flat(),
    pinyinInitials: [person.pinyinInitials ?? '', ...(person.departments ?? []).map(dept => dept.pinyinInitials ?? '')].flat(),
  })
}
const result = ref<PersonnelImpact | null>(null)
const personId = ref('')
const keyword = ref('')
const catalog = ref<WorkflowSchema[]>([])
const categorySettings = ref<WorkflowCategorySettings>({ items: [], revision: '' })
const overviewLoading = ref(false)
const overviewError = ref('')
const desktopMedia = window.matchMedia('(min-width: 961px)')
const desktop = ref(desktopMedia.matches)
const counts = computed(() => personnelWorkflowCounts(catalog.value, categorySettings.value))
const participants = computed(() => people.value
  .map(person => ({ ...person, count: counts.value.get(person.id) ?? 0 }))
  .filter(person => person.count > 0)
  .sort((a, b) => b.count - a.count || a.name.localeCompare(b.name, 'zh-Hans-CN') || a.id.localeCompare(b.id)))
const visibleParticipants = computed(() => participants.value.filter(person => {
  const employee = directoryById.value.get(person.id)
  return matchesDirectorySearchKeyword(keyword.value, {
    names: [person.name, employee?.department ?? '', ...(employee?.departments ?? []).map(dept => dept.name)],
    ids: [person.id, ...(employee?.departments ?? []).map(dept => dept.deptId)],
    pinyin: [employee?.pinyin ?? '', ...(employee?.departments ?? []).map(dept => dept.pinyin ?? '')].flat(),
    pinyinInitials: [employee?.pinyinInitials ?? '', ...(employee?.departments ?? []).map(dept => dept.pinyinInitials ?? '')].flat(),
  })
}))
const openFlows = ref<string[]>([])
const selectedFlowId = ref('')
const selectedNodeIds = ref<string[]>([])
const batchTarget = ref('')
const editing = ref<{
  flow: PersonnelFlow
  node: WorkflowNode
  branchPath: string[]
  source: string
  target: string
} | null>(null)
const replaced = ref(new Map<string, Map<string, Set<string>>>())
const loading = ref(false), saving = ref(false)
const error = ref(''), saveError = ref(''), notice = ref('')
const pickerId = useId()
const drawerTitleId = useId()
const editFormId = useId()
let requestSequence = 0
let disposed = false
const discardOpen = ref(false)
let resolveDiscard: ((allowed: boolean) => void) | null = null
const directory = computed(() => new Map(people.value.map(person => [person.id, person])))
const searchedId = computed(() => result.value?.person?.id)
const replacements = computed(() => people.value.filter(person =>
  person.active && (desktop.value
    ? person.id !== searchedId.value && !selectedRows.value.some(({ node }) => node.assignees?.includes(person.id))
    : !editing.value?.node.assignees?.includes(person.id)),
))

function personName(id: string) {
  const person = searchedId.value === id ? result.value?.person : undefined
  const name = person?.name && person.name !== id ? person.name : directory.value.get(id)?.name
  return name && name !== id ? name : '未登记姓名'
}

const flows = computed(() => (result.value?.flows ?? []).map(flow => {
  const rows = workflowRows(flow.nodes)
  return { flow, rows, hits: rows.filter(({ node }) => node.assignees?.includes(searchedId.value ?? '')).length }
}))
const activeFlow = computed(() => flows.value.find(({ flow }) => flow.id === selectedFlowId.value))
const selectedRows = computed(() => activeFlow.value?.rows.filter(({ node }) => selectedNodeIds.value.includes(node.id) && node.assignees?.includes(searchedId.value ?? '')) ?? [])
const canSaveBatch = computed(() => Boolean(selectedRows.value.length && batchTarget.value && replacements.value.some(person => person.id === batchTarget.value)))
const emptyFlowFilters = () => ({ name: '', category: '', status: '' })
const flowFilters = ref(emptyFlowFilters())
const flowCategories = computed(() => [...new Set(flows.value.map(({ flow }) => flow.category).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'zh-CN')))
const flowStatusOptions = [{ value: 'published', label: '已发布' }, { value: 'draft', label: '未发布' }]
const hasFlowFilters = computed(() => Boolean(flowFilters.value.name.trim() || flowFilters.value.category || flowFilters.value.status))
const filteredFlows = computed(() => flows.value.filter(({ flow }) => {
  const { name, category, status } = flowFilters.value
  return flow.name.toLocaleLowerCase().includes(name.trim().toLocaleLowerCase())
    && (!category || flow.category === category)
    && (!status || (flow.publishedVersion ? 'published' : 'draft') === status)
}))
function clearFlowFilters() { flowFilters.value = emptyFlowFilters() }
watch(personId, clearFlowFilters)
const presentedFlows = computed(() => desktop.value ? flows.value.filter(({ flow }) => flow.id === selectedFlowId.value) : flows.value)
const sourceMarked = computed(() => {
  const change = editing.value
  return change && (change.source === searchedId.value || replaced.value.get(change.flow.id)?.get(change.node.id)?.has(change.source))
})

function updateExpanded(flowId: string, event: Event) {
  const open = (event.target as HTMLDetailsElement).open
  if (open !== openFlows.value.includes(flowId)) {
    openFlows.value = open ? [...openFlows.value, flowId] : openFlows.value.filter(id => id !== flowId)
  }
}

function finishDiscard(allowed: boolean) {
  discardOpen.value = false
  const resolve = resolveDiscard
  resolveDiscard = null
  resolve?.(allowed && !saving.value)
}
async function discardEditing() {
  if (saving.value || discardOpen.value) return false
  if (editing.value?.target || batchTarget.value || selectedNodeIds.value.length) {
    if (desktop.value) {
      discardOpen.value = true
      if (!await new Promise<boolean>(resolve => { resolveDiscard = resolve })) return false
    } else if (!window.confirm('人员修改尚未保存，确定放弃吗？')) return false
  }
  editing.value = null
  selectedNodeIds.value = []; batchTarget.value = ''
  return true
}
async function canLeave() {
  if (!await discardEditing()) return false
  selectedFlowId.value = ''
  return true
}
async function openFlow(flow: PersonnelFlow) {
  if (loading.value || overviewLoading.value || !await canLeave()) return
  selectedFlowId.value = flow.id
  saveError.value = ''; notice.value = ''
}
function toggleNode(node: WorkflowNode) {
  if (saving.value || loading.value || discardOpen.value || !node.assignees?.includes(searchedId.value ?? '')) return
  selectedNodeIds.value = selectedNodeIds.value.includes(node.id) ? selectedNodeIds.value.filter(id => id !== node.id) : [...selectedNodeIds.value, node.id]
  saveError.value = ''; notice.value = ''
  if (batchTarget.value && !replacements.value.some(person => person.id === batchTarget.value)) {
    batchTarget.value = ''
    notice.value = '替换人员已在选中节点中，请重新选择'
  }
}
async function saveSelectedNodes() {
  if (saving.value || discardOpen.value || !canSaveBatch.value || !activeFlow.value || !searchedId.value) return
  const ids = selectedRows.value.map(({ node }) => node.id)
  const source = searchedId.value, target = batchTarget.value
  let current = activeFlow.value.flow, completed = 0
  saving.value = true; saveError.value = ''; notice.value = ''
  try {
    for (const id of ids) {
      const node = workflowRows(current.nodes).find(row => row.node.id === id)?.node
      if (!node?.assignees?.includes(source)) throw new Error('节点人员已变化，请重新排查')
      const { workflow, flow } = await savePersonnelAssignment({
        workflowId: current.id, nodeId: id, updatedAt: current.updatedAt, source, target, assignees: [...node.assignees],
      })
      current = flow
      if (result.value) result.value.flows = result.value.flows.map(item => item.id === flow.id ? flow : item)
      catalog.value = catalog.value.map(item => item.id === workflow.id ? workflow : item)
      selectedNodeIds.value = selectedNodeIds.value.filter(value => value !== id)
      completed++
      emit('changed', workflow)
    }
    batchTarget.value = ''
    notice.value = `已替换 ${completed} 个相关节点`
  } catch (cause) {
    const message = cause instanceof Error ? cause.message : '人员修改保存失败'
    saveError.value = completed ? `已替换 ${completed} 个节点，剩余 ${ids.length - completed} 个未完成：${message}` : message
  } finally { saving.value = false }
}

async function loadPeople() {
  if (overviewLoading.value || !await canLeave()) return
  const sequence = ++requestSequence
  overviewLoading.value = true
  overviewError.value = ''; error.value = ''; loading.value = false
  try {
    const [impact, directory, workflows, settings] = await Promise.all([
      getPersonnelImpact(), listUserDirectory(),
      desktop.value ? listWorkflows() : Promise.resolve([]),
      desktop.value ? getWorkflowCategorySettings() : Promise.resolve({ items: [], revision: '' }),
    ])
    if (disposed || sequence !== requestSequence) return
    people.value = impact.people
    directoryPeople.value = directory
    catalog.value = workflows
    categorySettings.value = settings
    if (desktop.value) {
      personId.value = participants.value.some(person => person.id === personId.value)
        ? personId.value : participants.value[0]?.id || ''
    } else personId.value = people.value.find(person => !person.active)?.id || ''
    result.value = null
  } catch (cause) {
    if (!disposed && sequence === requestSequence) overviewError.value = cause instanceof Error ? cause.message : '人员目录加载失败'
  } finally { if (!disposed && sequence === requestSequence) overviewLoading.value = false }
  if (!disposed && sequence === requestSequence && desktop.value && !overviewError.value && personId.value) await search()
}

async function changePerson(event: Event) {
  const select = event.target as HTMLSelectElement
  if (!await canLeave()) { select.value = personId.value; return }
  personId.value = select.value
  result.value = null
  error.value = ''
}
async function selectPerson(value: string) {
  if (value === personId.value || overviewLoading.value || !await canLeave()) return
  personId.value = value
  result.value = null
  error.value = ''
  if (desktop.value) await search()
}

async function search() {
  if (!personId.value || overviewLoading.value || !await canLeave()) return
  const sequence = ++requestSequence
  const selectedId = personId.value
  loading.value = true
  error.value = ''
  saveError.value = ''
  notice.value = ''
  result.value = null
  replaced.value.clear()
  try {
    const impact = await getPersonnelImpact(selectedId)
    if (disposed || sequence !== requestSequence || selectedId !== personId.value) return
    result.value = impact
    const flow = impact.flows[0]
    openFlows.value = flow ? [flow.id] : []
    const row = flows.value[0]?.rows.find(({ node }) => node.assignees?.includes(personId.value))
    if (!desktop.value && flow && row) editing.value = { flow, ...row, source: personId.value, target: '' }
  } catch (cause) {
    if (!disposed && sequence === requestSequence) error.value = cause instanceof Error ? cause.message : '人员排查失败'
  } finally { if (!disposed && sequence === requestSequence) loading.value = false }
}

async function editPerson(flow: PersonnelFlow, node: WorkflowNode, source: string, branchPath: string[]) {
  if (editing.value?.flow.id === flow.id && editing.value.node.id === node.id && editing.value.source === source) return
  if (!await discardEditing()) return
  editing.value = { flow, node, branchPath, source, target: '' }
  saveError.value = ''
  notice.value = ''
  await nextTick()
  const picker = document.getElementById(pickerId)
  if (picker && picker.getBoundingClientRect().bottom > window.innerHeight) picker.focus()
}

async function savePerson() {
  const change = editing.value
  if (!change?.target || saving.value) return
  saving.value = true
  saveError.value = ''
  notice.value = ''
  try {
    const { workflow, flow } = await savePersonnelAssignment({
      workflowId: change.flow.id, nodeId: change.node.id, updatedAt: change.flow.updatedAt,
      source: change.source, target: change.target, assignees: change.node.assignees ?? [],
    })
    if (result.value) result.value.flows = result.value.flows.map(item => item.id === flow.id ? flow : item)
    catalog.value = catalog.value.map(item => item.id === workflow.id ? workflow : item)
    const flowMarks = replaced.value.get(flow.id) ?? new Map<string, Set<string>>()
    const marks = flowMarks.get(change.node.id) ?? new Set<string>()
    marks.delete(change.source)
    marks.add(change.target)
    flowMarks.set(change.node.id, marks)
    replaced.value.set(flow.id, flowMarks)

    const row = workflowRows(flow.nodes).find(({ node }) => node.id === change.node.id)
    editing.value = row ? { flow, ...row, source: change.target, target: '' } : null
    notice.value = '已保存'
    emit('changed', workflow)
  } catch (cause) {
    saveError.value = cause instanceof Error ? cause.message : '人员修改保存失败'
  } finally { saving.value = false }
}

function zoomCanvas(event: WheelEvent) {
  const canvas = event.currentTarget as HTMLElement
  const diagram = canvas.firstElementChild as HTMLElement | null
  if (!diagram || !event.deltaY || Math.abs(event.deltaX) > Math.abs(event.deltaY)) return
  const unit = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? canvas.clientHeight : 1
  const delta = Math.max(-120, Math.min(120, event.deltaY * unit))
  const previous = Number(diagram.style.getPropertyValue('--personnel-zoom')) || 1
  const next = Math.max(.6, Math.min(1.4, previous * Math.exp(-delta / 480)))
  if (next === previous) return
  event.preventDefault()
  const before = diagram.getBoundingClientRect()
  diagram.style.setProperty('--personnel-zoom', String(next))
  const after = diagram.getBoundingClientRect()
  const ratio = next / previous
  canvas.scrollLeft += after.left + (event.clientX - before.left) * ratio - event.clientX
  canvas.scrollTop += after.top + (event.clientY - before.top) * ratio - event.clientY
}

function hasPendingChanges() { return saving.value || Boolean(editing.value?.target || batchTarget.value || selectedNodeIds.value.length) }
function beforeUnload(event: BeforeUnloadEvent) {
  if (!hasPendingChanges()) return
  event.preventDefault(); event.returnValue = ''
}
async function updateDesktop() {
  // Keep an in-progress edit in its current layout until it is saved or discarded.
  if (hasPendingChanges() || discardOpen.value) return
  desktop.value = desktopMedia.matches
  await loadPeople()
}
defineExpose({ canLeave, hasPendingChanges })
onMounted(() => { void loadPeople(); desktopMedia.addEventListener('change', updateDesktop); window.addEventListener('beforeunload', beforeUnload) })
onBeforeUnmount(() => { disposed = true; ++requestSequence; finishDiscard(false); desktopMedia.removeEventListener('change', updateDesktop); window.removeEventListener('beforeunload', beforeUnload) })
</script>

<template>
  <section class="oa-personnel-panel personnel-page" :class="{ 'personnel-page-desktop': desktop }" aria-label="人员排查">
    <aside v-if="desktop" class="personnel-sidebar" aria-label="参与审批的人员" :aria-busy="overviewLoading">
      <div class="personnel-filter-bar">
        <label class="personnel-filter"><Search :size="16" /><input v-model="keyword" type="search" aria-label="搜索参与人员" placeholder="搜索人员或部门" title="支持姓名、拼音、部门或账号" /></label>
        <button type="button" class="aw-button" aria-label="刷新人员及审批" title="刷新人员及审批" :disabled="overviewLoading || saving || discardOpen" @click="loadPeople"><RefreshCw :size="16" /></button>
      </div>
      <p v-if="overviewLoading" class="personnel-list-message" role="status">正在汇总审批人员…</p>
      <p v-else-if="overviewError" class="personnel-list-message aw-error" role="alert">{{ overviewError }} <button type="button" class="aw-button" @click="loadPeople">重试</button></p>
      <nav v-else class="personnel-list" aria-label="审批参与人员">
        <ul>
          <li v-for="person in visibleParticipants" :key="person.id">
            <button type="button" :aria-current="personId === person.id ? 'true' : undefined" :aria-label="`${person.name}（${person.id}），${person.count} 条审批`" :disabled="saving || discardOpen" @click="selectPerson(person.id)">
              <span class="personnel-list-person"><strong :title="`${person.name}（${person.id}）`">{{ person.name }}</strong><small :title="[directoryById.get(person.id)?.department, person.id, !person.active ? '不在在职目录' : ''].filter(Boolean).join(' · ')">{{ directoryById.get(person.id)?.department || (person.active ? person.id : '不在在职目录') }}</small></span>
              <span class="personnel-flow-count">{{ person.count }} 条</span>
            </button>
          </li>
        </ul>
        <p v-if="!visibleParticipants.length" class="personnel-list-message" role="status">{{ participants.length ? '没有匹配的人员' : '暂无参与审批的人员' }}</p>
      </nav>
    </aside>
    <div class="personnel-content" :aria-busy="loading || overviewLoading">
    <header v-if="!desktop" class="personnel-heading">
      <h2>人员排查</h2>
      <p>查看人员在各审批流程中的引用。</p>
    </header>
    <form v-if="!desktop" class="oa-personnel-search" @submit.prevent="search">
      <label class="oa-settings-field">
        查找人员
        <PersonnelPicker :model-value="personId" :users="searchPeople" label="查找人员" :disabled="overviewLoading || loading || saving" @update:model-value="selectPerson">
        <select aria-label="查找人员" :value="personId" :disabled="overviewLoading || loading || saving" @change="changePerson">
          <option value="" disabled>请选择人员</option>
          <option v-for="person in people" :key="person.id" :value="person.id">
            {{ person.name }}（{{ person.active ? person.id : '不在在职目录 · ' + person.id }}）
          </option>
        </select>
        </PersonnelPicker>
      </label>
      <button type="submit" class="aw-primary" :disabled="!personId || overviewLoading || loading || saving"><Search :size="15" />查找引用</button>
    </form>
    <p v-if="overviewLoading && !desktop" class="oa-personnel-message" role="status">正在加载人员目录…</p>
    <p v-if="overviewError && !desktop" class="aw-error oa-personnel-message" role="alert">{{ overviewError }} <button type="button" @click="loadPeople">重试</button></p>
    <p v-if="loading" class="oa-personnel-message" role="status">正在加载人员引用…</p>
    <p v-if="error" class="aw-error oa-personnel-message" role="alert">{{ error }} <button v-if="!loading" type="button" class="aw-button" @click="search">重试</button></p>

    <div v-if="flows.length" class="personnel-flows">
      <div v-if="desktop" class="personnel-table-panel">
        <div class="personnel-table-scroll">
          <table class="personnel-flow-table" aria-label="关联审批流程">
            <colgroup><col class="personnel-col-number" /><col /><col class="personnel-col-category" /><col class="personnel-col-status" /><col class="personnel-col-hits" /></colgroup>
            <thead>
              <tr><th scope="col">序号</th><th scope="col">流程名称</th><th scope="col">流程分类</th><th scope="col">发布状态</th><th scope="col">关联节点</th></tr>
              <tr class="personnel-table-filters">
                <td></td>
                <td><input v-model="flowFilters.name" type="search" aria-label="搜索流程名称" placeholder="搜索流程名称" :disabled="saving || discardOpen" /></td>
                <td><PlatformTableFilterMenu v-model="flowFilters.category" :options="flowCategories" searchable commit-on-select aria-label="筛选流程分类" placeholder="全部" search-placeholder="搜索分类" :disabled="saving || discardOpen" /></td>
                <td><PlatformTableFilterMenu v-model="flowFilters.status" :options="flowStatusOptions" commit-on-select aria-label="筛选发布状态" placeholder="全部" :disabled="saving || discardOpen" /></td>
                <td></td>
              </tr>
            </thead>
            <tbody>
              <tr v-for="({ flow, hits }, index) in filteredFlows" :key="flow.id" class="personnel-flow-row" :class="{ 'is-detail-open': selectedFlowId === flow.id }" @click="openFlow(flow)">
                <td class="personnel-row-number">{{ index + 1 }}</td>
                <td><button type="button" class="personnel-flow-link" :title="flow.name" :aria-label="`查看并修改${flow.name}`" aria-haspopup="dialog" :disabled="loading || saving || discardOpen" @click.stop="openFlow(flow)">{{ flow.name }}</button></td>
                <td :title="flow.category">{{ flow.category || '—' }}</td>
                <td><span class="personnel-publish-status" :class="{ published: flow.publishedVersion }">{{ flow.publishedVersion ? '已发布 v' + flow.publishedVersion : '未发布' }}</span></td>
                <td><span :class="hits ? 'personnel-marked' : 'personnel-resolved'">{{ hits ? hits + ' 处' : '已处理' }}</span></td>
              </tr>
              <tr v-if="!filteredFlows.length"><td colspan="5" class="personnel-table-empty" role="status">没有符合筛选条件的流程</td></tr>
            </tbody>
          </table>
        </div>
        <footer class="personnel-table-footer"><span role="status">{{ hasFlowFilters ? `筛选结果 ${filteredFlows.length} 条，共 ${flows.length} 条` : `共 ${flows.length} 条流程` }}</span><button v-if="hasFlowFilters" type="button" class="aw-text-button" :disabled="saving || discardOpen" @click="clearFlowFilters">清空流程筛选</button></footer>
      </div>
      <component :is="desktop ? ResizableDetailDrawer : 'details'" v-for="{ flow, rows, hits } in presentedFlows" :key="flow.id"
        :open="desktop || openFlows.includes(flow.id)"
        v-bind="desktop ? { suspended: discardOpen, labelledBy: drawerTitleId, closeOnBackdrop: !saving, closeOnEscape: !saving, contentFirst: true, resizeLabel: '调整流程修改侧栏宽度' } : {}"
        v-on="desktop ? { close: canLeave } : { toggle: (event: Event) => updateExpanded(flow.id, event) }">
        <summary v-if="!desktop">
          <strong>{{ flow.name }}</strong>
          <span>{{ flow.category }} · {{ flow.publishedVersion ? '已发布 v' + flow.publishedVersion : '未发布' }}</span>
          <span :class="hits ? 'personnel-marked' : 'personnel-resolved'">{{ hits ? hits + ' 处命中' : '命中已处理' }}</span>
          <ChevronDown :size="15" class="personnel-chevron" />
        </summary>
        <div :class="{ 'personnel-detail': desktop }" :aria-busy="desktop ? saving : undefined">
        <header v-if="desktop" class="personnel-detail-heading">
          <span class="personnel-detail-icon"><GitBranch :size="20" /></span>
          <div class="personnel-detail-title"><h2 :id="drawerTitleId">{{ flow.name }}</h2><p>{{ flow.category }}<span>{{ flow.publishedVersion ? '已发布 v' + flow.publishedVersion : '未发布' }}</span></p></div>
          <button type="button" class="personnel-detail-close" aria-label="关闭流程修改" :disabled="saving" @click="canLeave"><X :size="20" /></button>
        </header>
        <form v-if="desktop" :id="editFormId" class="personnel-batch-toolbar" aria-label="替换相关节点人员" @submit.prevent="saveSelectedNodes">
          <strong role="status">已选中 {{ selectedRows.length }} 个相关节点</strong>
          <div class="personnel-batch-target">
            <span>替换人员为</span>
            <PlatformDetailEditPicker
              v-model="batchTarget" class="personnel-replacement-picker" :options="replacementOptions"
              :match-option="matchesReplacement" aria-label="替换为" placeholder="请选择人员"
              search-placeholder="搜索人员" empty-text="无匹配人员" menu-width-class="w-full"
              :disabled="saving || !selectedRows.length" @change="saveError = ''; notice = ''"
            />
          </div>
          <small v-if="selectedRows.some(({ node }) => node.assigneeMode === 'direct_manager')">保存后选中的主管规则节点会改用指定人员。</small>
        </form>
        <div v-if="desktop || openFlows.includes(flow.id)" class="personnel-layout">
          <section :class="{ 'personnel-flow-section': desktop }">
          <h3 v-if="desktop" class="personnel-section-title">流程图</h3>
          <div class="personnel-canvas" role="region" :aria-label="flow.name + '流程图，使用滚轮缩放'" tabindex="0" @wheel="zoomCanvas">
            <div class="personnel-diagram">
              <PersonnelFlowNodes
                :nodes="flow.nodes" :searched-id="searchedId" :replaced="replaced.get(flow.id)"
                :selected="editing?.flow.id === flow.id ? editing : null" :person-name="personName" :disabled="saving || loading"
                :selection-mode="desktop" :selected-node-ids="selectedNodeIds" @toggle="toggleNode"
                @select="(node, id) => editPerson(flow, node, id, rows.find(row => row.node === node)?.branchPath ?? [])"
              />
            </div>
          </div>
          </section>
          <aside v-if="!desktop" class="personnel-editor" aria-label="修改人员">
            <header><PencilLine :size="16" /><h3>修改人员</h3></header>
            <form v-if="editing?.flow.id === flow.id" :id="editFormId" @submit.prevent="savePerson">
              <div class="personnel-edit-node">
                <strong>{{ editing.node.name }}</strong>
                <small>{{ editing.branchPath.join(' / ') || '主流程' }}</small>
              </div>
              <dl class="personnel-current">
                <dt>当前人员</dt>
                <dd :class="{ 'personnel-marked': sourceMarked }">{{ personName(editing.source) }}</dd>
              </dl>
              <label class="oa-settings-field" :for="pickerId">
                替换为
                <PersonnelPicker v-model="editing.target" :input-id="pickerId" :users="replacementPeople" label="替换为" :disabled="saving" @update:model-value="saveError = ''; notice = ''">
                <select :id="pickerId" v-model="editing.target" :class="{ 'personnel-marked': editing.target }" :disabled="saving" @change="saveError = ''; notice = ''">
                  <option value="">选择人员</option>
                  <option v-for="person in replacements" :key="person.id" :value="person.id">{{ personName(person.id) }}</option>
                </select>
                </PersonnelPicker>
              </label>
              <small v-if="editing.target && editing.node.assigneeMode === 'direct_manager'">保存后该节点会改用指定人员。</small>
              <p v-if="saveError && !desktop" class="aw-error personnel-edit-message" role="alert">{{ saveError }}</p>
              <p v-if="notice && !desktop" class="personnel-saved personnel-edit-message" role="status">{{ notice }}</p>
              <footer v-if="!desktop">
                <button type="submit" class="aw-primary" :disabled="saving || !editing.target">
                  <Save :size="15" />{{ saving ? '保存中…' : '保存' }}
                </button>
              </footer>
            </form>
            <p v-else class="personnel-editor-empty">点击流程图中的姓名修改人员</p>
          </aside>
        </div>
        <p v-if="desktop && saveError" class="personnel-detail-message aw-error" role="alert">{{ saveError }}</p>
        <p v-if="desktop && notice" class="personnel-detail-message personnel-saved" role="status">{{ notice }}</p>
        <footer v-if="desktop" class="personnel-detail-footer">
          <button type="button" class="aw-button" :disabled="saving" @click="canLeave">关闭</button>
          <button type="submit" :form="editFormId" class="aw-primary" :disabled="saving || !canSaveBatch"><Save :size="15" />{{ saving ? '替换中…' : '确定替换' }}</button>
        </footer>
        </div>
      </component>
    </div>
    <p v-else-if="!loading && !overviewLoading && !error && !overviewError" class="oa-empty oa-personnel-message">{{ result ? '没有匹配的流程引用' : desktop ? '暂无关联审批' : '选择人员后查找引用' }}</p>
    </div>
    <PlatformUnsavedChangesDialog :open="discardOpen" @cancel="finishDiscard(false)" @confirm="finishDiscard(true)" />
  </section>
</template>

<style scoped>
.personnel-page { background: #fff; color: #334155; }
.personnel-heading { padding: 16px 16px 0; }
.personnel-heading h2 { margin: 0; font-size: 18px; }
.personnel-heading p { margin: 5px 0 0; color: #63758e; font-size: 13px; }
.oa-personnel-search { flex-wrap: wrap; }
.personnel-flows { display: grid; gap: 10px; padding: 0 16px 16px; }
.personnel-flows details { container-type: inline-size; border: 1px solid #dfe7f1; border-radius: 8px; }
.personnel-flows summary { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 10px 12px; background: #f4f7fb; border-radius: 7px; cursor: pointer; list-style: none; }
.personnel-flows summary::-webkit-details-marker { display: none; }
.personnel-flows summary > span { color: #63758e; font-size: 12px; }
.personnel-chevron { margin-left: auto; }
details[open] .personnel-chevron { transform: rotate(180deg); }
.personnel-flows summary .personnel-resolved, .personnel-saved { color: #166645; }
.personnel-layout { display: grid; grid-template-columns: minmax(0, 1fr) 220px; }
.personnel-canvas {
  --personnel-wire: #acbed2;
  min-height: 270px;
  max-height: min(68vh, 640px);
  padding: 16px;
  overflow: auto;
  background-color: #f7f9fc;
  background-image: radial-gradient(circle, #d7e1ec .8px, transparent .9px);
  background-size: 9px 9px;
}
.personnel-diagram { width: max-content; min-width: 176px; margin-inline: auto; zoom: var(--personnel-zoom, 1); }
.personnel-editor { min-width: 0; display: flex; flex-direction: column; border-inline-start: 1px solid #dfe7f1; }
.personnel-editor > header { display: flex; align-items: center; gap: 7px; padding: 13px 14px; border-bottom: 1px solid #dfe7f1; }
.personnel-editor > header svg { color: #176ac4; }
.personnel-editor h3 { margin: 0; font-size: 14px; }
.personnel-editor form { display: flex; flex-direction: column; flex: 1; gap: 10px; padding: 13px 14px; }
.personnel-edit-node { padding-bottom: 10px; border-bottom: 1px solid #dfe7f1; overflow-wrap: anywhere; }
.personnel-edit-node small, .personnel-current dt, .personnel-editor form > small { display: block; color: #5f728b; font-size: 12px; }
.personnel-current { margin: 0; }
.personnel-current dd { display: inline-block; margin: 4px 0 0; overflow-wrap: anywhere; }
.personnel-marked, .personnel-flows summary .personnel-marked {
  padding: 2px 5px;
  border-radius: 4px;
  background: #fff0f1;
  color: #b4232e;
}
.personnel-editor .oa-settings-field { margin: 0; }
.personnel-editor select.personnel-marked { background: #fff0f1; color: #b4232e; }
.personnel-editor-empty, .personnel-edit-message { margin: 0; font-size: 13px; }
.personnel-editor-empty { padding: 13px 14px; color: #5f728b; }
.personnel-editor footer { display: flex; justify-content: flex-end; margin-top: auto; padding-top: 10px; border-top: 1px solid #dfe7f1; }
.personnel-page-desktop, .personnel-detail {
  --personnel-surface: var(--mj-surface, #fff);
  --personnel-soft: var(--mj-surface-soft, #f8fafc);
  --personnel-border: var(--mj-border, #e2e8f0);
  --personnel-text: var(--mj-text, #0f172a);
  --personnel-muted: var(--mj-muted, #64748b);
  --personnel-primary: var(--mj-primary, #2563eb);
  --personnel-selected: var(--mj-primary-soft, #eff6ff);
  --personnel-space: 12px;
  --personnel-sidebar-width: clamp(240px, 22%, 300px);
  --personnel-control-height: 36px;
}
.personnel-page-desktop {
  display: grid;
  grid-template-columns: var(--personnel-sidebar-width) minmax(0, 1fr);
  overflow: hidden;
  min-height: 0;
  color: var(--personnel-text);
}
.personnel-sidebar, .personnel-page-desktop .personnel-content { min-width: 0; min-height: 0; display: flex; flex-direction: column; overflow: hidden; }
.personnel-sidebar { border-right: 1px solid var(--personnel-border); }
.personnel-filter-bar { display: flex; flex: none; align-items: center; gap: 8px; margin: var(--personnel-space); }
.personnel-filter-bar .aw-button { width: var(--personnel-control-height); height: var(--personnel-control-height); padding: 0; flex: none; }
.personnel-filter { display: flex; flex: 1; min-width: 0; align-items: center; gap: 8px; min-height: var(--personnel-control-height); padding: 0 10px; border: 1px solid var(--personnel-border); border-radius: 8px; color: var(--personnel-muted); }
.personnel-filter svg { flex: none; }
.personnel-filter input { min-width: 0; width: 100%; height: var(--personnel-control-height); border: 0; background: transparent; font-size: 13px; }
.personnel-list { flex: 1; min-height: 0; overflow: auto; padding: 0 8px 8px; }
.personnel-list ul { list-style: none; margin: 0; padding: 0; }
.personnel-list li + li { margin-top: 4px; }
.personnel-list button { display: flex; align-items: center; justify-content: space-between; gap: 8px; width: 100%; min-height: var(--personnel-control-height); padding: 5px 8px; border: 1px solid transparent; border-radius: 8px; background: var(--personnel-surface); color: inherit; text-align: left; }
.personnel-list button:hover { background: var(--personnel-soft); }
.personnel-list button[aria-current='true'] { border-color: var(--personnel-primary); background: var(--personnel-selected); color: var(--personnel-primary); }
.personnel-list-person { min-width: 0; flex: 1; display: flex; align-items: center; gap: 8px; }
.personnel-list-person strong { flex: none; max-width: 55%; font-size: 14px; }
.personnel-list-person small { min-width: 0; font-size: 12px; color: var(--personnel-muted); }
.personnel-list-person strong, .personnel-list-person small { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.personnel-flow-count { flex: none; padding: 3px 6px; border-radius: 4px; background: var(--personnel-soft); color: var(--personnel-muted); font-size: 12px; font-variant-numeric: tabular-nums; white-space: nowrap; }
.personnel-list-message { padding: var(--personnel-space); margin: 0; color: var(--personnel-muted); font-size: 13px; }
.personnel-page-desktop .personnel-flows { display: flex; flex: 1; flex-direction: column; min-height: 0; overflow: hidden; padding: var(--personnel-space); }
.personnel-table-panel { display: flex; flex: 1; flex-direction: column; min-height: 0; border: 1px solid var(--personnel-border); border-radius: 8px; overflow: hidden; }
.personnel-table-scroll { flex: 1; min-height: 0; overflow: auto; }
.personnel-flow-table { width: 100%; table-layout: fixed; border-collapse: separate; border-spacing: 0; font-size: 13px; }
.personnel-col-number { width: 7%; }
.personnel-col-category, .personnel-col-status { width: 20%; }
.personnel-col-hits { width: 14%; }
.personnel-flow-table thead { position: sticky; top: 0; z-index: 10; background: var(--personnel-surface); }
.personnel-flow-table th { height: 32px; padding: 4px 8px; background: var(--personnel-soft); color: var(--personnel-muted); font-weight: 600; text-align: center; white-space: nowrap; }
.personnel-flow-table th, .personnel-flow-table td { border-right: 1px solid var(--personnel-border); border-bottom: 1px solid var(--personnel-border); }
.personnel-flow-table th:last-child, .personnel-flow-table td:last-child { border-right: 0; }
.personnel-table-filters td { padding: 4px 6px; background: var(--personnel-surface); }
.personnel-table-filters input[type='search'] { width: 100%; min-width: 0; height: 32px; padding: 0 8px; border: 1px solid var(--personnel-border); border-radius: 8px; background: var(--personnel-surface); color: var(--personnel-text); font-size: 13px; }
.personnel-table-filters input[type='search']:focus { border-color: var(--personnel-primary); outline: 2px solid var(--personnel-selected); }
.personnel-flow-row { cursor: pointer; }
.personnel-flow-row td { height: 44px; padding: 6px 8px; text-align: center; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.personnel-flow-row td:nth-child(2) { text-align: left; }
.personnel-flow-row:nth-child(even) { background: var(--personnel-soft); }
.personnel-flow-row:hover, .personnel-flow-row.is-detail-open { background: var(--personnel-selected); }
.personnel-row-number { color: var(--personnel-muted); font-variant-numeric: tabular-nums; }
.personnel-flow-link { max-width: 100%; padding: 0; border: 0; background: transparent; color: var(--personnel-primary); font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; text-align: left; }
.personnel-publish-status { display: inline-block; max-width: 100%; padding: 2px 6px; border-radius: 4px; background: var(--personnel-soft); color: var(--personnel-muted); font-size: 12px; overflow: hidden; text-overflow: ellipsis; vertical-align: middle; }
.personnel-publish-status.published { color: #047857; background: #ecfdf5; }
.personnel-flow-table .personnel-marked, .personnel-flow-table .personnel-resolved { font-size: 12px; }
.personnel-flow-table .personnel-resolved { color: #166645; }
.personnel-table-empty { height: 180px; padding: var(--personnel-space); text-align: center; color: var(--personnel-muted); }
.personnel-table-footer { display: flex; flex: none; align-items: center; justify-content: space-between; min-height: 42px; gap: 8px; padding: 4px var(--personnel-space); border-top: 1px solid var(--personnel-border); color: var(--personnel-muted); font-size: 12px; }
.personnel-detail { display: flex; flex-direction: column; height: 100%; min-height: 0; min-width: 0; color: var(--personnel-text); background: var(--personnel-soft); }
.personnel-detail-heading { display: flex; flex: none; align-items: center; gap: var(--personnel-space); padding: 16px; border-bottom: 1px solid var(--personnel-border); background: var(--personnel-surface); }
.personnel-detail-icon { display: grid; place-items: center; flex: none; width: 40px; height: 40px; border-radius: 50%; color: var(--personnel-primary); background: var(--personnel-selected); }
.personnel-detail-title { flex: 1; min-width: 0; }
.personnel-detail-title h2 { margin: 0; font-size: 16px; overflow-wrap: anywhere; }
.personnel-detail-title p { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 6px 0 0; font-size: 12px; color: var(--personnel-muted); }
.personnel-detail-title p span { padding: 2px 6px; border: 1px solid var(--personnel-border); border-radius: 4px; background: var(--personnel-soft); }
.personnel-detail-close { display: grid; place-items: center; flex: none; width: var(--personnel-control-height); height: var(--personnel-control-height); padding: 0; border: 0; border-radius: 50%; color: var(--personnel-muted); background: transparent; }
.personnel-detail-close:hover:not(:disabled) { background: var(--personnel-soft); }
.personnel-batch-toolbar { display: flex; flex: none; flex-wrap: wrap; align-items: center; gap: 10px 16px; padding: 12px 16px; border-bottom: 1px solid var(--personnel-border); background: var(--personnel-surface); }
.personnel-batch-toolbar > strong { font-size: 13px; font-weight: 600; white-space: nowrap; }
.personnel-batch-target { display: flex; flex: 1; min-width: 260px; align-items: center; gap: 8px; font-size: 13px; }
.personnel-batch-target > span { flex: none; }
.personnel-replacement-picker { flex: 1; min-width: 0; }
.personnel-batch-toolbar > small { flex-basis: 100%; color: var(--personnel-muted); font-size: 12px; }
.personnel-detail .personnel-layout { display: flex; flex: 1; flex-direction: column; min-height: 0; gap: 16px; overflow: auto; padding: 16px; }
.personnel-detail .personnel-flow-section, .personnel-detail .personnel-editor { flex: none; min-width: 0; border: 1px solid var(--personnel-border); border-radius: 8px; background: var(--personnel-surface); overflow: hidden; box-shadow: 0 1px 2px rgb(15 23 42 / 4%); }
.personnel-section-title, .personnel-detail .personnel-editor > header { display: flex; align-items: center; gap: 8px; margin: 0; padding: 14px; font-size: 14px; border-bottom: 1px solid var(--personnel-border); }
.personnel-section-title::before, .personnel-detail .personnel-editor > header::before { content: ''; flex: none; width: 3px; height: 14px; border-radius: 2px; background: var(--personnel-primary); }
.personnel-detail .personnel-flow-section { display: flex; flex: 1; flex-direction: column; min-height: 0; }
.personnel-detail .personnel-canvas { flex: 1; min-height: 0; max-height: none; }
.personnel-detail-message { flex: none; margin: 0; padding: 10px 16px; border-top: 1px solid var(--personnel-border); background: var(--personnel-surface); font-size: 13px; text-align: center; }
.personnel-detail-footer { display: flex; flex: none; justify-content: center; gap: var(--personnel-space); padding: var(--personnel-space) 16px; border-top: 1px solid var(--personnel-border); background: var(--personnel-surface); }
.personnel-detail-footer button { min-height: var(--personnel-control-height); padding-inline: 16px; }
@container (max-width: 590px) {
  .personnel-layout { grid-template-columns: minmax(0, 1fr); }
  .personnel-editor { border-inline-start: 0; border-top: 1px solid #dfe7f1; }
}
</style>
