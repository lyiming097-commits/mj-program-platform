<script setup>
import WarehouseFieldLabel from "@/components/common/WarehouseFieldLabel.vue";
import { computed, nextTick, reactive, ref, toRaw, watch } from "vue";

import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import WarehouseDialog from "@/components/common/WarehouseDialog.vue";
import WarehouseSearchSelect from '@/components/common/WarehouseSearchSelect.vue';
import WarehouseEntitySelect from '@/components/common/WarehouseEntitySelect.vue';
import BarcodeRuleSettingsForm from "@/components/settings/forms/BarcodeRuleSettingsForm.vue";
import ConfigFieldSettingsForm from "@/components/settings/forms/ConfigFieldSettingsForm.vue";
import MasterDataSettingsForm from "@/components/settings/forms/MasterDataSettingsForm.vue";
import ParameterSettingsForm from "@/components/settings/forms/ParameterSettingsForm.vue";
import { useCompanyWorkspace } from "@/composables/useCompanyWorkspace.js";

const props = defineProps({ open: Boolean, type: { type: String, default: "" }, record: { type: Object, default: null }, tab: { type: String, default: "" } });
const emit = defineEmits(["close", "dirty-change", "busy-change", "saved"]);
const companyWorkspace = useCompanyWorkspace(props, emit);
const { state, actions } = companyWorkspace;
const draft = reactive({});
const error = ref("");
const busy = ref(false);
const confirmDiscard = ref(false);
const snapshot = ref("");
const dirty = computed(() => props.open && JSON.stringify(draft) !== snapshot.value);
const typeMap = {
  company: ["公司", "独立维护公司，所属公司创建后不能更换"],
  materialProfile: ["公司默认仓库", "只修改当前公司对此全局物料的默认仓库"],
  warehouse: ["仓库设置", "维护仓库分类、位置、库容和负责人"],
  location: ["库位设置", "维护库位分类、载具、路径和智能能力"],
  barcodeRule: ["条码规则", "维护编码格式、标签模板和使用环节"],
  movementField: ["出入库清单字段", "配置出入库清单显示字段"],
  parameter: ["业务参数", "维护当前模块规则参数"],
};
const title = computed(() => `${props.record ? "编辑" : "新增"}${typeMap[props.type]?.[0] || "设置"}`);
const subtitle = computed(() => typeMap[props.type]?.[1] || "");

function initialize() {
  Object.keys(draft).forEach((key) => delete draft[key]);
  const firstWarehouse = state.warehouses[0]?.id || "";
  const defaults = {
    company: { code: "", name: "", shortName: "", status: "启用" },
    warehouse: { code: "WH-", name: "", type: "原材料库", location: "杭州工厂", capacity: 0, managerUserId: "", manager: "", status: "在用" },
    location: { code: "A-", warehouse: firstWarehouse, zone: "A 区", category: "原料托盘位", carrier: "托盘位", strategy: "先进先出", smart: "条码", route: "上架路径 01", capacity: 80, occupied: 0, status: "在用" },
    barcodeRule: { type: "周转箱条码", prefix: "BOX", format: "BOX-{周转箱编号}", scene: "上架、拣货、盘点、调拨复核", template: "60x40mm 标签", binding: "一物一码", status: "启用" },
    movementField: { key: "", label: "", sourceKey: "note", description: "自定义出入库清单字段。", enabled: true },
    parameter: { name: "", scope: "", value: "", status: "启用", icon: "settings-2" },
  };
  Object.assign(draft, structuredClone(toRaw(toRaw(props.record) || defaults[props.type] || {})));
  if(props.record) {
    if(props.record.warehouseId)draft.warehouse=props.record.warehouseId;
    if(props.type==='materialProfile') {
      const profile=state.materialCompanyProfiles.find(row=>row.materialId===props.record.materialId);
      Object.assign(draft,{id:profile?.id||'',version:profile?.version||'',defaultWarehouse:profile?.defaultWarehouseId||''});
    }
  }
  error.value = "";
  confirmDiscard.value = false;
  nextTick(() => { snapshot.value = JSON.stringify(draft); emit("dirty-change", false); });
}

function requestClose() {
  if (busy.value) return;
  if (dirty.value) confirmDiscard.value = true;
  else closeNow();
}

