<script setup>
import { LOGIN_SESSION_CHANGE_EVENT } from "@/session";
import { computed, nextTick, onActivated, onBeforeUnmount, onDeactivated, onMounted, reactive, ref, watch } from "vue";
import { Pencil, Plus, RotateCcw, Search, Trash2, X } from "@lucide/vue";
import { deleteExternalPerson, listExternalPeople, saveExternalPerson, toErrorMessage } from "@/api/dev-management";
import { applyExternalPersonChange, businessPeopleIdentity } from "@/data/useDevManagementDirectories";
import { useDevManagementNotifications } from "@/data/useDevManagementNotifications";
import FilterCountBadge from "./product-development/FilterCountBadge.vue";
import DevManagementDetailDrawer from "./DevManagementDetailDrawer.vue";
import UnsavedChangesDialog from "./UnsavedChangesDialog.vue";

const { notify } = useDevManagementNotifications();
const items = ref([]);
const total = ref(0);
const loadedSearch = ref(null);
const page = ref(1);
const totalPages = ref(1);
const search = ref("");
const loading = ref(false);
const loaded = ref(false);
const error = ref("");
const open = ref(false);
const selectedId = ref(null);
const draft = reactive({ name: "", phone: "", technicalResources: "" });
const savedDraft = ref("");
const busy = ref(false);
const saveError = ref("");
const discardOpen = ref(false);
const deleteTarget = ref(null);
const deleteError = ref("");
const nameRef = ref(null);
const createRef = ref(null);
let active = true;
let disposed = false;
let requestId = 0;
let writeRevision = 0;
let pendingRequest = null;
let pendingLeave = null;
let searchTimer = null;
let directoryIdentity = businessPeopleIdentity();
const dirty = computed(() => open.value && JSON.stringify(draft) !== savedDraft.value);
const locked = computed(() => busy.value || discardOpen.value || Boolean(deleteTarget.value));

async function load() {
  if (!active) return;
  const key = JSON.stringify([search.value.trim(), page.value, writeRevision]);
  if (pendingRequest?.key === key) return pendingRequest.promise;
  const id = ++requestId;
  const identity = businessPeopleIdentity();
  const requestedSearch = search.value.trim();
  const revision = writeRevision;
  loading.value = true;
  error.value = "";
  const promise = listExternalPeople({ search: search.value.trim(), page: page.value, pageSize: 20 })
    .then((data) => {
      if (!active || id !== requestId || revision !== writeRevision || identity !== businessPeopleIdentity()) return;
      items.value = data.items;
      total.value = data.total;
      loadedSearch.value = requestedSearch;
      totalPages.value = data.totalPages;
      loaded.value = true;
    })
    .catch((cause) => {
      if (active && id === requestId && revision === writeRevision && identity === businessPeopleIdentity()) error.value = toErrorMessage(cause, "人员列表加载失败");
    })
    .finally(() => {
      if (id !== requestId) return;
      loading.value = false;
      pendingRequest = null;
    });
  pendingRequest = { key, promise };
  return promise;
}

function edit(person = null) {
  if (locked.value) return;
  selectedId.value = person?.id || null;
  Object.assign(draft, { name: person?.name || "", phone: person?.phone || "", technicalResources: person?.technicalResources || "" });
  savedDraft.value = JSON.stringify(draft);
  saveError.value = "";
  open.value = true;
  nextTick(() => nameRef.value?.focus());
}

function requestLeave(action) {
  if (busy.value || deleteTarget.value || discardOpen.value) return false;
  if (dirty.value) {
    pendingLeave = action;
    discardOpen.value = true;
    return false;
  }
  action?.();
  return true;
}

function close() { requestLeave(() => { open.value = false; }); }
function discard() {
  const action = pendingLeave;
  pendingLeave = null;
  discardOpen.value = false;
  savedDraft.value = JSON.stringify(draft);
  open.value = false;
  action?.();
}
function cancelDiscard() { discardOpen.value = false; pendingLeave = null; }

async function save() {
  if (locked.value) return;
  if (!draft.name.trim() || !draft.phone.trim()) {
    saveError.value = "请填写姓名和手机号";
    return;
  }
  busy.value = true;
  saveError.value = "";
  const identity = businessPeopleIdentity();
  try {
    const person = await saveExternalPerson(selectedId.value, { ...draft, name: draft.name.trim(), phone: draft.phone.trim() });
    if (disposed || identity !== businessPeopleIdentity()) return;
    writeRevision += 1;
    requestId += 1;
    pendingRequest = null;
    applyExternalPersonChange(person, { identity });
    savedDraft.value = JSON.stringify(draft);
    open.value = false;
    notify(selectedId.value ? "外部人员已更新" : "外部人员已添加");
    await load();
  } catch (cause) {
    saveError.value = toErrorMessage(cause, "保存失败，请重试");
  } finally { busy.value = false; }
}

