<script setup>
import { useListRangeSelection } from '../composables/useListRangeSelection.js';

import { settingsRules, settingsTabForField } from '../validation/settings-rules.js';
import ProcurementDisabledHint from '../components/procurement/ProcurementDisabledHint.vue';

import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { Plus, UserRound } from "@lucide/vue";
import { useProcurementBusiness } from '../composables/procurement-business.js';
import { useProcurementToast } from '../composables/useProcurementToast.js';
import ProcurementLoadingState from '../components/common/ProcurementLoadingState.vue';
import UnsavedChangesDialog from '../components/UnsavedChangesDialog.vue';
import ProcurementSettingsNavigation from '../components/settings/ProcurementSettingsNavigation.vue';
import ProcurementSettingsManagement from '../components/settings/ProcurementSettingsManagement.vue';
import ProcurementSettingsToolbar from '../components/settings/ProcurementSettingsToolbar.vue';
import ProcurementSettingsOptionList from '../components/settings/ProcurementSettingsOptionList.vue';

import ProcurementMaterialPurchasers from '../components/settings/ProcurementMaterialPurchasers.vue';
import MaterialReassignmentDialog from '../components/settings/MaterialReassignmentDialog.vue';
import ProcurementSettingsAssignments from '../components/settings/ProcurementSettingsAssignments.vue';
import ProcurementSettingsRules from '../components/settings/ProcurementSettingsRules.vue';
import { useProcurementSettingsEditor } from '../composables/useProcurementSettingsEditor.js';
import { settingsGroupsFor, resolveSettingsSelection, SETTINGS_MANAGEMENT_PATHS, settingsTabValue } from '../domain/settings-navigation.js';
import { changedSettingsTabs } from '../domain/settings-draft.js';
import '../styles/procurement-settings.css';

const props = defineProps({ page: String, search: String, requestLeave: Function, canManageApp: Boolean, suspended: Boolean });
const emit = defineEmits(['dirty-change', 'busy-change', 'navigate', 'select-ledger', 'permissions-saved', 'permission-confirm-change', 'ledgers-updated']);
const business = useProcurementBusiness();
const feedback = useProcurementToast();
const management = ref(null);
const managementDirty = ref(false);
const managementBusy = ref(false);
const editorState = (event, value) => emit(event, value || (event === 'dirty-change' ? managementDirty.value : managementBusy.value));
const { draft, dirty, canEdit, catalog, directories, loading, saving,
  materialPreview, materialReceivers, confirmMaterialSave, refreshMaterialPreview, retiredSectionsRemoved,
  loadError, saveError, fieldErrors, validation, baseline, load, save, discard: discardSettings, touch, touchSeries } = useProcurementSettingsEditor(props, editorState, business, feedback);
watch(managementDirty, value => emit('dirty-change', value || dirty.value), { flush: 'sync' });
watch(managementBusy, value => emit('busy-change', value || saving.value), { flush: 'sync' });

const optionDefinitions = [
  ['demandTypes', '需求类型'],
  ['materialTypes', '采购物料类型'],
];
const numberDefinitions = {
  nodeDays: ['采购节点标准工期', [['request', '需求登记'], ['approval', '接单审批'], ['quote', '询价/比价'], ['order', '采购下单'], ['placed', '供应商备货'], ['arrival', '到货跟进'], ['inspect', '验收'], ['warehouse', '入库'], ['invoice', '发票'], ['payment', '付款'], ['expense', '辅助费用'], ['archive', '归档']]],
  reminderRules: ['提醒规则', [['dueSoonDays', '到期前提醒天数'], ['overdueGraceDays', '逾期宽限天数']]],
  targetDateRules: ['目标到货倒排规则', [['salesProductionDays', '销售任务生产时间'], ['salesReserveDays', '销售任务采购预留'], ['stockReserveDays', '备库采购预留'], ['departmentReserveDays', '部门采购预留'], ['rdReserveDays', '研发采购预留']]],
};
const desktopNumberDefinitions = {
  ...numberDefinitions,
  nodeDays: ['节点标准工期', [
    ['approval', '接单审批'], ['pending', '任务接收'], ['purchase', '备料'],
    ['assembly', '装配'], ['quality', '检验'], ['warehouse', '入库'],
    ['shipping', '出库'], ['expense', '辅费登记'], ['invoice', '发票'],
    ['payment', '付款'], ['archive', '归档'],
    ...numberDefinitions.nodeDays[1].filter(([key]) => ['request', 'quote', 'order', 'placed', 'arrival', 'inspect'].includes(key)),
  ]],
};
const matchingDefinitions = [['matchByCode', '按供应商编码匹配'], ['matchByName', '按供应商名称匹配'], ['matchByTaxNumber', '按税号匹配'], ['requireActiveSupplier', '仅允许匹配启用供应商']];

