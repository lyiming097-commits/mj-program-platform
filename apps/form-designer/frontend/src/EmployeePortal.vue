<script setup lang="ts">
import PersonnelPicker from './PersonnelPicker.vue'
import DepartmentPicker from './DepartmentPicker.vue'
import { departmentDisplay } from './department-value'
import ResizableDetailDrawer from './ResizableDetailDrawer.vue'
import { PlatformUnsavedChangesDialog } from '@platform-ui'
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js"
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { ArrowLeft, ArrowUpRight, BadgeCheck, BriefcaseBusiness, Check, ChevronRight, CircleUserRound, Clock3, FileText, GitFork, Inbox, LayoutGrid, Mail, Megaphone, RefreshCw, UserRound, X } from '@lucide/vue'
import { actOnTask, listApprovalRecords, listMyWorkflowRuns, listTaskHistory, listTaskInbox, listUserDirectory, listWorkflows, loadApprovalRecord, loadForm, recallWorkflowRun } from './api'
import type { ApprovalPortalView, ApprovalRecord, ApprovalRecordScope, ApprovalSection, ApprovalWorkspaceTarget, AuthUser, FormField, FormSchema, FormValues, WorkflowRunResult, WorkflowSchema, WorkflowTaskInboxItem } from './types'
import { portalApplications, portalCategories, type PortalCategory } from './portal-applications'
import WorkflowCatalog from './WorkflowCatalog.vue'
import { recycledCategories, refreshWorkflowCategories, workflowCategory } from './workflow-categories'
import StartApproval from './StartApproval.vue'
import FileUploadField from './FileUploadField.vue'
import ApprovalStatus from './ApprovalStatus.vue'
import ApprovalNavigation from './ApprovalNavigation.vue'
import ApprovalWorkspace from './ApprovalWorkspace.vue'
import './employee-portal.css'
import './approval-home.css'
import { isPortalEmbedded, readPortalEntry } from './portal-entry'

const props = defineProps<{ user: AuthUser; managementItems: { id: string; label: string }[]; recordPreview?: boolean;
  startData?: { workflows: WorkflowSchema[]; people: AuthUser[] } }>()
const emit = defineEmits<{ logout: []; navigate: [page: string]; configure: [target: ApprovalWorkspaceTarget]; workflowChanged: [workflow: WorkflowSchema]; viewChange: [view: ApprovalPortalView]; categoryChange: [category: PortalCategory]; closePreview: []; previewChanged: []; previewReady: [] }>()
type PublishedForm = { workflow: WorkflowSchema; form: FormSchema }
type HistoryEntry = { runId: string; workflowName: string; title: string; applicant: string; runStatus: string; nodeName: string; action: string; comment: string; createdAt: string }
type RecordTab = 'pending' | 'mine' | 'history' | 'copied'
const activeTab = ref<RecordTab>('pending')
const recordSection = ref<HTMLElement | null>(null)
const applicationSection = ref<HTMLElement | null>(null)
const catalogSection = ref<HTMLElement | null>(null)
const applicationCategory = ref<PortalCategory>('产品管理')
const standalone = import.meta.env.VITE_STANDALONE === '1'
const embeddedInPortal = isPortalEmbedded()
const initialRecordsEntry = embeddedInPortal && readPortalEntry()?.action === 'records' ? readPortalEntry() : null
let portalNavigationRequested = false
const previewTitle = readPortalEntry()?.action === 'start' ? '发起审批' : '申请详情'
const view = ref<ApprovalPortalView>(initialRecordsEntry ? 'records' : embeddedInPortal ? 'workspace' : 'home')
const statusOpen = computed(() => view.value === 'records')
const workspaceOpen = computed(() => view.value === 'workspace')
const settingsOpen = computed(() => view.value === 'settings')
watch(view, value => emit('viewChange', value), { immediate: true })
const workspacePage = ref<InstanceType<typeof ApprovalWorkspace> | null>(null)
const statusPage = ref<InstanceType<typeof ApprovalStatus> | null>(null)
const publishedForms = ref<PublishedForm[]>([])
const inbox = ref<WorkflowTaskInboxItem[]>([])
const history = ref<HistoryEntry[]>([])
const myApplications = ref<WorkflowRunResult[]>([])
const copiedApplications = ref<ApprovalRecord[]>([])
const copiedError = ref('')
const directory = ref<AuthUser[]>([])
let directoryRequest: Promise<AuthUser[]> | null = null
let directoryReady = false
function refreshDirectory(): Promise<AuthUser[]> {
  if (directoryRequest) return directoryRequest
  directoryRequest = listUserDirectory().then(users => {
    if (embeddedInPortal) { directory.value = users; directoryReady = true }
    return users
  }).finally(() => { directoryRequest = null })
  return directoryRequest
}
const loading = ref(false)
const taskUploads = ref<string[]>([])
function taskUploadBusy(fieldId: string, value: boolean) {
  taskUploads.value = [...taskUploads.value.filter(id => id !== fieldId), ...(value ? [fieldId] : [])]
}
const error = ref('')
const notice = ref('')
const startDialog = ref<(PublishedForm & { recalled?: WorkflowRunResult }) | null>(null)
const startApproval = ref<InstanceType<typeof StartApproval> | null>(null)
const submittedRun = ref<WorkflowRunResult | null>(null)
const submissionModal = ref<HTMLDialogElement | null>(null)
watch(submittedRun, async run => {
  if (run) {
    await nextTick()
    submissionModal.value?.showModal()
  }
})
function closeSubmission() {
  submissionModal.value?.close()
  submittedRun.value = null
}
const selectedTask = ref<WorkflowTaskInboxItem | null>(null)
const selectedApplication = ref<WorkflowRunResult | null>(null)
const recallPanelOpen = ref(false)
const recallComment = ref('')
const recallBusy = ref(false)
const applicationError = ref('')
const reeditBusy = ref(false)
const applicationBusy = computed(() => recallBusy.value || reeditBusy.value)
const canReedit = computed(() => selectedApplication.value?.status === 'recalled' &&
  selectedApplication.value.applicantUsername === props.user.username)