function confirmDelete(person) {
  if (locked.value) return;
  deleteTarget.value = person;
  deleteError.value = "";
}

async function remove() {
  if (!deleteTarget.value || busy.value) return;
  busy.value = true;
  deleteError.value = "";
  const identity = businessPeopleIdentity();
  try {
    const person = deleteTarget.value;
    await deleteExternalPerson(person.id);
    if (disposed || identity !== businessPeopleIdentity()) return;
    writeRevision += 1;
    requestId += 1;
    pendingRequest = null;
    applyExternalPersonChange(person, { deleted: true, identity });
    items.value = items.value.filter((item) => item.id !== person.id);
    total.value = Math.max(0, total.value - 1);
    deleteTarget.value = null;
    if (!items.value.length && page.value > 1) page.value -= 1;
    notify("外部人员已删除，已有负责人记录保留");
    await load();
    await nextTick();
    createRef.value?.focus();
  } catch (cause) { deleteError.value = toErrorMessage(cause, "删除失败，请重试"); }
  finally { busy.value = false; }
}

function changePage(value) {
  if (locked.value || value < 1 || value > totalPages.value) return;
  page.value = value;
  load();
}
watch(search, () => {
  requestId += 1; pendingRequest = null; loading.value = false;
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => { page.value = 1; load(); }, 250);
});

function resetIdentity() {
  const identity = businessPeopleIdentity();
  if (identity === directoryIdentity) return;
  directoryIdentity = identity;
  requestId += 1; pendingRequest = null; items.value = []; total.value = 0; loadedSearch.value = null; loaded.value = false;
  search.value = ""; page.value = 1; error.value = "";
  if (active) void load();
}
onMounted(() => { window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, resetIdentity); load(); });
onActivated(() => { active = true; load(); });
function deactivate() {
  active = false;
  requestId += 1;
  pendingRequest = null;
  loading.value = false;
  clearTimeout(searchTimer);
}
onDeactivated(deactivate);
onBeforeUnmount(() => { disposed = true; deactivate(); window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, resetIdentity); });
defineExpose({ hasPendingChanges: () => dirty.value || busy.value || Boolean(deleteTarget.value), requestLeave });
</script>

