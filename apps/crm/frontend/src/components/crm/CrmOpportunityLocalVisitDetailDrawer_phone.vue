<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import { Camera, History, Navigation, Pencil, RotateCcw, Save, Trash2, X } from '@lucide/vue';
import { customerContacts } from './mock-data_phone.js';
import { API_BASE_URL } from '@/config';
import { markMobileBackHandled, MOBILE_BACK_REQUEST_EVENT } from '@/router-lite';
import CrmHistoryDrawer from './CrmOpportunityLocalHistoryDrawer_phone.vue';

const props = defineProps({
  visit: {
    type: Object,
    default: null,
  },
  customers: {
    type: Array,
    default: () => [],
  },
  salespeople: {
    type: Array,
    default: () => [],
  },
  deletedIds: {
    type: Object,
    default: () => new Set(),
  },
  visitPurposes: {
    type: Array,
    default: () => [],
  },
  allowCustomerOpen: {
    type: Boolean,
    default: true,
  },
  stackLevel: {
    type: String,
    default: 'normal',
  },
  suspendBack: {
    type: Boolean,
    default: false,
  },
});

const emit = defineEmits(['close', 'update', 'delete', 'restore', 'open-customer']);

const editing = ref(false);
const editResult = ref('');
const editResultSnapshot = ref('');
const confirmAction = ref(null);
const closeConfirmAction = ref('');
const contactRows = ref([]);
const photoPreviewUrl = ref('');
const historyOpen = ref(false);
const editor = reactive({
  selectedIds: [],
  editingId: null,
  form: { name: '', phone: '', wechat: '', position: '' },
  newContact: null,
  confirmDeleteId: null,
});

const isDeleted = computed(() => props.visit ? props.deletedIds?.has?.(props.visit.id) : false);
const isNestedStack = computed(() => props.stackLevel === 'nested');

function cloneContact(ct = {}) {
  return {
    id: ct.id,
    name: ct.name || '',
    phone: ct.phone || '',
    wechat: ct.wechat || '',
    position: ct.position || '',
  };
}

function visitCustomerId(visit = props.visit) {
  if (!visit) return '';
  if (visit.customerId) return visit.customerId;
  const customer = props.customers.find(c => c.name === visit.customerName);
  return customer?.id || `draft-${visit.customerName || ''}`;
}

function resetEditorDrafts() {
  editor.editingId = null;
  editor.confirmDeleteId = null;
  editor.newContact = null;
  Object.assign(editor.form, { name: '', phone: '', wechat: '', position: '' });
}

function initContacts() {
  const customerId = visitCustomerId();
  const baseRows = (customerContacts.get(customerId) || []).map(cloneContact);
  const selectedContacts = Array.isArray(props.visit?.contacts) ? props.visit.contacts.map(cloneContact) : null;
  const byId = new Map(baseRows.map(ct => [ct.id, ct]));
  (selectedContacts || []).forEach(ct => byId.set(ct.id, ct));
  contactRows.value = [...byId.values()];
  editor.selectedIds = selectedContacts ? selectedContacts.map(ct => ct.id) : contactRows.value.map(ct => ct.id);
  resetEditorDrafts();
}

function selectedContactsForVisit() {
  if (!props.visit) return [];
  if (Array.isArray(props.visit.contacts)) return props.visit.contacts.map(cloneContact);
  return contactRows.value.map(cloneContact);
}

function visitPhotos(visit = props.visit) {
  if (!visit) return [];
  if (Array.isArray(visit.photos)) return visit.photos;
  if (Array.isArray(visit.images)) return visit.images;
  return [];
}

function visitPhotoLabel(visit = props.visit) {
  const photo = visitPhotos(visit)[0];
  if (!photo) return '暂无凭证';
  if (typeof photo === 'string') return photo;
  return photo.fileName || photo.localPath || photo.mediaId || photo.url || photo.localId || photo.id || '已拍摄凭证';
}