const taskValues = ref<FormValues>({})
const taskComment = ref('')
const targetUsername = ref('')
const actionBusy = ref(false)
const rejectPanelOpen = ref(false)
const rejectBehavior = ref<'' | 'return' | 'end'>('')
let noticeTimer: ReturnType<typeof setTimeout> | undefined

function cloneData<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T
}

const recordTabs = [
  { key: 'pending', label: '待我处理' }, { key: 'mine', label: '我创建的' },
  { key: 'history', label: '我已处理' }, { key: 'copied', label: '抄送我的' },
] as const
const recordCounts = computed(() => ({
  pending: new Set(inbox.value.map(item => item.runId)).size,
  mine: myApplications.value.length,
  history: new Set(history.value.map(item => item.runId)).size,
  copied: copiedApplications.value.length,
}))
const recordTitle = computed(() => recordTabs.find(item => item.key === activeTab.value)?.label ?? '')
const statusScope = ref<ApprovalRecordScope>(initialRecordsEntry?.scope ?? 'pending')
const navigationItem = computed<ApprovalSection>(() => statusOpen.value ? statusScope.value : settingsOpen.value ? 'settings' : 'workspace')
const navigationCounts = computed(() => ({
  pending: recordCounts.value.pending,
  mine: recordCounts.value.mine,
  processed: recordCounts.value.history,
  copied: recordCounts.value.copied,
}))
async function selectAppCategory(category: PortalCategory, scroll = false) {
  applicationCategory.value = category
  emit('categoryChange', category)
  if (scroll) {
    await nextTick()
    applicationSection.value?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  }
}
async function changeView(next: ApprovalPortalView) {
  if (next === view.value) return true
  if (!await confirmLeaveWorkspace()) return false
  view.value = next
  return true
}
function openApprovalCenter() { return changeView('workspace') }
async function openApprovalRecords(tab: RecordTab | ApprovalRecordScope) {
  if (!await changeView('records')) return
  statusScope.value = tab === 'history' ? 'processed' : tab
}
async function openPortalRecords(scope: ApprovalRecordScope) {
  portalNavigationRequested = true
  if (!await confirmLeaveWorkspace()) return false
  const wasOpen = statusOpen.value
  selectedTask.value = null
  selectedApplication.value = null
  startDialog.value = null
  closeSubmission()
  view.value = 'records'
  statusScope.value = scope
  await nextTick()
  if (wasOpen) await statusPage.value?.refresh()
  return true
}
function selectApprovalSection(item: ApprovalSection) {
  if (item === 'workspace' || item === 'settings') changeView(item)
  else openApprovalRecords(item)
}
async function showRecords(tab: RecordTab) {
  activeTab.value = tab
  await nextTick()
  recordSection.value?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}
async function openStatusDetail(id: string) {
  try { openApplication(await loadApprovalRecord(id)) }
  catch (cause) {
    const message = cause instanceof Error ? cause.message : '无法读取审批详情'
    if (workspaceOpen.value || settingsOpen.value) workspacePage.value?.showError(message)
    else if (statusOpen.value) statusPage.value?.showError(message)
    else error.value = message
  }
}
function openApplication(run: WorkflowRunResult) {
  selectedApplication.value = run
  recallPanelOpen.value = false
  recallComment.value = ''
  applicationError.value = ''
}
async function closeApplication() {
  if (props.recordPreview && !await confirmDiscard(recallDirty.value)) return
  if (!applicationBusy.value) selectedApplication.value = null
}
async function readPublishedForm(workflow: WorkflowSchema): Promise<PublishedForm | null> {
  const snapshot = workflow.publishedSnapshot
  if (!snapshot || workflow.disabledAt || workflow.deletedAt) return null
  return { workflow, form: snapshot.formSchema ?? await loadForm(snapshot.formId) }
}
async function reeditApplication() {
  const run = selectedApplication.value
  if (!run || !canReedit.value || applicationBusy.value) return
  reeditBusy.value = true
  applicationError.value = ''
  try {
    const workflow = (await listWorkflows()).find(item => item.id === run.workflowId)
    const item = workflow && await readPublishedForm(workflow)
    const permissions = item?.form.permissions
    if (!item || recycledCategories.value.has(workflowCategory(item.workflow)) || permissions?.canSubmit === false ||
      (permissions?.accessMode === 'members' && !permissions.members.includes(props.user.username))) {
      applicationError.value = '该流程当前不可发起，无法重新提交。'
      return
    }
    selectedApplication.value = null
    startDialog.value = { ...item, recalled: run }
  } catch (cause) {
    applicationError.value = cause instanceof Error ? cause.message : '无法打开重新编辑表单，请重试'
  } finally { reeditBusy.value = false }
}
async function confirmRecall() {
  const run = selectedApplication.value
  if (!run?.canRecall || recallBusy.value) return
  recallBusy.value = true
  applicationError.value = ''
  try {
    const result = await recallWorkflowRun(run.id, recallComment.value)
    selectedApplication.value = {
      ...run, status: result.runStatus, canRecall: false, recall: result.recall,
      tasks: run.tasks.map(task => ['pending', 'waiting', 'unassigned'].includes(task.status) ? { ...task, status: 'cancelled' as const } : task),
    }
    recallPanelOpen.value = false
    toast('申请已撤回，未完成的待办已取消')
    try { selectedApplication.value = await loadApprovalRecord(run.id) }
    catch { applicationError.value = '申请已撤回，详情刷新失败，请稍后重新打开' }
    await refresh()
    await statusPage.value?.refresh()
    await workspacePage.value?.refresh()
  } catch (cause) {
    applicationError.value = cause instanceof Error ? cause.message : '撤回申请失败，请重试'
    // An approver may have finished while this drawer was open.
    try {
      selectedApplication.value = await loadApprovalRecord(run.id)
      if (!selectedApplication.value.canRecall) recallPanelOpen.value = false
      await refresh()
      await statusPage.value?.refresh()
      await workspacePage.value?.refresh()
    } catch { /* Preserve the confirmation and reason if the network is unavailable. */ }
  } finally { recallBusy.value = false }
}
async function openStatusTask(id: string) {
  try {
    const tasks = await listTaskInbox()
    const task = tasks.find(item => item.runId === id)
    if (!task) { await statusPage.value?.refresh(); await workspacePage.value?.refresh(); const view = workspaceOpen.value ? workspacePage.value : statusPage.value; view?.showError('当前审批已更新，请刷新后查看'); return }
    openTask(task)
  } catch (cause) { const view = workspaceOpen.value ? workspacePage.value : statusPage.value; view?.showError(cause instanceof Error ? cause.message : '无法读取待办') }
}
const taskDirty = computed(() => Boolean(selectedTask.value && (taskComment.value || targetUsername.value ||
  rejectBehavior.value || JSON.stringify(taskValues.value) !== JSON.stringify(selectedTask.value.values || {}))))
