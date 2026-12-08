<script>
import {computed,ref} from "vue";
import {useModalFocus} from "@/composables/useModalFocus";
import {backdropDismiss as vBackdropDismiss} from '@platform-ui/backdrop-dismiss.js';
import {vFloatingLayer} from './floatingLayerDirective';
import {useProductArchiveWorkspaceContext} from './ProductArchiveWorkspaceContext_web';
import {Check,Copy,Edit3,GripVertical,Loader2,Package,Plus,RotateCcw,Save,Search,ShieldCheck,Trash2,UserRound,X,ChevronDown,ChevronRight,ChevronUp,Filter,AlertTriangle,ArrowRight,Boxes,Minus,Users,Building2} from "@lucide/vue";
export default {directives:{backdropDismiss:vBackdropDismiss,floatingLayer:vFloatingLayer},components:{Check,Copy,Edit3,GripVertical,Loader2,Package,Plus,RotateCcw,Save,Search,ShieldCheck,Trash2,UserRound,X,ChevronDown,ChevronRight,ChevronUp,Filter,AlertTriangle,ArrowRight,Boxes,Minus,Users,Building2},setup(){const context=useProductArchiveWorkspaceContext();const permissionPanel=ref(null),groupPanel=ref(null),combinationPanel=ref(null);
useModalFocus(computed(()=>context.baseBomMaintenanceSourcePicker.open),permissionPanel,{onEscape:context.closeBaseBomMaintenanceSourcePicker});
useModalFocus(computed(()=>context.bomGroupSourcePicker.open),groupPanel,{onEscape:context.closeBomGroupSourcePicker});
useModalFocus(context.productBomCombinationOpen,combinationPanel,{onEscape:context.requestCloseProductBomCombination});
return {...context,permissionPanel,groupPanel,combinationPanel};}};
</script>
<template>
<div
	        v-if="baseBomMaintenanceSourcePicker.open"
	        v-floating-layer="floatingLayerBinding('baseBomMaintenanceSourcePicker')"
	        class="fixed inset-0 flex items-center justify-center bg-slate-950/40 p-4"
	        v-backdrop-dismiss="closeBaseBomMaintenanceSourcePicker"
	      >
	        <section
	          ref="permissionPanel" tabindex="-1" role="dialog" aria-modal="true" aria-label="添加权限来源"
	          class="flex max-h-[calc(100vh-72px)] max-w-[calc(100vw-32px)] flex-col overflow-hidden rounded-md bg-white shadow-xl"
	          :class="baseBomMaintenanceSourcePicker.scope === 'departments' ? 'h-[640px] w-[760px]' : 'h-[560px] w-[560px]'"
	          @click.stop
	          @keydown.esc.stop.prevent="closeBaseBomMaintenanceSourcePicker"
	        >
	          <header class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-100 px-4 py-4">
	            <div class="min-w-0">
	              <h3 class="truncate text-base font-semibold text-slate-900">添加{{ baseBomMaintenanceSourcePickerSection.label }}</h3>
	            </div>
	            <button type="button" class="rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700" @click="closeBaseBomMaintenanceSourcePicker">
	              <X class="h-5 w-5" />
	            </button>
	          </header>

	          <div class="shrink-0 border-b border-slate-100 px-4 py-3">
	            <div class="flex h-10 items-center gap-2 rounded-md border border-slate-200 bg-white px-3">
	              <Search class="h-4 w-4 shrink-0 text-slate-400" />
	              <input
	                ref="baseBomMaintenanceSourceSearchInput"
	                v-model.trim="baseBomMaintenanceSourcePicker.keyword"
	                class="min-w-0 flex-1 border-0 bg-transparent text-sm outline-none placeholder:text-slate-400"
	                :placeholder="baseBomMaintenanceSourceSearchPlaceholder"
	                @keydown="handleBaseBomMaintenanceSourcePickerKeydown"
	              />
	            </div>
	          </div>

	          <div v-if="productPermissionLoading" class="flex min-h-0 flex-1 p-3">
	            <div class="flex min-h-0 flex-1 items-center justify-center rounded-md border border-dashed border-slate-200 bg-slate-50 text-sm font-medium text-slate-400">
	              权限目录加载中...
	            </div>
	          </div>

	          <div v-else-if="baseBomMaintenanceSourcePicker.scope === 'departments'" class="flex min-h-0 flex-1 p-3">
	            <div class="flex min-h-0 flex-1 flex-col overflow-hidden rounded-md border border-slate-200">
	              <div class="grid shrink-0 grid-cols-[minmax(0,1fr)_132px_72px] border-b border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-500">
	                <div>部门</div>
	                <div class="text-center">包含子部门</div>
	                <div class="text-right">人数</div>
	              </div>
	              <div class="min-h-0 flex-1 overflow-y-auto">
	                <div
	                  v-for="row in baseBomMaintenanceSourcePickerRows"
	                  :key="`base-bom-maintenance-departments-${row.id}`"
	                  class="grid min-h-10 cursor-pointer grid-cols-[minmax(0,1fr)_132px_72px] items-center gap-2 border-b border-slate-100 px-3 py-2 last:border-b-0 hover:bg-blue-50/50"
	                  :class="baseBomMaintenanceDepartmentForced(row.id) ? 'bg-slate-50 text-slate-400' : 'text-slate-700'"
	                  @click="toggleBaseBomMaintenanceDepartmentExpanded(row)"
	                >
	                  <div class="flex min-w-0 items-center gap-2" :style="{ paddingLeft: `${Number(row.depth || 0) * 18}px` }">
	                    <input
	                      type="checkbox"
	                      class="h-4 w-4 shrink-0 rounded border-slate-300 text-blue-600 focus:ring-blue-500 disabled:cursor-not-allowed disabled:opacity-60"
	                      :checked="baseBomMaintenanceDepartmentChecked(row.id)"
	                      :disabled="baseBomMaintenanceDepartmentForced(row.id)"
	                      @click.stop
	                      @change="toggleBaseBomMaintenanceDepartmentSource(row)"
	                    />
	                    <ChevronDown
	                      class="h-4 w-4 shrink-0 text-slate-400 transition-transform"
	                      :class="[
	                        row.hasChildren && baseBomMaintenanceExpandedDepartmentIds.has(row.id) ? 'rotate-0' : '-rotate-90',
	                        row.hasChildren ? '' : 'opacity-0',
	                      ]"
	                    />
	                    <span class="min-w-0 truncate text-sm font-medium">{{ row.name }}</span>
	                  </div>
	                  <label class="flex items-center justify-center gap-1.5 text-xs text-slate-500" @click.stop>
	                    <input
	                      type="checkbox"
	                      class="h-4 w-4 rounded border-slate-300 text-blue-600 focus:ring-blue-500 disabled:cursor-not-allowed disabled:opacity-60"
	                      :checked="baseBomMaintenanceDepartmentIncludesChildren(row.id)"
	                      :disabled="baseBomMaintenanceDepartmentForced(row.id)"
	                      @change="setBaseBomMaintenanceDepartmentIncludeSubDepartments(row, $event.target.checked)"
	                    />
	                    <span>包含</span>
	                  </label>
	                  <div class="truncate text-right text-xs text-slate-400">{{ row.meta }}</div>
	                </div>
	                <div v-if="!baseBomMaintenanceSourcePickerRows.length" class="px-3 py-8 text-center text-sm text-slate-400">
	                  无匹配数据
	                </div>
	              </div>
	            </div>
	          </div>

	          <div v-else class="flex min-h-0 flex-1 p-3">
	            <div class="flex min-h-0 flex-1 flex-col overflow-hidden rounded-md border border-slate-200">
	              <div class="grid shrink-0 grid-cols-[minmax(0,1fr)_220px] border-b border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-500">
	                <div>人员</div>
	                <div class="text-right">部门</div>
	              </div>
	              <div class="min-h-0 flex-1 overflow-y-auto">
	                <div
	                  v-for="row in baseBomMaintenanceSourcePickerRows"
	                  :key="`base-bom-maintenance-employees-${row.id}`"
	                  class="grid min-h-12 cursor-pointer grid-cols-[minmax(0,1fr)_220px] items-center gap-3 border-b border-slate-100 px-3 py-2.5 last:border-b-0 hover:bg-blue-50/50"
	                  :class="row.selected ? 'bg-blue-50 text-blue-700' : 'text-slate-700'"
	                  @click="toggleBaseBomMaintenanceEmployeeSource(row)"
	                >
	                  <div class="flex min-w-0 items-center gap-3.5">
	                    <input
	                      type="checkbox"
	                      class="h-4 w-4 shrink-0 rounded border-slate-300 text-blue-600 focus:ring-blue-500"
	                      :checked="baseBomMaintenanceEmployeeChecked(row.id)"
	                      @click.stop
	                      @change="toggleBaseBomMaintenanceEmployeeSource(row)"
	                    />
	                    <span class="min-w-0">
	                      <span class="block truncate text-[15px] font-semibold leading-5">{{ row.name }}</span>
	                    </span>
	                  </div>
	                  <div class="truncate text-right text-xs text-slate-400">{{ row.meta }}</div>
	                </div>
	                <div v-if="!baseBomMaintenanceSourcePickerRows.length" class="px-3 py-8 text-center text-sm text-slate-400">
	                  无匹配数据
	                </div>
	              </div>
	            </div>
	          </div>
	        </section>
	      </div>
