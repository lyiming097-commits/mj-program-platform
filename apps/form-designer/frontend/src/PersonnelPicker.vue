<script setup lang="ts" generic="T extends string | string[]">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue'
import { ChevronDown, ChevronRight, Users, X } from '@lucide/vue'
import { matchesDirectorySearchKeyword } from '@platform-ui/directory-search.js'
import type { PersonOption } from './personnel-directory'

const props = withDefaults(defineProps<{
  modelValue: T; users: PersonOption[]; label?: string; menuLabel?: string; inputId?: string;
  placeholder?: string; disabled?: boolean; loading?: boolean; error?: string; required?: boolean; invalid?: boolean;
  showLabel?: boolean; showSelection?: boolean; clearable?: boolean; maxSelected?: number;
}>(), { label: '搜索人员', placeholder: '搜索姓名、拼音或按部门选择', showSelection: true, clearable: true, maxSelected: Infinity })
const emit = defineEmits<{ 'update:modelValue': [T] }>()
const multiple = computed(() => Array.isArray(props.modelValue))
const selected = computed<string[]>(() => Array.isArray(props.modelValue) ? props.modelValue : props.modelValue ? [String(props.modelValue)] : [])
const selectedName = computed(() => props.users.find(user => user.username === selected.value[0])?.displayName || selected.value[0] || '')
const desktop = ref(window.innerWidth > 960)
const unavailable = computed(() => props.disabled || props.loading)
function updateDesktop() { desktop.value = window.innerWidth > 960; if (!desktop.value) void closeMenu() }

const department = ref('')
const query = ref('')
const open = ref(false)
const browsingPeople = ref(false)
const control = ref<HTMLElement | null>(null)
const search = ref<HTMLInputElement | null>(null)
const menu = ref<HTMLElement | null>(null)
const menuStyle = ref<Record<string, string>>({})
const uid = useId()
const searchId = computed(() => props.inputId || uid)
const menuId = `${uid}-menu`
const menuMetrics = { gap: 5, viewportPadding: 8, maxHeight: 360, desktopMinWidth: 961, minMenuWidth: 280 }
let restoringFocus = false
let positionFrame = 0
const departments = computed(() => {
  const entries = new Map<string, NonNullable<PersonOption['departments']>[number]>()
  for (const user of props.users) for (const item of user.departments || []) entries.set(item.deptId, item)
  return [...entries.values()].sort((a, b) => a.name.localeCompare(b.name, 'zh-CN'))
})
const visibleDepartments = computed(() => departments.value.filter(item => matchesDirectorySearchKeyword(query.value, {
    names: item.name, ids: item.deptId, pinyin: item.pinyin, pinyinInitials: item.pinyinInitials,
  })))
const departmentName = computed(() => departments.value.find(item => item.deptId === department.value)?.name || '全部人员')
const showPeople = computed(() => browsingPeople.value || Boolean(query.value.trim()))
const candidates = computed(() => props.users.filter(user =>
  (!department.value || user.departments?.some(item => item.deptId === department.value))
  && matchesDirectorySearchKeyword(query.value, { names: user.displayName, ids: [user.username, ...(user.searchIds || [])], pinyin: user.pinyin, pinyinInitials: user.pinyinInitials })))
