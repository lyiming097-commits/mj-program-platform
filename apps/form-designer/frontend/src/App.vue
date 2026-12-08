<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { isPortalEmbedded, isPortalRecordPreview, readPortalEntry } from './portal-entry'
import { PlatformTopBar, PlatformSidebar } from '@platform-ui'
import { ArrowLeft, FilePenLine, Home, X } from '@lucide/vue'
const Designer = defineAsyncComponent(() => import('./Designer.vue'))
import PortalRecordPreview from './PortalRecordPreview.vue'
import { apiFetchRaw, loadLoginSession, saveLoginSession } from './session'
import type { ApprovalPortalView, AuthUser } from './types'
import { portalCategories, type PortalCategory } from './portal-applications'
import './platform-shell.css'
const user = ref<AuthUser | null>(null)
const embeddedInPortal = isPortalEmbedded()
const recordPreview = isPortalRecordPreview()
const designer = ref<any>(null)
const platformSession = ref<any>(null)
const proxyStopping = ref(false)
const settingItems = [{ id: 'organization', label: '组织架构', path: '/auth/settings/organization' }]
const active = ref('工作台')
const portalView = ref<ApprovalPortalView>(embeddedInPortal ? 'workspace' : 'home')
const approvalCenterOpen = ref(false)
const approvalEditor = ref<{ form: boolean; workflow: boolean; busy?: boolean } | null>(null)
const showPrimaryNavigation = computed(() => !embeddedInPortal && Boolean(user.value) && active.value === '工作台' && portalView.value === 'home')
const showApprovalNavigation = computed(() => Boolean(user.value) && active.value === '工作台' && portalView.value !== 'home')
const selectedCategory = ref<PortalCategory>('产品管理')
const items = portalCategories.map(category => ({ id: category, label: category }))
function portalViewChanged(view: typeof portalView.value) {
  portalView.value = view
  if (view !== 'home') approvalCenterOpen.value = true
}
async function showHome(closeCenter = false) {
  if (await designer.value?.resetHome() && closeCenter) approvalCenterOpen.value = false
}
function selectCategory(item: PortalCategory | { id: PortalCategory }) {
  designer.value?.selectAppCategory(typeof item === 'string' ? item : item.id)
}
const managementItems = computed(() => user.value?.role === 'admin' ? [
  { id: '表单设计', label: '表单设计' },
  { id: '流程设计', label: '流程设计' },
  ...((user.value as AuthUser & { canManagePermissions?: boolean }).canManagePermissions ? [
    { id: '数据管理', label: '数据管理' },
  ] : []),
] : [])
const visibleManagementItems = computed(() => approvalEditor.value
  ? managementItems.value.filter(item => item.id === '表单设计' ? approvalEditor.value?.form : item.id === '流程设计' && approvalEditor.value?.workflow)
  : managementItems.value)