const recallDirty = computed(() => Boolean(selectedApplication.value && recallPanelOpen.value && recallComment.value))
const operationBusy = computed(() => actionBusy.value || Boolean(taskUploads.value.length) || applicationBusy.value)
const discardConfirmOpen = ref(false)
let resolveDiscard: ((allowed: boolean) => void) | null = null
function finishDiscard(allowed: boolean) {
  discardConfirmOpen.value = false
  const resolve = resolveDiscard
  resolveDiscard = null
  resolve?.(allowed && !operationBusy.value)
}
async function confirmDiscard(dirty: boolean) {
  if (operationBusy.value || discardConfirmOpen.value) return false
  if (!dirty) return true
  discardConfirmOpen.value = true
  return new Promise<boolean>(resolve => { resolveDiscard = resolve })
}
function hasPendingChanges() { return operationBusy.value || taskDirty.value || recallDirty.value || Boolean(startApproval.value?.hasPendingChanges()) || Boolean(workspacePage.value?.hasPendingChanges()) }
async function confirmLeaveWorkspace() {
  if (!await confirmDiscard(taskDirty.value || recallDirty.value)) return false
  return await startApproval.value?.requestLeave() !== false && await workspacePage.value?.canLeave() !== false
}
async function requestPreviewClose() {
  if (await confirmLeaveWorkspace()) emit('closePreview')
}
let previewOpened = false
watch(() => [selectedApplication.value, selectedTask.value, startDialog.value, submittedRun.value, operationBusy.value, loading.value], () => {
  if (!props.recordPreview) return
  if (selectedApplication.value || selectedTask.value || startDialog.value || submittedRun.value) previewOpened = true
  else if (previewOpened && !operationBusy.value && !loading.value) emit('closePreview')
}, { flush: 'post' })
async function resetHome() {
  if (!await confirmLeaveWorkspace()) return false
  view.value = embeddedInPortal ? 'workspace' : 'home'
  activeTab.value = 'pending'
  void refresh()
  return true
}
function showWorkspaceError(message: string) { workspacePage.value?.showError(message) }
async function refreshWorkspace() { await Promise.all([refresh(), workspacePage.value?.refresh()]) }
defineExpose({ resetHome, showWorkspaceError, refreshWorkspace, confirmLeaveWorkspace, hasPendingChanges, selectAppCategory, openApprovalCenter, openPortalRecords, requestPreviewClose })
function formatDate(value: string) {
  return new Date(value).toLocaleString('zh-CN', { hour12: false })
}
const taskPermissions = computed(() => new Map((selectedTask.value?.task.fieldPermissions ?? []).map((item) => [item.fieldId, item.permission])))
const currentTaskAction = ref('')
const taskCommentRequired = computed(() => selectedTask.value?.actions.find((item) => item.key === currentTaskAction.value)?.opinionMode === 'required')
const transferActionAvailable = computed(() => selectedTask.value?.actions.some((item) => item.key === 'transfer' || item.key === 'countersign') ?? false)

function toast(message: string) {
  notice.value = message
  if (noticeTimer) clearTimeout(noticeTimer)
  noticeTimer = setTimeout(() => { notice.value = '' }, 2600)
}

let refreshRequest = 0
async function refresh() {
  if (props.recordPreview) { emit('previewChanged'); return }
  const request = ++refreshRequest
  void refreshWorkflowCategories().catch(() => {})
  loading.value = true
  error.value = ''
  const catalog = listWorkflows().then(async workflows => {
    const items = (await Promise.all(workflows.map(workflow => readPublishedForm(workflow).catch(() => null))))
      .filter((item): item is PublishedForm => item !== null)
    // The embedded launch catalog is usable before unrelated personal records
    // and organization requests finish. Standalone/mobile keep their loading order.
    if (embeddedInPortal && request === refreshRequest) publishedForms.value = items
    return items
  })
  const [workflowResult, inboxResult, historyResult, directoryResult, applicationsResult, copiedResult] = await Promise.allSettled([
    catalog, listTaskInbox(), listTaskHistory(), refreshDirectory(), listMyWorkflowRuns(), listApprovalRecords('personal'),
  ])
  if (request !== refreshRequest) return
  if (workflowResult.status === 'fulfilled') {
    publishedForms.value = workflowResult.value
  } else error.value = workflowResult.reason instanceof Error ? workflowResult.reason.message : '无法读取已发布表单'
  if (inboxResult.status === 'fulfilled') inbox.value = inboxResult.value
  else if (!error.value) error.value = inboxResult.reason instanceof Error ? inboxResult.reason.message : '无法读取待办'
  if (historyResult.status === 'fulfilled') history.value = historyResult.value
  if (directoryResult.status === 'fulfilled') directory.value = directoryResult.value
  if (applicationsResult.status === 'fulfilled') myApplications.value = applicationsResult.value
  else if (!error.value) error.value = applicationsResult.reason instanceof Error ? applicationsResult.reason.message : '无法读取我的申请记录'
  copiedError.value = copiedResult.status === 'fulfilled' ? '' : '抄送记录加载失败，请刷新重试'
  if (copiedResult.status === 'fulfilled') copiedApplications.value = copiedResult.value.filter(record => record.copied === true)
  loading.value = false
}

