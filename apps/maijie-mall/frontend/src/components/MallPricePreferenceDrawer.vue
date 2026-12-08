<template>
  <el-drawer
    :model-value="drawerVisible"
    title="价格显示"
    size="min(560px, 100vw)"
    class="mall-price-preference-drawer"
    data-ai-dialog="mall.price-preference"
    :before-close="handleDrawerBeforeClose"
    @update:model-value="handleDrawerVisible"
  >
    <div ref="preferenceContent" v-loading="checkingAccess" class="price-preference-content">
      <p class="price-preference-intro">
        <span class="price-preference-intro-desktop">选择商城和购物车中显示的价格。</span>
        <span class="price-preference-intro-mobile">选择商城和购物车中显示的价格，并为每档价格设置独立调整比例和显示时长。</span>
      </p>

      <fieldset v-if="!checkingAccess && !loadError" class="price-option-list" :disabled="checkingAccess || saving || unlockingAdjustments || Boolean(loadError)">
        <legend>显示价格</legend>
        <template v-for="option in options" :key="option.value">
          <div
            v-if="option.value !== 'a1' || adjustmentAccessGranted"
            class="price-option-row"
            :class="{ selected: draft.price_type === option.value }"
          >
            <el-radio v-model="draft.price_type" :value="option.value" :disabled="checkingAccess || saving || unlockingAdjustments || Boolean(loadError)">
              {{ option.label }}
            </el-radio>
            <div class="price-option-controls" :class="{ 'without-adjustment': !adjustmentAccessGranted }">
              <div v-if="adjustmentAccessGranted" class="price-adjustment-field">
                <span>调整</span>
                <el-input-number
                  v-model="draft.adjustments[option.value]"
                  :disabled="checkingAccess || saving || unlockingAdjustments || Boolean(loadError)"
                  :min="minimumAdjustment"
                  :max="maximumAdjustment"
                  :step="1"
                  :precision="2"
                  controls-position="right"
                  :aria-label="`${option.label}调整比例`"
                />
                <span aria-hidden="true">%</span>
              </div>
              <div v-if="shouldShowDuration(option)" class="price-duration-field">
                <span>时长</span>
                <el-input-number
                  v-model="draft.display_durations_minutes[option.value]"
                  :disabled="checkingAccess || saving || unlockingAdjustments || Boolean(loadError)"
                  :min="minimumDisplayDuration"
                  :max="maximumDisplayDuration"
                  :step="1"
                  :precision="0"
                  controls-position="right"
                  :aria-label="`${option.label}显示时间（分钟）`"
                />
                <span>分钟</span>
              </div>
            </div>
          </div>
        </template>
      </fieldset>

      <p v-if="draft.price_type === 'a1' && !adjustmentAccessGranted" role="status">当前显示 A1 价格；验证后可查看和保存 A1 设置，也可直接切换其他价格。</p>

      <section v-if="!isDesktop || adjustmentAccessGranted" class="price-rule-note" aria-label="价格计算规则">
        <Info :size="18" aria-hidden="true" />
        <div>
          <strong>最低不低于 A1 价格</strong>
          <span>调整比例可以为正数或负数；计算结果低于 A1 价格时，商城按 A1 价格显示。</span>
        </div>
      </section>

      <section v-if="isDesktop && !adjustmentAccessGranted" class="price-adjustment-access" aria-label="价格设置入口">
        <p>修改价格，点击下方设置按钮进行密码验证。</p>
        <el-button
          :disabled="checkingAccess || saving || Boolean(loadError)"
          data-ai-action="mall.price-preference.settings.open"
          @click="openSettings"
        >设置</el-button>
      </section>

      <section v-if="!isDesktop" class="price-adjustment-access" aria-label="调整价格验证">
        <p v-if="!adjustmentAccessGranted">调整 A1 价格、价格浮动比例时，需输入验证密码核验。</p>
        <div v-if="!adjustmentAccessGranted" class="price-adjustment-password">
          <label for="mall-price-adjustment-password">验证密码</label>
          <el-input
            id="mall-price-adjustment-password"
            v-model="adjustmentPassword"
            :disabled="checkingAccess || saving || unlockingAdjustments || Boolean(loadError)"
            type="password"
            show-password
            autocomplete="current-password"
            placeholder="请输入验证密码"
            data-ai-field="mall.price-preference.adjustment-password"
            @keyup.enter="unlockAdjustments"
          />
          <el-button
            type="primary"
            :loading="unlockingAdjustments"
            :disabled="!adjustmentPassword || checkingAccess || saving || Boolean(loadError)"
            data-ai-action="mall.price-preference.adjustments.unlock"
            @click="unlockAdjustments"
          >验证</el-button>
        </div>
        <p v-if="adjustmentAccessError" class="price-preference-error" role="alert">{{ adjustmentAccessError }}</p>
      </section>

      <p v-if="loadError" class="price-preference-error" role="alert">{{ loadError }}</p>
      <p v-if="errorMessage" class="price-preference-error" role="alert">{{ errorMessage }}</p>
    </div>

    <el-dialog
      v-model="passwordDialogVisible"
      title="验证价格设置密码"
      width="min(400px, calc(100vw - 32px))"
      class="mall-price-access-dialog"
      append-to-body
      :before-close="handlePasswordBeforeClose"
      :close-on-click-modal="!unlockingAdjustments"
      :close-on-press-escape="!unlockingAdjustments"
      :show-close="!unlockingAdjustments"
      data-ai-dialog="mall.price-preference.settings-access"
      @opened="focusSettingsPassword"
      @closed="clearSettingsPassword"
      @close-auto-focus="handlePasswordCloseAutoFocus"
    >
      <div class="price-access-content">
        <p>价格档位和调整比例受密码保护。每次打开价格设置都需要输入访问密码。</p>
        <label for="mall-price-settings-password">访问密码</label>
        <el-input
          id="mall-price-settings-password"
          ref="settingsPasswordInput"
          v-model="adjustmentPassword"
          type="password"
          show-password
          autocomplete="current-password"
          placeholder="请输入访问密码"
          :disabled="unlockingAdjustments"
          :aria-invalid="Boolean(adjustmentAccessError)"
          :aria-describedby="adjustmentAccessError ? 'mall-price-settings-password-error' : undefined"
          data-ai-field="mall.price-preference.settings-password"
          @keyup.enter="unlockAdjustments"
        />
        <p v-if="adjustmentAccessError" id="mall-price-settings-password-error" class="price-preference-error" role="alert">{{ adjustmentAccessError }}</p>
      </div>
      <template #footer>
        <el-button :disabled="unlockingAdjustments" @click="passwordDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="unlockingAdjustments" :disabled="!adjustmentPassword" @click="unlockAdjustments">确认</el-button>
      </template>
    </el-dialog>

    <template #footer>
      <div class="price-preference-actions">
        <el-button @click="requestCloseAll">取消</el-button>
        <el-button
          type="primary"
          :loading="saving"
          :disabled="checkingAccess || unlockingAdjustments || Boolean(loadError)"
          data-ai-action="mall.price-preference.save"
          @click="savePreference"
        >保存</el-button>
      </div>
    </template>
  </el-drawer>