async function navigate(item: string | { id: string }) {
  const page = typeof item === 'string' ? item : item.id
  if (page === '工作台') { void showHome(); return }
  if (page === active.value || !visibleManagementItems.value.some(item => item.id === page)) return
  if (!await designer.value?.navigatePlatformPage(page)) return
  active.value = page
}
function userChanged(value: AuthUser) { user.value = value; platformSession.value = loadLoginSession() }
async function signOut() {
  await designer.value?.signOut()
}
function navigatePlatform(item: string | { path?: string }) {
  const path = typeof item === 'string' ? item : item.path
  if (!path) return
  const target = new URL(path, window.location.origin)
  if (target.origin !== window.location.origin) return
  designer.value?.requestPlatformAction(() => window.location.assign(target.href))
}
function stopProxy() {
  if (proxyStopping.value || !platformSession.value?.isProxying) return
  designer.value?.requestPlatformAction(async () => {
    proxyStopping.value = true
    try {
      const response = await apiFetchRaw('/api/auth/proxy/stop', { method: 'POST' })
      const data = await response.json()
      if (!response.ok) throw new Error(data?.error || '退出代理失败，请重试')
      saveLoginSession(data)
      window.location.reload()
    } finally { proxyStopping.value = false }
  })
}
function publishEditorState() {
  if (!embeddedInPortal || recordPreview) return
  const state = { open: Boolean(approvalEditor.value), active: Boolean(approvalEditor.value && active.value !== '工作台'),
    busy: Boolean(approvalEditor.value?.busy) }
  // The host acknowledges synchronously, including in WebViews that consume postMessage.
  const event = new CustomEvent('mj.portal.approval.editor.state', { detail: state, bubbles: true, cancelable: true })
  if (window.frameElement && !window.frameElement.dispatchEvent(event)) return
  window.parent.postMessage({ type: 'mj.portal.approval.editor.state', ...state }, window.location.origin)
}
watch([approvalEditor, active], publishEditorState, { flush: 'post' })
async function handlePortalEditorAction(action: string) {
  if (action === 'workspace') await designer.value?.openApprovalCenter()
  else if (action === 'resume') await designer.value?.resumeApprovalEditor()
  else if (action === 'close') await designer.value?.returnToWorkspace()
  else if (action !== 'query') return
  publishEditorState()
}
function receivePortalEditorAction(event: Event) {
  const { action, source } = (event as CustomEvent).detail ?? {}
  if (!embeddedInPortal || recordPreview || source !== window.parent || !['workspace', 'resume', 'close', 'query'].includes(action)) return
  event.preventDefault()
  void handlePortalEditorAction(action)
}
let pendingPortalPath = ''
let portalNavigationRequest = 0
async function openPortalPath(path: string) {
  const entry = readPortalEntry(path)
  if (!entry || recordPreview) return
  const request = ++portalNavigationRequest
  if (!designer.value || !user.value) { pendingPortalPath = path; return }
  if (entry.action === 'records') {
    if (await designer.value.openApprovalRecords(entry.scope) && request === portalNavigationRequest) {
      window.history.replaceState(window.history.state, '', path)
    }
  } else if (entry.action === 'workspace') await designer.value.openApprovalCenter()
  else designer.value.requestPlatformAction(() => window.location.assign(path))
}
watch([designer, user], async () => {
  if (!pendingPortalPath || !designer.value || !user.value) return
  await nextTick()
  const path = pendingPortalPath
  pendingPortalPath = ''
  await openPortalPath(path)
})
function receivePortalNavigation(event: Event) {
  const { path, source } = (event as CustomEvent).detail ?? {}
  if (!embeddedInPortal || recordPreview || source !== window.parent || typeof path !== 'string' || !readPortalEntry(path)) return
  event.preventDefault()
  void openPortalPath(path)
}
async function navigateFromPortal(event: MessageEvent) {
  if (window.parent === window || event.source !== window.parent || event.origin !== window.location.origin) return
  if (embeddedInPortal && !recordPreview && event.data?.type === 'mj.portal.approval.editor.action') {
    await handlePortalEditorAction(event.data.action)
    return
  }
  if (event.data?.type !== 'mj.portal.approval.navigate' || typeof event.data.path !== 'string') return
  await openPortalPath(event.data.path)
}
onMounted(() => {
  window.addEventListener('message', navigateFromPortal)
  // Listen on this document's window so reloading the iframe cannot retain an old editor.
  window.addEventListener('mj.portal.approval.editor.action', receivePortalEditorAction)
  window.addEventListener('mj.portal.approval.navigate', receivePortalNavigation)
  publishEditorState()
})
onBeforeUnmount(() => {
  window.removeEventListener('message', navigateFromPortal)
  window.removeEventListener('mj.portal.approval.editor.action', receivePortalEditorAction)
  window.removeEventListener('mj.portal.approval.navigate', receivePortalNavigation)
})
</script>
<template>
  <PortalRecordPreview v-if="recordPreview" />
  <template v-else>
  <PlatformTopBar v-if="!embeddedInPortal" fixed :session="platformSession" :setting-items="settingItems" :proxy-stopping="proxyStopping" @center-click="navigatePlatform('/')" @navigate="navigatePlatform" @stop-proxy="stopProxy" @logout="signOut" />
  <nav v-if="user && !embeddedInPortal" class="portal-top-tabs" :class="{ 'approval-center-open': approvalCenterOpen || approvalEditor }" aria-label="平台页面">
    <button type="button" :aria-current="active === '工作台' && portalView === 'home' ? 'page' : undefined" @click="showHome()"><Home :size="15" />首页</button>
    <button v-if="approvalCenterOpen" type="button" :aria-current="showApprovalNavigation ? 'page' : undefined" @click="designer?.openApprovalCenter()">审批中心</button>
    <button v-if="approvalCenterOpen" type="button" aria-label="关闭审批中心" @click="showHome(true)"><X :size="15" /></button>
    <button v-if="approvalEditor" type="button" :aria-current="active !== '工作台' ? 'page' : undefined" @click="designer?.resumeApprovalEditor()"><FilePenLine :size="15" />流程表单</button>
    <button v-if="approvalEditor" type="button" aria-label="关闭流程表单" @click="designer?.returnToWorkspace()"><X :size="15" /></button>
  </nav>
  <PlatformSidebar v-if="showPrimaryNavigation" fixed class="portal-sidebar" module-title="首页" :module-icon="Home" :items="items" :active-item-id="selectedCategory" @item-click="selectCategory" />
  <nav v-if="showPrimaryNavigation && !approvalCenterOpen && !approvalEditor" class="platform-mobile-nav" aria-label="应用导航">
    <button v-for="category in portalCategories" :key="category" :class="{ active: category === selectedCategory }" @click="selectCategory(category)">{{ category }}</button>
  </nav>
  <div class="platform-content" :class="{ authenticated: user, 'is-portal-embedded': embeddedInPortal, 'management-open': active !== '工作台', 'approval-editor-visible': approvalEditor && active !== '工作台', 'approval-navigation-open': showApprovalNavigation, 'without-primary-nav': user && !showPrimaryNavigation && !showApprovalNavigation }">
    <nav v-if="user && active !== '工作台'" class="management-navigation" aria-label="应用管理导航">
      <button v-if="embeddedInPortal || (!approvalEditor && portalView === 'workspace')" class="management-back" @click="designer?.returnToWorkspace()"><ArrowLeft :size="15" />返回审批中心</button>
      <button v-else-if="!approvalEditor" class="management-back" @click="navigate('工作台')"><ArrowLeft :size="15" />返回审批首页</button>
      <button v-for="item in visibleManagementItems" :key="item.id" :class="{ active: active === item.id || (active === '页面设置' && item.id === '表单设计') }" @click="navigate(item)">{{ item.label }}</button>
    </nav>
    <Designer ref="designer" :management-items="visibleManagementItems" @user-change="userChanged" @page-change="value => active = value" @portal-view-change="portalViewChanged" @portal-category-change="value => selectedCategory = value" @management-page="navigate" @editor-change="value => approvalEditor = value" />
  </div>
  </template>
</template>