let startRequest = 0
async function openStart(item: PublishedForm) {
  const request = ++startRequest
  const requestedView = view.value
  if (embeddedInPortal && !props.recordPreview && !directoryReady && item.form.fields.some(field => field.type === 'member')) {
    toast('正在加载表单人员…')
    try { await refreshDirectory() }
    catch {
      if (request === startRequest && requestedView === view.value) toast('表单人员加载失败，请重新打开申请重试')
      return
    }
    if (request !== startRequest || requestedView !== view.value) return
    notice.value = ''
  }
  startDialog.value = item
}
function onSubmitted(run: WorkflowRunResult) {
  if (props.recordPreview) {
    openApplication(run)
    toast('申请已提交')
  } else submittedRun.value = run
  startDialog.value = null
  void refresh()
  void workspacePage.value?.refresh()
  void statusPage.value?.refresh()
}

function openTask(item: WorkflowTaskInboxItem) {
  selectedTask.value = item
  taskValues.value = cloneData(item.values)
  taskComment.value = ''
  targetUsername.value = ''
  currentTaskAction.value = ''
  rejectPanelOpen.value = false
  rejectBehavior.value = ''
}

function taskFieldEditable(field: FormField) {
  return taskPermissions.value.get(field.id) === 'editable'
}

function formatAction(action: string) {
  const names: Record<string, string> = { agree: '同意', reject: '拒绝', save: '保存', transfer: '转交', countersign: '加签', return: '退回', recall: '撤回', complete: '完成' }
  return names[action] ?? action
}

async function handleTaskAction(action: string, confirmReject = false) {
  if (!selectedTask.value || actionBusy.value) return
  currentTaskAction.value = action
  if (action === 'reject') {
    rejectPanelOpen.value = true
    if (!confirmReject) return
    if (!rejectBehavior.value) { toast('请选择拒绝后处理方式'); return }
  } else rejectPanelOpen.value = false
  if (taskCommentRequired.value && !taskComment.value.trim()) { toast(`请填写${formatAction(action)}意见`); return }
  if ((action === 'transfer' || action === 'countersign') && !targetUsername.value) { toast('请选择要处理的成员'); return }
  actionBusy.value = true
  try {
    await actOnTask(selectedTask.value.runId, selectedTask.value.task.id, {
      action,
      comment: taskComment.value,
      values: cloneData(taskValues.value),
      targetUsername: action === 'transfer' || action === 'countersign' ? targetUsername.value : undefined,
      rejectBehavior: action === 'reject' ? rejectBehavior.value || undefined : undefined,
    })
    selectedTask.value = null
    toast(action === 'save' ? '审批内容已保存' : `已${formatAction(action)}`)
    await refresh()
    await statusPage.value?.refresh()
    await workspacePage.value?.refresh()
  } catch (cause) {
    toast(cause instanceof Error ? cause.message : '处理失败')
  } finally { actionBusy.value = false }
}

function taskAssigneeNames(task: WorkflowTaskInboxItem['task']) {
  if (task.status === 'pending' && (task.executionMode === 'sequential' || (task.nodeType === 'approval' && (task.approvalMode ?? 'sequential') === 'sequential'))) {
    const index = task.activeAssigneeIndex ?? 0
    const name = task.assigneeNames[index] ?? task.assignees[index]
    return name ? `${name}（第 ${index + 1}/${task.assignees.length} 位）` : ''
  }
  return task.assigneeNames.join('、') || task.assignees.join('、')
}

function runStatusText(status: string) {
  return ({ pending: '处理中', pending_assignment: '待分配', completed: '已完成', rejected: '已拒绝', returned: '已退回', recalled: '已撤回' } as Record<string, string>)[status] ?? status
}

function taskStatusText(status: string) {
  return ({ pending: '处理中', waiting: '等待前序', unassigned: '待分配', completed: '已完成', rejected: '已拒绝', returned: '已退回', recalled: '已撤回', cancelled: '已取消' } as Record<string, string>)[status] ?? status
}

const applicationMemberNames = computed(() => {
  const names = new Map(directory.value.map(person => [person.username, person.displayName]))
  const run = selectedApplication.value
  if (run?.applicantUsername && run.applicant) names.set(run.applicantUsername, run.applicant)
  for (const task of run?.tasks ?? []) {
    task.assignees.forEach((id, index) => {
      const name = task.assigneeNames[index]
      if (name) names.set(id, name)
    })
  }
  return names
})

function displayValue(value: unknown, field: FormField) {
  if (field.type === 'department') return departmentDisplay(value) || '--'
  const display = (item: unknown) => field.type === 'member'
    ? applicationMemberNames.value.get(String(item)) || String(item)
    : String(item)
  if (Array.isArray(value)) return value.length ? value.map(display).join('、') : '--'
  return value === undefined || value === null || value === '' ? '--' : display(value)
}

let startDataConsumed = false
async function loadPreviewRecord() {
  if (loading.value) return
  loading.value = true
  error.value = ''
  try {
    const entry = readPortalEntry()
    if (!entry || !['start', 'detail', 'handle'].includes(entry.action)) throw new Error('申请链接无效')
    if (entry.action === 'start') {
      // Draft member IDs must be restored against the directory before mounting
      // the form; record viewing can enrich its names independently below.
      const initialData = !startDataConsumed ? props.startData : undefined
      startDataConsumed = true
      const [workflows, people] = initialData
        ? [initialData.workflows, initialData.people]
        : await Promise.all([listWorkflows(), listUserDirectory()])
      directory.value = people
      const workflow = workflows.find(item => item.id === entry.id)
      const item = workflow ? await readPublishedForm(workflow) : null
      const permissions = item?.form.permissions
      if (!item || permissions?.canSubmit === false || (permissions?.accessMode === 'members' && !permissions.members.includes(props.user.username))) {
        throw new Error('此审批流程已下线或当前账号无权发起，请关闭后刷新首页')
      }
      openStart(item)
      return
    }
    // Names already present in the record can be shown immediately. The full
    // directory progressively enriches names and pickers without hiding it.
    void listUserDirectory().then(people => { directory.value = people }).catch(() => {})
    if (entry.action === 'handle') {
      const task = (await listTaskInbox()).find(item => item.runId === entry.id)
      if (!task) throw new Error('当前审批已更新或已处理，请关闭后刷新首页')
      openTask(task)
    } else openApplication(await loadApprovalRecord(entry.id))
  } catch (cause) { error.value = cause instanceof Error ? cause.message : '无法读取申请，请重试' }
  finally {
    loading.value = false
    await nextTick()
    emit('previewReady')
  }
}