</template>

<script setup>
import { nextTick, reactive, ref, watch } from 'vue'
import { useMediaQuery } from '@vueuse/core'
import { ElMessage } from 'element-plus'
import { Info } from 'lucide-vue-next'
import api from '../api'
import { confirmDiscardChanges, stableSnapshot } from '../utils/unsavedChanges'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
})
const emit = defineEmits(['update:modelValue', 'saved'])
const isDesktop = useMediaQuery('(min-width: 768px)')

const DEFAULT_OPTIONS = Object.freeze([
  { value: 'market_reference', label: '媒体价格', temporary: false },
  { value: 'budget', label: '预算价', temporary: true },
  { value: 'dealer', label: '经销商价', temporary: true },
  { value: 'salesperson', label: '出厂价', temporary: true },
  { value: 'a1', label: 'A1价格', temporary: true },
])
const drawerVisible = ref(false)
const checkingAccess = ref(false)
const loadError = ref('')
let preferenceLoadId = 0
const verifiedAccessPassword = ref('')
const adjustmentPassword = ref('')
const adjustmentAccessGranted = ref(false)
const unlockingAdjustments = ref(false)
const adjustmentAccessError = ref('')
const passwordDialogVisible = ref(false)
const settingsPasswordInput = ref(null)
const preferenceContent = ref(null)
const saving = ref(false)
const errorMessage = ref('')
const initialPreferenceSnapshot = ref('')
const options = ref([...DEFAULT_OPTIONS])
const minimumAdjustment = ref(-100)
const maximumAdjustment = ref(1000)
const minimumDisplayDuration = ref(1)
const maximumDisplayDuration = ref(1440)
const draft = reactive({
  price_type: 'market_reference',
  display_durations_minutes: {
    budget: 10,
    dealer: 10,
    salesperson: 10,
    a1: 10,
  },
  adjustments: {
    market_reference: 0,
    budget: 0,
    dealer: 0,
    salesperson: 0,
    a1: 0,
  },
})