<div
	        v-if="bomGroupSourcePicker.open"
	        v-floating-layer="floatingLayerBinding('bomGroupSourcePicker')"
	        class="fixed inset-0 flex items-center justify-center bg-slate-950/40 p-4"
	        v-backdrop-dismiss="closeBomGroupSourcePicker"
	      >
	        <section
	          ref="groupPanel" tabindex="-1" role="dialog" aria-modal="true" aria-label="添加分组来源"
	          class="flex max-h-[calc(100vh-72px)] max-w-[calc(100vw-32px)] flex-col overflow-hidden rounded-md bg-white shadow-xl"
	          :class="bomGroupSourcePicker.scope === 'departments' ? 'h-[640px] w-[760px]' : 'h-[560px] w-[560px]'"
	          @click.stop
	          @keydown.esc.stop.prevent="closeBomGroupSourcePicker"
	        >
	          <header class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-100 px-4 py-4">
	            <div class="min-w-0">
	              <h3 class="truncate text-base font-semibold text-slate-900">添加{{ bomGroupSourcePickerSection.label }}</h3>
	            </div>
	            <button type="button" class="rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700" @click="closeBomGroupSourcePicker">
	              <X class="h-5 w-5" />
	            </button>
	          </header>

	          <div class="shrink-0 border-b border-slate-100 px-4 py-3">
	            <div class="flex h-10 items-center gap-2 rounded-md border border-slate-200 bg-white px-3">
	              <Search class="h-4 w-4 shrink-0 text-slate-400" />
	              <input
	                ref="bomGroupSourceSearchInput"
	                v-model.trim="bomGroupSourcePicker.keyword"
	                class="min-w-0 flex-1 border-0 bg-transparent text-sm outline-none placeholder:text-slate-400"
	                :placeholder="bomGroupSourceSearchPlaceholder"
	                @keydown="handleBomGroupSourcePickerKeydown"
	              />
	            </div>
	          </div>

	          <div v-if="productPermissionLoading" class="flex min-h-0 flex-1 p-3">
	            <div class="flex min-h-0 flex-1 items-center justify-center rounded-md border border-dashed border-slate-200 bg-slate-50 text-sm font-medium text-slate-400">
	              权限目录加载中...
	            </div>
	          </div>

	          <div v-else-if="bomGroupSourcePicker.scope === 'departments'" class="flex min-h-0 flex-1 p-3">
	            <div class="flex min-h-0 flex-1 flex-col overflow-hidden rounded-md border border-slate-200">
	              <div class="grid shrink-0 grid-cols-[minmax(0,1fr)_132px_72px] border-b border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-500">
	                <div>部门</div>
	                <div class="text-center">包含子部门</div>
	                <div class="text-right">人数</div>
	              </div>
	              <div class="min-h-0 flex-1 overflow-y-auto">
	                <div
	                  v-for="row in bomGroupSourcePickerRows"
	                  :key="`bom-departments-${row.id}`"
	                  class="grid min-h-10 cursor-pointer grid-cols-[minmax(0,1fr)_132px_72px] items-center gap-2 border-b border-slate-100 px-3 py-2 last:border-b-0 hover:bg-blue-50/50"
	                  :class="bomGroupDepartmentForced(row.id) ? 'bg-slate-50 text-slate-400' : 'text-slate-700'"
	                  @click="toggleBomGroupDepartmentExpanded(row)"
	                >
	                  <div class="flex min-w-0 items-center gap-2" :style="{ paddingLeft: `${Number(row.depth || 0) * 18}px` }">
	                    <input
	                      type="checkbox"
	                      class="h-4 w-4 shrink-0 rounded border-slate-300 text-blue-600 focus:ring-blue-500 disabled:cursor-not-allowed disabled:opacity-60"
	                      :checked="bomGroupDepartmentChecked(row.id)"
	                      :disabled="bomGroupDepartmentForced(row.id)"
	                      @click.stop
	                      @change="toggleBomGroupDepartmentSource(row)"
	                    />
	                    <ChevronDown
	                      class="h-4 w-4 shrink-0 text-slate-400 transition-transform"
	                      :class="[
	                        row.hasChildren && bomGroupExpandedDepartmentIds.has(row.id) ? 'rotate-0' : '-rotate-90',
	                        row.hasChildren ? '' : 'opacity-0',
	                      ]"
	                    />
	                    <span class="min-w-0 truncate text-sm font-medium">{{ row.name }}</span>
	                  </div>
	                  <label class="flex items-center justify-center gap-1.5 text-xs text-slate-500" @click.stop>
	                    <input
	                      type="checkbox"
	                      class="h-4 w-4 rounded border-slate-300 text-blue-600 focus:ring-blue-500 disabled:cursor-not-allowed disabled:opacity-60"
	                      :checked="bomGroupDepartmentIncludesChildren(row.id)"
	                      :disabled="bomGroupDepartmentForced(row.id)"
	                      @change="setBomGroupDepartmentIncludeSubDepartments(row, $event.target.checked)"
	                    />
	                    <span>包含</span>
	                  </label>
	                  <div class="truncate text-right text-xs text-slate-400">{{ row.meta }}</div>
	                </div>
	                <div v-if="!bomGroupSourcePickerRows.length" class="px-3 py-8 text-center text-sm text-slate-400">
	                  无匹配数据
	                </div>
	              </div>
	            </div>
	          </div>

	          <div v-else class="flex min-h-0 flex-1 p-3">
	            <div class="flex min-h-0 flex-1 flex-col overflow-hidden rounded-md border border-slate-200">
	              <div class="grid shrink-0 grid-cols-[minmax(0,1fr)_220px] border-b border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-500">
	                <div>人员</div>
	                <div class="text-right">部门</div>
	              </div>
	              <div class="min-h-0 flex-1 overflow-y-auto">
	                <div
	                  v-for="row in bomGroupSourcePickerRows"
	                  :key="`bom-employees-${row.id}`"
	                  class="grid min-h-12 cursor-pointer grid-cols-[minmax(0,1fr)_220px] items-center gap-3 border-b border-slate-100 px-3 py-2.5 last:border-b-0 hover:bg-blue-50/50"
	                  :class="row.selected ? 'bg-blue-50 text-blue-700' : 'text-slate-700'"
	                  @click="toggleBomGroupEmployeeSource(row)"
	                >
	                  <div class="flex min-w-0 items-center gap-3.5">
	                    <input
	                      type="checkbox"
	                      class="h-4 w-4 shrink-0 rounded border-slate-300 text-blue-600 focus:ring-blue-500"
	                      :checked="bomGroupEmployeeChecked(row.id)"
	                      @click.stop
	                      @change="toggleBomGroupEmployeeSource(row)"
	                    />
	                    <span class="min-w-0">
	                      <span class="block truncate text-[15px] font-semibold leading-5">{{ row.name }}</span>
	                    </span>
	                  </div>
	                  <div class="truncate text-right text-xs text-slate-400">{{ row.meta }}</div>
	                </div>
	                <div v-if="!bomGroupSourcePickerRows.length" class="px-3 py-8 text-center text-sm text-slate-400">
	                  无匹配数据
	                </div>
	              </div>
	            </div>
	          </div>
	        </section>
	      </div>