function person(id: string) { return props.users.find(user => user.username === id) }
function optionLabel(user: PersonOption) { return user.nameOnly ? user.displayName : `${user.displayName}（${user.username}）` }
function selectionTitle(id: string) { const user = person(id); return user ? [optionLabel(user), user.note || user.department].filter(Boolean).join(' · ') : id }
function departmentCount(id: string) { return props.users.filter(user => user.departments?.some(item => item.deptId === id)).length }
function positionMenu() {
  if (!open.value || !control.value) return
  if (window.innerWidth < menuMetrics.desktopMinWidth || !control.value.getClientRects().length) { closeMenu(); return }
  const anchor = control.value.getBoundingClientRect()
  const view = window.visualViewport
  const left = (view?.offsetLeft || 0) + menuMetrics.viewportPadding
  const top = (view?.offsetTop || 0) + menuMetrics.viewportPadding
  const right = left + (view?.width || innerWidth) - menuMetrics.viewportPadding * 2
  const bottom = top + (view?.height || innerHeight) - menuMetrics.viewportPadding * 2
  const below = Math.max(0, bottom - anchor.bottom - menuMetrics.gap)
  const above = Math.max(0, anchor.top - top - menuMetrics.gap)
  const upwards = below < menuMetrics.maxHeight && above > below
  const width = Math.min(Math.max(anchor.width, menuMetrics.minMenuWidth), right - left)
  menuStyle.value = {
    width: `${width}px`, maxHeight: `${Math.min(menuMetrics.maxHeight, upwards ? above : below)}px`,
    left: `${Math.max(left, Math.min(anchor.left, right - width))}px`,
    top: upwards ? 'auto' : `${anchor.bottom + menuMetrics.gap}px`,
    bottom: upwards ? `${innerHeight - anchor.top + menuMetrics.gap}px` : 'auto',
    zIndex: control.value.closest('[aria-modal="true"]') ? 'var(--mj-layer-dialog-menu, 180)' : 'var(--mj-layer-menu, 90)',
  }
}
function schedulePosition(event?: Event) {
  if (event?.target instanceof Node && menu.value?.contains(event.target)) return
  cancelAnimationFrame(positionFrame)
  positionFrame = requestAnimationFrame(positionMenu)
}
async function openMenu() {
  if (unavailable.value || restoringFocus || open.value) return
  open.value = true
  await nextTick()
  positionMenu()
  search.value?.focus({ preventScroll: true })
}
async function closeMenu(restoreFocus = false) {
  if (!open.value && !restoreFocus) return
  open.value = false
  query.value = ''
  department.value = ''
  browsingPeople.value = false
  if (restoreFocus) {
    await nextTick()
    restoringFocus = true
    search.value?.focus({ preventScroll: true })
    restoringFocus = false
  }
}
function browseDepartment(id: string) {
  department.value = id
  browsingPeople.value = true
  query.value = ''
  nextTick(() => { search.value?.focus({ preventScroll: true }); positionMenu() })
}
function browseDepartments() {
  department.value = ''
  browsingPeople.value = false
  query.value = ''
  nextTick(() => search.value?.focus({ preventScroll: true }))
}
function contains(target: EventTarget | null) {
  return target instanceof Node && (control.value?.contains(target) || menu.value?.contains(target))
}
function outside(event: Event) { if (open.value && !contains(event.target)) void closeMenu() }
async function handleKeydown(event: KeyboardEvent) {
  if (unavailable.value || !contains(event.target)) return
  if (event.key === 'Escape' && open.value) {
    event.preventDefault()
    event.stopImmediatePropagation()
    await closeMenu(true)
    return
  }
  const isSearch = event.target === search.value
  if (!['ArrowDown', 'ArrowUp', 'Home', 'End', 'Enter'].includes(event.key)) return
  if (isSearch && ['Home', 'End'].includes(event.key)) return
  if (event.key === 'Enter' && !isSearch) {
    if (event.target instanceof HTMLInputElement && event.target.type === 'checkbox') { event.preventDefault(); event.target.click() }
    return
  }
  event.preventDefault()
  event.stopPropagation()
  await openMenu()
  const options = [...(menu.value?.querySelectorAll<HTMLElement>('[data-assignee-option]:not(:disabled)') || [])]
  if (!options.length) return
  const index = options.indexOf(document.activeElement as HTMLElement)
  const next = event.key === 'End' || (index < 0 && event.key === 'ArrowUp') ? options.length - 1
    : event.key === 'Home' || index < 0 ? 0
      : Math.max(0, Math.min(options.length - 1, index + (event.key === 'ArrowUp' ? -1 : 1)))
  options[next]?.focus({ preventScroll: true })
  options[next]?.scrollIntoView({ block: 'nearest' })
}
function isDisabled(id: string) { return unavailable.value || (multiple.value && !selected.value.includes(id) && selected.value.length >= props.maxSelected) }
function toggle(id: string) {
  if (isDisabled(id)) return
  if (!multiple.value && selected.value.includes(id)) { void closeMenu(true); return }
  const value = multiple.value ? selected.value.includes(id) ? selected.value.filter(value => value !== id) : [...selected.value, id] : id
  emit('update:modelValue', value as T)
  if (!multiple.value) void closeMenu(true)
}
function clear() {
  if (unavailable.value) return
  emit('update:modelValue', (multiple.value ? [] : '') as T)
  void closeMenu(true)
}
watch(unavailable, value => { if (value) void closeMenu() })
onMounted(() => {
  document.addEventListener('pointerdown', outside, true)
  document.addEventListener('focusin', outside, true)
  document.addEventListener('keydown', handleKeydown, true)
  window.addEventListener('resize', schedulePosition)
  window.addEventListener('resize', updateDesktop)
  window.addEventListener('scroll', schedulePosition, true)
  window.visualViewport?.addEventListener('resize', schedulePosition)
})
onBeforeUnmount(() => {
  cancelAnimationFrame(positionFrame)
  document.removeEventListener('pointerdown', outside, true)
  document.removeEventListener('focusin', outside, true)
  document.removeEventListener('keydown', handleKeydown, true)
  window.removeEventListener('resize', schedulePosition)
  window.removeEventListener('resize', updateDesktop)
  window.removeEventListener('scroll', schedulePosition, true)
  window.visualViewport?.removeEventListener('resize', schedulePosition)
})
</script>