function isTemporaryOption(option) {
  return option.temporary ?? option.value !== 'market_reference'
}

function shouldShowDuration(option) {
  if (!isTemporaryOption(option)) return false
  if (!isDesktop.value) return true
  return adjustmentAccessGranted.value && ['salesperson', 'a1'].includes(option.value)
}

function preferenceSnapshot() {
  return stableSnapshot({
    price_type: draft.price_type,
    adjustments: draft.adjustments,
    display_durations_minutes: draft.display_durations_minutes,
  })
}

function applyPreference(value = {}) {
  draft.price_type = value.price_type || 'market_reference'
  for (const option of DEFAULT_OPTIONS) {
    draft.adjustments[option.value] = Number(value.adjustments?.[option.value] ?? 0)
  }
  if (Array.isArray(value.options) && value.options.length) {
    options.value = value.options.map(option => (
      option.value === 'salesperson' ? { ...option, label: '出厂价' } : option
    ))
  }
  minimumAdjustment.value = Number(value.minimum_adjustment ?? -100)
  maximumAdjustment.value = Number(value.maximum_adjustment ?? 1000)
  minimumDisplayDuration.value = Number(value.minimum_display_duration_minutes ?? 1)
  maximumDisplayDuration.value = Number(value.maximum_display_duration_minutes ?? 1440)
  const durationValues = value.display_durations_minutes || {}
  for (const option of DEFAULT_OPTIONS) {
    if (!isTemporaryOption(option)) continue
    draft.display_durations_minutes[option.value] = Number(
      durationValues[option.value] ?? value.display_duration_minutes ?? 10,
    )
  }
  initialPreferenceSnapshot.value = preferenceSnapshot()
}

function closeAll() {
  preferenceLoadId += 1
  passwordDialogVisible.value = false
  drawerVisible.value = false
  verifiedAccessPassword.value = ''
  adjustmentPassword.value = ''
  adjustmentAccessGranted.value = false
  adjustmentAccessError.value = ''
  emit('update:modelValue', false)
}

function hasUnsavedPreference() {
  return drawerVisible.value && Boolean(initialPreferenceSnapshot.value) && preferenceSnapshot() !== initialPreferenceSnapshot.value
}

async function requestCloseAll() {
  if (saving.value || unlockingAdjustments.value || passwordDialogVisible.value) return
  if (hasUnsavedPreference() && !(await confirmDiscardChanges({
    message: '当前价格显示设置尚未保存，退出后将不会保留。',
  }))) return
  closeAll()
}

async function handleDrawerBeforeClose(done) {
  if (saving.value || unlockingAdjustments.value || passwordDialogVisible.value) return
  if (hasUnsavedPreference() && !(await confirmDiscardChanges({
    message: '当前价格显示设置尚未保存，退出后将不会保留。',
  }))) return
  done()
}

function handleDrawerVisible(value) {
  if (!value) closeAll()
}

function openSettings() {
  if (checkingAccess.value || saving.value || unlockingAdjustments.value || loadError.value) return
  adjustmentPassword.value = ''
  adjustmentAccessError.value = ''
  passwordDialogVisible.value = true
}

function handlePasswordBeforeClose(done) {
  if (!unlockingAdjustments.value) done()
}

