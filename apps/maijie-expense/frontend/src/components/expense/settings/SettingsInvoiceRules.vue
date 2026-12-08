<script setup>
import { computed, reactive, shallowRef } from "vue";
import { Building2, Pencil, Plus, Trash2, X } from "lucide-vue-next";

import { INVOICE_TITLES } from "@/data/expenseSeed";
import { useExpenseConfiguration } from "@/composables/useExpenseConfiguration";
import ExpenseConfirmDialog from "@/components/expense/ExpenseConfirmDialog.vue";
import { useExpenseLeaveGuard } from "@/composables/useExpenseLeaveGuard";
import { useExpenseSettingsState } from "@/composables/useExpenseSettingsState";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";

const emit = defineEmits(["saved", "error", "dirty-change", "busy-change"]);
const { data: titles, dirty: dataDirty, loading, saving, loaded, error, load, save: persistTitles } = useExpenseConfiguration("invoice-titles", INVOICE_TITLES);
const editOpen = shallowRef(false);
const deleteTarget = shallowRef(null);
const draft = reactive({ id: "", name: "", taxNumber: "", phone: "", bank: "", accountSuffix: "", enabled: true });

const editorSnapshot = shallowRef("");
const editorDirty = computed(() => editOpen.value && JSON.stringify(draft) !== editorSnapshot.value);
const dirty = computed(() => dataDirty.value || editorDirty.value);
const busy = computed(() => loading.value || saving.value);
useExpenseSettingsState(emit, dirty, busy);
const { confirmOpen, requestLeave, cancelLeave, discardLeave } = useExpenseLeaveGuard(editorDirty, busy);
function closeEditor() { requestLeave(() => { editOpen.value = false; }); }
function closeDelete() { if (!busy.value) deleteTarget.value = null; }

function openEditor(item = null) {
  if (busy.value || !loaded.value) return;
  Object.assign(draft, item || { id: "", name: "", taxNumber: "", phone: "", bank: "", accountSuffix: "", enabled: true });
  editorSnapshot.value = JSON.stringify(draft);
  editOpen.value = true;
}

async function persistAndEmit(message) {
  if (busy.value || !loaded.value) return;
  try {
    await persistTitles();
    emit("saved", message);
  } catch (error) {
    emit("error", error instanceof Error ? error.message : "发票抬头保存失败");
  }
}

async function saveTitle() {
  if (busy.value || !loaded.value) return;
  if (!draft.name.trim() || !draft.taxNumber.trim()) return;
  if (draft.id) {
    titles.value = titles.value.map((item) => item.id === draft.id ? { ...draft } : item);
  } else {
    const item = { ...draft, id: `invoice-title-${Date.now()}` };
    draft.id = item.id;
    titles.value.push(item);
  }
  editOpen.value = false;
  await persistAndEmit("发票抬头已保存");
}

async function confirmDelete() {
  if (busy.value || !loaded.value) return;
  const id = deleteTarget.value?.id;
  titles.value = titles.value.filter((item) => item.id !== id);
  deleteTarget.value = null;
  await persistAndEmit("发票抬头已删除");
}
</script>

