<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue';
import { Download, Plus, X } from '@lucide/vue';
import { apiGet, apiPost } from '@/api';

const props = defineProps({
  category: { type: Object, required: true },
  accountName: { type: String, default: '' },
  canManage: Boolean,
});
const emit = defineEmits(['close', 'saved', 'manage']);
const endpoint = '/api/crm/customer-map-category-preferences';
const dialog = ref(null);
const profile = ref(null);
const disabled = ref([]);
const busy = ref(true);
const saving = ref(false);
const conflicted = ref(false);
const confirmClose = ref(false);
const error = ref('');
const originalFocus = document.activeElement;
const controller = new AbortController();
const requiredIds = computed(() => new Set(profile.value?.requiredIds || []));
const groups = computed(() => [
  { id: 'required', label: '公司规定', items: props.category.children.filter(row => requiredIds.value.has(row.id)) },
  { id: 'recommended', label: '公司推荐', items: props.category.children.filter(row => !requiredIds.value.has(row.id)) },
  { id: 'custom', label: '个人自定义', items: [] },
]);
const dirty = computed(() => Boolean(profile.value && JSON.stringify(disabled.value) !== JSON.stringify(profile.value.disabledIds)));

async function load() {
  error.value = '';
  busy.value = true;
  try {
    const value = await apiGet(endpoint, null, { signal: controller.signal });
    if (!Array.isArray(value.disabledIds) || !Array.isArray(value.requiredIds)) throw new Error('分类设置尚未发布');
    const committed = [...value.disabledIds].sort();
    const next = new Set(committed);
    if (profile.value) {
      const original = new Set(profile.value.disabledIds);
      const draft = new Set(disabled.value);
      const required = new Set(value.requiredIds);
      for (const { id } of props.category.children) {
        if (required.has(id) || original.has(id) === draft.has(id)) continue;
        if (draft.has(id)) next.add(id);
        else next.delete(id);
      }
    }
    profile.value = { ...value, disabledIds: committed };
    disabled.value = [...next].sort();
    conflicted.value = false;
    emit('saved', profile.value);
  } catch (cause) {
    if (!controller.signal.aborted) error.value = cause?.status === 404 ? '分类显示设置尚未发布' : cause?.message || '分类设置加载失败';
  } finally {
    busy.value = false;
  }
}

function toggle(id, visible) {
  const next = new Set(disabled.value);
  if (visible) next.delete(id);
  else next.add(id);
  disabled.value = [...next].sort();
}

function close() {
  if (saving.value) return;
  if (dirty.value) confirmClose.value = true;
  else dialog.value.close();
}

async function save() {
  if (!dirty.value || busy.value || saving.value || conflicted.value) return;
  saving.value = true;
  error.value = '';
  try {
    const value = await apiPost(endpoint, { revision: profile.value.revision, disabledIds: disabled.value }, { signal: controller.signal });
    profile.value = value;
    disabled.value = [...value.disabledIds].sort();
    emit('saved', value);
    dialog.value?.close();
  } catch (cause) {
    if (!controller.signal.aborted) {
      conflicted.value = cause?.status === 409;
      error.value = conflicted.value ? '分类设置已更新。请读取最新设置，你的修改会保留。' : cause?.message || '分类设置保存失败';
    }
  } finally {
    saving.value = false;
  }
}

onMounted(() => { dialog.value.showModal(); void load(); });
onBeforeUnmount(() => {
  controller.abort();
  if (originalFocus?.isConnected) nextTick(() => originalFocus.focus({ preventScroll: true }));
});
</script>