function focusSettingsPassword() {
  settingsPasswordInput.value?.focus()
}

function clearSettingsPassword() {
  if (passwordDialogVisible.value) return
  adjustmentPassword.value = ''
  adjustmentAccessError.value = ''
}

async function handlePasswordCloseAutoFocus(event) {
  if (!adjustmentAccessGranted.value || !drawerVisible.value) return
  event?.preventDefault?.()
  await nextTick()
  preferenceContent.value?.querySelector('.price-adjustment-field input')?.focus()
}

async function prepareOpen() {
  const requestId = ++preferenceLoadId
  drawerVisible.value = true
  checkingAccess.value = true
  loadError.value = ''
  errorMessage.value = ''
  verifiedAccessPassword.value = ''
  adjustmentPassword.value = ''
  adjustmentAccessGranted.value = false
  adjustmentAccessError.value = ''
  initialPreferenceSnapshot.value = ''
  unlockingAdjustments.value = false
  try {
    const response = await api.get('/mall-price-preference', { params: { summary: 1 } })
    if (requestId !== preferenceLoadId || !props.modelValue) return
    applyPreference(response.data || {})
  } catch {
    if (requestId !== preferenceLoadId || !props.modelValue) return
    loadError.value = '价格显示设置加载失败，请关闭后重试。'
  } finally {
    if (requestId === preferenceLoadId) checkingAccess.value = false
  }
}

async function unlockAdjustments() {
  if (!adjustmentPassword.value || saving.value || unlockingAdjustments.value || checkingAccess.value || loadError.value) return
  const requestId = preferenceLoadId
  unlockingAdjustments.value = true
  adjustmentAccessError.value = ''
  try {
    const password = adjustmentPassword.value
    const response = await api.post('/mall-price-access', { password })
    if (requestId !== preferenceLoadId || !props.modelValue) return
    const selection = { price_type: draft.price_type, durations: { ...draft.display_durations_minutes } }
    applyPreference(response.data?.preference || {})
    draft.price_type = selection.price_type
    Object.assign(draft.display_durations_minutes, selection.durations)
    verifiedAccessPassword.value = password
    adjustmentAccessGranted.value = true
    passwordDialogVisible.value = false
    adjustmentPassword.value = ''
    errorMessage.value = ''
  } catch (error) {
    if (requestId !== preferenceLoadId || !props.modelValue) return
    adjustmentAccessError.value = error.response?.data?.code === 'INVALID_PRICE_SETTINGS_PASSWORD'
      ? '访问密码不正确，请重新输入。'
      : '密码验证失败，请稍后重试。'
  } finally {
    if (requestId === preferenceLoadId) unlockingAdjustments.value = false
  }
}

async function savePreference() {
  if (saving.value || checkingAccess.value || unlockingAdjustments.value || loadError.value) return
  if (!adjustmentAccessGranted.value && draft.price_type === 'a1') {
    errorMessage.value = isDesktop.value ? '请先点击“设置”验证密码，再保存 A1 价格。' : '请先在下方验证密码，再保存 A1 价格。'
    return
  }
  saving.value = true
  errorMessage.value = ''
  try {
    const response = await api.put('/mall-price-preference', {
      price_type: draft.price_type,
      ...(adjustmentAccessGranted.value ? {
        access_password: verifiedAccessPassword.value,
        adjustments: { ...draft.adjustments },
      } : {}),
      display_durations_minutes: { ...draft.display_durations_minutes },
    })
    applyPreference(response.data || {})
    ElMessage.success('价格显示设置已保存')
    emit('saved', response.data || {})
    closeAll()
  } catch {
    errorMessage.value = '价格显示设置保存失败，请重试。'
  } finally {
    saving.value = false
  }
}

watch(
  () => props.modelValue,
  (value) => {
    if (value) prepareOpen()
    else closeAll()
  },
)
</script>

<style scoped>
.price-preference-content {
  min-height: 500px;
  color: #1f2937;
}

.price-access-content {
  min-height: 118px;
}

.price-access-content > p:first-child {
  margin: 0 0 14px;
  color: #64748b;
  font-size: 13px;
  line-height: 1.6;
}

