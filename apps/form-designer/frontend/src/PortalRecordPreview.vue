<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { X } from '@lucide/vue'
import EmployeePortal from './EmployeePortal.vue'
import ResizableDetailDrawer from './ResizableDetailDrawer.vue'
import { currentUser, listUserDirectory, listWorkflows } from './api'
import { disposeSession, initializeSession } from './session'
import { setStorageUser } from './storage'
import type { AuthUser, WorkflowSchema } from './types'
import { readPortalEntry } from './portal-entry'

const user = ref<AuthUser | null>(null)
const startData = ref<{ workflows: WorkflowSchema[]; people: AuthUser[] }>()
const error = ref('')
const loading = ref(false)
const portal = ref<InstanceType<typeof EmployeePortal> | null>(null)
const hostFrame = window.frameElement
const title = readPortalEntry()?.action === 'start' ? '发起审批' : '申请详情'
function notify(action: 'ready' | 'closed' | 'changed') {
  // Only the same-origin host can access this frame element. Its synchronous
  // acknowledgement avoids depending on a native WebView's message bridge.
  const event = new CustomEvent('mj.portal.approval.record', {
    detail: { action }, bubbles: true, cancelable: true,
  })
  if (hostFrame && !hostFrame.dispatchEvent(event)) return
  window.parent.postMessage({ type: 'mj.portal.approval.record', action }, window.location.origin)
}
async function requestClose() {
  if (portal.value) await portal.value.requestPreviewClose()
  else notify('closed')
}
async function load() {
  if (loading.value) return
  loading.value = true
  error.value = ''
  try {
    disposeSession()
    await initializeSession()
    // Each API independently checks the validated session and business access.
    // Load the start form's prerequisites together, and only mount it once all
    // succeed so saved member IDs are still restored against a real directory.
    const starting = readPortalEntry()?.action === 'start'
    const [account, workflows, people] = await Promise.all([
      currentUser(),
      starting ? listWorkflows() : Promise.resolve([]),
      starting ? listUserDirectory() : Promise.resolve([]),
    ])
    startData.value = starting ? { workflows, people } : undefined
    setStorageUser(account.username)
    user.value = account
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '无法读取申请，请刷新重试'
  } finally {
    loading.value = false
    if (error.value) {
      await nextTick()
      notify('ready')
    }
  }
}
function beforeUnload(event: BeforeUnloadEvent) {
  if (!portal.value?.hasPendingChanges()) return
  event.preventDefault()
  event.returnValue = ''
}
function receive(event: MessageEvent) {
  if (event.origin !== window.location.origin || event.source !== window.parent || event.data?.type !== 'mj.portal.approval.record.request') return
  handleRequest(event.data.action)
}
function receiveFrameEvent(event: Event) {
  const { action, source } = (event as CustomEvent).detail ?? {}
  if (source !== window.parent || !['close', 'focus'].includes(action)) return
  event.preventDefault()
  handleRequest(action)
}
function handleRequest(action: string) {
  if (action === 'close') void requestClose()
  if (action === 'focus') {
    window.focus()
    const panel = document.querySelector<HTMLElement>('.platform-detail-drawer-panel')
    ;(panel?.querySelector<HTMLElement>('button:not([disabled])') || panel)?.focus()
  }
}
onMounted(() => {
  document.documentElement.classList.add('approval-record-preview')
  window.addEventListener('message', receive)
  window.addEventListener('mj.portal.approval.record.request', receiveFrameEvent)
  window.addEventListener('beforeunload', beforeUnload)
  void load()
})
onBeforeUnmount(() => {
  disposeSession()
  window.removeEventListener('message', receive)
  window.removeEventListener('mj.portal.approval.record.request', receiveFrameEvent)
  window.removeEventListener('beforeunload', beforeUnload)
  document.documentElement.classList.remove('approval-record-preview')
})
</script>

<template>
  <EmployeePortal v-if="user" ref="portal" :user="user" :management-items="[]" :start-data="startData" record-preview
    @preview-ready="notify('ready')" @close-preview="notify('closed')" @preview-changed="notify('changed')" />
  <ResizableDetailDrawer v-else open content-first labelled-by="record-preview-loading-title" @close="requestClose">
    <section class="employee-dialog employee-drawer-content">
      <header><h2 id="record-preview-loading-title" class="employee-dialog-heading">{{ title }}</h2><button class="employee-close" :aria-label="`关闭${title}`" @click="requestClose"><X :size="18" /></button></header>
      <div class="employee-dialog-body"><p :role="error ? 'alert' : 'status'">{{ error || '正在读取申请…' }}</p></div>
      <footer><button v-if="error" class="employee-primary-button" :disabled="loading" @click="load">重试</button><button class="employee-secondary-button" @click="requestClose">关闭</button></footer>
    </section>
  </ResizableDetailDrawer>
</template>

<style>
html.approval-record-preview, html.approval-record-preview body, html.approval-record-preview #app,
html.approval-record-preview .employee-app { background: transparent; }
html.approval-record-preview .employee-app { height: 100vh; min-height: 0; }
/* The homepage already animates the opening shell. Loading/auth/detail swaps
   inside this dedicated frame must stay in the same position. */
html.approval-record-preview .platform-detail-drawer-panel { animation: none; }
</style>