<template>
  <div v-if="desktop" class="personnel-picker">
    <label v-if="showLabel" class="setting-label" :for="searchId">{{ label }}</label>
    <div ref="control" class="assignee-search-control">
      <input :id="searchId" ref="search" :value="open ? query : multiple ? '' : selectedName" type="text" role="combobox" autocomplete="off"
        class="setting-input" :placeholder="department ? `${departmentName}内搜索人员` : placeholder"
        :disabled="unavailable" :aria-label="label" :title="!multiple && selected[0] ? selectionTitle(selected[0]) : undefined" :aria-required="required || undefined" :aria-invalid="invalid || undefined" :aria-expanded="open" :aria-controls="menuId" aria-haspopup="dialog"
        @focus="openMenu" @click="openMenu" @input="query = ($event.target as HTMLInputElement).value; openMenu()" />
      <button v-if="clearable && !multiple && selected.length && !open" type="button" class="icon-button small-icon" :disabled="unavailable" :aria-label="`清除${label}`" @click="clear"><X :size="14" /></button>
      <button v-else type="button" class="icon-button small-icon" :disabled="unavailable" :aria-label="open ? '收起人员选择' : '展开人员选择'"
        @click="open ? closeMenu(true) : openMenu()"><ChevronDown :size="14" aria-hidden="true" /></button>
    </div>
    <Teleport to="body">
      <div v-if="open" :id="menuId" ref="menu" class="assignee-menu" :style="menuStyle" role="dialog"
        :aria-label="menuLabel || label" :data-platform-picker-trigger="searchId">
        <div class="assignee-menu-heading">
          <template v-if="browsingPeople">
            <button type="button" class="assignee-back" @click="browseDepartments">全部部门</button>
            <ChevronRight :size="14" aria-hidden="true" /><strong>{{ departmentName }}</strong>
          </template>
          <span v-else>{{ query.trim() ? '搜索结果' : '按部门选择成员' }}</span>
        </div>
        <p v-if="error" class="assignee-empty" role="alert">{{ error }}</p>
        <div class="assignee-menu-content">
          <div v-if="!browsingPeople" role="group" aria-label="部门">
            <button v-if="!query.trim()" type="button" class="assignee-department" data-assignee-option @click="browseDepartment('')">
              <Users :size="15" aria-hidden="true" /><span>全部人员</span><small>{{ users.length }} 人</small><ChevronRight :size="14" aria-hidden="true" />
            </button>
            <button v-for="item in visibleDepartments" :key="item.deptId" type="button" class="assignee-department"
              :aria-label="`选择部门 ${item.name}`" :title="item.departmentPathText || item.name" data-assignee-option @click="browseDepartment(item.deptId)">
              <span>{{ item.name }}</span><small>{{ departmentCount(item.deptId) }} 人</small><ChevronRight :size="14" aria-hidden="true" />
            </button>
          </div>
          <div v-if="showPeople" role="group" :aria-label="`${label}候选人员`">
            <p v-if="!browsingPeople && visibleDepartments.length" class="assignee-result-label">人员</p>
            <template v-for="user in candidates" :key="user.username">
            <label v-if="multiple" class="assignee-candidate" :class="{ disabled: isDisabled(user.username) }">
              <input type="checkbox" :checked="selected.includes(user.username)" :disabled="isDisabled(user.username)" :aria-label="optionLabel(user)"
                data-assignee-option @change="toggle(user.username)" />
              <span><strong>{{ user.displayName }}</strong><small>{{ user.note || user.department || '未分配部门' }}<template v-if="!user.nameOnly"> · {{ user.username }}</template></small></span>
            </label>
            <button v-else type="button" class="assignee-candidate assignee-single" data-assignee-option
              :aria-label="optionLabel(user)" :aria-pressed="selected.includes(user.username)" :disabled="unavailable" @click="toggle(user.username)">
              <span><strong>{{ user.displayName }}</strong><small>{{ user.note || user.department || '未分配部门' }}<template v-if="!user.nameOnly"> · {{ user.username }}</template></small></span>
            </button>
            </template>
            <p v-if="!candidates.length && (browsingPeople || !visibleDepartments.length)" class="assignee-empty" role="status">没有匹配人员，请调整部门或搜索条件</p>
          </div>
        </div>
        <div class="assignee-menu-footer"><span>已选 {{ selected.length }} 人</span><button type="button" @click="closeMenu(true)">完成</button></div>
      </div>
    </Teleport>
    <div v-if="multiple && showSelection && selected.length" class="personnel-selection" :aria-label="`已选${label}`">
      <span v-for="id in selected" :key="id" class="personnel-chip" :title="selectionTitle(id)"><span>{{ person(id)?.displayName || id }}</span><button type="button" :disabled="unavailable" :aria-label="`移除${label} ${person(id)?.displayName || id}（${id}）`" @click="toggle(id)"><X :size="12" /></button></span>
    </div>
  </div>
  <slot v-else />
