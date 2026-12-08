<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { Loader2, Pencil, Plus, RefreshCw, Save, Trash2, X } from "@lucide/vue";

import { productionOrderApi } from "@/api/productionOrderApi";

const fields = [
  { key: "companyName", label: "公司名称", wide: true },
  { key: "taxNumber", label: "税号" },
  { key: "bankName", label: "开户银行" },
  { key: "bankAccount", label: "账号" },
  { key: "address", label: "地址", wide: true, multiline: true },
  { key: "phone", label: "电话" },
];
const items = ref([]);
const loading = ref(false);
const loadError = ref("");
const drawerOpen = ref(false);
const selectedItem = ref(null);
const editForm = ref(null);
const originalForm = ref(null);
const formElement = ref(null);
const saving = ref(false);
const deleting = ref(false);
const deleteConfirmOpen = ref(false);
const discardConfirmOpen = ref(false);
const discardAction = ref("cancel");
const drawerError = ref("");
let requestSeq = 0;
let suppressRowClickUntil = 0;
let dragState = null;

const isCreating = computed(() => drawerOpen.value && !selectedItem.value);
const isEditing = computed(() => Boolean(editForm.value));
const drawerTitle = computed(() => isCreating.value ? "新增我司主体" : (selectedItem.value?.companyName || "我司主体详情"));
const formChanged = computed(() => Boolean(editForm.value && originalForm.value && fields.some(({ key }) => editForm.value[key] !== originalForm.value[key])));

function text(value) { return String(value ?? "").trim() || "-"; }
function emptyForm() { return Object.fromEntries(fields.map(({ key }) => [key, ""])); }
function formFromItem(item) { return Object.fromEntries(fields.map(({ key }) => [key, String(item?.[key] || "")])); }

async function loadItems() {
  const seq = ++requestSeq;
  loading.value = true;
  loadError.value = "";
  try {
    const response = await productionOrderApi.crmCompanyEntities();
    if (seq === requestSeq) items.value = Array.isArray(response?.items) ? response.items : [];
  } catch (error) {
    if (seq === requestSeq) {
      items.value = [];
      loadError.value = error instanceof Error ? error.message : "我司主体加载失败";
    }
  } finally {
    if (seq === requestSeq) loading.value = false;
  }
}

async function openRow(row) {
  if (!row?.id || Date.now() < suppressRowClickUntil) return;
  selectedItem.value = { ...row };
  editForm.value = null;
  originalForm.value = null;
  drawerError.value = "";
  deleteConfirmOpen.value = false;
  drawerOpen.value = true;
  try {
    const response = await productionOrderApi.crmCompanyEntity(row.id);
    if (response?.item && drawerOpen.value && String(selectedItem.value?.id) === String(row.id)) selectedItem.value = response.item;
  } catch (error) {
    drawerError.value = error instanceof Error ? error.message : "我司主体详情加载失败";
  }
}

function startCreate() {
  selectedItem.value = null;
  editForm.value = emptyForm();
  originalForm.value = emptyForm();
  drawerError.value = "";
  deleteConfirmOpen.value = false;
  drawerOpen.value = true;
}
function startEdit() {
  if (!selectedItem.value) return;
  editForm.value = formFromItem(selectedItem.value);
  originalForm.value = { ...editForm.value };
  drawerError.value = "";
  deleteConfirmOpen.value = false;
}
function closeImmediately() {
  drawerOpen.value = false;
  selectedItem.value = null;
  editForm.value = null;
  originalForm.value = null;
  drawerError.value = "";
  deleteConfirmOpen.value = false;
  discardConfirmOpen.value = false;
}
function requestClose() {
  if (formChanged.value) {
    discardAction.value = "close";
    discardConfirmOpen.value = true;
  }
  else closeImmediately();
}
function cancelEdit() {
  if (formChanged.value) {
    discardAction.value = "cancel";
    discardConfirmOpen.value = true;
    return;
  }
  if (isCreating.value) closeImmediately();
  else editForm.value = null;
}
function confirmDiscard() {
  const action = discardAction.value;
  discardConfirmOpen.value = false;
  if (isCreating.value || action === "close") closeImmediately();
  else {
    editForm.value = null;
    originalForm.value = null;
  }
}