<template>
  <div class="min-h-[560px] bg-white">
    <p v-if="loading" class="p-5 text-sm text-slate-500" role="status">正在加载配置…</p>
    <p v-if="error" class="p-5 text-sm text-rose-700" role="alert">{{ error }}</p>
    <button v-if="!loading && !loaded" type="button" class="expense-button-secondary m-5" @click="load">重新加载配置</button>
    <button v-if="dataDirty && !editOpen" type="button" class="expense-button-primary m-5" :disabled="busy || !loaded" @click="persistAndEmit('配置已保存')">{{ saving ? '保存中…' : '重试保存' }}</button>
    <section class="min-w-0" :inert="busy || !loaded">
      <header class="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-5 py-4">
        <div><h2 class="text-lg font-bold text-slate-950">发票抬头</h2><p class="mt-1 text-xs text-slate-400">维护报销人可选择的开票主体资料</p></div>
        <div class="flex items-center gap-3"><span class="rounded-md bg-blue-50 px-2.5 py-1 text-xs font-semibold text-blue-700">{{ titles.length }} 项</span><button type="button" class="expense-button-primary h-8 min-h-8 px-3 text-xs" @click="openEditor()"><Plus class="h-3.5 w-3.5" />添加抬头</button></div>
      </header>
      <div class="flex flex-wrap gap-x-6 gap-y-1 border-b border-slate-200 bg-slate-50 px-5 py-3 text-xs text-slate-500"><strong class="text-slate-700">抬头要求</strong><span>报销票据的购买方信息需与所选主体一致</span><span>停用后仍保留历史单据中的主体信息</span></div>
      <div class="divide-y divide-slate-100">
        <article v-for="item in titles" :key="item.id" class="flex flex-wrap items-center gap-3 px-5 py-4 hover:bg-slate-50">
          <span class="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-blue-50 text-blue-600"><Building2 class="h-5 w-5" /></span>
          <div class="min-w-[260px] flex-1"><strong class="block text-sm text-slate-900">{{ item.name }}</strong><small class="mt-1 block text-xs text-slate-400">{{ item.taxNumber }} · {{ item.phone }}</small><small class="mt-1 block text-xs text-slate-400">{{ item.bank }} · {{ item.accountSuffix }}</small></div>
          <label class="inline-flex cursor-pointer items-center gap-2 text-xs text-slate-500"><span class="expense-switch" :class="item.enabled ? 'expense-switch-on' : ''"><input v-model="item.enabled" class="sr-only" type="checkbox" @change="persistAndEmit(`${item.name}${item.enabled ? '已启用' : '已停用'}`)" /><i /></span>{{ item.enabled ? "启" : "停" }}</label>
          <button type="button" class="expense-button-secondary h-8 min-h-8 px-3 text-xs" @click="openEditor(item)"><Pencil class="h-3.5 w-3.5" />编辑</button>
          <button type="button" class="expense-button-secondary h-8 min-h-8 px-3 text-xs text-rose-600" @click="deleteTarget = item"><Trash2 class="h-3.5 w-3.5" />删除</button>
        </article>
        <div v-if="!titles.length" class="flex min-h-56 flex-col items-center justify-center px-5 text-center"><Building2 class="h-8 w-8 text-slate-300" /><h3 class="mt-3 text-sm font-semibold text-slate-700">还没有发票抬头</h3><p class="mt-1 text-xs text-slate-400">添加后，报销人可以在申请信息中选择对应开票主体。</p><button type="button" class="expense-button-primary mt-4" @click="openEditor()"><Plus class="h-4 w-4" />添加抬头</button></div>
      </div>
    </section>

    <Teleport to="body"><div v-if="editOpen" class="fixed inset-0 z-[190] flex items-center justify-center bg-slate-950/35 p-4" v-backdrop-dismiss="closeEditor"><section class="w-full max-w-xl rounded-xl bg-white p-5 shadow-xl" role="dialog" :inert="saving" aria-modal="true" aria-label="发票抬头编辑" @keydown.esc.stop="closeEditor" @click.stop><header class="flex items-center justify-between"><h2 class="text-base font-bold text-slate-900">{{ draft.id ? "编辑抬头" : "添加抬头" }}</h2><button type="button" class="expense-icon-button" aria-label="关闭" @click="closeEditor"><X class="h-4 w-4" /></button></header><div class="mt-4 grid gap-4 sm:grid-cols-2"><label class="expense-field sm:col-span-2"><span>企业抬头</span><input v-model.trim="draft.name" class="expense-input" /></label><label class="expense-field"><span>纳税人识别号</span><input v-model.trim="draft.taxNumber" class="expense-input" /></label><label class="expense-field"><span>联系电话</span><input v-model.trim="draft.phone" class="expense-input" /></label><label class="expense-field"><span>开户银行</span><input v-model.trim="draft.bank" class="expense-input" /></label><label class="expense-field"><span>账号后四位</span><input v-model.trim="draft.accountSuffix" class="expense-input" maxlength="4" /></label></div><footer class="mt-5 flex justify-end gap-2"><button type="button" class="expense-button-secondary" @click="closeEditor">取消</button><button type="button" class="expense-button-primary" :disabled="!draft.name || !draft.taxNumber" @click="saveTitle">保存</button></footer></section></div></Teleport>
    <Teleport to="body"><div v-if="deleteTarget" class="fixed inset-0 z-[195] flex items-center justify-center bg-slate-950/35 p-4" v-backdrop-dismiss="closeDelete"><section class="w-full max-w-sm rounded-xl bg-white p-5 shadow-xl" role="dialog" :inert="saving" aria-modal="true" aria-label="删除发票抬头" @click.stop><h2 class="text-base font-bold text-slate-900">删除该发票抬头？</h2><p class="mt-2 text-sm text-slate-500">{{ deleteTarget.name }}</p><footer class="mt-5 flex justify-end gap-2"><button type="button" class="expense-button-secondary" @click="closeDelete">取消</button><button type="button" class="expense-button-warning" @click="confirmDelete">确认删除</button></footer></section></div></Teleport>
    <ExpenseConfirmDialog :open="confirmOpen" @cancel="cancelLeave" @confirm="discardLeave" />
  </div>
</template>