const initialSelection = workspaceSelection(props.search || window.location.search);
const activeGroup = ref(initialSelection.group);
const activeTab = ref(initialSelection.tab);
const managementMode = computed(() => activeGroup.value === 'commerceIntegration' ? 'commerceIntegration' : SETTINGS_MANAGEMENT_PATHS[activeGroup.value] ? activeGroup.value : '');
const groups = computed(settingsGroupsFor);


const assignmentCategoriesSupported = computed(() => Array.isArray(catalog.value.assignmentCategoryNodes) && catalog.value.assignmentPurchaserPolicy === "category_only");
const leaveDialog = ref(false);
const pendingLeave = ref(null);
let replacementSearch = null;

const desktopGroupId = computed(() => activeGroup.value === 'all' ? groups.value[0].id : activeGroup.value);
const selectedGroup = computed(() => groups.value.find(group => group.id === desktopGroupId.value) || groups.value[0]);
const selectedTab = computed(() => selectedGroup.value.tabs.find(tab => tab.id === activeTab.value) || selectedGroup.value.tabs[0]);

const displaySections = computed(() => (groups.value.filter(group => group.id === desktopGroupId.value)));
const changedTabs = computed(() => changedSettingsTabs(draft.value, baseline.value));
const visibleOptionDefinitions = computed(() => optionDefinitions.filter(([key]) => (activeTab.value === key)));

function revealSettingError(key) {
  const tabId = settingsTabForField(key);
  const group = groups.value.find(group => group.tabs.some(tab => tab.id === tabId));
  if (!group) return;
  activeGroup.value = group.id; activeTab.value = tabId;
  replaceSelectionPath(settingPath(group.id, tabId));
}

function tabSearchText(group, tab) {
  const data = draft.value || {};
  const value = settingsTabValue(data, tab.id);
  return `${group.label} ${tab.label} ${JSON.stringify(value ?? '')}`.toLowerCase();
}
function visibleTabs(group) {
  const term = '';
  return group.tabs.filter(tab => !term || tabSearchText(group, tab).includes(term));
}
function settingPath(groupId, tabId) {
  const params = new URLSearchParams(props.search || window.location.search);
  params.delete('scope');
  params.delete('settingsLedgerId');
  params.set('group', groupId);
  if (groupId === 'all') params.delete('tab');
  else params.set('tab', tabId);
  const pathname = SETTINGS_MANAGEMENT_PATHS[groupId] || (SETTINGS_MANAGEMENT_PATHS[props.page]
    ? '/procurement-management/settings/procurement/' : window.location.pathname);
  return `${pathname}?${params.toString()}${window.location.hash}`;
}
function workspaceSelection(query) {
  return SETTINGS_MANAGEMENT_PATHS[props.page] ? { group: props.page, tab: props.page } : resolveSettingsSelection(query);
}
function replaceSelectionPath(path) {
  if (path === window.location.pathname + window.location.search + window.location.hash) return;
  replacementSearch = new URL(path, window.location.origin).search;
  emit('navigate', path, true);
}
function syncSelection(query = props.search || window.location.search) {
  const selection = workspaceSelection(query);
  activeGroup.value = selection.group;
  activeTab.value = selection.tab;
  const params = new URLSearchParams(query || '');
  // Preserve legacy group URLs unless the selected tab moved groups.
  const preserveAllSelection = params.get('group') === 'all' && !params.has('tab');
  if (!SETTINGS_MANAGEMENT_PATHS[props.page] && (((!preserveAllSelection)) || (params.has('tab') && params.get('group') !== selection.group))) {
    replaceSelectionPath(settingPath(selection.group, selection.tab));
  }
}
function requestAction(action) {
  if (saving.value || managementBusy.value) return;
  if (managementMode.value) { props.requestLeave(action); return; }
  if (!dirty.value) { action(); return; }
  pendingLeave.value = action; leaveDialog.value = true;
}
function discardAndLeave() {
  const action = pendingLeave.value; pendingLeave.value = null; leaveDialog.value = false; discard(); action?.();
}