async function saveItem() {
  if (!editForm.value || saving.value || !formElement.value?.reportValidity()) return;
  saving.value = true;
  drawerError.value = "";
  try {
    const response = isCreating.value
      ? await productionOrderApi.createCrmCompanyEntity(editForm.value)
      : await productionOrderApi.updateCrmCompanyEntity(selectedItem.value.id, editForm.value);
    const saved = response?.item;
    if (!saved?.id) throw new Error("我司主体保存失败");
    const index = items.value.findIndex((item) => String(item.id) === String(saved.id));
    if (index >= 0) items.value.splice(index, 1, saved);
    else items.value.unshift(saved);
    selectedItem.value = saved;
    editForm.value = null;
    originalForm.value = null;
  } catch (error) {
    drawerError.value = error instanceof Error ? error.message : "我司主体保存失败";
  } finally {
    saving.value = false;
  }
}

async function confirmDelete() {
  if (!selectedItem.value?.id || deleting.value) return;
  deleting.value = true;
  drawerError.value = "";
  try {
    await productionOrderApi.deleteCrmCompanyEntity(selectedItem.value.id);
    items.value = items.value.filter((item) => String(item.id) !== String(selectedItem.value.id));
    closeImmediately();
  } catch (error) {
    drawerError.value = error instanceof Error ? error.message : "我司主体删除失败";
  } finally {
    deleting.value = false;
  }
}

function startDrag(event) {
  if (event.button !== 0 || event.target?.closest?.("button,input,textarea,a")) return;
  dragState = { element: event.currentTarget, startX: event.clientX, scrollLeft: event.currentTarget.scrollLeft, moved: false };
  event.currentTarget.classList.add("is-dragging");
}
function moveDrag(event) {
  if (!dragState) return;
  const delta = event.clientX - dragState.startX;
  if (Math.abs(delta) > 4) dragState.moved = true;
  if (dragState.moved) {
    event.preventDefault();
    dragState.element.scrollLeft = dragState.scrollLeft - delta * 1.15;
  }
}
function endDrag() {
  if (!dragState) return;
  if (dragState.moved) suppressRowClickUntil = Date.now() + 250;
  dragState.element.classList.remove("is-dragging");
  dragState = null;
}
function handleKeydown(event) {
  if (event.key !== "Escape") return;
  if (discardConfirmOpen.value) discardConfirmOpen.value = false;
  else if (drawerOpen.value) requestClose();
}

onMounted(() => {
  window.addEventListener("keydown", handleKeydown);
  loadItems();
});
onBeforeUnmount(() => {
  requestSeq += 1;
  window.removeEventListener("keydown", handleKeydown);
});
</script>