.price-access-content label {
  display: block;
  margin-bottom: 7px;
  color: #1e293b;
  font-size: 13px;
  font-weight: 650;
}

.price-preference-intro {
  margin: 0 0 18px;
  color: #64748b;
  font-size: 13px;
  line-height: 1.65;
}

.price-option-list {
  display: grid;
  gap: 9px;
  margin: 0;
  padding: 0;
  border: 0;
}

.price-option-list legend {
  margin-bottom: 9px;
  color: #0f172a;
  font-size: 14px;
  font-weight: 700;
}

.price-option-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 12px;
  min-height: 66px;
  box-sizing: border-box;
  padding: 10px 12px;
  border: 1px solid #dbe3ed;
  border-radius: 7px;
  background: #fff;
  transition: border-color 160ms ease, background 160ms ease;
}

.price-option-row.selected {
  border-color: #60a5fa;
  background: #f8fbff;
}

.price-option-row :deep(.el-radio) {
  min-width: 0;
  margin-right: 0;
}

.price-option-row :deep(.el-radio__label) {
  overflow: hidden;
  color: #1e293b;
  font-size: 13px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: normal;
}

.price-option-controls {
  --adjustment-control-slot: 164px;
  --duration-control-slot: 162px;
  --control-slot-gap: 14px;
  display: grid;
  grid-template-columns: var(--adjustment-control-slot) var(--duration-control-slot);
  align-items: center;
  justify-content: start;
  gap: var(--control-slot-gap);
  flex: 0 0 calc(var(--adjustment-control-slot) + var(--duration-control-slot) + var(--control-slot-gap));
  width: calc(var(--adjustment-control-slot) + var(--duration-control-slot) + var(--control-slot-gap));
  min-width: 0;
}

.price-option-controls.without-adjustment {
  grid-template-columns: var(--duration-control-slot);
  flex-basis: var(--duration-control-slot);
  width: var(--duration-control-slot);
}

.price-adjustment-field {
  display: flex;
  align-items: center;
  gap: 7px;
  color: #64748b;
  font-size: 12px;
}

.price-adjustment-field :deep(.el-input-number) {
  width: 118px;
}

.price-duration-field {
  display: flex;
  align-items: center;
  gap: 7px;
  color: #64748b;
  font-size: 12px;
  white-space: nowrap;
}

.price-duration-field :deep(.el-input-number) {
  width: 96px;
}

.price-rule-note {
  display: grid;
  grid-template-columns: 20px minmax(0, 1fr);
  gap: 10px;
  margin-top: 18px;
  padding: 13px 14px;
  border-left: 3px solid #2563eb;
  background: #eff6ff;
  color: #1d4ed8;
}

.price-rule-note strong,
.price-rule-note span {
  display: block;
}

.price-adjustment-access {
  margin-top: 14px;
}

.price-adjustment-access > p:first-child {
  margin: 0 0 10px;
  color: #475569;
  font-size: 13px;
}

.price-adjustment-password {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 10px;
}

.price-adjustment-password label {
  color: #334155;
  font-size: 13px;
  font-weight: 600;
}

.price-rule-note strong {
  font-size: 13px;
}

.price-rule-note span {
  margin-top: 4px;
  color: #475569;
  font-size: 12px;
  line-height: 1.55;
}

.price-preference-error {
  margin: 14px 0 0;
  color: #b42318;
  font-size: 13px;
}

.price-preference-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

.price-preference-intro-desktop {
  display: none;
}

@media (min-width: 768px) {
  .price-preference-intro-desktop {
    display: inline;
  }

  .price-preference-intro-mobile,
  .price-option-controls.without-adjustment {
    display: none;
  }

  .price-adjustment-field {
    white-space: nowrap;
  }
}

@media (max-width: 620px) {
  :global(#app .mall-price-preference-drawer.el-drawer) {
    width: 100vw !important;
    max-width: none;
  }
}

@media (max-width: 480px) {
  .price-option-row {
    grid-template-columns: 1fr;
  }

  .price-option-controls {
    display: flex;
    flex: 0 0 auto;
    width: 100%;
    flex-wrap: wrap;
    justify-content: flex-end;
    gap: 8px 14px;
  }
}
</style>