<template>
  <section  class="personnel-page" data-ai-page="personnel">
    <div class="personnel-panel">
      <header class="personnel-header">
        <div><h1>人员列表</h1></div>
        <button ref="createRef" type="button" class="personnel-button primary" :disabled="locked" aria-haspopup="dialog" data-ai-action="create-external-person" @click="edit()"><Plus aria-hidden="true" />新增人员</button>
      </header>
      <div class="personnel-toolbar">
        <label class="personnel-search"><Search aria-hidden="true" /><input v-model="search" type="search" aria-label="搜索外部人员" :aria-description="loadedSearch === search.trim() && !error ? `${total} 位人员` : '数量加载中'" placeholder="搜索姓名、手机号或技术资源" :disabled="locked" /><FilterCountBadge :count="loadedSearch === search.trim() && !error ? total : null" unit="位人员" :loading="loading" :error="!!error" /></label>
        <button type="button" class="personnel-button" :disabled="loading || locked" data-ai-action="refresh-external-people" @click="load"><RotateCcw aria-hidden="true" />刷新</button>
      </div>
      <div v-if="error" class="personnel-error" role="alert">{{ error }} <button type="button" class="personnel-button" :disabled="loading" @click="load">重试</button></div>
      <div class="personnel-table-scroll" :aria-busy="loading">
        <table>
          <caption class="sr-only">外部人员列表</caption>
          <thead><tr><th scope="col">姓名</th><th scope="col">手机号</th><th scope="col">技术资源</th><th scope="col">操作</th></tr></thead>
          <tbody>
            <tr v-for="person in items" :key="person.id" :data-person-id="person.id">
              <td>{{ person.name }}</td><td>{{ person.phone }}</td><td><div class="personnel-resources" :title="person.technicalResources">{{ person.technicalResources || '—' }}</div></td>
              <td><div class="personnel-actions"><button type="button" class="personnel-icon" :aria-label="`编辑${person.name}的资料`" :disabled="locked" data-ai-action="edit-external-person" @click="edit(person)"><Pencil aria-hidden="true" /></button><button type="button" class="personnel-icon danger" :aria-label="`删除${person.name}`" :disabled="locked" data-ai-action="delete-external-person" @click="confirmDelete(person)"><Trash2 aria-hidden="true" /></button></div></td>
            </tr>
            <tr v-if="!items.length"><td colspan="4" class="personnel-empty" role="status">{{ loading ? '正在加载人员…' : error ? '暂时无法加载人员列表，请重试' : loaded ? search ? '没有匹配的人员' : '暂无外部人员，点击“新增人员”添加' : '正在准备人员列表…' }}</td></tr>
          </tbody>
        </table>
      </div>
      <footer class="personnel-pagination"><span>共 {{ total }} 人 · 每页 20 条</span><div><button type="button" class="personnel-button" :disabled="page <= 1 || loading || locked" @click="changePage(page - 1)">上一页</button><span aria-live="polite">第 {{ page }} / {{ totalPages }} 页</span><button type="button" class="personnel-button" :disabled="page >= totalPages || loading || locked" @click="changePage(page + 1)">下一页</button></div></footer>
    </div>
    <p v-if="busy" class="sr-only" role="status" aria-live="polite">正在提交外部人员资料，请稍候。</p>
    <DevManagementDetailDrawer :open="open" presentation="dialog" :z-index="170" labelled-by="personnel-detail-title" :suspended="locked" @close="close">
      <form class="personnel-drawer personnel-form-dialog" :aria-busy="busy" data-dev-management-layer-panel tabindex="-1" @submit.prevent="save">
        <header><h2 id="personnel-detail-title">{{ selectedId ? '编辑外部人员' : '新增外部人员' }}</h2><button type="button" class="personnel-icon" aria-label="关闭人员详情" :disabled="locked" @click="close"><X aria-hidden="true" /></button></header>
        <div class="personnel-form-body"><div class="personnel-form-card"><h3>人员资料</h3>
          <label for="external-person-name">姓名 <span aria-hidden="true">*</span></label><input id="external-person-name" ref="nameRef" v-model="draft.name" required maxlength="128" autocomplete="off" :disabled="busy" />
          <label for="external-person-phone">手机号 <span aria-hidden="true">*</span></label><input id="external-person-phone" v-model="draft.phone" type="tel" required maxlength="64" autocomplete="off" aria-describedby="external-person-phone-help" :disabled="busy" /><small id="external-person-phone-help">同一手机号只能关联一位未删除的外部人员。</small>
          <label for="external-person-resources">技术资源</label><textarea id="external-person-resources" v-model="draft.technicalResources" rows="7" maxlength="20000" :disabled="busy" placeholder="填写技术能力、专业领域或可提供的资源" />
        </div><p v-if="saveError" class="personnel-error" role="alert">{{ saveError }}</p></div>
        <footer><button type="button" class="personnel-button" :disabled="locked" @click="close">取消</button><button type="submit" class="personnel-button primary" :disabled="locked" data-ai-action="save-external-person">{{ busy ? '正在保存…' : '保存' }}</button></footer>
      </form>
    </DevManagementDetailDrawer>
    <UnsavedChangesDialog :open="discardOpen" @cancel="cancelDiscard" @confirm="discard" />
    <UnsavedChangesDialog :open="Boolean(deleteTarget)" title="删除外部人员" :message="`确认删除“${deleteTarget?.name || ''}”？删除后不可再选择，已有负责人和历史记录会保留。`" cancel-text="取消" confirm-text="确认删除" confirm-action="confirm-delete-external-person" :busy="busy" :error-message="deleteError" @cancel="deleteTarget = null" @confirm="remove" />
  </section>
</template>

