<script setup>
import { shallowRef } from "vue";
import { Building2, FileCog, FolderKanban, ListChecks, Send, ShieldAlert, UserCog } from "lucide-vue-next";

import SettingsAdminRoles from "@/components/expense/settings/SettingsAdminRoles.vue";
import SettingsExpenseInfo from "@/components/expense/settings/SettingsExpenseInfo.vue";
import SettingsInvoiceRules from "@/components/expense/settings/SettingsInvoiceRules.vue";
import SettingsWorkflow from "@/components/expense/settings/SettingsWorkflow.vue";
import SettingsDepartments from "@/components/expense/settings/SettingsDepartments.vue";
import SettingsProjects from "@/components/expense/settings/SettingsProjects.vue";
import ExpenseConfirmDialog from "@/components/expense/ExpenseConfirmDialog.vue";
import { useExpenseLeaveGuard } from "@/composables/useExpenseLeaveGuard";
import { useExpenseSettingsState } from "@/composables/useExpenseSettingsState";

defineProps({
  canManage: { type: Boolean, default: false },
});

const emit = defineEmits(["notify", "dirty-change", "busy-change"]);
const initialSection = new URLSearchParams(window.location.search).get("settingsTab");
const activeSection = shallowRef(["invoices", "info", "workflow", ...(window.matchMedia("(min-width: 768px)").matches ? ["departments", "projects"] : [])].includes(initialSection) ? initialSection : "roles");
const dirty = shallowRef(false);
const busy = shallowRef(false);
useExpenseSettingsState(emit, dirty, busy);
const { confirmOpen, requestLeave, cancelLeave, discardLeave } = useExpenseLeaveGuard(dirty, busy,
  () => emit("notify", "配置正在保存，请完成后再切换。", "warning"));
function changeSection(id) {
  if (id === activeSection.value) return;
  requestLeave(() => {
    dirty.value = false; activeSection.value = id;
    const url = new URL(window.location.href); url.searchParams.set("settingsTab", id);
    window.history.replaceState(window.history.state, "", url);
  });
}

const sections = [
  { id: "roles", label: "管理员权限", icon: UserCog },
  { id: "invoices", label: "抬头类型", icon: FileCog },
  { id: "info", label: "科目类型", icon: ListChecks },
  { id: "workflow", label: "审批流程", icon: Send },
  { id: "departments", label: "部门管理", icon: Building2 },
  { id: "projects", label: "项目设置", icon: FolderKanban },
];
</script>

<template>
  <div class="expense-page flex min-h-0 flex-1 flex-col">
    <section v-if="!canManage" class="expense-panel flex min-h-[420px] flex-col items-center justify-center px-6 text-center">
      <span class="flex h-12 w-12 items-center justify-center rounded-lg bg-amber-50 text-amber-600"><ShieldAlert class="h-5 w-5" /></span>
      <h1 class="mt-4 text-base font-bold text-slate-900">暂无设置权限</h1>
      <p class="mt-1 text-sm text-slate-500">审批设置仅对报销管理员和系统管理员开放。</p>
    </section>

    <template v-else>
      <nav class="expense-panel flex shrink-0 flex-wrap items-center gap-2 px-3 py-2" aria-label="审批设置" role="tablist">
        <button v-for="section in sections" :id="`expense-settings-tab-${section.id}`" :key="section.id" type="button" role="tab" class="expense-tab" :class="[activeSection === section.id ? 'expense-tab-active' : '', ['departments', 'projects'].includes(section.id) ? 'hidden! md:inline-flex!' : '']" :aria-selected="activeSection === section.id" :aria-controls="`expense-settings-panel-${section.id}`" :disabled="busy" @click="changeSection(section.id)">
          <component :is="section.icon" class="h-4 w-4 shrink-0" />{{ section.label }}
        </button>
      </nav>
      <section :id="`expense-settings-panel-${activeSection}`" class="mt-3 min-h-0 flex-1 overflow-y-auto" role="tabpanel" :aria-labelledby="`expense-settings-tab-${activeSection}`">
        <SettingsAdminRoles v-if="activeSection === 'roles'" @dirty-change="dirty = $event" @busy-change="busy = $event" @saved="emit('notify', $event)" @error="emit('notify', $event, 'warning')" />
        <SettingsInvoiceRules v-else-if="activeSection === 'invoices'" @dirty-change="dirty = $event" @busy-change="busy = $event" @saved="emit('notify', $event)" @error="emit('notify', $event, 'warning')" />
        <SettingsExpenseInfo v-else-if="activeSection === 'info'" @dirty-change="dirty = $event" @busy-change="busy = $event" @saved="emit('notify', $event)" @error="emit('notify', $event, 'warning')" />
        <SettingsDepartments v-else-if="activeSection === 'departments'" @dirty-change="dirty = $event" @busy-change="busy = $event" @saved="emit('notify', $event)" @error="emit('notify', $event, 'warning')" />
        <SettingsProjects v-else-if="activeSection === 'projects'" @dirty-change="dirty = $event" @busy-change="busy = $event" @saved="emit('notify', $event)" @error="emit('notify', $event, 'warning')" />
        <SettingsWorkflow v-else @dirty-change="dirty = $event" @busy-change="busy = $event" @saved="emit('notify', $event)" @error="emit('notify', $event, 'warning')" />
      </section>
    </template>
    <ExpenseConfirmDialog :open="confirmOpen" @cancel="cancelLeave" @confirm="discardLeave" />
  </div>
</template>