function normalizePhotoUrl(value) {
  const raw = String(value || '').trim();
  if (!raw) return '';
  if (/^data:image\//i.test(raw) || /^blob:/i.test(raw)) return raw;
  if (raw.startsWith('/images/')) return new URL(raw, API_BASE_URL).toString();
  if (raw.startsWith('images/')) return new URL(`/${raw}`, API_BASE_URL).toString();
  if (/^https?:\/\//i.test(raw)) {
    try {
      const url = new URL(raw);
      if (url.pathname.startsWith('/images/')) {
        return new URL(url.pathname + url.search + url.hash, API_BASE_URL).toString();
      }
    } catch {
      return raw;
    }
    return raw;
  }
  return '';
}

function visitPhotoUrl(visit = props.visit) {
  const photo = visitPhotos(visit)[0];
  if (!photo) return '';
  if (typeof photo === 'string') return normalizePhotoUrl(photo);
  if (typeof photo !== 'object') return '';
  const candidates = [photo.url, photo.localUrl, photo.previewUrl, photo.thumbUrl, photo.downloadUrl, photo.localPath, photo.remoteUrl];
  for (const value of candidates) {
    const normalized = normalizePhotoUrl(value);
    if (normalized) return normalized;
  }
  return '';
}

function locationMeta(visit = props.visit) {
  const location = visit?.location || {};
  const latitude = location.latitude ?? location.lat;
  const longitude = location.longitude ?? location.lng;
  const latitudeNumber = Number(latitude);
  const longitudeNumber = Number(longitude);
  const parts = [];
  if (Number.isFinite(latitudeNumber)) {
    parts.push(`纬度 ${latitudeNumber.toFixed(6)}`);
  }
  if (Number.isFinite(longitudeNumber)) {
    parts.push(`经度 ${longitudeNumber.toFixed(6)}`);
  }
  if (location.accuracy !== undefined && location.accuracy !== null && location.accuracy !== '') {
    parts.push(`精度 ${location.accuracy}m`);
  }
  return parts.join(' · ');
}

function visitDepartmentLabel(visit = props.visit) {
  const visitDepartments = Array.isArray(visit?.departments) ? visit.departments : [];
  const visitDepartmentNames = visitDepartments
    .map(department => String(department?.name || department?.deptName || department?.department || '').trim())
    .filter(Boolean);
  if (visitDepartmentNames.length) return [...new Set(visitDepartmentNames)].join(' / ');
  const visitorName = String(visit?.visitor || '').trim();
  const employee = props.salespeople.find(person =>
    person.name === visitorName ||
    person.rawName === visitorName ||
    person.id === visit?.visitorId ||
    person.userId === visit?.visitorUserId
  );
  const departments = Array.isArray(employee?.departments) ? employee.departments : [];
  const names = departments
    .map(department => String(department?.name || department?.deptName || department?.id || '').trim())
    .filter(Boolean);
  if (names.length) return [...new Set(names)].join(' / ');
  const savedDepartment = String(visit?.dept || visit?.department || '').trim();
  return savedDepartment || employee?.group || '-';
}

function normalizeVisitResult(value) {
  return String(value || '').trim();
}

function hasPendingVisitEdit() {
  return editing.value && normalizeVisitResult(editResult.value) !== editResultSnapshot.value;
}

function startEdit() {
  if (!props.visit) return;
  editResult.value = props.visit.result || '';
  editResultSnapshot.value = normalizeVisitResult(props.visit.result);
  confirmAction.value = null;
  closeConfirmAction.value = '';
  resetEditorDrafts();
  editing.value = true;
}

function saveEdit() {
  if (!props.visit) return;
  emit('update', {
    id: props.visit.id,
    updates: {
      result: editResult.value,
    },
    onSaved: (saved) => {
      editResult.value = saved?.result ?? editResult.value;
      editing.value = false;
      closeConfirmAction.value = '';
      editResultSnapshot.value = normalizeVisitResult(editResult.value);
    },
  });
}

function cancelEdit() {
  if (hasPendingVisitEdit()) {
    closeConfirmAction.value = 'cancel-edit';
    return;
  }
  discardVisitEdit();
}

function discardVisitEdit() {
  editing.value = false;
  editResult.value = props.visit?.result || '';
  editResultSnapshot.value = normalizeVisitResult(props.visit?.result);
  closeConfirmAction.value = '';
  resetEditorDrafts();
}

function closeDrawer() {
  if (hasPendingVisitEdit()) {
    closeConfirmAction.value = 'close';
    return;
  }
  forceCloseDrawer();
}

function forceCloseDrawer() {
  editing.value = false;
  confirmAction.value = null;
  closeConfirmAction.value = '';
  photoPreviewUrl.value = '';
  historyOpen.value = false;
  resetEditorDrafts();
  emit('close');
}

function cancelCloseConfirm() {
  closeConfirmAction.value = '';
}

function confirmDiscardVisitEdit() {
  if (closeConfirmAction.value === 'cancel-edit') {
    discardVisitEdit();
    return;
  }
  closeConfirmAction.value = '';
  forceCloseDrawer();
}

function handleMobileBackRequest(event) {
  if (props.suspendBack) return;
  if (photoPreviewUrl.value) {
    photoPreviewUrl.value = '';
    markMobileBackHandled(event);
    return;
  }
  if (historyOpen.value) {
    historyOpen.value = false;
    markMobileBackHandled(event);
    return;
  }
  if (!props.visit) return;
  if (closeConfirmAction.value) {
    cancelCloseConfirm();
    markMobileBackHandled(event);
    return;
  }
  if (confirmAction.value) {
    confirmAction.value = null;
    markMobileBackHandled(event);
    return;
  }
  if (editor.confirmDeleteId) {
    editor.confirmDeleteId = null;
    markMobileBackHandled(event);
    return;
  }
  if (editor.editingId || editor.newContact) {
    resetEditorDrafts();
    markMobileBackHandled(event);
    return;
  }
  if (editing.value) {
    closeDrawer();
    markMobileBackHandled(event);
    return;
  }
  closeDrawer();
  markMobileBackHandled(event);
}

function confirmDeleteOrRestore() {
  if (!props.visit) return;
  if (confirmAction.value === 'delete') emit('delete', props.visit.id);
  if (confirmAction.value === 'restore') emit('restore', props.visit.id);
  confirmAction.value = null;
}

watch(
  () => props.visit,
  visit => {
    editing.value = false;
    confirmAction.value = null;
    closeConfirmAction.value = '';
    photoPreviewUrl.value = '';
    historyOpen.value = false;
    if (visit) initContacts();
  },
  { immediate: true },
);

onMounted(() => {
  window.addEventListener(MOBILE_BACK_REQUEST_EVENT, handleMobileBackRequest, true);
});

onBeforeUnmount(() => {
  window.removeEventListener(MOBILE_BACK_REQUEST_EVENT, handleMobileBackRequest, true);
});
</script>

<template>
  <Teleport to="body">
    <template v-if="visit">
      <div class="crm-phone-detail-mask fixed inset-0 z-[60]" :class="{ 'is-nested-stack': isNestedStack }" v-backdrop-dismiss="closeDrawer" />
      <div class="crm-phone-detail-sheet fixed inset-x-0 bottom-0 z-[70] mx-auto flex w-full flex-col bg-white shadow-2xl" :class="{ 'is-nested-stack': isNestedStack }">
        <div class="crm-phone-bottom-grip mx-auto mt-2" />
        <div class="crm-phone-drawer-header">
          <div class="min-w-0 flex-1">
            <div class="crm-phone-drawer-kicker">拜访详情</div>
            <button v-if="allowCustomerOpen" class="crm-phone-drawer-title crm-phone-drawer-title-button" @click="emit('open-customer', visit)">
              {{ visit.customerName || '拜访记录' }}
            </button>
            <h3 v-else class="crm-phone-drawer-title crm-phone-drawer-title-static">{{ visit.customerName || '拜访记录' }}</h3>
            <div class="crm-phone-drawer-time">{{ visit.startTime || '-' }}</div>
          </div>
          <button class="crm-phone-drawer-close" @click="closeDrawer">
            <X class="h-4.5 w-4.5 text-gray-400" />
          </button>
        </div>

        <div class="crm-phone-detail-body flex-1 space-y-3 overflow-y-auto bg-slate-100 px-4 pb-4 pt-3">
          <div class="crm-phone-visit-summary-card">
            <div class="crm-phone-info-field">
              <p>拜访人员</p>
              <strong class="crm-phone-visit-value">{{ visit.visitor || '-' }}</strong>
            </div>
            <div class="crm-phone-info-field">
              <p>拜访部门</p>
              <strong class="crm-phone-visit-value">{{ visitDepartmentLabel() }}</strong>
            </div>
          </div>

          <div class="crm-phone-detail-card">
            <div class="mb-1.5 flex items-center justify-between">
              <p class="crm-phone-section-title">客户联系人</p>
            </div>
            <div class="crm-phone-visit-contact-list">
              <div v-for="ct in selectedContactsForVisit()" :key="ct.id" class="crm-phone-visit-contact-card">
                <div class="crm-phone-visit-contact-name-line crm-phone-visit-contact-name-line--view">
                  <div class="crm-phone-visit-contact-pair">
                    <span class="crm-phone-visit-contact-label">姓名</span>
                    <strong class="crm-phone-visit-contact-value crm-phone-visit-contact-name">{{ ct.name || '-' }}</strong>
                  </div>
                  <div class="crm-phone-visit-contact-pair">
                    <span class="crm-phone-visit-contact-label">职位</span>
                    <strong class="crm-phone-visit-contact-value">{{ ct.position || '-' }}</strong>
                  </div>
                </div>
                <div class="crm-phone-visit-contact-row">
                  <span class="crm-phone-visit-contact-label">手机</span>
                  <strong class="crm-phone-visit-contact-value">{{ ct.phone || '-' }}</strong>
                </div>
                <div class="crm-phone-visit-contact-row">
                  <span class="crm-phone-visit-contact-label">微信</span>
                  <strong class="crm-phone-visit-contact-value">{{ ct.wechat || '-' }}</strong>
                </div>
              </div>
              <div v-if="!selectedContactsForVisit().length" class="crm-phone-visit-contact-empty">未选择联系人</div>
            </div>
          </div>

          <div class="crm-phone-detail-card">
            <p class="crm-phone-section-title">拜访信息</p>
            <div class="mt-2 grid gap-2">
              <div class="crm-phone-info-row">
                <span>拜访目的</span>
                <strong class="crm-phone-visit-value">{{ visit.purpose || '-' }}</strong>
              </div>
              <div class="crm-phone-info-block">
                <span>备注</span>
                <strong class="crm-phone-visit-value crm-phone-visit-value--multiline">{{ visit.summary || '-' }}</strong>
              </div>
              <div class="crm-phone-info-block">
                <span>拜访结果</span>
                <textarea v-if="editing" v-model="editResult" class="crm-phone-edit-control crm-phone-edit-control--active min-h-[78px] resize-none" placeholder="填写拜访结果" />
                <strong v-else class="crm-phone-visit-value crm-phone-visit-value--multiline" :class="{ 'is-empty': !visit.result }">{{ visit.result || '未填写' }}</strong>
              </div>
            </div>
          </div>

          <div class="crm-phone-detail-card crm-phone-visit-proof-section">
            <div class="mb-1.5 flex items-center justify-between gap-3">
              <p class="crm-phone-section-title">当前定位</p>
              <span class="text-[11px] font-semibold text-slate-400">钉钉获取</span>
            </div>
            <div class="crm-phone-visit-location-card">
              <Navigation class="h-4 w-4 shrink-0 text-blue-600" />
              <div class="min-w-0 flex-1">
                <p class="crm-phone-visit-value crm-phone-visit-value--location">{{ visit.address || '暂无定位' }}</p>
              </div>
            </div>
          </div>
          <div class="crm-phone-detail-card crm-phone-visit-proof-section">
            <div class="mb-1.5 flex items-center justify-between gap-3">
              <p class="crm-phone-section-title">签到凭证</p>
              <span class="text-[11px] font-semibold text-slate-400">钉钉水印相机</span>
            </div>
            <button
              v-if="visitPhotoUrl()"
              type="button"
              class="crm-phone-visit-photo-card is-ready"
              @click.stop="photoPreviewUrl = visitPhotoUrl()"
            >
              <img :src="visitPhotoUrl()" alt="签到凭证" />
            </button>
            <div v-else class="crm-phone-visit-photo-card" :class="{ 'is-ready': visitPhotos().length }">
              <Camera class="h-5 w-5 shrink-0" />
              <span class="min-w-0 flex-1">
                <span class="block text-sm font-semibold">暂无凭证</span>
              </span>
            </div>
          </div>
        </div>

        <div v-if="!editing && confirmAction" class="crm-phone-confirm-mask" v-backdrop-dismiss="() => { confirmAction = null }">
          <div class="crm-phone-confirm-card" @click.stop>
            <div class="crm-phone-confirm-title">{{ confirmAction === 'delete' ? '确认删除拜访记录？' : '确认恢复拜访记录？' }}</div>
            <p class="crm-phone-confirm-text">{{ confirmAction === 'delete' ? '记录将移入回收站，后续可恢复。' : '记录将从回收站恢复到拜访列表。' }}</p>
            <div class="crm-phone-confirm-actions">
              <button class="crm-phone-confirm-button crm-phone-confirm-button-secondary" @click="confirmAction = null">取消</button>
              <button class="crm-phone-confirm-button" :class="confirmAction === 'delete' ? 'crm-phone-confirm-button-danger' : 'crm-phone-confirm-button-primary'" @click="confirmDeleteOrRestore">
              确定{{ confirmAction === 'delete' ? '删除' : '恢复' }}
            </button>
            </div>
          </div>
        </div>
        <div v-if="closeConfirmAction" class="crm-phone-confirm-mask" v-backdrop-dismiss="cancelCloseConfirm">
          <div class="crm-phone-confirm-card" @click.stop>
            <div class="crm-phone-confirm-title">是否放弃修改</div>
            <p class="crm-phone-confirm-text">当前拜访结果存在未保存的修改，关闭后这些内容不会保留。</p>
            <div class="crm-phone-confirm-actions">
              <button class="crm-phone-confirm-button crm-phone-confirm-button-primary" @click="cancelCloseConfirm">继续编辑</button>
              <button class="crm-phone-confirm-button crm-phone-confirm-button-danger" @click="confirmDiscardVisitEdit">确认放弃</button>
            </div>
          </div>
        </div>

        <div class="flex shrink-0 justify-center border-t border-slate-100 bg-white px-4 py-3">
          <template v-if="editing">
            <button class="crm-phone-bottom-primary-button flex-1" @click="saveEdit">
              <Save class="h-3.5 w-3.5" /> 保存
            </button>
            <button class="crm-phone-bottom-secondary-button ml-2 flex-1" @click="cancelEdit">
              <X class="h-3.5 w-3.5" /> 取消
            </button>
          </template>
          <template v-else>
            <button v-if="visit?.id" class="crm-phone-bottom-secondary-button flex-1" @click="historyOpen = true">
              <History class="h-3.5 w-3.5" /> 历史
            </button>
            <button v-if="!isDeleted" class="crm-phone-bottom-danger-button ml-2 flex-1" @click="confirmAction = 'delete'">
              <Trash2 class="h-3.5 w-3.5" /> 删除
            </button>
            <button v-if="!isDeleted" class="crm-phone-bottom-primary-button ml-2 flex-1" @click="startEdit">
              <Pencil class="h-3.5 w-3.5" /> 编辑
            </button>
            <button v-if="isDeleted" class="crm-phone-bottom-primary-button ml-2 flex-1" @click="confirmAction = 'restore'">
              <RotateCcw class="h-3.5 w-3.5" /> 恢复
            </button>
          </template>
        </div>
      </div>
    </template>
  </Teleport>

  <CrmHistoryDrawer
    :open="historyOpen"
    module="visit"
    :target-id="visit?.id || ''"
    :title="visit?.customerName || '拜访记录'"
    @close="historyOpen = false"
  />

  <Teleport to="body">
    <div v-if="photoPreviewUrl" class="crm-phone-photo-preview-mask" :class="{ 'is-nested-stack': isNestedStack }" v-backdrop-dismiss="() => { photoPreviewUrl = '' }">
      <div class="crm-phone-photo-preview-sheet" @click.stop>
        <div class="crm-phone-bottom-grip mx-auto mt-2" />
        <div class="crm-phone-photo-preview-head">
          <p>签到凭证</p>
          <button type="button" @click="photoPreviewUrl = ''">
            <X class="h-4.5 w-4.5" />
          </button>
        </div>
        <div class="crm-phone-photo-preview-body">
          <img :src="photoPreviewUrl" alt="签到凭证预览" />
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.crm-phone-detail-mask {
  background: rgba(15, 23, 42, 0.38);
}

.crm-phone-detail-mask.is-nested-stack {
  z-index: 140;
}

.crm-phone-detail-sheet {
  max-width: 560px;
  height: 90vh;
  max-height: calc(100vh - 10px);
  overflow: hidden;
  border-radius: 14px 14px 0 0;
  border: 1px solid rgba(226, 232, 240, 0.92);
  border-bottom: 0;
  animation: crmPhoneBottomSheetIn 0.2s ease-out;
}

.crm-phone-detail-sheet.is-nested-stack {
  z-index: 150;
}

@supports (height: 100dvh) {
  .crm-phone-detail-sheet {
    height: min(90dvh, calc(100dvh - 10px));
    max-height: calc(100dvh - 10px);
  }
}

.crm-phone-bottom-grip {
  width: 2.2rem;
  height: 0.22rem;
  border-radius: 999px;
  background: rgb(203 213 225);
}

.crm-phone-detail-body {
  -webkit-overflow-scrolling: touch;
  overscroll-behavior: contain;
  scrollbar-width: none;
}

.crm-phone-detail-body::-webkit-scrollbar,
.visit-contact-scroll::-webkit-scrollbar {
  display: none;
}

.crm-phone-drawer-header {
  position: relative;
  z-index: 10;
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: space-between;
  gap: 0.85rem;
  border-bottom: 1px solid #e6edf5;
  background: #ffffff;
  padding: 0.72rem 0.9rem 0.7rem;
}

.crm-phone-drawer-kicker {
  color: #64748b;
  font-size: 0.68rem;
  line-height: 0.95rem;
  font-weight: 700;
}

.crm-phone-drawer-title {
  margin-top: 0.12rem;
  min-width: 0;
  overflow: hidden;
  color: #1d4ed8;
  font-size: 1.08rem;
  line-height: 1.35rem;
  font-weight: 800;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-phone-drawer-title-button {
  display: block;
  width: 100%;
  text-decoration: underline;
  text-decoration-thickness: 1px;
  text-underline-offset: 0.16rem;
  text-align: left;
}

.crm-phone-drawer-title-static {
  color: #0f172a;
}

.crm-phone-drawer-time {
  margin-top: 0.3rem;
  color: #64748b;
  font-size: 0.78rem;
  line-height: 1.05rem;
  font-weight: 700;
}

.crm-phone-drawer-tags {
  display: flex;
  min-width: 0;
  flex-wrap: wrap;
  gap: 0.35rem;
  margin-top: 0.35rem;
}

.crm-phone-drawer-tags span {
  display: inline-flex;
  align-items: center;
  border-radius: 4px;
  border: 1px solid transparent;
  padding: 0.08rem 0.42rem;
  font-size: 0.68rem;
  line-height: 0.95rem;
  font-weight: 700;
}

.crm-phone-drawer-tag-blue {
  border-color: #bfdbfe !important;
  background: #eff6ff;
  color: #1d4ed8;
}

.crm-phone-drawer-tag-slate {
  border-color: #e2e8f0 !important;
  background: #f8fafc;
  color: #475569;
}

.crm-phone-drawer-tag-red {
  border-color: #fecaca !important;
  background: #fef2f2;
  color: #b91c1c;
}

.crm-phone-drawer-close {
  display: inline-flex;
  height: 2rem;
  width: 2rem;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  border-radius: 7px;
  background: #f1f5f9;
}

.crm-phone-detail-card,
.crm-phone-visit-summary-card {
  border-radius: 9px;
  border: 1px solid rgba(226, 232, 240, 0.92);
  background: #ffffff;
  box-shadow:
    0 8px 18px rgba(148, 163, 184, 0.14),
    inset 0 1px 0 rgba(255, 255, 255, 0.86);
}

.crm-phone-detail-card {
  padding: 0.66rem;
}

.crm-phone-visit-summary-card {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 0.55rem;
  padding: 0.66rem;
}

.crm-phone-info-field,
.crm-phone-info-row,
.crm-phone-info-block {
  min-width: 0;
  border-radius: 7px;
  border: 1px solid rgba(226, 232, 240, 0.9);
  background: #ffffff;
  padding: 0.52rem 0.62rem;
}

.crm-phone-info-field p,
.crm-phone-info-row span,
.crm-phone-info-block span {
  display: block;
  color: #64748b;
  font-size: 0.7rem;
  line-height: 0.95rem;
  font-weight: 600;
}

.crm-phone-info-field strong,
.crm-phone-info-row strong,
.crm-phone-info-block strong,
.crm-phone-link-value {
  display: block;
  margin-top: 0.18rem;
  min-width: 0;
  color: #0f172a;
  font-size: 0.86rem;
  line-height: 1.2rem;
  font-weight: 700;
  text-align: left;
  word-break: break-word;
}

.crm-phone-link-value {
  color: #2563eb;
}

.crm-phone-visit-value {
  display: block !important;
  margin-top: 0.22rem !important;
  min-width: 0;
  overflow: hidden;
  border-radius: 6px;
  border: 1px solid rgba(226, 232, 240, 0.95);
  background: #f8fafc;
  padding: 0.34rem 0.52rem;
  color: #111827 !important;
  font-size: 0.84rem;
  line-height: 1.1rem;
  font-weight: 700;
  text-align: left;
  text-overflow: ellipsis;
  white-space: nowrap;
  box-shadow: inset 0 1px 2px rgba(148, 163, 184, 0.08);
}

.crm-phone-visit-value--multiline,
.crm-phone-visit-value--location {
  min-height: 2.1rem;
  white-space: normal;
  overflow-wrap: anywhere;
}

.crm-phone-visit-value.is-empty {
  color: #d97706 !important;
}

.crm-phone-section-title {
  color: #475569;
  font-size: 0.74rem;
  line-height: 1rem;
  font-weight: 700;
}

.crm-phone-edit-control {
  margin-top: 0.35rem;
  min-height: 2.35rem;
  width: 100%;
  border-radius: 7px;
  border: 1px solid rgba(203, 213, 225, 0.95);
  background: #ffffff;
  padding: 0.52rem 0.62rem;
  color: #0f172a;
  font-size: 0.84rem;
  line-height: 1.25rem;
  outline: none;
}

.crm-phone-edit-control--active {
  border-color: #2563eb;
  background: #eff6ff;
  color: #1e3a8a;
  box-shadow:
    0 0 0 2px rgba(37, 99, 235, 0.14),
    inset 0 1px 2px rgba(37, 99, 235, 0.08);
}

.crm-phone-edit-control--active:focus {
  border-color: #1d4ed8;
  background: #ffffff;
  box-shadow:
    0 0 0 3px rgba(37, 99, 235, 0.18),
    0 10px 24px rgba(37, 99, 235, 0.1);
}

.crm-phone-bottom-primary-button,
.crm-phone-bottom-secondary-button,
.crm-phone-bottom-danger-button {
  display: inline-flex;
  min-height: 2.5rem;
  align-items: center;
  justify-content: center;
  gap: 0.35rem;
  border-radius: 9px;
  padding: 0.55rem 0.9rem;
  font-size: 0.85rem;
  line-height: 1rem;
  font-weight: 700;
}

.crm-phone-bottom-primary-button {
  background: #2563eb;
  color: #ffffff;
  box-shadow: 0 10px 22px rgba(37, 99, 235, 0.22);
}

.crm-phone-bottom-secondary-button {
  border: 1px solid rgba(203, 213, 225, 0.95);
  background: #ffffff;
  color: rgb(51 65 85);
}

.crm-phone-bottom-danger-button {
  border: 1px solid rgba(252, 165, 165, 0.85);
  background: rgb(254 242 242);
  color: rgb(185 28 28);
}

.crm-phone-confirm-mask {
  position: absolute;
  inset: 0;
  z-index: 120;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(15, 23, 42, 0.28);
  padding: 1rem;
}

.crm-phone-confirm-card {
  width: min(20.5rem, calc(100vw - 2.5rem));
  border-radius: 10px;
  border: 1px solid #e6edf5;
  background: #ffffff;
  padding: 1rem;
  box-shadow: 0 20px 48px rgba(15, 23, 42, 0.18);
}

.crm-phone-confirm-title {
  color: #0f172a;
  font-size: 0.95rem;
  line-height: 1.25rem;
  font-weight: 700;
}

.crm-phone-confirm-text {
  margin-top: 0.45rem;
  color: #64748b;
  font-size: 0.78rem;
  line-height: 1.22rem;
}

.crm-phone-confirm-actions {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0.55rem;
  margin-top: 1rem;
}

.crm-phone-confirm-button {
  display: inline-flex;
  min-height: 2.35rem;
  align-items: center;
  justify-content: center;
  border-radius: 7px;
  padding: 0.5rem 0.75rem;
  font-size: 0.82rem;
  line-height: 1rem;
  font-weight: 700;
}

.crm-phone-confirm-button-primary {
  background: #2563eb;
  color: #ffffff;
  box-shadow: 0 8px 18px rgba(37, 99, 235, 0.2);
}

.crm-phone-confirm-button-secondary {
  border: 1px solid #d7e0ea;
  background: #ffffff;
  color: #475569;
}

.crm-phone-confirm-button-danger {
  background: #dc2626;
  color: #ffffff;
  box-shadow: 0 8px 18px rgba(220, 38, 38, 0.18);
}

.crm-phone-visit-location-card,
.crm-phone-visit-photo-card {
  display: flex;
  min-height: 3.15rem;
  align-items: center;
  gap: 0.58rem;
  border-radius: 9px;
  border: 1px solid rgba(219, 234, 254, 0.95);
  background: rgba(239, 246, 255, 0.58);
  padding: 0.62rem 0.7rem;
  color: rgb(51 65 85);
}

.crm-phone-visit-photo-card {
  width: fit-content;
  margin-left: auto;
  border-style: dashed;
  color: rgb(37 99 235);
  text-decoration: none;
}

.crm-phone-visit-photo-card.is-ready {
  border-style: solid;
  border-color: rgba(226, 232, 240, 0.95);
  background: #ffffff;
  color: rgb(4 120 87);
  padding: 0.32rem;
}

.crm-phone-visit-photo-card img {
  width: 6.2rem;
  height: 6.2rem;
  flex: 0 0 auto;
  border-radius: 8px;
  object-fit: cover;
  background: rgb(241 245 249);
}

.crm-phone-photo-preview-mask {
  position: fixed;
  inset: 0;
  z-index: 160;
  display: flex;
  align-items: flex-end;
  justify-content: center;
  background: rgba(15, 23, 42, 0.36);
}

.crm-phone-photo-preview-mask.is-nested-stack {
  z-index: 190;
}

.crm-phone-photo-preview-sheet {
  display: flex;
  width: 100%;
  max-width: 560px;
  max-height: min(88vh, calc(100vh - 1rem));
  flex-direction: column;
  overflow: hidden;
  border-radius: 14px 14px 0 0;
  border: 1px solid rgba(226, 232, 240, 0.92);
  border-bottom: 0;
  background: #ffffff;
  box-shadow: 0 -18px 42px rgba(15, 23, 42, 0.24);
  animation: crmPhoneBottomSheetIn 0.2s ease-out;
}

.crm-phone-photo-preview-head {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: space-between;
  border-bottom: 1px solid #edf2f7;
  padding: 0.72rem 0.9rem;
}

.crm-phone-photo-preview-head p {
  color: #0f172a;
  font-size: 0.92rem;
  line-height: 1.2rem;
  font-weight: 800;
}

.crm-phone-photo-preview-head button {
  display: inline-flex;
  width: 2rem;
  height: 2rem;
  align-items: center;
  justify-content: center;
  border-radius: 7px !important;
  background: #f1f5f9;
  color: #475569;
}

.crm-phone-photo-preview-body {
  display: flex;
  min-height: 0;
  flex: 1 1 auto;
  align-items: center;
  justify-content: center;
  overflow: auto;
  background: #0f172a;
  padding: 0.65rem;
}

.crm-phone-photo-preview-body img {
  max-width: 100%;
  max-height: calc(88vh - 4.5rem);
  border-radius: 8px;
  object-fit: contain;
}

.crm-phone-visit-contact-list {
  display: grid;
  gap: 0.55rem;
}

.crm-phone-visit-contact-card {
  overflow: hidden;
  border-radius: 8px;
  border: 1px solid rgba(226, 232, 240, 0.95);
  background: #ffffff;
  padding: 0.62rem;
  box-shadow: 0 5px 14px rgba(148, 163, 184, 0.1);
}

.crm-phone-visit-contact-card.is-selected {
  border-color: rgba(59, 130, 246, 0.42);
  background: #eff6ff;
}

.crm-phone-visit-contact-card.is-editing {
  background: #ffffff;
}

.crm-phone-visit-contact-name-line {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) minmax(0, 0.82fr) auto;
  gap: 0.5rem;
  align-items: center;
}

.crm-phone-visit-contact-name-line--view,
.crm-phone-visit-contact-name-line--new {
  grid-template-columns: minmax(0, 1fr) minmax(0, 0.82fr);
}

.crm-phone-visit-contact-row {
  display: grid;
  grid-template-columns: 3.1rem minmax(0, 1fr);
  gap: 0.42rem;
  align-items: center;
  margin-top: 0.45rem;
  padding: 0;
}

.crm-phone-visit-contact-pair {
  display: grid;
  grid-template-columns: 2.35rem minmax(0, 1fr);
  gap: 0.32rem;
  align-items: center;
  min-width: 0;
  padding: 0;
}

.crm-phone-visit-contact-label {
  color: #64748b;
  font-size: 0.72rem;
  line-height: 1rem;
  font-weight: 700;
  white-space: nowrap;
}

.crm-phone-visit-contact-value {
  display: block;
  min-width: 0;
  overflow: hidden;
  border-radius: 6px;
  border: 1px solid rgba(226, 232, 240, 0.95);
  background: #f8fafc;
  padding: 0.34rem 0.52rem;
  color: #64748b;
  font-size: 0.84rem;
  line-height: 1.1rem;
  font-weight: 700;
  text-align: right;
  text-overflow: ellipsis;
  white-space: nowrap;
  box-shadow: inset 0 1px 2px rgba(148, 163, 184, 0.08);
}

.crm-phone-visit-contact-name {
  color: #0f172a;
  font-weight: 800;
}

.crm-phone-visit-contact-select {
  display: inline-flex;
  width: 1.25rem;
  height: 1.25rem;
  align-items: center;
  justify-content: center;
  border-radius: 5px !important;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: transparent;
}

.crm-phone-visit-contact-select.is-selected {
  border-color: #2563eb;
  background: #2563eb;
  color: #ffffff;
}

.crm-phone-visit-contact-edit {
  display: inline-flex;
  min-width: 3rem;
  height: 2.08rem;
  align-items: center;
  justify-content: center;
  border-radius: 7px !important;
  border: 1px solid #bfdbfe;
  background: #ffffff;
  color: #2563eb;
  font-size: 0.76rem;
  font-weight: 800;
}

.crm-phone-visit-contact-input {
  min-width: 0;
  width: 100%;
  min-height: 1.68rem !important;
  border-radius: 6px !important;
  border: 1px solid #dbe4ee !important;
  background: #ffffff !important;
  padding: 0.28rem 0.45rem;
  color: #0f172a;
  font-size: 0.82rem;
  font-weight: 700;
  text-align: right;
  outline: none;
}

.crm-phone-visit-contact-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 0.45rem;
  margin-top: 0.62rem;
  border-top: 1px solid #edf2f7;
  padding-top: 0.58rem;
}