</template>

<style scoped>
.personnel-picker, .assignee-menu { --assignee-picker-gap: 8px; --assignee-picker-radius: 8px; --assignee-picker-hover: var(--mj-color-primary-soft, #eff6ff); --assignee-picker-surface: var(--mj-color-surface, #fff); --assignee-picker-control-height: 36px; }
.personnel-picker { display: grid; gap: var(--assignee-picker-gap); min-width: 0; width: 100%; }
.personnel-picker .setting-label { margin: 0; }
.assignee-search-control { position: relative; }
.assignee-search-control .setting-input { height: var(--assignee-picker-control-height); padding-right: 34px; }
.assignee-search-control > button { position: absolute; right: 4px; top: 5px; }
.assignee-menu { position: fixed; display: flex; flex-direction: column; overflow: hidden; border: 1px solid var(--line); border-radius: var(--assignee-picker-radius); background: var(--assignee-picker-surface); box-shadow: 0 12px 28px rgb(15 23 42 / 16%); font-size: 12px; }
.assignee-menu-heading, .assignee-menu-footer { display: flex; align-items: center; gap: 4px; padding: var(--assignee-picker-gap); flex: none; color: var(--muted); }
.assignee-menu-heading { border-bottom: 1px solid var(--line); }
.assignee-menu-heading strong { min-width: 0; overflow-wrap: anywhere; font-weight: 500; color: var(--text); }
.assignee-menu-content { overflow: auto; min-height: 0; padding: 4px; }
.assignee-menu button { border: 0; background: transparent; font: inherit; }
.assignee-menu .assignee-back { color: var(--blue); padding: 4px; flex: none; }
.assignee-department { display: flex; align-items: center; width: 100%; min-height: var(--assignee-picker-control-height); gap: var(--assignee-picker-gap); padding: var(--assignee-picker-gap); text-align: left; border-radius: 4px; }
.assignee-department > span { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.assignee-department small { color: var(--muted); white-space: nowrap; font-size: 12px; }
.assignee-menu-footer { border-top: 1px solid var(--line); justify-content: space-between; }
.assignee-menu-footer button { color: var(--blue); border-radius: 4px; padding: 4px var(--assignee-picker-gap); }
.assignee-result-label { color: var(--muted); margin: 0; padding: var(--assignee-picker-gap); }
.assignee-candidate { display: flex; gap: var(--assignee-picker-gap); align-items: center; padding: var(--assignee-picker-gap); cursor: pointer; }
.assignee-candidate:hover, .assignee-candidate:focus-within, .assignee-menu button:hover { background: var(--assignee-picker-hover); }
.assignee-candidate input { accent-color: var(--blue); flex: none; }
.assignee-candidate > span { display: grid; gap: 4px; min-width: 0; overflow-wrap: anywhere; }
.assignee-candidate strong { font-size: 12px; font-weight: 500; }
.assignee-candidate small { font-size: 12px; color: var(--muted); }
.assignee-empty { padding: var(--assignee-picker-gap); color: var(--muted); font-size: 12px; line-height: 1.6; margin: 0; }
@media (max-width: 960px) { .personnel-picker, .assignee-menu { display: none; } }
.personnel-picker .assignee-search-control input.setting-input { box-sizing: border-box; width: 100%; min-width: 0; height: var(--assignee-picker-control-height); border: 1px solid var(--line); border-radius: 6px; padding: 0 34px 0 10px; background: var(--assignee-picker-surface); font-size: 13px; color: var(--text); }
.personnel-picker .assignee-search-control input:disabled { background: var(--mj-color-surface-muted, #f8fafc); cursor: not-allowed; }
.assignee-menu .assignee-single { width: 100%; text-align: left; }
.assignee-candidate.disabled { opacity: .5; cursor: not-allowed; }
.personnel-selection { display: flex; flex-wrap: wrap; gap: 6px; }
.personnel-chip { display: inline-flex; align-items: center; gap: 4px; max-width: 100%; padding: 3px 6px; border-radius: 4px; background: var(--assignee-picker-hover); font-size: 12px; }
.personnel-chip > span { min-width: 0; overflow-wrap: anywhere; }
.personnel-chip button { display: grid; place-items: center; flex: none; width: 22px; height: 22px; border: 0; background: transparent; color: var(--muted); }
</style>