function closeNow() {
  confirmDiscard.value = false;
  snapshot.value = JSON.stringify(draft);
  emit("dirty-change", false);
  emit("close");
}

async function submit() {
  if (busy.value) return;
  busy.value = true;
  emit("busy-change", true);
  try {
  let result;
  if (["company", "warehouse", "location", "barcodeRule"].includes(props.type)) {
    const idKey = props.type === "barcodeRule" ? "type" : "code";
    result = await actions.saveMasterRecord(props.type, { ...draft }, props.record?.backendId || props.record?.[idKey] || "");
  } else if (props.type === 'materialProfile') result = await actions.saveMaterialCompanyProfile({...draft});
  else if (props.type === "movementField") {
    result = await actions.saveConfigField("movement", { ...draft }, props.record?.backendId || props.record?.key || "");
  } else if (props.type === "parameter") result = await actions.saveParameter(props.tab, { ...draft }, props.record?.backendId || props.record?.name || "");
  if (!result?.ok) { error.value = result?.message || "保存失败"; return; }
  snapshot.value = JSON.stringify(draft);
  emit("dirty-change", false);
  emit("saved", result);
  if (result.refreshRequired) { error.value = result.message; return; }
  emit("close");
  } catch (reason) { error.value = reason.message || "保存失败"; }
  finally { busy.value = false; emit("busy-change", false); }
}

watch(() => props.open, (open) => { if (open) initialize(); }, { immediate: true });
watch(dirty, (value) => emit("dirty-change", value));
companyWorkspace.bindGuard({dirty,busy,reset:()=>{snapshot.value=JSON.stringify(draft); emit("dirty-change",false);}});
watch(() => state.meta.loaded, loaded => { if (loaded && props.open) { initialize(); } });

defineExpose({ discardPendingChanges: closeNow });
</script>

<template>
  <WarehouseDialog :global-form="['company'].includes(type)" :open="open" :title="title" :subtitle="subtitle" wide :busy="busy" :confirmation="{ title: record ? '确认保存本次修改吗？' : '确认创建这条设置吗？', message: '确认后将保存当前设置并刷新列表。', confirmText: '确认保存' }" @close="requestClose" @confirm="submit">
    <div v-if="error" class="wm-form-error" role="alert">{{ error }}</div>
    <div v-if="type === 'company'" class="wm-form-grid"><label><WarehouseFieldLabel :required="!record">公司编码</WarehouseFieldLabel><input v-model="draft.code" :readonly="Boolean(record)" pattern="[A-Za-z0-9_-]+" required /></label><label><WarehouseFieldLabel required>公司名称</WarehouseFieldLabel><input v-model="draft.name" required /></label><label><span>简称</span><input v-model="draft.shortName" /></label><label><span>状态</span><WarehouseSearchSelect v-model="draft.status" :options="['启用','停用']" aria-label="公司状态" :clearable="false" /></label></div>
    <MasterDataSettingsForm v-if="open && ['warehouse', 'location'].includes(type)" :key="`${type}:${record?.backendId || record?.id || 'new'}`" :type="type" :draft="draft" :state="state" :editing="Boolean(record)" />
    <div v-else-if="type==='materialProfile'" class="wm-form-grid">
      <p class="wm-form-full">{{ draft.materialCode }} · {{ draft.materialName }}</p>
      <label class="wm-form-full"><span>当前公司默认仓库</span><WarehouseEntitySelect v-model="draft.defaultWarehouse" resource="master-data/warehouses" label="当前公司默认仓库" :filters="{status:'在用'}" :unavailable="row=>row.status!=='在用'" /></label>
      <p class="wm-form-full">可清空默认仓库；不会移动现有库存或改变其他公司的配置。</p>
    </div>
    <BarcodeRuleSettingsForm v-else-if="type === 'barcodeRule'" :draft="draft" :editing="Boolean(record)" />
    <ConfigFieldSettingsForm v-else-if="type === 'movementField'" :draft="draft" />
    <ParameterSettingsForm v-else-if="type === 'parameter'" :draft="draft" :editing="Boolean(record)" />
  </WarehouseDialog>
  <UnsavedChangesDialog :open="confirmDiscard" fallback-focus-selector=".wm-dialog" @cancel="confirmDiscard = false" @confirm="closeNow" />
</template>