.crm-phone-visit-contact-primary,
.crm-phone-visit-contact-secondary,
.crm-phone-visit-contact-danger,
.crm-phone-visit-contact-plain-danger,
.crm-phone-visit-contact-add {
  display: inline-flex;
  min-height: 2rem;
  align-items: center;
  justify-content: center;
  gap: 0.3rem;
  border-radius: 7px !important;
  padding: 0.42rem 0.65rem;
  font-size: 0.78rem;
  line-height: 1rem;
  font-weight: 800;
}

.crm-phone-visit-contact-primary,
.crm-phone-visit-contact-add {
  background: #2563eb;
  color: #ffffff;
}

.crm-phone-visit-contact-secondary {
  border: 1px solid #d7e0ea;
  background: #ffffff;
  color: #475569;
}

.crm-phone-visit-contact-danger {
  background: #dc2626;
  color: #ffffff;
}

.crm-phone-visit-contact-plain-danger {
  background: #fef2f2;
  color: #dc2626;
}

.crm-phone-visit-contact-add {
  width: 100%;
  background: #eff6ff;
  color: #2563eb;
}

.crm-phone-visit-contact-empty {
  border-radius: 8px;
  border: 1px dashed #dbe4ee;
  background: #f8fafc;
  padding: 0.85rem;
  text-align: center;
  color: #94a3b8;
  font-size: 0.78rem;
  font-weight: 700;
}