function showTab(id) { return (activeTab.value === id); }
function continueEditing() { pendingLeave.value = null; leaveDialog.value = false; }
function chooseGroup(id) {
  const firstTab = id === 'all' ? groups.value[0].tabs[0] : visibleTabs(groups.value.find(group => group.id === id) || groups.value[0])[0] || groups.value.find(group => group.id === id)?.tabs[0];
  const tabId = firstTab?.id || groups.value[0].tabs[0].id;
  if (id === activeGroup.value && (id === 'all' || activeTab.value === tabId)) return;
  const action = () => { activeGroup.value = id; activeTab.value = tabId; emit('navigate', settingPath(id, tabId)); };
  (managementMode.value) || SETTINGS_MANAGEMENT_PATHS[id] ? requestAction(action) : action();
}
function chooseTab(groupId, tabId) {
  if (groupId === activeGroup.value && tabId === activeTab.value) return;
  const action = () => {
    activeGroup.value = groupId;
    activeTab.value = tabId;
    emit('navigate', settingPath(groupId, tabId));
  };
  (action());
}

function addOption(key) {
  draft.value.options[key].push({ id: `${key}-${Date.now()}`, label: '新选项', enabled: true, sortOrder: draft.value.options[key].length }); touch();
}
function moveOption(key, index, delta) {
  const parts = key.split('.');
  const rows = parts.length === 1 ? draft.value.options[key] : draft.value[parts[0]][parts[1]], target = index + delta; if (target < 0 || target >= rows.length) return;
  [rows[index], rows[target]] = [rows[target], rows[index]]; rows.forEach((row, order) => { row.sortOrder = order; }); touch(parts.length === 1 ? `options.${key}` : key);
}
function assignCategory(level, categoryId, userId) {
  if (!canEdit.value || !assignmentCategoriesSupported.value || saving.value) return;
  const rules = draft.value.productRules.categoryPurchasers || (draft.value.productRules.categoryPurchasers = []);
  const index = rules.findIndex(row => Number(row.level) === Number(level) && Number(row.categoryId) === Number(categoryId));
  if (!userId) { if (index >= 0) rules.splice(index, 1); }
  else if (index >= 0) rules[index].userId = userId;
  else rules.push({ categoryId: Number(categoryId), level: Number(level), userId });
  touch();
}
function addSupplierStatus() { draft.value.supplier.statuses.push({ id: `supplier-status-${Date.now()}`, label: '新供应商状态', enabled: true, sortOrder: draft.value.supplier.statuses.length }); touch(); }
function download(filename, content, type = 'application/json') { const url = URL.createObjectURL(new Blob([content], { type })); const anchor = document.createElement('a'); anchor.href = url; anchor.download = filename; anchor.click(); URL.revokeObjectURL(url); }
function exportSettings() { if (!draft.value) return; download('采购公共设置.json', JSON.stringify(draft.value, null, 2)); feedback.success('采购公共设置已导出。'); }
function reloadSettings() { requestAction(() => load()); }


function discard() { discardSettings(); management.value?.discard(); managementDirty.value = false; }
function beforeUnload(event) { if (!dirty.value && !saving.value && !managementDirty.value && !managementBusy.value) return; event.preventDefault(); event.returnValue = ''; }
watch(() => [props.page, props.search], ([, value]) => {
  const params = new URLSearchParams(value || '');
  // Only presentation remaps preserve the current search. Normal
  // navigation retains the existing behavior of restoring the URL search term.
  replacementSearch = null;
  syncSelection(value);
});
onMounted(() => { window.addEventListener('beforeunload', beforeUnload); syncSelection(); });
onBeforeUnmount(() => { window.removeEventListener('beforeunload', beforeUnload); emit('dirty-change', false); emit('busy-change', false); });
defineExpose({ discard });
const supplierStatusSelection = useListRangeSelection(() => draft.value?.supplier.statuses || [], {
  selected: option => option.enabled,
  eligible: () => canEdit.value,
  apply: changes => {
    for (const { row, checked } of changes) row.enabled = checked;
    touch();
  },
  scope: () => [draft.value, canEdit.value],
});
</script>

