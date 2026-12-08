<script setup>
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';

import { Download, RefreshCw, Save } from '@lucide/vue';

defineProps({ title: { type: String, required: true }, management: Boolean, canEdit: Boolean, loading: Boolean, saving: Boolean, dirty: Boolean, ready: Boolean, saveError: String });
const emit = defineEmits(['refresh', 'export', 'save']);
</script>

<template>
  <header class="procurement-settings-content-toolbar" :class="{ 'is-management': management }">
    <div class="procurement-settings-toolbar-heading">
      <h1>采购设置</h1>
      <strong class="procurement-settings-current-title">{{ title }}</strong>
      <template v-if="!management">
        <span class="procurement-settings-scope-note">公共配置，对所有账套统一生效</span>
        <span class="procurement-settings-save-state" :class="{ 'is-dirty': dirty, 'is-error': saveError }" role="status">{{ saving ? '保存中…' : saveError ? '保存失败' : loading ? '加载中…' : !ready ? '未加载' : dirty ? '有未保存修改' : '已保存' }}</span>
        <span v-if="ready && !canEdit" class="procurement-settings-permission">只读</span>
      </template>
    </div>
    <div v-if="!management" class="procurement-settings-actions procurement-settings-desktop-actions">
      <ProcurementDisabledHint :disabled="loading || saving" :reason="(loading) ? ('正在加载数据，请稍候再试。') : (saving) ? ('正在保存，请稍候再操作。') : ''"><button type="button" class="procurement-button procurement-button-secondary" :disabled="loading || saving" @click="emit('refresh')"><RefreshCw :size="16"/>刷新</button></ProcurementDisabledHint>
      <ProcurementDisabledHint :disabled="!ready || loading || saving" :reason="(!ready) ? ('设置尚未加载完成，请先刷新并等待加载完成。') : (loading) ? ('正在加载数据，请稍候再试。') : (saving) ? ('正在保存，请稍候再操作。') : ''"><button type="button" class="procurement-button procurement-button-secondary" :disabled="!ready || loading || saving" @click="emit('export')"><Download :size="16"/>导出</button></ProcurementDisabledHint>
      <ProcurementDisabledHint :disabled="!ready || !dirty || !canEdit || saving || loading" :reason="(!ready) ? ('设置尚未加载完成，请先刷新并等待加载完成。') : (!dirty) ? ('设置没有修改，无需保存。') : (!canEdit) ? ('当前账号没有修改采购设置的权限，需要应用管理员权限。') : (saving) ? ('正在保存，请稍候再操作。') : (loading) ? ('正在加载数据，请稍候再试。') : ''"><button type="button" class="procurement-button procurement-button-primary" :disabled="!ready || !dirty || !canEdit || saving || loading" :aria-busy="saving" data-validation-submit @click="emit('save')"><Save :size="16"/>{{ saving ? '保存中…' : '保存设置' }}</button></ProcurementDisabledHint>
    </div>
  </header>
  <p v-if="!management && saveError" class="procurement-settings-save-error" role="alert">{{ saveError }}</p>
</template>
