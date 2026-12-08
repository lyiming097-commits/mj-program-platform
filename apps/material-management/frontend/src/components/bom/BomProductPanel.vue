<script>
import {computed,ref,watch} from 'vue';
import {Boxes,Plus} from '@lucide/vue';
import {useProductArchiveWorkspaceContext} from './ProductArchiveWorkspaceContext_web';
export default {components:{Boxes,Plus},setup(){
 const context=useProductArchiveWorkspaceContext();
 const overlayProductBomPanelActiveTab=ref('base');
 const overlayProductBomRows=computed(()=>context.overlayProduct.value?.bomRows||[]);
 const overlayProductBomCombinationGroupOptions=context.overlayProductBomCombinationGroupOptions;
 const overlayProductBomCombinationGroupId=context.overlayProductBomCombinationGroupId;
 watch(overlayProductBomCombinationGroupOptions,groups=>{if(!groups.some(g=>String(g.id)===String(overlayProductBomCombinationGroupId.value)))overlayProductBomCombinationGroupId.value=groups[0]?.id||'';},{immediate:true});
 const overlayProductBomCombinationRows=computed(()=>context.filterProductBomCombinationsByGroup(context.overlayProduct.value?.bomCombinationRows||[],overlayProductBomCombinationGroupId.value));
 const overlayProductBomCombinationGroup=computed(()=>overlayProductBomCombinationGroupOptions.value.find(g=>String(g.id)===String(overlayProductBomCombinationGroupId.value)));
 const overlayProductBomActionsEnabled=computed(()=>context.productBomCombinationGroupCanCreate(overlayProductBomCombinationGroupId.value));
const BOM_CONFIRMATION_FIELDS = [
  { prefix: "drawing", label: "图纸确认" },
  { prefix: "workshopSample", label: "车间打样确认" },
];
function normalizeConfirmationFlag(value) {
  if (value === true || value === 1) return true;
  return ["1", "true", "yes", "y", "on"].includes(String(value || "").trim().toLowerCase());
}
function productBomConfirmationStatus(row, prefix) {
  const confirmedKey = `${prefix}Confirmed`;
  const confirmedAt = row?.[`${prefix}ConfirmedAt`];
  const expiresAt = row?.[`${prefix}ConfirmationExpiresAt`];
  const expiresTime = expiresAt ? Date.parse(expiresAt) : NaN;
  if (row?.[`${prefix}ConfirmationExpired`] || (
    normalizeConfirmationFlag(row?.[confirmedKey])
    && confirmedAt
    && Number.isFinite(expiresTime)
    && expiresTime <= Date.now()
  )) return "已过期";
  return normalizeConfirmationFlag(row?.[confirmedKey])
    ? "已确认"
    : (row?.[`${prefix}ConfirmationStatus`] || "未确认");
}
function productBomConfirmationClass(status) {
  if (status === "已确认") return "border-emerald-200 bg-emerald-50 text-emerald-700";
  if (status === "已过期") return "border-amber-200 bg-amber-50 text-amber-700";
  return "border-slate-200 bg-slate-50 text-slate-500";
}
function productBomConfirmationTitle(row, prefix) {
  const status = productBomConfirmationStatus(row, prefix);
  const expiresAt = row?.[`${prefix}ConfirmationExpiresAt`];
  const confirmedBy = row?.[`${prefix}ConfirmedBy`];
  const details = [status];
  if (expiresAt) {
    const date = new Date(expiresAt);
    const formatted = Number.isNaN(date.getTime()) ? "-" : date.toLocaleString("zh-CN", {
      year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
    });
    details.push(`${status === "已过期" ? "过期于" : "有效期至"} ${formatted}`);
  }
  if (confirmedBy) details.push(`确认人：${confirmedBy}`);
  return details.join(" · ");
}
 return {BOM_CONFIRMATION_FIELDS,normalizeConfirmationFlag,productBomConfirmationClass,productBomConfirmationStatus,productBomConfirmationTitle,...context,overlayProductBomPanelActiveTab,overlayProductBomRows,overlayProductBomCombinationRows,overlayProductBomCombinationGroup,overlayProductBomActionsEnabled,PRODUCT_BOM_PANEL_BASE:'base',PRODUCT_BOM_PANEL_COMBINATION:'combination'};
}};
</script>
<template>
<section class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
	                <div class="mb-4 flex w-fit items-center gap-1 rounded-md border border-slate-200 bg-slate-50 p-1">
	                  <button
	                    type="button"
	                    class="h-8 rounded-[4px] px-4 text-xs font-semibold transition-all"
	                    :class="overlayProductBomPanelActiveTab === PRODUCT_BOM_PANEL_COMBINATION ? 'bg-white text-blue-700 shadow-sm ring-1 ring-slate-200/70' : 'text-slate-500 hover:bg-white/70 hover:text-blue-700'"
	                    @click="overlayProductBomPanelActiveTab = PRODUCT_BOM_PANEL_COMBINATION"
	                  >
	                    BOM组合
	                  </button>
	                  <button
	                    type="button"
	                    class="h-8 rounded-[4px] px-4 text-xs font-semibold transition-all"
	                    :class="overlayProductBomPanelActiveTab === PRODUCT_BOM_PANEL_BASE ? 'bg-white text-blue-700 shadow-sm ring-1 ring-slate-200/70' : 'text-slate-500 hover:bg-white/70 hover:text-blue-700'"
	                    @click="overlayProductBomPanelActiveTab = PRODUCT_BOM_PANEL_BASE"
	                  >
	                    产品BOM
	                  </button>
                </div>
                <div class="mb-4 flex flex-wrap items-center justify-between gap-3">
                  <div class="flex min-w-0 items-center gap-2">
                    <div class="h-3.5 w-1 rounded-sm bg-blue-600"></div>
                    <Boxes class="h-4 w-4 text-blue-600" />
	                    <h3 class="text-[15px] font-semibold text-gray-900">{{ overlayProductBomPanelActiveTab === PRODUCT_BOM_PANEL_BASE ? '产品BOM' : 'BOM组合' }}</h3>
                    <span class="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-bold text-slate-500">{{ overlayProductBomPanelActiveTab === PRODUCT_BOM_PANEL_BASE ? overlayProductBomRows.length : overlayProductBomCombinationRows.length }} 项</span>
                  </div>
	                  <div v-if="overlayProductBomPanelActiveTab === PRODUCT_BOM_PANEL_COMBINATION" class="flex shrink-0 items-center gap-2">
                    <label class="inline-flex h-8 items-center gap-2 rounded-md border border-slate-200 bg-white px-2.5 text-xs font-semibold text-slate-500">
                      <span class="shrink-0">BOM部门</span>
                      <select
                        v-model="overlayProductBomCombinationGroupId"
                        class="h-6 min-w-[150px] max-w-[220px] rounded border border-slate-200 bg-slate-50 px-2 text-xs font-semibold text-slate-700 outline-none transition-colors focus:border-blue-300 focus:bg-white focus:ring-2 focus:ring-blue-100 disabled:text-slate-400"
                        :disabled="!overlayProductBomCombinationGroupOptions.length"
                      >
                        <option v-if="!overlayProductBomCombinationGroupOptions.length" value="">暂无BOM部门</option>
                        <option
                          v-for="group in overlayProductBomCombinationGroupOptions"
                          :key="`overlay-product-bom-combo-group-option-${group.id}`"
                          :value="group.id"
                        >
                          {{ group.name }}（{{ group.count }}）
                        </option>
                      </select>
                    </label>
                    <button
                      v-if="overlayProductBomActionsEnabled"
                      type="button"
                      class="inline-flex h-8 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white transition-colors hover:bg-blue-700 disabled:bg-slate-300"
                      :disabled="archiveSaving || !overlayProductBomRows.length"
                      @click="openProductBomCombinationCreate(overlayProduct)"
                    >
                      <Plus class="h-3.5 w-3.5" />新增BOM组合
                    </button>
                  </div>
                </div>
                <div v-if="overlayProductBomPanelActiveTab === PRODUCT_BOM_PANEL_BASE" class="bom-related-table overflow-x-auto rounded-md border border-slate-200" role="region" tabindex="0" :aria-label="overlayProductBomPanelActiveTab === PRODUCT_BOM_PANEL_BASE ? '关联产品BOM明细' : '关联产品BOM组合'">
                  <div class="grid bom-related-base-grid bg-slate-50 text-xs font-semibold text-slate-500">
                    <div class="border-r border-slate-200 px-3 py-2 text-center">序号</div>
                    <div class="border-r border-slate-200 px-3 py-2">物料代码</div>
                    <div class="border-r border-slate-200 px-3 py-2">物料名称</div>
                    <div class="border-r border-slate-200 px-3 py-2">物料规格</div>
                    <div class="border-r border-slate-200 px-3 py-2 text-center">分类</div>
                    <div class="border-r border-slate-200 px-3 py-2 text-center">来源</div>
	                    <div class="border-r border-slate-200 px-3 py-2 text-center">合计数量</div>
	                    <div v-for="field in BOM_CONFIRMATION_FIELDS" :key="`overlay-product-bom-confirmation-head-${field.prefix}`" class="border-r border-slate-200 px-2 py-2 text-center">{{ field.label }}</div>
                  </div>
                  <div
                    v-for="(material, index) in overlayProductBomRows"
	                    :key="`${material.materialId || material.id}-${index}-overlay-product-bom-row`"
	                    class="grid cursor-pointer bom-related-base-grid border-t border-slate-100 text-sm text-slate-700 transition-colors hover:bg-blue-50/40 focus:bg-blue-50/60 focus:outline-none focus:ring-2 focus:ring-inset focus:ring-blue-100"
	                    :class="{ 'product-bom-discarded-row': material.deleted }"
                    tabindex="0"
                    role="button"
	                    :aria-label="`打开产品BOM ${material.materialCode || material.materialName || index + 1} 详情`"
	                    title="点击打开产品BOM详情"
                    @click="openProductBomMaterialDetail(material)"
                    @keydown.enter.prevent="openProductBomMaterialDetail(material)"
                  >
                    <div class="border-r border-slate-100 px-3 py-2 text-center text-xs font-semibold text-slate-400">{{ index + 1 }}</div>
                    <div class="min-w-0 border-r border-slate-100 px-3 py-2 font-mono text-xs font-semibold text-blue-700">
                      <div class="truncate" :title="material.materialCode">{{ material.materialCode || '-' }}</div>
                    </div>
                    <div class="min-w-0 border-r border-slate-100 px-3 py-2">
                      <div class="truncate font-semibold text-slate-900" :title="material.materialName">{{ material.materialName || '-' }}</div>
                    </div>
                    <div class="min-w-0 border-r border-slate-100 px-3 py-2">
                      <div class="truncate" :title="material.materialSpec">{{ material.materialSpec || '-' }}</div>
                    </div>
                    <div class="border-r border-slate-100 px-3 py-2 text-center text-xs font-semibold text-slate-500">{{ material.materialCategory || '-' }}</div>
                    <div class="border-r border-slate-100 px-3 py-2 text-center text-xs font-semibold text-slate-500">{{ material.supplyType || '-' }}</div>
	                    <div class="border-r border-slate-100 px-2 py-2 text-center text-xs font-semibold text-slate-600">{{ productBomQuantityDisplay(material.quantity) }}</div>
	                    <div v-for="field in BOM_CONFIRMATION_FIELDS" :key="`overlay-product-bom-confirmation-${material.id}-${field.prefix}`" class="border-r border-slate-100 px-2 py-2 text-center">
	                      <span class="inline-flex max-w-full rounded border px-1.5 py-0.5 text-[10px] font-semibold" :class="productBomConfirmationClass(productBomConfirmationStatus(material, field.prefix))" :title="productBomConfirmationTitle(material, field.prefix)">{{ productBomConfirmationStatus(material, field.prefix) }}</span>
	                    </div>
	                  </div>
	                  <div v-if="!overlayProductBomRows.length" class="border-t border-slate-100 py-12 text-center text-sm font-medium text-slate-400">暂无产品BOM</div>
	                </div>
	                <div v-else class="bom-related-table overflow-x-auto rounded-md border border-slate-200" role="region" tabindex="0" :aria-label="overlayProductBomPanelActiveTab === PRODUCT_BOM_PANEL_BASE ? '关联产品BOM明细' : '关联产品BOM组合'">
                  <div class="grid bom-related-combination-grid bg-slate-50 text-xs font-semibold text-slate-500">
                    <div class="border-r border-slate-200 px-3 py-2 text-center">序号</div>
                    <div class="border-r border-slate-200 px-3 py-2">组合名称</div>
                    <div class="border-r border-slate-200 px-3 py-2">组合物料</div>
                    <div class="border-r border-slate-200 px-3 py-2 text-center">明细数</div>
                    <div class="border-r border-slate-200 px-3 py-2 text-center">更新时间</div>
                    <div class="px-3 py-2 text-center">操作</div>
                  </div>
                  <div
                    v-for="(combination, index) in overlayProductBomCombinationRows"
                    :key="`${combination.id}-overlay-product-bom-combination-row`"
                    class="grid bom-related-combination-grid border-t border-slate-100 text-sm text-slate-700 transition-colors hover:bg-blue-50/40"
                  >
                    <div class="border-r border-slate-100 px-3 py-2 text-center text-xs font-semibold text-slate-400">{{ index + 1 }}</div>
                    <div class="min-w-0 border-r border-slate-100 px-3 py-2">
                      <div class="truncate font-semibold text-slate-900" :title="combination.name">{{ combination.name || '-' }}</div>
                      <div class="mt-0.5 truncate text-xs text-slate-400" :title="combination.remark">{{ combination.remark || '-' }}</div>
                      <div class="mt-1 flex min-w-0 flex-wrap gap-1.5">
                        <span class="max-w-[140px] truncate rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-[11px] font-semibold text-slate-500" :title="combination.bomGroupName || productBomCombinationGroupName(combination.bomGroupId)">
                          {{ combination.bomGroupName || productBomCombinationGroupName(combination.bomGroupId) }}
                        </span>
                        <span
                          v-if="productBomCombinationWarningCount(combination)"
                          class="rounded border border-amber-200 bg-amber-50 px-1.5 py-0.5 text-[11px] font-bold text-amber-700"
                          :title="productBomCombinationWarningText(combination)"
                        >
                          超量 {{ productBomCombinationWarningCount(combination) }}
                        </span>
                      </div>
                    </div>
                    <div class="min-w-0 border-r border-slate-100 px-3 py-2">
                      <div class="flex flex-wrap gap-1.5">
                        <span
                          v-for="item in combination.items.slice(0, 4)"
                          :key="`${combination.id}-${item.materialId || item.id}`"
                          class="max-w-[180px] truncate rounded-full px-2 py-0.5 text-[11px] font-semibold"
                          :class="productBomCombinationItemHasWarning(combination, item) ? 'bg-amber-50 text-amber-700 ring-1 ring-amber-200' : 'bg-blue-50 text-blue-700'"
                          :title="`${item.materialCode} ${item.materialName} × ${productBomQuantityDisplay(item.quantity)}`"
                        >
                          {{ item.materialCode || item.materialName }} × {{ productBomQuantityDisplay(item.quantity) }}
                        </span>
                        <span v-if="combination.items.length > 4" class="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-500">+{{ combination.items.length - 4 }}</span>
                      </div>
                    </div>
                    <div class="border-r border-slate-100 px-3 py-2 text-center text-xs font-semibold text-slate-500">{{ combination.items.length }}</div>
                    <div class="border-r border-slate-100 px-3 py-2 text-center font-mono text-[11px] text-slate-500">{{ formatShortDateTime(combination.updatedAt) }}</div>
                    <div class="flex items-center justify-center gap-1 px-2 py-2">
                      <button v-if="productBomCombinationCanEdit(combination)" type="button" class="inline-flex h-7 items-center justify-center rounded-md border border-blue-200 bg-blue-50 px-2 text-xs font-semibold text-blue-600 transition-colors hover:bg-blue-100" @click="openProductBomCombinationEdit(combination, overlayProduct)">编辑</button>
                      <button v-if="productBomCombinationCanEdit(combination)" type="button" class="inline-flex h-7 items-center justify-center rounded-md border border-red-200 bg-red-50 px-2 text-xs font-semibold text-red-600 transition-colors hover:bg-red-100" @click="requestDeleteProductBomCombination(combination, overlayProduct)">删除</button>
                      <span v-if="!productBomCombinationCanEdit(combination)" class="text-xs font-medium text-slate-400">-</span>
                    </div>
                  </div>
                  <div v-if="!overlayProductBomCombinationRows.length" class="border-t border-slate-100 py-12 text-center text-sm font-medium text-slate-400">{{ overlayProductBomCombinationGroup ? '当前BOM部门暂无BOM组合' : '暂无BOM组合' }}</div>
                </div>
              </section>
</template>

<style scoped>
.bom-related-table {
  --bom-base-columns: 52px 150px minmax(180px, 1.1fr) minmax(160px, 1fr) 96px 88px 92px 100px 120px;
  --bom-base-min-width: 1038px;
  --bom-combination-columns: 52px minmax(180px, 0.9fr) minmax(260px, 1.4fr) 120px 96px 108px;
  --bom-combination-min-width: 816px;
}
.bom-related-base-grid {
  grid-template-columns: var(--bom-base-columns);
  min-width: var(--bom-base-min-width);
}
.bom-related-combination-grid {
  grid-template-columns: var(--bom-combination-columns);
  min-width: var(--bom-combination-min-width);
}
</style>
