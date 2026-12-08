<script setup>
import { visitPeopleLabel } from './visit-counting_web.js';
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, ref, watch } from 'vue';
import { Camera, History, Navigation, Pencil, RotateCcw, Save, Trash2, X } from '@lucide/vue';
import { customerContacts, visitPurposes as defaultVisitPurposes } from './mock-data_web.js';
import { API_BASE_URL } from '@/config';
import CrmHistoryDrawer from './CrmHistoryDrawer_web.vue';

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
    default: () => defaultVisitPurposes,
  },
  allowCustomerOpen: {
    type: Boolean,
    default: true,
  },
  customerOpenError: { type: String, default: '' },
  readonly: {
    type: Boolean,
    default: false,
  },
  stackLevel: {
    type: String,
    default: 'normal',
  },
  suspendBack: {
    type: Boolean,
    default: false,
  },
  embeddedModal: { type: Boolean, default: false },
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
const dialogRef = ref(null);

const isDeleted = computed(() => props.visit ? props.deletedIds?.has?.(props.visit.id) : false);
const isReadonly = computed(() => props.readonly || props.visit?.canEdit === false);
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

function initContacts() {
  const customerId = visitCustomerId();
  const baseRows = (customerContacts.get(customerId) || []).map(cloneContact);
  const selectedContacts = Array.isArray(props.visit?.contacts) ? props.visit.contacts.map(cloneContact) : null;
  const byId = new Map(baseRows.map(ct => [ct.id, ct]));
  (selectedContacts || []).forEach(ct => byId.set(ct.id, ct));
  contactRows.value = [...byId.values()];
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

function normalizeVisitResult(value) {
  return String(value || '').trim();
}

function hasPendingVisitEdit() {
  return editing.value && normalizeVisitResult(editResult.value) !== editResultSnapshot.value;
}

function startEdit() {
  if (isReadonly.value) return;
  if (!props.visit) return;
  editResult.value = props.visit.result || '';
  editResultSnapshot.value = normalizeVisitResult(props.visit.result);
  confirmAction.value = null;
  closeConfirmAction.value = '';
  editing.value = true;
}

function saveEdit() {
  if (isReadonly.value) return;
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

function discardVisitEdit() {
  editing.value = false;
  editResult.value = props.visit?.result || '';
  editResultSnapshot.value = normalizeVisitResult(props.visit?.result);
  closeConfirmAction.value = '';
}

function cancelEdit() {
  if (hasPendingVisitEdit()) {
    closeConfirmAction.value = 'cancel-edit';
    return;
  }
  discardVisitEdit();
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

function confirmDeleteOrRestore() {
  if (isReadonly.value) return;
  if (!props.visit) return;
  if (confirmAction.value === 'delete') emit('delete', props.visit.id);
  if (confirmAction.value === 'restore') emit('restore', props.visit.id);
  confirmAction.value = null;
}

function handleEmbeddedKeydown(event) {
  if (!props.embeddedModal || props.suspendBack || historyOpen.value || photoPreviewUrl.value || event.defaultPrevented) return;
  if (event.key === 'Escape') {
    event.preventDefault();
    event.stopPropagation();
    if (closeConfirmAction.value) cancelCloseConfirm();
    else if (confirmAction.value) confirmAction.value = null;
    else closeDrawer();
  } else if (event.key === 'Tab') {
    const elements = [...dialogRef.value.querySelectorAll('button:not([disabled]), textarea:not([disabled]), input:not([disabled]), [tabindex="0"]')]
      .filter(element => element.getClientRects().length);
    const first = elements[0];
    const last = elements[elements.length - 1];
    if (event.shiftKey && (document.activeElement === first || document.activeElement === dialogRef.value)) {
      event.preventDefault();
      last?.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first?.focus();
    }
  }
}

watch(
  () => props.visit,
  visit => {
    editing.value = false;
    confirmAction.value = null;
    closeConfirmAction.value = '';
    photoPreviewUrl.value = '';
    historyOpen.value = false;
    if (visit) {
      initContacts();
      if (props.embeddedModal) nextTick(() => dialogRef.value?.focus({ preventScroll: true }));
    }
  },
  { immediate: true },
);

watch(
  () => isReadonly.value,
  value => {
    if (value) {
      editing.value = false;
      confirmAction.value = null;
      closeConfirmAction.value = '';
    }
  },
);

defineExpose({
  hasPendingChanges: hasPendingVisitEdit,
});
</script>

<template>
  <Teleport to="body">
    <template v-if="visit">
      <div class="fixed inset-0 bg-black/20" :class="isNestedStack ? 'z-[140]' : 'z-[60]'" v-backdrop-dismiss="closeDrawer" />
      <div ref="dialogRef" :role="embeddedModal ? 'dialog' : undefined" :aria-modal="embeddedModal ? true : undefined" :aria-label="embeddedModal ? `${visit.customerName || '拜访记录'} - 拜访详情` : undefined" :tabindex="embeddedModal ? -1 : undefined" :inert="embeddedModal && Boolean(suspendBack || historyOpen || photoPreviewUrl)" class="crm-drawer-slide-in fixed right-0 top-0 flex h-full w-[50vw] max-w-[90vw] flex-col bg-white shadow-xl" :class="isNestedStack ? 'z-[150]' : 'z-[70]'" @keydown="handleEmbeddedKeydown">
        <div class="flex shrink-0 items-center justify-between border-b border-gray-100 px-5 py-4">
          <div class="flex min-w-0 items-center gap-2">
            <h3 class="truncate text-gray-900">{{ visit.customerName || '拜访记录' }} - 拜访详情</h3>
            <span v-if="isDeleted" class="rounded-full bg-red-100 px-2 py-0.5 text-xs text-red-600">已删除</span>
          </div>
          <button aria-label="关闭拜访详情" class="rounded-full p-1 text-gray-400 transition-colors hover:bg-gray-100" @click="closeDrawer">
            <X class="h-5 w-5" />
          </button>
        </div>

        <div class="flex-1 space-y-4 overflow-y-auto p-5">
          <div><p class="text-xs text-gray-400">拜访时间</p><p class="mt-0.5 text-sm text-gray-800">{{ visit.startTime || '-' }}</p></div>
          <div><p class="text-xs text-gray-400">拜访人员</p><p class="mt-0.5 text-sm text-gray-800">{{ visitPeopleLabel(visit) }}</p></div>
          <div>
            <p class="text-xs text-gray-400">客户名称</p>
            <button v-if="allowCustomerOpen && visit.canViewCustomer === true" class="mt-0.5 text-left text-sm font-medium text-blue-600 transition-colors hover:text-blue-700 hover:underline" @click="emit('open-customer', visit)">
              {{ visit.customerName || '-' }}
            </button>
            <p v-else class="mt-0.5 text-sm text-gray-800">{{ visit.customerName || '-' }}</p>
            <p v-if="customerOpenError" role="alert" class="mt-1 text-xs text-red-600">{{ customerOpenError }}</p>
          </div>

          <div>
            <div class="mb-1.5 flex items-center justify-between">
              <p class="text-xs text-gray-400">客户联系人</p>
            </div>
            <div class="overflow-hidden rounded-lg border border-gray-100">
              <table class="w-full table-fixed text-xs">
                <thead class="bg-gray-50 text-gray-500">
                  <tr>
                    <th class="border-b border-r border-gray-100 px-2 py-2 text-left font-medium">联系人</th>
                    <th class="border-b border-r border-gray-100 px-2 py-2 text-left font-medium">手机</th>
                    <th class="border-b border-r border-gray-100 px-2 py-2 text-left font-medium">微信</th>
                    <th class="border-b border-gray-100 px-2 py-2 text-left font-medium">职位</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="ct in selectedContactsForVisit()" :key="ct.id" class="border-b border-gray-50 last:border-0">
                    <td class="border-r border-gray-50 px-2 py-2 text-gray-800">{{ ct.name || '-' }}</td>
                    <td class="border-r border-gray-50 px-2 py-2 text-gray-600">{{ ct.phone || '-' }}</td>
                    <td class="border-r border-gray-50 px-2 py-2 text-gray-600">{{ ct.wechat || '-' }}</td>
                    <td class="px-2 py-2 text-gray-600">{{ ct.position || '-' }}</td>
                  </tr>
                  <tr v-if="!selectedContactsForVisit().length">
                    <td colspan="4" class="px-3 py-4 text-center text-xs text-gray-400">未选择联系人</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>

          <div>
            <p class="text-xs text-gray-400">拜访目的</p>
            <p class="mt-0.5 text-sm text-gray-800">{{ visit.purpose || '-' }}</p>
          </div>
          <div>
            <p class="text-xs text-gray-400">备注</p>
            <p class="mt-0.5 whitespace-pre-wrap text-sm text-gray-800">{{ visit.summary || '-' }}</p>
          </div>
          <div>
            <p class="text-xs text-gray-400">当前定位</p>
            <div class="mt-0.5 flex items-center gap-2 text-sm text-gray-600">
              <Navigation class="h-4 w-4 text-blue-600" /> {{ visit.address || '暂无定位' }}
            </div>
          </div>
          <div>
            <p class="text-xs text-gray-400">签到凭证</p>
            <button
              v-if="visitPhotoUrl()"
              type="button"
              class="mt-0.5 flex w-full items-center justify-center overflow-hidden rounded-xl border border-gray-200 bg-gray-50 p-2 text-sm text-gray-500"
              @click.stop="photoPreviewUrl = visitPhotoUrl()"
            >
              <img :src="visitPhotoUrl()" :alt="visitPhotoLabel()" class="max-h-56 max-w-full rounded-lg object-contain" />
            </button>
            <div v-else class="mt-0.5 flex items-center justify-center gap-2 rounded-xl border border-dashed border-gray-300 p-6 text-sm text-gray-400">
              <Camera class="h-5 w-5" /> 暂无图片
            </div>
          </div>
          <div>
            <p class="text-xs text-gray-400">拜访结果</p>
            <textarea v-if="editing" v-model="editResult" class="mt-0.5 min-h-[80px] w-full resize-none rounded-2xl border border-gray-200 bg-gray-50 px-4 py-2 text-sm outline-none" placeholder="填写拜访结果" />
            <p v-else class="mt-0.5 whitespace-pre-wrap text-sm text-gray-800">{{ visit.result || '-' }}</p>
          </div>
        </div>

        <div v-if="!editing && confirmAction" class="mx-5 mb-3 space-y-3 rounded-xl border border-gray-200 bg-gray-50 p-4">
          <p class="text-sm text-gray-700">{{ confirmAction === 'delete' ? '确定要删除此拜访记录吗？删除后可恢复。' : '确定要恢复此拜访记录吗？' }}</p>
          <div class="flex gap-2">
            <button class="rounded-full px-4 py-1.5 text-sm text-white" :class="confirmAction === 'delete' ? 'bg-red-600 hover:bg-red-700' : 'bg-green-600 hover:bg-green-700'" @click="confirmDeleteOrRestore">
              确定{{ confirmAction === 'delete' ? '删除' : '恢复' }}
            </button>
            <button class="rounded-full bg-gray-200 px-4 py-1.5 text-sm text-gray-600 hover:bg-gray-300" @click="confirmAction = null">取消</button>
          </div>
        </div>

        <div v-if="closeConfirmAction" class="mx-5 mb-3 space-y-3 rounded-xl border border-gray-200 bg-gray-50 p-4">
          <p class="text-sm font-semibold text-gray-900">是否放弃修改</p>
          <p class="text-sm text-gray-700">当前拜访结果存在未保存的修改，关闭后这些内容不会保留。</p>
          <div class="flex gap-2">
            <button class="rounded-full bg-blue-600 px-4 py-1.5 text-sm text-white hover:bg-blue-700" @click="cancelCloseConfirm">继续编辑</button>
            <button class="rounded-full bg-red-600 px-4 py-1.5 text-sm text-white hover:bg-red-700" @click="confirmDiscardVisitEdit">确认放弃</button>
          </div>
        </div>

        <div class="flex items-center justify-center gap-2 border-t border-gray-100 px-5 py-3">
          <template v-if="isReadonly">
            <button v-if="visit?.id" class="flex items-center gap-1.5 rounded-full bg-gray-100 px-3 py-1.5 text-sm text-gray-600 transition-colors hover:bg-gray-200" @click="historyOpen = true">
              <History class="h-3.5 w-3.5" /> 历史记录
            </button>
            <button class="flex items-center gap-1.5 rounded-full bg-gray-100 px-3 py-1.5 text-sm text-gray-600 transition-colors hover:bg-gray-200" @click="closeDrawer">
              关闭
            </button>
          </template>
          <template v-else-if="editing">
            <button class="flex items-center gap-1.5 rounded-full bg-blue-50 px-3 py-1.5 text-sm text-blue-600 transition-colors hover:bg-blue-100" @click="saveEdit">
              <Save class="h-3.5 w-3.5" /> 保存
            </button>
            <button class="flex items-center gap-1.5 rounded-full bg-gray-100 px-3 py-1.5 text-sm text-gray-600 transition-colors hover:bg-gray-200" @click="cancelEdit">
              <X class="h-3.5 w-3.5" /> 取消
            </button>
          </template>
          <template v-else>
            <button v-if="visit?.id" class="flex items-center gap-1.5 rounded-full bg-gray-100 px-3 py-1.5 text-sm text-gray-600 transition-colors hover:bg-gray-200" @click="historyOpen = true">
              <History class="h-3.5 w-3.5" /> 历史记录
            </button>
            <button v-if="!isDeleted" class="flex items-center gap-1.5 rounded-full bg-blue-50 px-3 py-1.5 text-sm text-blue-600 transition-colors hover:bg-blue-100" @click="startEdit">
              <Pencil class="h-3.5 w-3.5" /> 编辑
            </button>
            <button class="flex items-center gap-1.5 rounded-full px-3 py-1.5 text-sm transition-colors" :class="isDeleted ? 'bg-green-50 text-green-600 hover:bg-green-100' : 'bg-red-50 text-red-600 hover:bg-red-100'" @click="confirmAction = isDeleted ? 'restore' : 'delete'">
              <RotateCcw v-if="isDeleted" class="h-3.5 w-3.5" />
              <Trash2 v-else class="h-3.5 w-3.5" />
              {{ isDeleted ? '恢复' : '删除' }}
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
    <div v-if="photoPreviewUrl" class="fixed inset-0 flex items-center justify-center bg-black/70 p-8" :class="isNestedStack ? 'z-[170]' : 'z-[90]'" v-backdrop-dismiss="() => { photoPreviewUrl = '' }">
      <div class="max-h-full max-w-full rounded-xl bg-white p-3 shadow-2xl" @click.stop>
        <div class="mb-2 flex items-center justify-between gap-4">
          <p class="text-sm font-medium text-gray-700">签到凭证</p>
          <button class="rounded-full p-1 text-gray-400 hover:bg-gray-100" @click="photoPreviewUrl = ''">
            <X class="h-5 w-5" />
          </button>
        </div>
        <img :src="photoPreviewUrl" alt="签到凭证预览" class="max-h-[80vh] max-w-[80vw] rounded-lg object-contain" />
      </div>
    </div>
  </Teleport>
</template>