.crm-phone-detail-body input,
.crm-phone-detail-body textarea,
.crm-phone-detail-body select {
  min-height: 2.25rem;
  border-radius: 8px !important;
  border-color: rgba(203, 213, 225, 0.95) !important;
  background: #ffffff !important;
  font-size: 0.85rem;
  box-shadow: none !important;
}

.crm-phone-detail-sheet button {
  border-radius: 8px !important;
}

.crm-phone-detail-body > div > .overflow-hidden table,
.crm-phone-detail-body > div > .overflow-hidden thead,
.crm-phone-detail-body > div > .overflow-hidden tbody,
.crm-phone-detail-body > div > .overflow-hidden tr,
.crm-phone-detail-body > div > .overflow-hidden td {
  display: block;
  width: 100% !important;
}

.crm-phone-detail-body > div > .overflow-hidden thead {
  display: none;
}

.crm-phone-detail-body > div > .overflow-hidden tbody {
  display: grid;
  gap: 0.6rem;
}

.crm-phone-detail-body > div > .overflow-hidden tr {
  border-radius: 9px;
  border: 1px solid rgba(226, 232, 240, 0.95);
  background: #ffffff;
  overflow: hidden;
}

.crm-phone-detail-body > div > .overflow-hidden td {
  border: 0 !important;
  padding: 0.45rem 0.65rem !important;
  font-size: 0.8rem;
}

.crm-phone-detail-body > div > .overflow-hidden td:nth-child(1)::before {
  content: "联系人";
}

.crm-phone-detail-body > div > .overflow-hidden td:nth-child(2)::before {
  content: "手机";
}

.crm-phone-detail-body > div > .overflow-hidden td:nth-child(3)::before {
  content: "职位";
}

.crm-phone-detail-body > div > .overflow-hidden td:nth-child(-n + 3) {
  display: grid;
  grid-template-columns: 3.6rem minmax(0, 1fr);
  gap: 0.55rem;
}

.crm-phone-detail-body > div > .overflow-hidden td::before {
  color: rgb(100 116 139);
}

@keyframes crmPhoneBottomSheetIn {
  from {
    transform: translateY(32px);
    opacity: 0.88;
  }
  to {
    transform: translateY(0);
    opacity: 1;
  }
}
</style>
