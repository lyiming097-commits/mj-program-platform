<script setup>
import CommerceIntegrationSettings from './CommerceIntegrationSettings.vue';
import { ref } from 'vue';
import { ShieldAlert } from '@lucide/vue';
import AdminPermissionSettings from '../AdminPermissionSettings.vue';
import ProcurementPermissionChoices from './ProcurementPermissionChoices.vue';
import LedgerMaintenanceWorkspace from '../../workspaces/LedgerMaintenanceWorkspace.vue';
import { PROCUREMENT_PERMISSION_OPTIONS } from '../../domain/permission-options.js';
import '../../styles/procurement-settings-management.css';

const props = defineProps({ mode: String, embedded: Boolean, canManageApp: Boolean, suspended: Boolean, requestLeave: Function });
const emit = defineEmits(['dirty-change', 'busy-change', 'confirm-open-change', 'permissions-saved', 'ledgers-updated']);
const ledger = ref(null);
const commerce = ref(null);
const permissionEditor = ref(null);
const permissionRole = ref('admin');
const permissionGeneration = ref(0);
const focusPermissionChoice = ref(false);

function chooseRole(id) {
  if (id === permissionRole.value) return;
  props.requestLeave(() => { permissionRole.value = id; focusPermissionChoice.value = true; });
}
function discard() {
  if (props.mode === 'commerceIntegration') commerce.value?.discard();
  else if (props.mode === 'ledgerMaintenance') ledger.value?.discard();
  else if (props.embedded) permissionEditor.value?.discard();
  else permissionGeneration.value += 1;
}
defineExpose({ discard });
</script>

<template>
  <CommerceIntegrationSettings v-if="mode === 'commerceIntegration'" ref="commerce" :can-manage-app="canManageApp" :suspended="suspended" @dirty-change="emit('dirty-change', $event)" @busy-change="emit('busy-change', $event)" />
  <LedgerMaintenanceWorkspace
    v-else-if="mode === 'ledgerMaintenance'" ref="ledger"
    :embedded="embedded" :can-manage-app="canManageApp" :suspended="suspended" :request-leave="requestLeave"
    @dirty-change="emit('dirty-change', $event)" @busy-change="emit('busy-change', $event)" @ledgers-updated="emit('ledgers-updated')"
  />
  <section v-else class="procurement-settings-layout" :class="{ 'procurement-settings-permissions-embedded': embedded }">
    <header class="procurement-page-header"><div><p v-if="!embedded" class="procurement-page-kicker">设置</p><h1 class="procurement-settings-current-title">应用权限设置</h1><p>{{ embedded ? '配置应用管理员、采购主管和采购人员三级权限。' : '应用管理员拥有全部权限；采购主管可办理业务和审批；采购人员可办理普通业务。' }}</p></div></header>
    <section v-if="!canManageApp" class="procurement-panel procurement-denied-panel"><ShieldAlert class="h-6 w-6 text-amber-600"/><div><h2>暂无管理员权限</h2><p>请联系应用管理员为当前账号分配权限。</p></div></section>
    <template v-else>
      <nav v-if="!embedded" class="flex flex-wrap gap-2" aria-label="权限类型"><button v-for="{ id, label } in PROCUREMENT_PERMISSION_OPTIONS" :key="id" type="button" class="procurement-button procurement-button-secondary" :aria-pressed="permissionRole === id" @click="chooseRole(id)">{{ label }}</button></nav>
      <AdminPermissionSettings
        :key="embedded ? 'desktop-permissions' : `${permissionRole}:${permissionGeneration}`" ref="permissionEditor"
        :business-role="permissionRole === 'admin' ? undefined : permissionRole"
        :show-all-role-summaries="embedded"
        class="procurement-permission-panel" :class="{ 'permission-workbench-role-choices': embedded }"
        @dirty-change="emit('dirty-change', $event)" @busy-change="emit('busy-change', $event)"
        @confirm-open-change="emit('confirm-open-change', $event)" @saved="emit('permissions-saved')"
      >
        <template v-if="embedded" #permission-choices="{ summaries, disabled }">
          <ProcurementPermissionChoices :selected="permissionRole" :summaries="summaries" :disabled="disabled" :focus-selected="focusPermissionChoice" @select="chooseRole" />
        </template>
      </AdminPermissionSettings>
    </template>
  </section>
</template>