<div v-if="productBomCombinationOpen" v-floating-layer="floatingLayerBinding('productBomCombination')" class="fixed inset-0 flex justify-end bg-slate-950/15" role="dialog" aria-modal="true" aria-labelledby="bom-combination-title" v-backdrop-dismiss="requestCloseProductBomCombination">
	        <section ref="combinationPanel" tabindex="-1" class="crm-drawer-slide-in flex h-full w-full min-w-0 flex-col overflow-hidden bg-white shadow-2xl sm:w-[92vw] lg:w-[78vw] lg:max-w-[1180px]" @click.stop @keydown.esc.stop.prevent="requestCloseProductBomCombination">
	          <header class="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-5 py-4">
	            <div class="min-w-0">
	              <h3 id="bom-combination-title" class="truncate text-base font-bold text-slate-950">{{ productBomCombinationMode === 'edit' ? '编辑BOM组合' : '新增BOM组合' }}</h3>
	              <p class="mt-1 truncate text-xs font-medium text-slate-400">{{ productBomCombinationTargetTitle() }}</p>
	            </div>
	            <label class="flex min-w-0 shrink-0 items-center gap-2">
	              <span class="whitespace-nowrap text-xs font-semibold text-slate-600">所属BOM部门 <b class="text-red-500">*</b></span>
	              <select v-model="productBomCombinationForm.bomGroupId" class="h-9 w-[220px] max-w-[42vw] rounded-md border border-slate-200 bg-white px-3 text-sm font-medium text-slate-800 outline-none transition-colors focus:border-blue-400 focus:ring-2 focus:ring-blue-100">
	                <option value="" disabled>请选择BOM部门</option>
	                <option v-for="group in productBomConfiguredGroups" :key="`bom-combination-header-group-${group.id}`" :value="group.id">{{ group.name }}</option>
	              </select>
	            </label>
	          </header>

	          <div class="flex min-h-0 flex-1 flex-col overflow-hidden bg-[#F6F7F9] p-5">
	            <div v-if="productBomCombinationError" class="mb-4 shrink-0 rounded-md border border-red-100 bg-red-50 px-3 py-2 text-sm font-medium text-red-600">{{ productBomCombinationError }}</div>
	            <section class="mb-4 shrink-0 rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
	              <div class="mb-4 flex items-center gap-2">
	                <span class="h-4 w-1 rounded-full bg-blue-600"></span>
	                <Boxes class="h-4 w-4 text-blue-600" />
	                <h4 class="text-sm font-bold text-slate-900">组合信息</h4>
	              </div>
	              <div class="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
	                <label class="block">
	                  <span class="mb-1.5 block text-xs font-semibold text-slate-600">组合名称 <b class="text-red-500">*</b></span>
	                  <input v-model.trim="productBomCombinationForm.name" maxlength="128" class="h-9 w-full rounded-md border border-slate-200 bg-white px-3 text-sm font-medium text-slate-800 outline-none transition-colors focus:border-blue-400 focus:ring-2 focus:ring-blue-100" placeholder="请输入组合名称" />
	                </label>
	                <label class="block">
	                  <span class="mb-1.5 block text-xs font-semibold text-slate-600">备注</span>
	                  <input v-model.trim="productBomCombinationForm.remark" maxlength="5000" class="h-9 w-full rounded-md border border-slate-200 bg-white px-3 text-sm font-medium text-slate-800 outline-none transition-colors focus:border-blue-400 focus:ring-2 focus:ring-blue-100" placeholder="可选" />
	                </label>
	              </div>
	            </section>

	            <section class="flex min-h-0 flex-1 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
	              <div class="mb-4 flex shrink-0 flex-wrap items-center justify-between gap-3">
	                <div class="flex items-center gap-2">
	                  <span class="h-4 w-1 rounded-full bg-blue-600"></span>
	                  <Check class="h-4 w-4 text-blue-600" />
	                  <h4 class="text-sm font-bold text-slate-900">选择组合物料</h4>
	                </div>
	                <div class="text-xs font-semibold text-slate-500">
	                  已选 <span class="text-blue-600">{{ productBomCombinationSelectedCount }}</span> 项
	                </div>
	              </div>
	              <div v-if="productBomCombinationFormWarnings.length" class="mb-4 max-h-24 shrink-0 overflow-auto rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs font-semibold text-amber-800" style="scrollbar-width:thin">
	                <div class="mb-1 flex items-center gap-1.5">
	                  <span class="h-2 w-2 rounded-full bg-amber-500"></span>
	                  以下物料组合数量超过当前产品BOM总数，系统允许保存，后续可用于部门间互相验证。
	                </div>
	                <div class="space-y-1">
	                  <div v-for="warning in productBomCombinationFormWarnings" :key="`bom-combination-form-warning-${warning.materialId}`">
	                    {{ warning.materialCode || warning.materialName }}：需要 {{ productBomQuantityDisplay(warning.requiredQuantity) }}，当前 {{ productBomQuantityDisplay(warning.availableQuantity) }}，超 {{ productBomQuantityDisplay(warning.shortageQuantity) }}
	                  </div>
	                </div>
	              </div>
	              <div class="product-bom-combination-table-scroll min-h-0 flex-1 overflow-auto rounded-md border border-slate-200" style="scrollbar-width:thin">
	                <div class="min-w-[1432px]">
	                <div class="product-bom-combination-grid sticky top-0 z-30 h-9 min-w-[1432px] bg-slate-50 text-center text-xs font-semibold text-slate-500">
	                  <div class="product-bom-combination-left-first border-r border-slate-200 bg-slate-50 px-3 py-2">选择</div>
	                  <div class="product-bom-combination-left-second border-r border-slate-200 bg-slate-50 px-3 py-2">物料名称 / 物料代码</div>
	                  <div class="border-r border-slate-200 px-3 py-2">物料规格</div>
	                  <div class="border-r border-slate-200 px-3 py-2">单位</div>
	                  <div class="border-r border-slate-200 px-3 py-2">物料分类</div>
	                  <div class="border-r border-slate-200 px-3 py-2">来源类型</div>
	                  <div class="border-r border-slate-200 px-3 py-2">一级科目</div>
	                  <div class="border-r border-slate-200 px-3 py-2">二级科目</div>
	                  <div class="border-r border-slate-200 px-3 py-2">三级科目</div>
	                  <div class="product-bom-combination-fixed-block product-bom-combination-fixed-grid h-[76px] border-b border-slate-200 bg-slate-50">
	                    <div class="flex items-center justify-center border-r border-slate-200 px-1 leading-4"><span>BOM<br />总数</span></div>
	                    <div class="flex items-center justify-center border-r border-slate-200 px-1 leading-4"><span>BOM<br />剩余</span></div>
	                    <div class="flex items-center justify-center px-1 leading-4"><span>组合<br />数量</span></div>
	                  </div>
	                </div>
	                <div class="product-bom-combination-grid sticky top-9 z-20 h-10 min-w-[1432px] border-t border-slate-200 bg-white text-center text-xs text-slate-500">
	                  <div class="product-bom-combination-left-first border-r border-slate-100 bg-white px-2 py-1.5">
	                    <button
	                      v-if="productBomCombinationFilterActiveCount"
	                      type="button"
	                      class="inline-flex h-7 items-center gap-1 rounded-md px-1.5 font-semibold text-blue-600 transition-colors hover:bg-blue-50 hover:text-blue-700"
	                      title="清除全部筛选"
	                      @click="clearProductBomCombinationFilters"
	                    >
	                      <X class="h-3.5 w-3.5" />清除
	                    </button>
	                  </div>
	                  <div class="product-bom-combination-left-second border-r border-slate-100 bg-white px-2 py-1.5">
	                    <div class="product-table-search-filter" :class="{ 'is-active': productBomCombinationFilters.keyword }">
	                      <div class="flex h-7 min-w-0 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-2 text-slate-400 transition-colors focus-within:border-blue-400 focus-within:text-blue-600 focus-within:ring-2 focus-within:ring-blue-100">
	                        <Search class="h-3 w-3 shrink-0" />
	                        <input
	                          v-model.trim="productBomCombinationFilters.keyword"
	                          class="min-w-0 flex-1 border-0 bg-transparent text-xs font-semibold text-slate-700 outline-none placeholder:text-slate-400"
                          placeholder="搜索物料名称或物料代码"
	                          @click.stop
	                          @mousedown.stop
	                        />
	                        <button
	                          v-if="productBomCombinationFilters.keyword"
	                          type="button"
	                          class="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700"
	                          title="清除搜索"
	                          @click.stop="productBomCombinationFilters.keyword = ''"
	                        >
	                          <X class="h-3 w-3" />
	                        </button>
	                      </div>
	                    </div>
	                  </div>
	                  <div class="border-r border-slate-100 px-2 py-1.5"></div>
	                  <div class="border-r border-slate-100 px-2 py-1.5"></div>
                  <div
	                    v-for="field in PRODUCT_BOM_COMBINATION_FILTER_FIELDS"
	                    :key="`product-bom-combination-header-filter-${field.key}`"
	                    class="product-table-filter relative border-r border-slate-100 px-2 py-1.5"
	                    data-product-bom-combination-filter-surface
	                    :data-product-bom-combination-filter-key="field.key"
	                    @mousedown.stop
	                    @click.stop
	                  >
	                    <button
	                      type="button"
	                      class="crm-filter-trigger product-table-filter-trigger w-full gap-1 px-1.5 text-xs"
	                      :class="productBomCombinationFilterButtonClass(field.key)"
	                      :title="productBomCombinationFilters[field.key] || field.label"
	                      @click="toggleProductBomCombinationFilter(field.key)"
	                    >
	                      <span class="crm-filter-value">{{ productBomCombinationFilterLabel(field.key) }}</span>
	                      <ChevronDown class="h-3 w-3 shrink-0" />
	                      <span
	                        v-if="productBomCombinationFilters[field.key]"
	                        class="crm-filter-clear"
	                        @click.stop="clearProductBomCombinationFilter(field.key)"
	                      >×</span>
	                    </button>
                    <div v-if="productBomCombinationFilterOpen === field.key" class="crm-filter-menu product-table-filter-menu w-full min-w-[176px]">
	                      <div class="crm-filter-search-wrap">
	                        <input
	                          v-model.trim="productBomCombinationFilterSearch[field.key]"
	                          class="crm-filter-search"
	                          :placeholder="`搜索${field.label}`"
	                          @keydown.stop="onProductBomCombinationFilterKeydown($event, field.key)"
	                        />
	                      </div>
	                      <button
	                        v-for="option in productBomCombinationFilteredFilterOptionsFor(field.key)"
	                        :key="`${field.key}-${option}`"
	                        type="button"
	                        class="crm-filter-option justify-between gap-2"
	                        :class="{ 'is-selected': productBomCombinationFilters[field.key] === option }"
	                        :title="option"
	                        @click="selectProductBomCombinationFilter(field.key, option)"
	                      >
	                        <span class="min-w-0 truncate">{{ option }}</span>
	                        <Check v-if="productBomCombinationFilters[field.key] === option" class="h-3 w-3 shrink-0" />
	                      </button>
	                      <div v-if="!productBomCombinationFilteredFilterOptionsFor(field.key).length" class="crm-filter-empty">无匹配选项</div>
	                    </div>
                  </div>
	                </div>
	                <div
	                  v-for="material in productBomCombinationFilteredBomRows"
	                  :key="`${material.materialId || material.id}-bom-combination-picker-row`"
	                  class="product-bom-combination-grid group min-w-[1432px] cursor-pointer border-t border-slate-100 text-sm text-slate-700 transition-colors hover:bg-blue-50/50"
	                  role="checkbox" tabindex="0" :aria-checked="productBomCombinationSelected(material)" :aria-label="`选择物料 ${material.materialCode}`"
                          @keydown.space.self.prevent="toggleProductBomCombinationMaterial(material)"
                          @keydown.enter.self.prevent="toggleProductBomCombinationMaterial(material)"
                          @click="toggleProductBomCombinationMaterial(material)"
	                >
	                  <div class="product-bom-combination-left-first border-r border-slate-100 bg-white px-3 py-2 text-center transition-colors group-hover:bg-blue-50">
	                    <span v-if="productBomCombinationSelected(material)" class="inline-flex h-5 w-5 items-center justify-center rounded-[4px] bg-blue-600 text-white shadow-sm">
	                      <Check class="h-3 w-3" :stroke-width="3" />
	                    </span>
	                    <span v-else class="inline-flex h-5 w-5 items-center justify-center rounded-[4px] border border-slate-200 bg-white"></span>
	                  </div>
	                  <div class="product-bom-combination-left-second min-w-0 border-r border-slate-100 bg-white px-3 py-2 transition-colors group-hover:bg-blue-50">
	                    <div class="whitespace-normal break-words font-semibold leading-5 text-slate-900">{{ material.materialName || '-' }}</div>
	                    <div class="mt-0.5 whitespace-normal break-all text-xs font-medium leading-4 text-slate-400">{{ material.materialCode || '-' }}</div>
	                  </div>
	                  <div class="min-w-0 border-r border-slate-100 px-3 py-2">
	                    <div class="whitespace-normal break-words" :title="material.materialSpec">{{ material.materialSpec || '-' }}</div>
	                  </div>
	                  <div class="border-r border-slate-100 px-3 py-2 text-center text-xs font-medium text-slate-600">{{ material.unit || '-' }}</div>
	                  <div class="min-w-0 border-r border-slate-100 px-3 py-2 text-center text-xs">{{ material.materialCategory || '-' }}</div>
	                  <div class="min-w-0 border-r border-slate-100 px-3 py-2 text-center text-xs">{{ material.supplyType || '-' }}</div>
	                  <div class="min-w-0 border-r border-slate-100 px-3 py-2 text-center text-xs" :title="material.subjectLevelOne">{{ material.subjectLevelOne || '-' }}</div>
	                  <div class="min-w-0 border-r border-slate-100 px-3 py-2 text-center text-xs" :title="material.subjectLevelTwo">{{ material.subjectLevelTwo || '-' }}</div>
	                  <div class="min-w-0 border-r border-slate-100 px-3 py-2 text-center text-xs" :title="material.subjectLevelThree">{{ material.subjectLevelThree || '-' }}</div>
	                  <div class="product-bom-combination-fixed-block product-bom-combination-fixed-grid bg-white transition-colors group-hover:bg-blue-50">
	                    <div class="border-r border-slate-100 px-2 py-2 text-center text-xs font-semibold text-slate-500">{{ productBomQuantityDisplay(material.quantity) }}</div>
	                    <div
	                      class="border-r border-slate-100 px-2 py-2 text-center text-xs font-semibold"
	                      :class="Number(productBomCombinationRemainingQuantity(material)) < 0 ? 'text-red-600' : 'text-slate-500'"
	                    >
	                      {{ productBomCombinationRemainingQuantity(material) }}
	                    </div>
	                    <div class="px-2 py-1.5 text-center">
	                      <input
	                        :value="productBomCombinationMaterialQuantity(material)"
	                        inputmode="decimal"
	                        class="h-8 w-full rounded-md border bg-white px-2 text-center text-xs font-semibold outline-none transition-colors focus:ring-2 disabled:bg-slate-100 disabled:text-slate-400"
	                        :class="productBomCombinationFormItemHasWarning(material) ? 'border-amber-300 text-amber-700 focus:border-amber-400 focus:ring-amber-100' : 'border-slate-200 text-slate-700 focus:border-blue-300 focus:ring-blue-100'"
	                        :disabled="!productBomCombinationSelected(material)"
	                        @click.stop
	                        @pointerdown.stop
	                        @input="setProductBomCombinationQuantity(material, $event.target.value)"
	                      />
	                    </div>
	                  </div>
	                </div>
	                <div v-if="!productBomCombinationFilteredBomRows.length" class="border-t border-slate-100 py-12 text-center text-sm font-medium text-slate-400">
	                  {{ productBomCombinationTargetBomRows.length ? '没有匹配的物料' : '当前产品暂无产品BOM，请先在产品BOM页面维护' }}
	                </div>
	                </div>
	              </div>
	            </section>
	          </div>

	          <footer class="flex shrink-0 items-center justify-center gap-3 border-t border-slate-200 bg-white px-5 py-3">
	            <button type="button" class="inline-flex h-9 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-4 text-sm font-semibold text-slate-600 hover:bg-slate-50" :disabled="productBomCombinationSaving" @click="requestCloseProductBomCombination">
	              <X class="h-4 w-4" />取消
	            </button>
	            <button
	              type="button"
	              class="inline-flex h-9 items-center gap-1.5 rounded-md bg-blue-600 px-4 text-sm font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-60"
	              :disabled="productBomCombinationSaveDisabled"
	              @click="saveProductBomCombination"
	            >
	              <Loader2 v-if="productBomCombinationSaving" class="h-4 w-4 animate-spin" />
	              <Save v-else class="h-4 w-4" />
	              {{ productBomCombinationSaving ? '保存中...' : '保存' }}
	            </button>
	          </footer>
	        </section>
	      </div>
</template>
