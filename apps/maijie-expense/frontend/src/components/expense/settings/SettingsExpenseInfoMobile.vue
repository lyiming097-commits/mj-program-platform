<script setup>
import { computed, reactive, shallowRef } from "vue";
import { Pencil, Plus, Trash2, X } from "lucide-vue-next";

import ExpenseSelect from "@/components/expense/ExpenseSelect.vue";
import { apiGet, apiPut } from "@/api";
import { effectiveExpenseCategories } from "@/utils/expenseCategories";
import { EXPENSE_CATEGORY_DEFINITIONS, expenseCategoryDocumentType } from "@/data/expenseSeed";
import { useExpenseConfiguration } from "@/composables/useExpenseConfiguration";
import ExpenseConfirmDialog from "@/components/expense/ExpenseConfirmDialog.vue";
import { useExpenseLeaveGuard } from "@/composables/useExpenseLeaveGuard";
import { useExpenseSettingsState } from "@/composables/useExpenseSettingsState";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";

const emit = defineEmits(["saved", "error", "dirty-change", "busy-change"]);
const catalogSupported = shallowRef(false);
const { data: categories, dirty: dataDirty, loading, saving, loaded, error, load, save: persistCategories } = useExpenseConfiguration("expense-categories", EXPENSE_CATEGORY_DEFINITIONS, {
  get: async path => { const response = await apiGet(path); catalogSupported.value = response.expenseCategoryCatalogVersion >= 1; return { ...response, data: effectiveExpenseCategories(response.data, response) }; },
  put: (path, body) => { if (!catalogSupported.value) throw new Error("新费用类型正在预览，配套后端发布后可保存"); return apiPut(path, body); },
});
const visibleCategories = computed(() => categories.value.filter(item => !item.legacyOnly));
const editorOpen = shallowRef(false);
const deleteTarget = shallowRef(null);
const draft = reactive({ id: "", name: "", code: "", group: "其他类型", catalogVersion: 1, description: "", requiresInvoice: true, documentType: "普通报销单", enabled: true });
const invoiceRequirementOptions = [
  { value: true, label: "需要发票" },
  { value: false, label: "无需发票" },
];
const documentTypeOptions = ["普通报销单", "专用报销单"];

const editorSnapshot = shallowRef("");
const editorDirty = computed(() => editorOpen.value && JSON.stringify(draft) !== editorSnapshot.value);
const dirty = computed(() => dataDirty.value || editorDirty.value);
const busy = computed(() => loading.value || saving.value);
useExpenseSettingsState(emit, dirty, busy);
const { confirmOpen, requestLeave, cancelLeave, discardLeave } = useExpenseLeaveGuard(editorDirty, busy);
function closeEditor() { requestLeave(() => { editorOpen.value = false; }); }
function closeDelete() { if (!busy.value) deleteTarget.value = null; }

function openEditor(item = null) {
  if (busy.value || !loaded.value) return;
  const value = item
    ? { ...item, documentType: expenseCategoryDocumentType(item) }
    : { id: "", name: "", code: "", group: "其他类型", catalogVersion: 1, description: "", requiresInvoice: true, documentType: "普通报销单", enabled: true };
  Object.assign(draft, value);
  editorSnapshot.value = JSON.stringify(draft);
  editorOpen.value = true;
}

async function persistAndEmit(message) {
  if (busy.value || !loaded.value) return;
  if (!catalogSupported.value) { emit("error", "新费用类型正在预览，配套后端发布后可保存"); return; }
  try {
    await persistCategories();
    emit("saved", message);
  } catch (error) {
    emit("error", error instanceof Error ? error.message : "费用分类保存失败");
  }
}

async function saveCategory() {
  if (busy.value || !loaded.value) return;
  if (!draft.name.trim() || !draft.code.trim()) return;
  if (draft.id) categories.value = categories.value.map((item) => item.id === draft.id ? { ...draft } : item);
  else {
    const item = { ...draft, id: `category-${Date.now()}` };
    draft.id = item.id;
    categories.value.push(item);
  }
  editorOpen.value = false;
  await persistAndEmit("费用分类已保存");
}

async function confirmDelete() {
  if (busy.value || !loaded.value) return;
  const id = deleteTarget.value?.id;
  categories.value = categories.value.filter((item) => item.id !== id);
  deleteTarget.value = null;
  await persistAndEmit("费用分类已删除");
}
</script>

