<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, reactive, ref, watch } from 'vue';
import { Camera, Check, Navigation, Pencil, Plus, RotateCcw, Save, Trash2, X } from '@lucide/vue';
import { customerContacts, visitPurposes as defaultVisitPurposes } from './mock-data.js';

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
});

const emit = defineEmits(['close', 'update', 'delete', 'restore', 'open-customer']);

const editing = ref(false);
const editPurpose = ref('');
const editSummary = ref('');
const editResult = ref('');
const confirmAction = ref(null);
const contactRows = ref([]);
const contactDrag = reactive({ down: false, startX: 0, scrollLeft: 0 });
const editor = reactive({
  selectedIds: [],
  editingId: null,
  form: { name: '', phone: '', wechat: '', position: '' },
  newContact: null,
  confirmDeleteId: null,
});

const isDeleted = computed(() => props.visit ? props.deletedIds?.has?.(props.visit.id) : false);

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

function writeContacts(rows) {
  const customerId = visitCustomerId();
  if (!customerId) return;
  const cloned = rows.map(cloneContact);
  customerContacts.set(customerId, cloned);
  contactRows.value = cloned;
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
  if (!editing.value && Array.isArray(props.visit.contacts)) return props.visit.contacts.map(cloneContact);
  const selected = new Set(editor.selectedIds);
  return contactRows.value.filter(ct => selected.has(ct.id)).map(cloneContact);
}

function editorSelectedCount() {
  const validIds = new Set(contactRows.value.map(ct => ct.id));
  return editor.selectedIds.filter(id => validIds.has(id)).length;
}

function isContactSelected(id) {
  return editor.selectedIds.includes(id);
}

function toggleContactSelection(id) {
  editor.selectedIds = isContactSelected(id)
    ? editor.selectedIds.filter(item => item !== id)
    : [...editor.selectedIds, id];
}

function startContactEdit(ct) {
  editor.editingId = ct.id;
  editor.confirmDeleteId = null;
  editor.newContact = null;
  Object.assign(editor.form, cloneContact(ct));
}

function cancelContactEdit() {
  editor.editingId = null;
  editor.confirmDeleteId = null;
}

function saveContactEdit() {
  if (!editor.editingId) return;
  writeContacts(contactRows.value.map(ct => (
    ct.id === editor.editingId ? cloneContact({ ...ct, ...editor.form, id: ct.id }) : ct
  )));
  resetEditorDrafts();
}

function startNewContact() {
  if (editor.editingId || editor.newContact) return;
  editor.newContact = { name: '', phone: '', wechat: '', position: '' };
}