onMounted(async () => {
  if (props.recordPreview) { await loadPreviewRecord(); return }
  emit('categoryChange', applicationCategory.value)
  await refresh()
  if (portalNavigationRequested) return
  const entry = readPortalEntry()
  if (!entry) return
  if (initialRecordsEntry && entry.action === 'records') return
  if (entry.action === 'start') {
    const item = publishedForms.value.find(item => item.workflow.id === entry.id)
    if (item) openStart(item)
    else {
      error.value = '此审批流程已下线或当前账号无权发起，请刷新首页后重试'
      if (embeddedInPortal) workspacePage.value?.showError(error.value)
    }
  } else if (entry.action === 'workspace') openApprovalCenter()
  else {
    await openApprovalRecords(entry.scope)
    await nextTick()
    if (entry.action === 'handle') await openStatusTask(entry.id)
    else if (entry.action === 'detail') await openStatusDetail(entry.id)
  }
})
async function closeTask() {
  if (!await confirmDiscard(taskDirty.value)) return
  selectedTask.value = null
}
</script>

<template>
  <div class="employee-app approval-app">
    <PlatformUnsavedChangesDialog :open="discardConfirmOpen" @cancel="finishDiscard(false)" @confirm="finishDiscard(true)" />
    <template v-if="!recordPreview">
    <ApprovalNavigation v-if="view !== 'home'" :active="navigationItem" :counts="navigationCounts" @select="selectApprovalSection" />
    <KeepAlive>
      <ApprovalWorkspace v-if="workspaceOpen || settingsOpen" ref="workspacePage" :user="user" :items="publishedForms" :directory="directory" :settings-mode="settingsOpen" @start="openStart" @detail="openStatusDetail" @handle="openStatusTask" @configure="target => emit('configure', target)" @changed="item => { emit('workflowChanged', item); refresh() }" />
    </KeepAlive>
    <ApprovalStatus v-if="statusOpen" ref="statusPage" :scope="statusScope" :directory="directory" @detail="openStatusDetail" @handle="openStatusTask" />
    <main v-else-if="view === 'home'" class="employee-main approval-home">
      <div v-if="error" class="employee-error" role="alert">{{ error }}</div>
      <div class="portal-overview">
        <section ref="recordSection" class="approval-record-panel" aria-label="审批记录">
          <header class="portal-record-header">
            <nav class="portal-tabs" aria-label="审批记录类型">
              <button v-for="tab in recordTabs" :key="tab.key" type="button" :aria-pressed="activeTab === tab.key" @click="activeTab = tab.key">{{ tab.label }} ({{ recordCounts[tab.key] }})</button>
            </nav>
            <div class="portal-record-actions">
              <button class="approval-refresh" :disabled="loading" aria-label="刷新审批记录" title="刷新审批记录" @click="refresh"><RefreshCw :size="15" /></button>
              <button class="approval-text-button" aria-label="更多审批记录" @click="openApprovalRecords(activeTab)">更多<ChevronRight :size="14" /></button>
            </div>
          </header>
          <div class="portal-record-body" :aria-label="recordTitle" :aria-busy="loading">
        <div v-if="activeTab === 'pending'">
          <div v-if="inbox.length" class="inbox-list">
            <button v-for="item in inbox" :key="`${item.runId}-${item.task.id}`" class="inbox-row" @click="openTask(item)">
              <span :class="['inbox-type-icon', item.task.nodeType]"><UserRound v-if="item.task.nodeType === 'approval'" :size="17" /><BadgeCheck v-else :size="17" /></span>
              <span class="inbox-copy"><b>{{ item.title }}</b><small>{{ item.applicant }} · {{ item.workflowName }} · {{ item.task.nodeName }}</small></span>
              <span class="inbox-side"><b>{{ taskAssigneeNames(item.task) }}</b><small>{{ formatDate(item.createdAt) }}</small></span><ChevronRight :size="16" />
            </button>
          </div>
          <div v-else class="approval-empty" role="status"><Inbox :size="29" /><span>{{ loading ? '正在加载…' : '暂无待处理的审批' }}</span></div>
        </div>
        <div v-else-if="activeTab === 'history'">
          <div v-if="history.length" class="history-list"><button v-for="(item, index) in history" @click="openStatusDetail(item.runId)" :key="`${item.runId}-${item.nodeName}-${index}`" class="history-row"><span class="history-icon"><Clock3 :size="17" /></span><span class="history-copy"><b>{{ item.title }}</b><small>{{ item.applicant }} · {{ item.workflowName }} · {{ item.nodeName }} · {{ formatDate(item.createdAt) }}</small></span><span class="history-action">{{ formatAction(item.action) }}</span></button></div>
          <div v-else class="approval-empty" role="status">{{ loading ? '正在加载…' : '暂无已处理的审批' }}</div>
        </div>
        <div v-else-if="activeTab === 'copied'">
          <p v-if="copiedError" class="employee-error" role="alert">{{ copiedError }}</p>
          <div v-else-if="copiedApplications.length" class="application-list">
            <button v-for="record in copiedApplications" :key="record.id" class="application-row" @click="openStatusDetail(record.id)">
              <span class="application-icon"><Mail :size="17" /></span>
              <span class="application-copy"><b>{{ record.title }}</b><small>{{ record.workflowName }} · {{ record.applicant }}</small></span>
              <ChevronRight :size="16" />
            </button>
          </div>
          <div v-else class="approval-empty" role="status">{{ loading ? '正在加载…' : '暂无抄送给我的审批' }}</div>
        </div>
        <div v-else>
          <div v-if="myApplications.length" class="application-list"><button v-for="run in myApplications" :key="run.id" class="application-row" @click="openApplication(run)"><span class="application-icon"><FileText :size="17" /></span><span class="application-copy"><b>{{ run.title }}</b><small>{{ run.workflowName }} · {{ formatDate(run.createdAt) }}</small></span><span class="application-side"><b :class="['application-status', run.status]">{{ runStatusText(run.status) }}</b></span><ChevronRight :size="16" /></button></div>
          <div v-else class="approval-empty" role="status">{{ loading ? '正在加载…' : '暂无发起的审批' }}</div>
        </div>
          </div>
        </section>
        <section class="portal-notices" aria-labelledby="portal-notices-title">
          <header><span class="portal-notice-icon"><Megaphone :size="19" /></span><div><h2 id="portal-notices-title">通知公告</h2><p>企业信息发布</p></div></header>
          <div class="portal-notice-empty"><Megaphone :size="30" /><span>暂无通知公告</span></div>
        </section>
      </div>
      <div ref="catalogSection" class="approval-catalog-anchor"><WorkflowCatalog :items="publishedForms" :loading="loading" @start="openStart" @more="openApprovalCenter" /></div>
      <section ref="applicationSection" class="portal-applications" aria-labelledby="portal-applications-title">
        <nav class="portal-tabs" aria-label="应用分类">
          <button v-for="category in portalCategories" :key="category" type="button" :aria-pressed="applicationCategory === category" @click="selectAppCategory(category)">{{ category }}</button>
        </nav>
        <h2 id="portal-applications-title"><LayoutGrid :size="15" />应用</h2>
        <div v-if="portalApplications[applicationCategory].length" class="portal-app-grid">
          <template v-for="app in portalApplications[applicationCategory]" :key="app.name">
            <component :is="app.approvalCenter ? 'button' : app.href && !standalone ? 'a' : 'div'" class="portal-app-card" :href="!standalone ? app.href : undefined" :type="app.approvalCenter ? 'button' : undefined" @click="app.approvalCenter && catalogSection?.scrollIntoView({ block: 'start' })">
              <span class="portal-app-icon"><BriefcaseBusiness :size="18" /></span>
              <span class="portal-app-copy"><strong>{{ app.name }}</strong><small>{{ app.description }}</small></span>
              <ArrowUpRight v-if="app.approvalCenter || (app.href && !standalone)" :size="15" />
              <small v-else class="portal-app-state">{{ app.href ? '本地未启动' : '待接入' }}</small>
            </component>
          </template>
        </div>
        <p v-else class="portal-app-empty">暂无应用</p>
      </section>
    </main>
    </template>

    <ResizableDetailDrawer v-if="recordPreview && !selectedApplication && !selectedTask && !startDialog && !submittedRun" open content-first labelled-by="record-preview-title" @close="requestPreviewClose">
      <section class="employee-dialog employee-drawer-content">
        <header><h2 id="record-preview-title" class="employee-dialog-heading">{{ previewTitle }}</h2><button class="employee-close" :aria-label="`关闭${previewTitle}`" @click="requestPreviewClose"><X :size="18" /></button></header>
        <div class="employee-dialog-body"><p :role="error ? 'alert' : 'status'">{{ error || '正在读取申请…' }}</p></div>
        <footer><button v-if="error" class="employee-primary-button" :disabled="loading" @click="loadPreviewRecord">重试</button><button class="employee-secondary-button" @click="requestPreviewClose">关闭</button></footer>
      </section>
    </ResizableDetailDrawer>

    <StartApproval v-if="startDialog" ref="startApproval" :workflow="startDialog.workflow" :form="startDialog.form" :user="user" :directory="directory" :recalled="startDialog.recalled"
      :homepage="recordPreview" :suspended="recordPreview && discardConfirmOpen" :confirm-discard="recordPreview ? confirmDiscard : undefined" @close="startDialog = null" @submitted="onSubmitted" />

    <ResizableDetailDrawer v-if="selectedTask" :open="Boolean(selectedTask)" :content-first="recordPreview" :suspended="actionBusy || Boolean(taskUploads.length) || discardConfirmOpen" @close="closeTask">
      <section class="employee-dialog employee-drawer-content task-dialog" role="dialog" aria-modal="true" :aria-label="selectedTask.task.nodeName">
        <header><span :class="['employee-dialog-icon', selectedTask.task.nodeType]"><UserRound v-if="selectedTask.task.nodeType === 'approval'" :size="17" /><BadgeCheck v-else :size="17" /></span><span class="employee-dialog-heading"><b>{{ selectedTask.task.nodeName }}</b><small>{{ selectedTask.workflowName }} · {{ selectedTask.task.nodeType === 'approval' ? '审批任务' : '执行任务' }}</small></span><button class="employee-close" aria-label="关闭" @click="closeTask"><X :size="18" /></button></header>
        <div class="task-context"><span>申请事项 <b>{{ selectedTask.title }}</b></span><span>发起人 <b>{{ selectedTask.applicant }}</b></span><span>申请时间 <b>{{ new Date(selectedTask.createdAt).toLocaleString() }}</b></span></div>
        <div class="employee-dialog-body">
          <div class="task-assignee-line"><span>处理人</span><b>{{ taskAssigneeNames(selectedTask.task) }}</b></div>
          <div class="employee-form-grid task-fields">
            <div v-for="field in selectedTask.form.fields" :key="field.id" :class="['employee-form-field', field.width]">
              <label>{{ field.label }}<i v-if="field.required">*</i><small v-if="!taskFieldEditable(field)">只读</small></label>
              <p v-if="field.type === 'description'" class="employee-description">{{ taskValues[field.id] ?? field.defaultValue ?? '--' }}</p>
              <textarea v-else-if="field.type === 'textarea'" v-model="taskValues[field.id] as string" :readonly="!taskFieldEditable(field)" :placeholder="field.placeholder" rows="3"></textarea>
              <div v-else-if="field.type === 'radio' || field.type === 'checkbox'" class="employee-choice-list"><label v-for="option in field.options" :key="option"><input v-model="taskValues[field.id]" :disabled="!taskFieldEditable(field)" :type="field.type === 'radio' ? 'radio' : 'checkbox'" :name="`${selectedTask.task.id}-${field.id}`" :value="option" />{{ option }}</label></div>
              <select v-else-if="field.type === 'select' || field.type === 'multiSelect'" v-model="taskValues[field.id]" :disabled="!taskFieldEditable(field)" :multiple="field.type === 'multiSelect'"><option v-if="field.type === 'select'" value="" disabled>{{ field.placeholder || '请选择' }}</option><option v-for="option in field.options" :key="option" :value="option">{{ option }}</option></select>
              <PersonnelPicker v-else-if="field.type === 'member'" :model-value="String(taskValues[field.id] ?? '')" :users="directory" :label="field.label" :required="field.required" :disabled="!taskFieldEditable(field) || actionBusy" @update:model-value="taskValues[field.id] = $event"><div class="employee-input-wrap"><input v-model="taskValues[field.id] as string" :readonly="!taskFieldEditable(field)" :placeholder="field.placeholder" /></div></PersonnelPicker>
              <DepartmentPicker v-else-if="field.type === 'department'" :model-value="taskValues[field.id]" :label="field.label" :required="field.required" :disabled="!taskFieldEditable(field) || actionBusy" @update:model-value="taskValues[field.id] = $event"><template #default="{ value, update }"><div class="employee-input-wrap"><input :value="value" :readonly="!taskFieldEditable(field) || actionBusy" :placeholder="field.placeholder" @input="update(($event.target as HTMLInputElement).value)" /></div></template></DepartmentPicker>
              <FileUploadField v-else-if="field.type === 'image' || field.type === 'attachment'" :model-value="taskValues[field.id]" :field-id="field.id" :label="field.label" :image="field.type === 'image'" :workflow-id="selectedTask.workflowId" :run-id="selectedTask.runId" :task-id="selectedTask.task.id" :readonly="!taskFieldEditable(field)" :disabled="actionBusy" @update:model-value="taskValues[field.id] = $event" @busy="taskUploadBusy(field.id, $event)" />
              <div v-else class="employee-input-wrap"><input v-model="taskValues[field.id] as string" :readonly="!taskFieldEditable(field)" :type="field.type === 'number' ? 'number' : field.type === 'date' ? 'date' : 'text'" :step="field.type === 'number' ? 'any' : undefined" :placeholder="field.placeholder" /></div>
            </div>
          </div>
          <label class="employee-comment-label">处理意见<textarea v-model="taskComment" rows="2" placeholder="填写审批或执行备注"></textarea></label>
          <div v-if="rejectPanelOpen" class="employee-reject-panel" role="group" aria-label="拒绝后处理">
            <b>拒绝后处理</b>
            <label><input v-model="rejectBehavior" type="radio" value="return" name="reject-behavior" :disabled="actionBusy" />退回发起人</label>
            <label><input v-model="rejectBehavior" type="radio" value="end" name="reject-behavior" :disabled="actionBusy" />结束流程</label>
            <div><button class="employee-secondary-button" :disabled="actionBusy" @click="rejectPanelOpen = false; rejectBehavior = ''; currentTaskAction = ''">取消拒绝</button><button class="employee-action-button" :disabled="actionBusy || !rejectBehavior" @click="handleTaskAction('reject', true)">{{ actionBusy ? '处理中…' : '确认拒绝' }}</button></div>
          </div>
          <div v-if="transferActionAvailable" class="employee-comment-label">转交/加签成员<PersonnelPicker v-model="targetUsername" :users="directory.filter(item => item.username !== user.username)" label="转交/加签成员" :disabled="actionBusy"><select v-model="targetUsername"><option value="">选择成员</option><option v-for="person in directory.filter((item) => item.username !== user.username)" :key="person.username" :value="person.username">{{ person.displayName }} · {{ person.department }}</option></select></PersonnelPicker></div>
        </div>
        <footer><button class="employee-secondary-button" :disabled="actionBusy || Boolean(taskUploads.length)" @click="closeTask">关闭</button><button v-for="action in selectedTask.actions" :key="action.key" :class="['employee-action-button', { primary: action.key === 'agree' || action.key === 'complete' }]" :disabled="actionBusy || Boolean(taskUploads.length)" @click="handleTaskAction(action.key)">{{ actionBusy && currentTaskAction === action.key ? '处理中…' : action.name }}</button></footer>
      </section>
    </ResizableDetailDrawer>

    <ResizableDetailDrawer v-if="selectedApplication" :open="Boolean(selectedApplication)" :content-first="recordPreview" :suspended="applicationBusy || (recordPreview && discardConfirmOpen)" @close="closeApplication">
      <section class="employee-dialog employee-drawer-content application-dialog" role="dialog" aria-modal="true" :aria-label="`${selectedApplication.title}流程详情`">
        <header><span class="employee-dialog-icon"><CircleUserRound :class="{ 'application-heading-person-desktop': !recordPreview }" :size="20" aria-hidden="true" /><GitFork v-if="!recordPreview" class="application-heading-flow-mobile" :size="17" aria-hidden="true" /></span><span class="employee-dialog-heading"><b>{{ selectedApplication.title }}</b><small>{{ selectedApplication.workflowName }} · 第 {{ selectedApplication.workflowVersion }} 版</small></span><button class="employee-close" aria-label="关闭" :disabled="applicationBusy" @click="closeApplication"><X :size="18" /></button></header>
        <div class="application-context"><span>申请人 <b>{{ selectedApplication.applicant }}</b></span><span>提交时间 <b>{{ new Date(selectedApplication.createdAt).toLocaleString() }}</b></span><span>流程状态 <b>{{ runStatusText(selectedApplication.status) }}</b></span></div>
        <div class="employee-dialog-body application-detail-body">
          <div v-if="applicationError" class="employee-error" role="alert">{{ applicationError }}</div>
          <section v-if="recallPanelOpen" class="application-recall-panel" aria-label="撤回确认">
            <h3>确认撤回这条申请？</h3>
            <p>撤回后，未完成的审批和执行待办将取消，申请内容及已有处理记录会保留。</p>
            <label class="employee-comment-label">撤回原因（选填）<textarea v-model="recallComment" maxlength="2000" rows="2" :disabled="recallBusy" placeholder="填写撤回原因"></textarea></label>
          </section>
          <section v-if="selectedApplication.recall" class="application-recall-record" aria-label="撤回记录">
            <h3>撤回记录</h3>
            <p>{{ selectedApplication.recall.displayName }} · 已撤回 · {{ formatDate(selectedApplication.recall.createdAt) }}</p>
            <p v-if="selectedApplication.recall.comment">{{ selectedApplication.recall.comment }}</p>
          </section>
          <section class="application-form-card" aria-labelledby="application-form-title">
            <header class="application-form-heading">
              <h3 id="application-form-title"><FileText :size="16" aria-hidden="true" />申请内容</h3>
              <span>只读</span>
            </header>
            <div class="application-form-content">
              <dl v-if="selectedApplication.formSchema?.fields.length" class="employee-form-grid application-values">
                <div v-for="field in selectedApplication.formSchema.fields" :key="field.id" :class="['employee-form-field', field.width]">
                  <dt>{{ field.label }}</dt>
                  <dd>
                    <FileUploadField
                      v-if="field.type === 'image' || field.type === 'attachment'"
                      :model-value="selectedApplication.values?.[field.id]" :field-id="field.id" :label="field.label"
                      :image="field.type === 'image'" :run-id="selectedApplication.id" readonly
                    />
                    <p v-else class="application-value">{{ displayValue(selectedApplication.values?.[field.id] ?? field.defaultValue, field) }}</p>
                  </dd>
                </div>
              </dl>
              <p v-else class="application-no-fields">没有可显示的表单内容</p>
            </div>
          </section>
          <section class="application-detail-section">
            <h3>流程记录</h3>
            <ol v-if="selectedApplication.tasks.length" class="application-timeline">
              <li v-for="task in selectedApplication.tasks" :key="task.id" :class="['application-timeline-item', task.status]">
                <span class="application-timeline-marker"><Mail v-if="task.nodeType === 'cc'" :size="14" /><UserRound v-else-if="task.nodeType === 'approval'" :size="14" /><BadgeCheck v-else :size="14" /></span>
                <div class="application-timeline-content">
                  <div class="application-timeline-heading"><b>{{ task.nodeName }}</b><span :class="['application-status', task.status]">{{ task.nodeType === 'cc' && task.status === 'completed' ? '已抄送' : taskStatusText(task.status) }}</span></div>
                  <small>{{ task.nodeType === 'cc' ? '抄送' : task.nodeType === 'approval' ? '审批' : '执行' }} · {{ task.assigneeNames.join('、') || '未分配' }}</small>
                  <div v-if="task.decisions?.length" class="application-decisions">
                    <div v-for="(decision, index) in task.decisions" :key="`${decision.username}-${index}`" class="application-decision"><span><b>{{ decision.displayName }}</b> · {{ formatAction(decision.action) }}<template v-if="decision.action === 'reject' && decision.rejectBehavior"> · {{ decision.rejectBehavior === 'return' ? '退回发起人' : '结束流程' }}</template><small>{{ new Date(decision.createdAt).toLocaleString() }}</small></span><p v-if="decision.comment">{{ decision.comment }}</p></div>
                  </div>
                </div>
              </li>
            </ol>
            <div v-else class="application-no-fields">此流程没有审批或执行节点</div>
          </section>
        </div>
        <footer>
          <template v-if="selectedApplication.canRecall">
            <button v-if="!recallPanelOpen" class="employee-action-button application-recall-button" @click="recallPanelOpen = true; applicationError = ''">撤回申请</button>
            <template v-else>
              <button class="employee-secondary-button" :disabled="recallBusy" @click="recallPanelOpen = false">取消撤回</button>
              <button class="employee-action-button application-recall-button" :disabled="recallBusy" @click="confirmRecall">{{ recallBusy ? '撤回中…' : '确认撤回' }}</button>
            </template>
          </template>
          <button v-if="canReedit" type="button" class="employee-primary-button" :disabled="applicationBusy" @click="reeditApplication">{{ reeditBusy ? '加载中…' : '重新编辑' }}</button>
          <button :class="canReedit ? 'employee-secondary-button' : 'employee-primary-button'" :disabled="applicationBusy" @click="closeApplication">关闭</button>
        </footer>
      </section>
    </ResizableDetailDrawer>

    <Teleport to="body">
      <dialog v-if="submittedRun" ref="submissionModal" v-backdrop-dismiss="closeSubmission" class="submission-modal-shell" aria-labelledby="submission-modal-title" @cancel.prevent="closeSubmission">
        <section class="submission-modal" @click.stop>
          <header><h2 id="submission-modal-title">提交成功</h2><button class="submission-close" aria-label="关闭" @click="closeSubmission"><X :size="20" /></button></header>
          <div class="submission-modal-body">
            <h3>审批流程</h3>
            <div class="submission-timeline-scroll" tabindex="0" aria-label="审批流程节点">
              <ol class="submission-timeline">
                <li><span class="submission-avatar"><UserRound :size="26" /></span><div><b>{{ submittedRun.applicant }}</b><small>提交申请</small></div></li>
                <li v-for="task in submittedRun.tasks" :key="task.id">
                  <span class="submission-avatar"><Mail v-if="task.nodeType === 'cc'" :size="26" /><UserRound v-else-if="task.nodeType === 'approval'" :size="26" /><BadgeCheck v-else :size="26" /></span>
                  <div><b>{{ task.assigneeNames.join('、') || '待分配' }}</b><small>{{ task.nodeName }}</small><span class="submission-node-status">{{ task.nodeType === 'cc' && task.status === 'completed' ? '已抄送' : taskStatusText(task.status) }}</span></div>
                </li>
              </ol>
              <p v-if="!submittedRun.tasks.length" class="submission-empty">{{ submittedRun.status === 'completed' ? '无需审批，流程已完成' : '申请已提交，请在申请详情中查看后续进度' }}</p>
            </div>
          </div>
          <footer><span role="status"><Check :size="15" />流程已提交</span><button @click="closeSubmission">确定</button></footer>
        </section>
      </dialog>
    </Teleport>

    <Transition name="employee-notice"><div v-if="notice" class="employee-toast">{{ notice }}</div></Transition>
  </div>
</template>