<style scoped>
.personnel-page{display:flex;flex:1;min-height:0;padding:16px;color:#334155;font-size:13px}.personnel-panel{display:flex;flex:1;min-width:0;min-height:0;flex-direction:column;border:1px solid #e2e8f0;border-radius:8px;background:#fff;overflow:hidden}.personnel-header{display:flex;align-items:center;justify-content:space-between;gap:16px;padding:14px 16px;border-bottom:1px solid #e2e8f0}.personnel-header h1,.personnel-drawer h2{margin:0;font-size:16px;font-weight:600;color:#0f172a}.personnel-header p{margin:5px 0 0;color:#64748b;font-size:12px}.personnel-button{display:inline-flex;align-items:center;justify-content:center;gap:6px;border:1px solid #cbd5e1;border-radius:6px;padding:6px 12px;background:#fff;color:#334155;font-size:12px;line-height:20px;white-space:nowrap}.personnel-button svg,.personnel-icon svg,.personnel-search svg{width:15px;height:15px}.personnel-button:hover:not(:disabled),.personnel-icon:hover:not(:disabled){background:#eff6ff;border-color:#93c5fd;color:#2563eb}.personnel-button.primary{background:#2563eb;border-color:#2563eb;color:white}.personnel-button.primary:hover:not(:disabled){background:#1d4ed8}.personnel-button:disabled,.personnel-icon:disabled{cursor:not-allowed;opacity:.5}.personnel-button:focus-visible,.personnel-icon:focus-visible{outline:2px solid #3b82f6;outline-offset:2px}.personnel-toolbar{display:flex;gap:10px;padding:12px 16px;border-bottom:1px solid #e2e8f0}.personnel-search{display:flex;align-items:center;gap:8px;width:340px;border:1px solid #cbd5e1;border-radius:6px;padding:0 10px;color:#64748b}.personnel-search input{width:100%;border:0;padding:7px 0;outline:none;background:transparent;font-size:13px}.personnel-search:focus-within{outline:2px solid #93c5fd}.personnel-table-scroll{flex:1;min-height:0;overflow:auto}.personnel-table-scroll table{width:100%;border-collapse:separate;border-spacing:0;table-layout:fixed}.personnel-table-scroll th{position:sticky;top:0;z-index:1;background:#f1f5f9;color:#475569;text-align:left;font-size:12px;font-weight:600}.personnel-table-scroll th,.personnel-table-scroll td{padding:10px 14px;border-bottom:1px solid #e2e8f0;overflow-wrap:anywhere}.personnel-table-scroll th:nth-child(1){width:18%}.personnel-table-scroll th:nth-child(2){width:20%}.personnel-table-scroll th:last-child{width:100px}.personnel-table-scroll tbody tr:nth-child(even){background:#f8fafc}.personnel-table-scroll tbody tr:hover{background:#eff6ff}.personnel-resources{display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden;white-space:pre-wrap;line-height:1.6}.personnel-actions{display:flex;gap:6px}.personnel-icon{display:inline-flex;align-items:center;justify-content:center;width:30px;height:30px;border:1px solid transparent;border-radius:5px;background:transparent;color:#64748b}.personnel-icon.danger{color:#dc2626}.personnel-icon.danger:hover:not(:disabled){background:#fef2f2;border-color:#fecaca;color:#b91c1c}.personnel-empty{text-align:center;color:#64748b;height:160px}.personnel-pagination{display:flex;align-items:center;justify-content:space-between;gap:16px;padding:10px 16px;border-top:1px solid #e2e8f0;color:#64748b;font-size:12px}.personnel-pagination>div{display:flex;align-items:center;gap:12px}.personnel-error{display:flex;align-items:center;gap:10px;padding:10px 14px;background:#fef2f2;color:#b91c1c;font-size:13px}.personnel-drawer{display:flex;flex-direction:column;width:min(560px,var(--platform-layout-width, 100vw));height:100%;margin-left:auto;background:#f8fafc;color:#334155;font-size:13px}.personnel-drawer>header,.personnel-drawer>footer{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:14px 18px;background:white;border-bottom:1px solid #e2e8f0}.personnel-drawer>footer{justify-content:flex-end;border-top:1px solid #e2e8f0;border-bottom:0}.personnel-form-body{flex:1;min-height:0;overflow:auto;padding:16px}.personnel-form-card{display:flex;flex-direction:column;padding:16px;border:1px solid #e2e8f0;border-radius:8px;background:white}.personnel-form-card h3{margin:0 0 16px;font-size:14px;font-weight:600;color:#0f172a}.personnel-form-card label{margin-bottom:6px;font-size:12px;color:#475569}.personnel-form-card label span{color:#dc2626}.personnel-form-card input,.personnel-form-card textarea{border:1px solid #cbd5e1;border-radius:6px;padding:8px 10px;font:inherit;background:white;min-width:0;resize:vertical}.personnel-form-card input:focus,.personnel-form-card textarea:focus{outline:2px solid #93c5fd;border-color:#60a5fa}.personnel-form-card input{margin-bottom:16px}.personnel-form-card small{margin:-10px 0 18px;color:#64748b;font-size:12px}
.personnel-drawer.personnel-form-dialog {
  width: min(560px, calc(var(--platform-layout-width, 100vw) - 32px));
  height: auto;
  max-height: calc(100dvh - 48px);
  margin: 0;
  overflow: hidden;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  box-shadow: 0 22px 60px rgb(15 23 42 / 22%);
}
.personnel-form-dialog > header,
.personnel-form-dialog > footer { flex-shrink: 0; }
</style>