function saveNewContact() {
  if (!editor.newContact?.name?.trim()) return;
  const contact = cloneContact({
    ...editor.newContact,
    id: `visit-ct-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    name: editor.newContact.name.trim(),
    phone: editor.newContact.phone?.trim() || '',
    wechat: editor.newContact.wechat?.trim() || '',
    position: editor.newContact.position?.trim() || '',
  });
  writeContacts([...contactRows.value, contact]);
  editor.selectedIds = [...editor.selectedIds, contact.id];
  editor.newContact = null;
}

function deleteContact(id) {
  writeContacts(contactRows.value.filter(ct => ct.id !== id));
  editor.selectedIds = editor.selectedIds.filter(item => item !== id);
  resetEditorDrafts();
}

function startEdit() {
  if (!props.visit) return;
  editPurpose.value = props.visit.purpose;
  editSummary.value = props.visit.summary || '';
  editResult.value = props.visit.result || '';
  confirmAction.value = null;
  initContacts();
  editing.value = true;
}

function saveEdit() {
  if (!props.visit) return;
  emit('update', {
    id: props.visit.id,
    updates: {
      purpose: editPurpose.value,
      summary: editSummary.value,
      result: editResult.value,
      contacts: selectedContactsForVisit(),
    },
    onSaved: () => {
      editing.value = false;
    },
  });
}

function cancelEdit() {
  editing.value = false;
  initContacts();
}

function closeDrawer() {
  editing.value = false;
  confirmAction.value = null;
  resetEditorDrafts();
  emit('close');
}

function confirmDeleteOrRestore() {
  if (!props.visit) return;
  if (confirmAction.value === 'delete') emit('delete', props.visit.id);
  if (confirmAction.value === 'restore') emit('restore', props.visit.id);
  confirmAction.value = null;
}

function startContactDrag(event) {
  if (event.target?.closest?.('button,input,textarea,select')) return;
  contactDrag.down = true;
  contactDrag.startX = event.pageX;
  contactDrag.scrollLeft = event.currentTarget.scrollLeft;
}

function moveContactDrag(event) {
  if (!contactDrag.down) return;
  event.currentTarget.scrollLeft = contactDrag.scrollLeft - (event.pageX - contactDrag.startX) * 1.2;
}

function endContactDrag() {
  contactDrag.down = false;
}

watch(
  () => props.visit,
  visit => {
    editing.value = false;
    confirmAction.value = null;
    if (visit) initContacts();
  },
  { immediate: true },
);
</script>

<template>
  <Teleport to="body">
    <template v-if="visit">
      <div class="fixed inset-0 z-[60] bg-black/20" v-backdrop-dismiss="closeDrawer" />
      <div class="crm-drawer-slide-in fixed right-0 top-0 z-[70] flex h-full w-[50vw] max-w-[90vw] flex-col bg-white shadow-xl">
        <div class="flex shrink-0 items-center justify-between border-b border-gray-100 px-5 py-4">
          <div class="flex items-center gap-2">
            <h3 class="text-gray-900">{{ visit.customerName }} - 拜访详情</h3>
            <span v-if="isDeleted" class="rounded-full bg-red-100 px-2 py-0.5 text-xs text-red-600">已删除</span>
          </div>
          <button class="rounded-full p-1 text-gray-400 transition-colors hover:bg-gray-100" @click="closeDrawer">
            <X class="h-5 w-5" />
          </button>
        </div>

        <div class="flex-1 space-y-4 overflow-y-auto p-5">
          <div><p class="text-xs text-gray-400">拜访时间</p><p class="mt-0.5 text-sm text-gray-800">{{ visit.startTime }}</p></div>
          <div><p class="text-xs text-gray-400">拜访人员</p><p class="mt-0.5 text-sm text-gray-800">{{ visit.visitor }}</p></div>
          <div>
            <p class="text-xs text-gray-400">客户名称</p>
            <button class="mt-0.5 text-left text-sm font-medium text-blue-600 transition-colors hover:text-blue-700 hover:underline" @click="emit('open-customer', visit)">
              {{ visit.customerName }}
            </button>
          </div>

          <div>
            <div class="mb-1.5 flex items-center justify-between">
              <p class="text-xs text-gray-400">客户联系人</p>
              <span v-if="editing" class="text-[11px] text-gray-400">已选 {{ editorSelectedCount() }} 人</span>
            </div>
            <div v-if="editing" class="visit-contact-scroll cursor-grab overflow-auto rounded-lg border border-gray-200 bg-white active:cursor-grabbing" style="scrollbar-width:none" @mousedown="startContactDrag" @mousemove="moveContactDrag" @mouseup="endContactDrag" @mouseleave="endContactDrag">
              <table class="w-full min-w-[780px] table-fixed border-separate border-spacing-0 text-xs">
                <colgroup>
                  <col style="width:56px;min-width:56px" />
                  <col style="width:140px;min-width:140px" />
                  <col style="width:160px;min-width:160px" />
                  <col style="width:170px;min-width:170px" />
                  <col style="width:130px;min-width:130px" />
                  <col style="width:124px;min-width:124px" />
                </colgroup>
                <thead class="bg-gray-50 text-gray-500">
                  <tr>
                    <th class="sticky left-0 z-20 border-b border-r border-gray-200 bg-gray-50 px-2 py-2 text-center font-medium shadow-[4px_0_12px_-5px_rgba(15,23,42,0.14)]">选中</th>
                    <th class="sticky left-[56px] z-20 border-b border-r border-gray-200 bg-gray-50 px-2 py-2 text-left font-medium shadow-[4px_0_12px_-5px_rgba(15,23,42,0.14)]">联系人</th>
                    <th class="border-b border-r border-gray-200 bg-gray-50 px-2 py-2 text-left font-medium">手机</th>
                    <th class="border-b border-r border-gray-200 bg-gray-50 px-2 py-2 text-left font-medium">微信</th>
                    <th class="border-b border-r border-gray-200 bg-gray-50 px-2 py-2 text-left font-medium">职位</th>
                    <th class="sticky right-0 z-20 border-b border-l border-gray-200 bg-gray-50 px-2 py-2 text-center font-medium shadow-[-4px_0_12px_-5px_rgba(15,23,42,0.14)]">操作</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="ct in contactRows" :key="ct.id" class="group hover:bg-blue-50">
                    <td class="sticky left-0 z-10 border-b border-r border-gray-200 bg-white px-2 py-2 text-center shadow-[4px_0_12px_-5px_rgba(15,23,42,0.12)] transition-colors group-hover:bg-blue-50">
                      <button class="inline-flex h-4 w-4 items-center justify-center rounded border transition-colors" :class="isContactSelected(ct.id) ? 'border-blue-500 bg-blue-500 text-white' : 'border-gray-300 bg-white text-transparent'" @click="toggleContactSelection(ct.id)">
                        <Check class="h-3 w-3" />
                      </button>
                    </td>
                    <td class="sticky left-[56px] z-10 border-b border-r border-gray-200 bg-white px-2 py-2 shadow-[4px_0_12px_-5px_rgba(15,23,42,0.12)] transition-colors group-hover:bg-blue-50">
                      <input v-if="editor.editingId === ct.id" v-model="editor.form.name" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="姓名" />
                      <span v-else class="font-medium text-gray-800">{{ ct.name || '-' }}</span>
                    </td>
                    <td class="border-b border-r border-gray-200 bg-white px-2 py-2 transition-colors group-hover:bg-blue-50">
                      <input v-if="editor.editingId === ct.id" v-model="editor.form.phone" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="手机号" />
                      <span v-else class="text-gray-600">{{ ct.phone || '-' }}</span>
                    </td>
                    <td class="border-b border-r border-gray-200 bg-white px-2 py-2 transition-colors group-hover:bg-blue-50">
                      <input v-if="editor.editingId === ct.id" v-model="editor.form.wechat" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="微信" />
                      <span v-else class="text-gray-600">{{ ct.wechat || '-' }}</span>
                    </td>
                    <td class="border-b border-r border-gray-200 bg-white px-2 py-2 transition-colors group-hover:bg-blue-50">
                      <input v-if="editor.editingId === ct.id" v-model="editor.form.position" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="职位" />
                      <span v-else class="text-gray-600">{{ ct.position || '-' }}</span>
                    </td>
                    <td class="sticky right-0 z-10 border-b border-l border-gray-200 bg-white px-2 py-2 shadow-[-4px_0_12px_-5px_rgba(15,23,42,0.12)] transition-colors group-hover:bg-blue-50">
                      <div v-if="editor.editingId === ct.id" class="flex justify-center gap-1">
                        <template v-if="editor.confirmDeleteId === ct.id">
                          <button class="rounded bg-red-50 p-1 text-red-600 hover:bg-red-100" title="确认删除" @click="deleteContact(ct.id)"><Check class="h-3.5 w-3.5" /></button>
                          <button class="rounded bg-gray-100 p-1 text-gray-500 hover:bg-gray-200" title="取消" @click="editor.confirmDeleteId = null"><X class="h-3.5 w-3.5" /></button>
                        </template>
                        <template v-else>
                          <button class="rounded bg-green-50 p-1 text-green-600 hover:bg-green-100" title="保存" @click="saveContactEdit"><Check class="h-3.5 w-3.5" /></button>
                          <button class="rounded bg-gray-100 p-1 text-gray-500 hover:bg-gray-200" title="取消" @click="cancelContactEdit"><X class="h-3.5 w-3.5" /></button>
                          <button class="rounded p-1 text-red-500 hover:bg-red-50" title="删除" @click="editor.confirmDeleteId = ct.id"><Trash2 class="h-3.5 w-3.5" /></button>
                        </template>
                      </div>
                      <button v-else-if="!editor.newContact" class="mx-auto flex rounded bg-blue-50 p-1 text-blue-600 hover:bg-blue-100" title="编辑" @click="startContactEdit(ct)">
                        <Pencil class="h-3.5 w-3.5" />
                      </button>
                    </td>
                  </tr>
                  <tr v-if="editor.newContact" class="bg-blue-50">
                    <td class="sticky left-0 z-10 border-b border-r border-blue-100 bg-blue-50 px-2 py-2 text-center text-blue-500 shadow-[4px_0_12px_-5px_rgba(15,23,42,0.12)]"><Check class="mx-auto h-3.5 w-3.5" /></td>
                    <td class="sticky left-[56px] z-10 border-b border-r border-blue-100 bg-blue-50 px-2 py-2 shadow-[4px_0_12px_-5px_rgba(15,23,42,0.12)]"><input v-model="editor.newContact.name" autofocus class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="姓名" /></td>
                    <td class="border-b border-r border-blue-100 bg-blue-50 px-2 py-2"><input v-model="editor.newContact.phone" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="手机号" /></td>
                    <td class="border-b border-r border-blue-100 bg-blue-50 px-2 py-2"><input v-model="editor.newContact.wechat" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="微信" /></td>
                    <td class="border-b border-r border-blue-100 bg-blue-50 px-2 py-2"><input v-model="editor.newContact.position" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="职位" /></td>
                    <td class="sticky right-0 z-10 border-b border-l border-blue-100 bg-blue-50 px-2 py-2 shadow-[-4px_0_12px_-5px_rgba(15,23,42,0.12)]">
                      <div class="flex justify-center gap-1">
                        <button class="rounded bg-green-50 p-1 text-green-600 hover:bg-green-100" title="保存" @click="saveNewContact"><Check class="h-3.5 w-3.5" /></button>
                        <button class="rounded bg-gray-100 p-1 text-gray-500 hover:bg-gray-200" title="取消" @click="editor.newContact = null"><X class="h-3.5 w-3.5" /></button>
                      </div>
                    </td>
                  </tr>
                  <tr v-else-if="!editor.editingId" class="cursor-pointer border-t border-dashed border-gray-200 hover:bg-blue-50/40" @click="startNewContact">
                    <td colspan="6" class="px-3 py-2 text-center text-xs font-medium text-blue-600">
                      <span class="inline-flex items-center gap-1.5"><Plus class="h-3.5 w-3.5" /> 新增联系人</span>
                    </td>
                  </tr>
                  <tr v-if="!contactRows.length && !editor.newContact">
                    <td colspan="6" class="px-3 py-5 text-center text-xs text-gray-400">暂无联系人，可新增</td>
                  </tr>
                </tbody>
              </table>
            </div>

            <div v-else class="overflow-hidden rounded-lg border border-gray-100">
              <table class="w-full table-fixed text-xs">
                <thead class="bg-gray-50 text-gray-500">
                  <tr>
                    <th class="border-b border-r border-gray-100 px-2 py-2 text-left font-medium">联系人</th>
                    <th class="border-b border-r border-gray-100 px-2 py-2 text-left font-medium">手机</th>
                    <th class="border-b border-gray-100 px-2 py-2 text-left font-medium">职位</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="ct in selectedContactsForVisit()" :key="ct.id" class="border-b border-gray-50 last:border-0">
                    <td class="border-r border-gray-50 px-2 py-2 text-gray-800">{{ ct.name || '-' }}</td>
                    <td class="border-r border-gray-50 px-2 py-2 text-gray-600">{{ ct.phone || '-' }}</td>
                    <td class="px-2 py-2 text-gray-600">{{ ct.position || '-' }}</td>
                  </tr>
                  <tr v-if="!selectedContactsForVisit().length">
                    <td colspan="3" class="px-3 py-4 text-center text-xs text-gray-400">未选择联系人</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>

          <div>
            <p class="text-xs text-gray-400">拜访目的</p>
            <CrmSearchableSelect v-if="editing" v-model="editPurpose" :options="visitPurposes" class="mt-0.5" :clearable="false" search-placeholder="搜索拜访目的" aria-label="拜访目的" />
            <p v-else class="mt-0.5 text-sm text-gray-800">{{ visit.purpose }}</p>
          </div>
          <div>
            <p class="text-xs text-gray-400">备注</p>
            <textarea v-if="editing" v-model="editSummary" class="mt-0.5 min-h-[80px] w-full resize-none rounded-2xl border border-gray-200 bg-gray-50 px-4 py-2 text-sm outline-none" placeholder="输入备注" />
            <p v-else class="mt-0.5 text-sm text-gray-800">{{ visit.summary || '-' }}</p>
          </div>
          <div>
            <p class="text-xs text-gray-400">当前定位</p>
            <div class="mt-0.5 flex items-center gap-2 text-sm text-gray-600">
              <Navigation class="h-4 w-4 text-blue-600" /> {{ visit.address }}
            </div>
          </div>
          <div>
            <p class="text-xs text-gray-400">签到凭证</p>
            <div class="mt-0.5 flex items-center justify-center gap-2 rounded-xl border border-dashed border-gray-300 p-6 text-sm text-gray-400">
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

        <div class="flex items-center justify-center gap-2 border-t border-gray-100 px-5 py-3">
          <template v-if="editing">
            <button class="flex items-center gap-1.5 rounded-full bg-blue-50 px-3 py-1.5 text-sm text-blue-600 transition-colors hover:bg-blue-100" @click="saveEdit">
              <Save class="h-3.5 w-3.5" /> 保存
            </button>
            <button class="flex items-center gap-1.5 rounded-full bg-gray-100 px-3 py-1.5 text-sm text-gray-600 transition-colors hover:bg-gray-200" @click="cancelEdit">
              <X class="h-3.5 w-3.5" /> 取消
            </button>
          </template>
          <template v-else>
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
</template>