<template>
  <section class="entity-panel flex min-h-0 flex-1 flex-col bg-white">
    <header class="entity-toolbar shrink-0">
      <div class="entity-title"><strong>我司主体资料</strong><span>共 {{ items.length }} 个我司主体</span></div>
      <div class="entity-actions">
        <button type="button" class="entity-icon-button" title="刷新我司主体" :disabled="loading" @click="loadItems"><RefreshCw class="h-4 w-4" :class="{ 'animate-spin': loading }" /></button>
        <button type="button" class="entity-primary-button" @click="startCreate"><Plus class="h-4 w-4" />新增</button>
      </div>
    </header>

    <p v-if="loadError" class="entity-error">{{ loadError }}<button type="button" @click="loadItems">重试</button></p>
    <div class="entity-table-scroll min-h-0 flex-1" @pointerdown="startDrag" @pointermove="moveDrag" @pointerup="endDrag" @pointercancel="endDrag" @pointerleave="endDrag">
      <table class="entity-table">
        <colgroup><col class="w-company" /><col class="w-tax" /><col class="w-bank" /><col class="w-account" /><col class="w-address" /><col class="w-phone" /></colgroup>
        <thead><tr><th>公司名称</th><th>税号</th><th>开户银行</th><th>账号</th><th>地址</th><th>电话</th></tr></thead>
        <tbody>
          <tr v-if="loading && !items.length"><td colspan="6" class="entity-empty"><Loader2 class="h-5 w-5 animate-spin" />正在加载我司主体...</td></tr>
          <tr v-else-if="!items.length"><td colspan="6" class="entity-empty">暂无我司主体</td></tr>
          <tr v-for="item in items" v-else :key="item.id" class="entity-row" @click="openRow(item)">
            <td :title="item.companyName">{{ text(item.companyName) }}</td><td class="font-mono" :title="item.taxNumber">{{ text(item.taxNumber) }}</td><td :title="item.bankName">{{ text(item.bankName) }}</td><td class="font-mono">{{ text(item.bankAccount) }}</td><td :title="item.address">{{ text(item.address) }}</td><td class="text-center">{{ text(item.phone) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>

  <Teleport to="body">
    <div v-if="drawerOpen" class="entity-drawer-layer" role="dialog" aria-modal="true" aria-label="我司主体详情">
      <button type="button" class="entity-drawer-backdrop" aria-label="关闭我司主体详情" v-backdrop-dismiss="requestClose" />
      <aside class="entity-drawer">
        <header><div class="min-w-0"><span>我司主体</span><h2 :title="drawerTitle">{{ drawerTitle }}</h2></div><button type="button" class="entity-close" title="关闭" @click="requestClose"><X class="h-5 w-5" /></button></header>
        <div class="entity-drawer-body">
          <form ref="formElement" class="entity-form" @submit.prevent="saveItem">
            <label v-for="field in fields" :key="field.key"><span>{{ field.label }}</span><textarea v-if="field.multiline && isEditing" v-model.trim="editForm[field.key]" required maxlength="512" rows="3" /><input v-else-if="isEditing" v-model.trim="editForm[field.key]" required :maxlength="field.key === 'companyName' || field.key === 'bankName' ? 255 : 64" /><strong v-else>{{ text(selectedItem?.[field.key]) }}</strong></label>
          </form>
          <p v-if="drawerError" class="entity-error drawer-error">{{ drawerError }}</p>
        </div>
        <footer>
          <template v-if="isEditing"><button type="button" class="entity-primary-button" :disabled="saving" @click="saveItem"><Loader2 v-if="saving" class="h-4 w-4 animate-spin" /><Save v-else class="h-4 w-4" />{{ saving ? '保存中...' : '保存' }}</button><button type="button" class="entity-button" :disabled="saving" @click="cancelEdit">取消</button></template>
          <template v-else-if="selectedItem"><template v-if="deleteConfirmOpen"><button type="button" class="entity-danger-button" :disabled="deleting" @click="confirmDelete"><Loader2 v-if="deleting" class="h-4 w-4 animate-spin" /><Trash2 v-else class="h-4 w-4" />{{ deleting ? '删除中...' : '确认删除' }}</button><button type="button" class="entity-button" :disabled="deleting" @click="deleteConfirmOpen = false">取消删除</button></template><button v-else type="button" class="entity-danger-button is-plain" @click="deleteConfirmOpen = true"><Trash2 class="h-4 w-4" />删除</button><button type="button" class="entity-primary-button" @click="startEdit"><Pencil class="h-4 w-4" />编辑</button></template>
        </footer>
      </aside>
    </div>
    <div v-if="discardConfirmOpen" class="entity-confirm-layer" role="alertdialog" aria-modal="true" aria-label="放弃修改" v-backdrop-dismiss="() => { discardConfirmOpen = false }"><section @click.stop><header>是否放弃修改</header><p>当前内容尚未保存，放弃后本次修改不会保留。</p><footer><button type="button" class="entity-button" @click="discardConfirmOpen = false">继续编辑</button><button type="button" class="entity-danger-button" @click="confirmDiscard">确认放弃</button></footer></section></div>
  </Teleport>
</template>

<style scoped>
.entity-panel { color:#0f172a; }
.entity-toolbar { display:flex;min-height:56px;align-items:center;justify-content:space-between;gap:12px;border-bottom:1px solid #e2e8f0;padding:0 16px; }
.entity-title { display:flex;flex-direction:column;gap:3px; }.entity-title strong{font-size:16px}.entity-title span{color:#94a3b8;font-size:12px}
.entity-actions { display:flex;flex-wrap:wrap;align-items:center;justify-content:flex-end;gap:8px; }
.entity-button,.entity-icon-button,.entity-primary-button,.entity-danger-button { display:inline-flex;height:32px;align-items:center;justify-content:center;gap:6px;border:1px solid #dbe3ee;border-radius:6px;background:#fff;padding:0 12px;color:#475569;font-size:14px;font-weight:500; }
.entity-button:hover,.entity-icon-button:hover{border-color:#93c5fd;background:#eff6ff;color:#1d4ed8}.entity-icon-button{width:34px;padding:0}.entity-primary-button{border-color:#2563eb;background:#2563eb;color:#fff}.entity-primary-button:hover{background:#1d4ed8}.entity-danger-button{border-color:#dc2626;background:#dc2626;color:#fff}.entity-danger-button.is-plain{border-color:#fecaca;background:#fff;color:#dc2626}.entity-button:disabled,.entity-icon-button:disabled,.entity-primary-button:disabled,.entity-danger-button:disabled{cursor:not-allowed;opacity:.5}
.entity-error { margin:10px 16px;border:1px solid #fecaca;border-radius:6px;background:#fef2f2;padding:8px 10px;color:#b91c1c;font-size:13px; }.entity-error button{margin-left:8px;border:0;background:transparent;color:#1d4ed8;font-weight:700}
.entity-table-scroll { overflow:auto;cursor:grab;scrollbar-width:none;background:#fff; }.entity-table-scroll::-webkit-scrollbar{display:none}.entity-table-scroll.is-dragging{cursor:grabbing;user-select:none}
.entity-table { min-width:1410px;width:100%;table-layout:fixed;border-collapse:separate;border-spacing:0;font-size:14px; }.entity-table th,.entity-table td{border-right:1px solid #e2e8f0;border-bottom:1px solid #f1f5f9;padding:12px;text-align:left;vertical-align:middle;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.entity-table thead{position:sticky;top:0;z-index:10}.entity-table th{background:#f8fafc;color:#334155;font-weight:600;text-align:center}.entity-table tbody tr:nth-child(even){background:rgb(248 250 252 / .5)}.entity-row{cursor:pointer}.entity-row:hover{background:rgb(239 246 255 / .6)}
.w-company{width:240px}.w-tax{width:190px}.w-bank{width:270px}.w-account{width:180px}.w-address{width:380px}.w-phone{width:150px}.entity-empty{height:260px!important;text-align:center!important;color:#94a3b8}.entity-empty svg{display:inline-block;margin-right:7px;vertical-align:middle}
.entity-drawer-layer { position:fixed;inset:0;z-index:2147483600;display:flex;justify-content:flex-end; }.entity-drawer-backdrop{position:absolute;inset:0;border:0;background:rgb(15 23 42 / 42%)}.entity-drawer{position:relative;display:flex;height:100%;width:min(760px,100vw);flex-direction:column;background:#f8fafc;box-shadow:-18px 0 48px rgb(15 23 42 / 18%);animation:entity-drawer-in 160ms cubic-bezier(.16,1,.3,1) both}.entity-drawer>header{display:flex;min-height:66px;align-items:center;justify-content:space-between;gap:16px;border-bottom:1px solid #e2e8f0;background:#fff;padding:12px 20px}.entity-drawer>header span{color:#94a3b8;font-size:12px;font-weight:600}.entity-drawer h2{max-width:620px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:#0f172a;font-size:17px}.entity-close{display:inline-flex;height:34px;width:34px;align-items:center;justify-content:center;border:0;border-radius:7px;background:transparent;color:#64748b}.entity-close:hover{background:#f1f5f9;color:#0f172a}
.entity-drawer{width:min(640px,100vw)}
.entity-drawer-body{min-height:0;flex:1;overflow-y:auto;padding:20px}.entity-form{display:grid;gap:12px}.entity-form label{display:block;border:1px solid #e2e8f0;border-radius:8px;background:#fff;padding:12px 16px}.entity-form label>span{display:block;color:#64748b;font-size:12px;font-weight:600}.entity-form label>strong{display:block;margin-top:6px;white-space:pre-wrap;overflow-wrap:anywhere;color:#0f172a;font-size:14px;line-height:1.7}.entity-form input,.entity-form textarea{width:100%;margin-top:6px;border:1px solid #cbd5e1;border-radius:6px;background:#fff;padding:8px 10px;color:#0f172a;font-size:14px;outline:0}.entity-form input{height:36px}.entity-form textarea{resize:none}.entity-form input:focus,.entity-form textarea:focus{border-color:#3b82f6;box-shadow:0 0 0 2px rgb(59 130 246 / 13%)}.drawer-error{margin:14px 0 0}.entity-drawer>footer{display:flex;min-height:58px;align-items:center;justify-content:center;gap:8px;border-top:1px solid #e2e8f0;background:#fff;padding:10px 20px}
.entity-confirm-layer{position:fixed;inset:0;z-index:2147483646;display:flex;align-items:center;justify-content:center;background:rgb(15 23 42 / 45%);padding:16px}.entity-confirm-layer>section{width:min(380px,100%);overflow:hidden;border:1px solid #e2e8f0;border-radius:8px;background:#fff;box-shadow:0 22px 52px rgb(15 23 42 / 22%)}.entity-confirm-layer header{border-bottom:1px solid #e2e8f0;padding:16px 18px;color:#0f172a;font-size:16px;font-weight:800}.entity-confirm-layer p{margin:0;padding:18px;color:#64748b;font-size:13px;line-height:1.7}.entity-confirm-layer footer{display:flex;justify-content:flex-end;gap:8px;border-top:1px solid #e2e8f0;background:#f8fafc;padding:12px 18px}
@keyframes entity-drawer-in{from{transform:translateX(100%)}to{transform:translateX(0)}}
@media(max-width:720px){.entity-toolbar{align-items:stretch;flex-direction:column;padding-block:10px}.entity-actions{justify-content:stretch}}
</style>