<template>
  <div class="min-h-[560px] bg-white">
    <p v-if="loading" class="p-5 text-sm text-slate-500" role="status">正在加载配置…</p>
    <p v-if="error" class="p-5 text-sm text-rose-700" role="alert">{{ error }}</p>
    <p v-if="loaded && !catalogSupported" class="border-b border-amber-100 bg-amber-50 px-5 py-3 text-xs text-amber-800" role="status">新费用类型正在预览，配套后端发布后可保存设置。</p>
    <button v-if="!loading && !loaded" type="button" class="expense-button-secondary m-5" @click="load">重新加载配置</button>
    <button v-if="dataDirty && !editorOpen" type="button" class="expense-button-primary m-5" :disabled="busy || !loaded" @click="persistAndEmit('配置已保存')">{{ saving ? '保存中…' : '重试保存' }}</button>
    <section class="min-w-0" :inert="busy || !loaded">
      <header class="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-5 py-4">
        <div><h2 class="text-lg font-bold text-slate-950">费用分类</h2><p class="mt-1 text-xs text-slate-400">维护报销填写时可选择的费用类型及票据要求</p></div>
        <div class="flex items-center gap-3"><span class="rounded-md bg-blue-50 px-2.5 py-1 text-xs font-semibold text-blue-700">{{ visibleCategories.length }} 项</span><button type="button" class="expense-button-primary h-8 min-h-8 px-3 text-xs" @click="openEditor()"><Plus class="h-3.5 w-3.5" />添加分类</button></div>
      </header>
      <div class="divide-y divide-slate-100">
        <article v-for="item in visibleCategories" :key="item.id" class="flex flex-wrap items-center gap-3 px-5 py-4 hover:bg-slate-50">
          <div class="min-w-[280px] flex-1"><strong class="block text-sm text-slate-900">{{ item.name }}</strong><small class="mt-1 block text-xs text-slate-400">{{ item.group }} · {{ item.code }}<template v-if="item.description"> · {{ item.description }}</template></small></div>
          <span class="rounded-md px-2 py-1 text-xs font-semibold" :class="item.requiresInvoice ? 'bg-blue-50 text-blue-700' : 'bg-slate-100 text-slate-500'">{{ item.requiresInvoice ? "需要发票" : "无需发票" }}</span>
          <span class="rounded-md bg-slate-100 px-2 py-1 text-xs font-semibold text-slate-600">{{ expenseCategoryDocumentType(item) }}</span>
          <label class="inline-flex cursor-pointer items-center gap-2 text-xs text-slate-500"><span class="expense-switch" :class="item.enabled ? 'expense-switch-on' : ''"><input v-model="item.enabled" class="sr-only" type="checkbox" @change="persistAndEmit(`${item.name}${item.enabled ? '已启用' : '已停用'}`)" /><i /></span>{{ item.enabled ? "启" : "停" }}</label>
          <button type="button" class="expense-button-secondary h-8 min-h-8 px-3 text-xs" @click="openEditor(item)"><Pencil class="h-3.5 w-3.5" />编辑</button><button type="button" class="expense-button-secondary h-8 min-h-8 px-3 text-xs text-rose-600" @click="deleteTarget = item"><Trash2 class="h-3.5 w-3.5" />删除</button>
        </article>
        <div v-if="!categories.length" class="flex min-h-56 flex-col items-center justify-center px-5 text-center"><h3 class="text-sm font-semibold text-slate-700">还没有费用分类</h3><p class="mt-1 text-xs text-slate-400">添加后，报销人可以在费用明细中选择对应类型。</p><button type="button" class="expense-button-primary mt-4" @click="openEditor()"><Plus class="h-4 w-4" />添加分类</button></div>
      </div>
    </section>

    <Teleport to="body">
      <div v-if="editorOpen" class="fixed inset-0 z-[190] flex items-center justify-center bg-slate-950/35 p-4" v-backdrop-dismiss="closeEditor">
        <section class="w-full max-w-xl rounded-xl bg-white p-5 shadow-xl" role="dialog" :inert="saving" aria-modal="true" aria-label="费用分类编辑" @keydown.esc.stop="closeEditor" @click.stop>
          <header class="flex items-center justify-between"><h2 class="text-base font-bold text-slate-900">{{ draft.id ? "编辑分类" : "添加分类" }}</h2><button type="button" class="expense-icon-button" aria-label="关闭" @click="closeEditor"><X class="h-4 w-4" /></button></header>
          <div class="mt-4 grid gap-4 sm:grid-cols-2">
            <label class="expense-field"><span>分类名称</span><input v-model.trim="draft.name" class="expense-input" /></label>
            <label class="expense-field"><span>分类编码</span><input v-model.trim="draft.code" class="expense-input" /></label>
            <label class="expense-field sm:col-span-2"><span>使用说明</span><textarea v-model.trim="draft.description" class="expense-input min-h-[88px] resize-none py-2" /></label>
            <label class="expense-field"><span>发票要求</span><ExpenseSelect v-model="draft.requiresInvoice" :options="invoiceRequirementOptions" aria-label="发票要求" /></label>
            <label class="expense-field"><span>单据归类</span><ExpenseSelect v-model="draft.documentType" :options="documentTypeOptions" aria-label="单据归类" /></label>
          </div>
          <footer class="mt-5 flex justify-end gap-2"><button type="button" class="expense-button-secondary" @click="closeEditor">取消</button><button type="button" class="expense-button-primary" :disabled="!draft.name || !draft.code" @click="saveCategory">保存</button></footer>
        </section>
      </div>
    </Teleport>
    <Teleport to="body"><div v-if="deleteTarget" class="fixed inset-0 z-[195] flex items-center justify-center bg-slate-950/35 p-4" v-backdrop-dismiss="closeDelete"><section class="w-full max-w-sm rounded-xl bg-white p-5 shadow-xl" role="dialog" :inert="saving" aria-modal="true" aria-label="删除费用分类" @click.stop><h2 class="text-base font-bold text-slate-900">删除该费用分类？</h2><p class="mt-2 text-sm text-slate-500">{{ deleteTarget.name }}</p><footer class="mt-5 flex justify-end gap-2"><button type="button" class="expense-button-secondary" @click="closeDelete">取消</button><button type="button" class="expense-button-warning" @click="confirmDelete">确认删除</button></footer></section></div></Teleport>
    <ExpenseConfirmDialog :open="confirmOpen" @cancel="cancelLeave" @confirm="discardLeave" />
  </div>
</template>