<template>
  <section v-form-validation="{ gate: validation, errors: fieldErrors, rules: () => managementMode ? [] : settingsRules(draft), reveal: revealSettingError }" class="pm-workspace procurement-settings-workspace" aria-label="采购设置">
    

    
    
    
    <section  class="procurement-settings-shell">
      <ProcurementSettingsNavigation  :groups="groups" :active-group="selectedGroup" :active-tab="selectedTab.id" :changed-tabs="managementDirty ? [...changedTabs, managementMode] : changedTabs" :disabled="saving || managementBusy" @select-group="chooseGroup" @select-tab="chooseTab(selectedGroup.id, $event)"/>
      <ProcurementSettingsToolbar  :title="selectedTab.label" :management="Boolean(managementMode)" :can-edit="canEdit" :loading="loading" :saving="saving" :dirty="dirty" :ready="Boolean(draft)" :save-error="saveError" @refresh="reloadSettings" @export="exportSettings" @save="save"/>
      <ProcurementDisabledHint as="div" region :disabled="saving" reason="正在保存采购设置，请稍候再修改。" label="采购设置内容" id="pm-settings-content" class="procurement-settings-content" :class="{ 'procurement-settings-management-content': managementMode }" :role="('tabpanel')" :aria-labelledby="(selectedGroup.tabs.length > 1 ? `pm-settings-tab-${selectedTab.id}` : `pm-settings-group-${selectedGroup.id}`)">
        <ProcurementSettingsManagement v-if="managementMode" :key="managementMode" ref="management" :mode="managementMode" :embedded="true" :can-manage-app="canManageApp" :suspended="suspended" :request-leave="requestLeave" @dirty-change="managementDirty=$event" @busy-change="managementBusy=$event" @confirm-open-change="emit('permission-confirm-change', $event)" @permissions-saved="emit('permissions-saved')" @ledgers-updated="emit('ledgers-updated')"/>
        <template v-else>
        <ProcurementLoadingState v-if="(loading)" variant="inline" label="正在加载采购设置…"/>
        <section v-else-if="(loadError)" class="procurement-settings-error" role="alert"><div class="procurement-settings-error-copy"><strong>{{ loadError }}</strong><span>请重试加载采购公共设置。</span></div><button type="button" class="procurement-button procurement-button-secondary" @click="load">重新加载</button></section>
        <template v-if="draft">
        <p v-if="!retiredSectionsRemoved" class="pm-inline-info" role="status">后端待发布：已移除设置的服务端清理尚未上线。</p>
        <div v-if="!canEdit" class="procurement-settings-readonly" role="status"><UserRound :size="16"/>仅应用管理员可以维护设置。</div>
        <p v-if="(selectedTab.help)" class="procurement-settings-field-help">{{ selectedTab.help }}</p>

        <section v-if="displaySections.some(section => section.id === 'options')" class="procurement-settings-section"><header><div><h2>采购基础资料</h2><p>列表项支持改名、排序和启停；停用项不会从历史单据中消失。</p></div></header>
          <div class="procurement-settings-option-grid">
            <ProcurementSettingsOptionList v-for="[key,label] in visibleOptionDefinitions" :key="key" :label="label" :rows="draft.options[key]" :validation-path="`options.${key}`" :can-edit="canEdit"  @add="addOption(key)" @move="(index,delta) => moveOption(key,index,delta)" @change="touch"/>
          </div>
        </section>

        <section v-if="displaySections.some(section => section.id === 'productRules')" class="procurement-settings-section"><header><div><h2>产品目录与采购规则</h2><p>产品系列、产品和型号来自产品档案；一级、二级、三级分类均可独立设置负责人，具体产品优先使用更细分类的配置。</p></div></header>
          <ProcurementMaterialPurchasers v-if="(showTab('materialPurchasers'))" :rules="draft.productRules.materialPurchasers || []" :employees="directories.employees" :policy="catalog.materialPurchasingPolicy" :can-edit="canEdit" :saving="saving" @update="draft.productRules.materialPurchasers=$event;touch()"/>
          <div class="procurement-settings-two-column"><article v-if="showTab('seriesPurchasers')" class="procurement-settings-card"><div class="procurement-settings-card-title"><h3>分类采购负责人</h3></div><ProcurementSettingsAssignments :category-rules="draft.productRules.categoryPurchasers" :assignment-purchaser-policy="catalog.assignmentPurchaserPolicy" :assignment-category-nodes="catalog.assignmentCategoryNodes" :saving="saving" :employees="directories.employees" :can-edit="canEdit"  @assign="assignCategory"/></article></div>
        </section>

        

        <section v-if="(displaySections.some(section => section.id === 'workflow'))" class="procurement-settings-section"><header><div><h2>流程与时效</h2><p>设置均为公共默认值；已有任务保存的计划不会被追溯修改。</p></div></header><div class="procurement-settings-number-grid"><article v-for="[key,[title,fields]] in Object.entries(desktopNumberDefinitions).filter(([key]) => showTab(key))" :key="key" class="procurement-settings-card"><h3>{{ title }}</h3><ProcurementSettingsRules :fields="fields" :values="draft.workflow[key]" :validation-path="`workflow.${key}`" :can-edit="canEdit" numeric @change="touch(`workflow.${key}`)"/><p v-if="(key === 'nodeDays')" class="settings-rules-note">使用自然日，可设为 0；以要求交期为归档截止日，从归档向接单审批倒排全部 11 个节点，包含付款、发票和辅费登记。实际开始和完成独立记录，晚开始或返工保留原截止日期。独立采购单各环节按业务进入时间计时。</p><p v-if="(key === 'reminderRules')" class="settings-rules-note">临期从截止日前指定天数开始；逾期宽限期结束后计入逾期统计。</p><p v-if="(key === 'targetDateRules')" class="settings-rules-note">按来源交付或使用日期扣除相应生产及采购预留天数，只影响后续计算。</p></article></div></section>




        

        <section v-if="(displaySections.some(section => section.id === 'supplier'))" class="procurement-settings-section"><header><div><h2>供应商与匹配</h2><p>供应商状态可维护；匹配规则控制采购侧查找供应商的条件。</p></div></header><div class="procurement-settings-two-column"><article v-if="showTab('supplierStatuses')" class="procurement-settings-card settings-dictionary"><div class="procurement-settings-card-title"><h3>供应商状态</h3><button v-if="canEdit" type="button" class="procurement-button procurement-button-secondary" @click="addSupplierStatus"><Plus :size="16"/>新增供应商状态</button></div><div  class="settings-dictionary-columns" aria-hidden="true"><span>名称</span><span>启用</span><span>排序</span></div><div v-for="(option,index) in draft.supplier.statuses" :key="option.id" class="procurement-settings-option-row"><ProcurementDisabledHint :disabled="!canEdit" reason="当前账号没有修改采购设置的权限，需要应用管理员权限。"><input v-validation-field="{ key: ['supplier','statuses',index,'label'].join('.'), value: option.label, identity: option }" v-model="option.label" :disabled="!canEdit" aria-label="供应商状态名称" @input="touch"/></ProcurementDisabledHint><label><ProcurementDisabledHint :disabled="!canEdit" reason="当前账号没有修改采购设置的权限，需要应用管理员权限。"><input v-validation-field="{ key: ['supplier','statuses',index,'enabled'].join('.'), value: option.enabled, identity: option }" v-bind="supplierStatusSelection.bind(option)" :checked="option.enabled" type="checkbox" :disabled="!canEdit"/></ProcurementDisabledHint>启用</label><ProcurementDisabledHint v-if="canEdit" :disabled="index === 0" reason="该项已是第一项，不能继续上移。"><button type="button" class="procurement-settings-move" :aria-label="`上移${option.label}`" :disabled="index === 0" @click="moveOption('supplier.statuses',index,-1)">↑</button></ProcurementDisabledHint><ProcurementDisabledHint v-if="canEdit" :disabled="index === draft.supplier.statuses.length - 1" reason="该项已是最后一项，不能继续下移。"><button type="button" class="procurement-settings-move" :aria-label="`下移${option.label}`" :disabled="index === draft.supplier.statuses.length - 1" @click="moveOption('supplier.statuses',index,1)">↓</button></ProcurementDisabledHint></div></article><article v-if="showTab('supplierMatching')" class="procurement-settings-card"><h3>供应商匹配规则</h3><ProcurementSettingsRules :fields="matchingDefinitions" :values="draft.supplier.matching" :can-edit="canEdit" :help="{matchByCode:'供应商编码完全一致时参与自动匹配。', matchByName:'供应商名称完全一致时参与自动匹配。', matchByTaxNumber:'税号完全一致时参与自动匹配。', requireActiveSupplier:'仅匹配账套合作档案中处于有效状态的供应商。'}" @change="touch('supplier.matching')"/></article></div></section>

        </template>
        </template>
      </ProcurementDisabledHint>
    </section>
    <MaterialReassignmentDialog :preview="materialPreview" :receivers="materialReceivers" :employees="directories.employees" :busy="saving" :error="saveError" @close="materialPreview=null" @refresh="refreshMaterialPreview" @confirm="confirmMaterialSave"/>
    <UnsavedChangesDialog :open="leaveDialog" title="是否放弃修改" message="当前采购设置草稿尚未保存，离开后本次修改不会保留。" cancel-text="继续编辑" confirm-text="确认放弃" @cancel="continueEditing" @confirm="discardAndLeave"/>
  </section>
</template>