<template>
  <Teleport to="body">
    <dialog ref="dialog" aria-labelledby="map-category-settings-title" class="crm-map-settings"
      @cancel.prevent="close" @keydown.esc.stop @close="emit('close')">
      <header class="flex items-center justify-between border-b border-slate-200 px-4 py-2">
        <h2 id="map-category-settings-title" class="text-[15px] font-semibold">{{ category.name }}分类设置</h2>
        <button type="button" aria-label="关闭分类设置" class="grid h-8 w-8 place-items-center rounded text-slate-500 hover:bg-slate-100" :disabled="saving" @click="close"><X :size="17" /></button>
      </header>
      <div class="overflow-auto px-3 pb-3">
        <div class="my-2 flex min-h-8 items-center gap-2 text-xs text-slate-500" role="toolbar" aria-label="分类操作">
          <span class="mr-auto">当前账号 · {{ profile?.actorName || accountName }}</span>
          <button v-if="canManage" type="button" class="text-blue-700 underline" :disabled="saving || dirty" @click="emit('manage')">分类管理</button>
          <button type="button" class="crm-map-settings-icon" aria-label="新增个人自定义分类" title="个人分类未接入客户分类接口" disabled><Plus :size="16" /></button>
          <button type="button" class="crm-map-settings-icon" aria-label="导入分类客户" title="批量导入接口暂不可用" disabled><Download :size="16" /></button>
        </div>
        <p v-if="error" role="alert" class="mb-2 rounded bg-red-50 px-3 py-2 text-xs text-red-700">
          {{ error }} <button v-if="!profile || conflicted" type="button" class="ml-2 underline" :disabled="busy || saving || confirmClose"
            @click="load">{{ conflicted ? '读取最新设置' : '重试' }}</button>
        </p>
        <fieldset v-for="group in groups" :key="group.id" :aria-label="group.label" :disabled="busy || saving || confirmClose"
          class="mt-2 min-w-0 border-t border-slate-200 pt-1.5">
          <legend class="pr-1.5 text-[13px] font-semibold text-slate-700">{{ group.label }} <span class="ml-1 text-[11px] font-normal text-slate-500">{{ group.items.length }}</span></legend>
          <div v-if="group.items.length" class="grid grid-cols-2 gap-x-4">
            <label v-for="row in group.items" :key="row.id" class="flex min-h-[35px] min-w-0 items-center gap-1.5 border-b border-slate-100 px-px py-1 text-[13px]"
              :class="group.id === 'required' ? 'text-slate-500' : 'cursor-pointer hover:bg-slate-50'">
              <input type="checkbox" class="h-[15px] w-[15px] shrink-0 accent-blue-600 disabled:grayscale" :aria-label="row.name" :checked="!disabled.includes(row.id)"
                :disabled="!profile || group.id === 'required'" @change="toggle(row.id, $event.target.checked)" />
              <span class="min-w-0 flex-1 break-words" :title="row.name">{{ row.name }}</span>
              <small class="shrink-0 text-[11px] text-slate-500">{{ group.id === 'required' ? '固定显示' : disabled.includes(row.id) ? '已关闭' : '已开启' }}</small>
            </label>
          </div>
          <p v-else class="px-1.5 py-1 text-xs text-slate-400">暂无分类</p>
        </fieldset>
      </div>
      <footer v-if="confirmClose" class="flex items-center gap-2 border-t border-slate-200 px-4 py-2 text-xs" role="alert">
        <span class="mr-auto">显示设置尚未保存。</span>
        <button type="button" class="rounded border border-slate-200 px-2 py-1" @click="confirmClose = false">继续编辑</button>
        <button type="button" class="rounded bg-red-600 px-2 py-1 text-white" @click="dialog.close()">放弃修改</button>
      </footer>
      <footer v-else class="flex justify-end gap-2 border-t border-slate-200 px-4 py-2 text-xs">
        <button type="button" class="rounded border border-slate-200 px-3 py-1.5" :disabled="saving" @click="close">关闭</button>
        <button type="button" class="rounded bg-blue-600 px-3 py-1.5 text-white disabled:opacity-50" :disabled="!dirty || busy || saving || conflicted" @click="save">{{ saving ? '保存中' : '保存' }}</button>
      </footer>
    </dialog>
  </Teleport>
</template>

<style scoped>
.crm-map-settings { position:fixed; inset:0; width:min(640px, calc(100vw - 24px)); max-height:calc(100dvh - 24px); margin:auto; overflow:auto; padding:0; border:1px solid #cbd5e1; border-radius:8px; background:white; color:#283441; box-shadow:0 12px 36px #0f172a26; }
.crm-map-settings::backdrop { background:#0f172a40; }
.crm-map-settings-icon { display:grid; place-items:center; width:28px; height:28px; border:1px solid #e2e8f0; border-radius:4px; }
.crm-map-settings-icon:disabled { color:#94a3b8; }
</style>
