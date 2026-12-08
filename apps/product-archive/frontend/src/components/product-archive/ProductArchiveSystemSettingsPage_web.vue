<script>
import { computed, ref } from "vue";
import {
  Check,
  Copy,
  Edit3,
  GripVertical,
  Loader2,
  Package,
  Plus,
  RotateCcw,
  Save,
  Search,
  ShieldCheck,
  Trash2,
  UserMinus,
  UserRound,
  X,
} from "@lucide/vue";
import { useProductArchiveWorkspaceContext } from "./ProductArchiveWorkspaceContext_web";
import ProductArchiveCategoryMedia_web from "./ProductArchiveCategoryMedia_web.vue";

export default {
  name: "ProductArchiveSystemSettingsPage",
  components: {
    ProductArchiveCategoryMedia_web,
    Check,
    Copy,
    Edit3,
    GripVertical,
    Loader2,
    Package,
    Plus,
    RotateCcw,
    Save,
    Search,
    ShieldCheck,
    Trash2,
    UserMinus,
    UserRound,
    X,
  },
  setup() {
    const context = useProductArchiveWorkspaceContext();
    const permissionPanel = ref("members");
    const showFieldPermissions = computed(() => Boolean(
      context.productPermissionSelectedGroup.value && !context.productPermissionSelectedGroupIsSystemAdmin.value,
    ));
    function selectPermissionGroup(group) {
      if (context.selectedProductPermissionGroupId.value === group.id) return;
      context.selectedProductPermissionGroupId.value = group.id;
      permissionPanel.value = "members";
    }
    return {
      ...context,
      permissionPanel,
      showFieldPermissions,
      selectPermissionGroup,
      Check,
      Copy,
      Edit3,
      GripVertical,
      Loader2,
      Package,
      Plus,
      Save,
      Search,
      ShieldCheck,
      Trash2,
      UserRound,
      X,
    };
  },
};
</script>

<template>
        <div v-if="activeModule === 'systemSettings' && systemSettingsView === 'productArchiveManagement' && !sharedPermissionsOnly" class="shrink-0 border-b border-slate-100 bg-white px-3 py-2">
          <div class="flex flex-wrap gap-2">
            <button
              v-for="tab in productArchiveManagementTabs"
              :key="tab.id"
              type="button"
              class="inline-flex h-8 shrink-0 items-center rounded-md px-3 text-sm font-semibold transition-colors"
              :class="productArchiveSettingsView === tab.id ? 'bg-blue-600 text-white shadow-sm' : 'bg-slate-100 text-slate-600 hover:bg-slate-200 hover:text-slate-900'"
              @click="selectProductArchiveManagementTab(tab)"
            >
              {{ tab.label }}
            </button>
          </div>
        </div>

        <ProductArchiveCategoryMedia_web
          v-if="activeModule === 'systemSettings' && systemSettingsView === 'productArchiveManagement' && productArchiveSettingsView === 'categoryMedia' && productFieldPermissions.canManage"
          :categories="productCategoryRows"
          :request-leave="requestNavigationWithDiscard"
          @guard-change="setCategoryMediaGuard"
        />

        <div v-if="activeModule === 'systemSettings' && systemSettingsView === 'bomManagement'" class="shrink-0 border-b border-slate-200 bg-slate-50 px-3 py-2">
          <div class="flex flex-wrap gap-2">
            <button
              v-for="tab in bomManagementTabs"
              :key="tab.id"
              type="button"
              class="inline-flex h-8 shrink-0 items-center rounded-md px-3 text-sm font-semibold transition-colors"
              :class="bomManagementSettingsView === tab.id ? 'bg-blue-600 text-white shadow-sm' : 'bg-slate-100 text-slate-600 hover:bg-slate-200 hover:text-slate-900'"
              @click="selectBomManagementTab(tab)"
            >
              {{ tab.label }}
            </button>
          </div>
        </div>

        <div v-if="activeModule === 'systemSettings' && systemSettingsView === 'productArchiveManagement' && productArchiveSettingsView === 'map'" class="flex min-h-0 flex-1 flex-col overflow-hidden p-3">
          <p v-if="productFourthCategoryBackendPending" role="status" class="mb-2 shrink-0 text-xs text-slate-500">三级分类待正式发布后可保存，当前可查看界面并填写名称。</p>
          <p v-if="productCategorySaving" role="status" class="mb-2 shrink-0 text-xs text-slate-500">分类正在处理，请稍候…</p>
          <div v-if="productCategoryError" role="alert" class="mb-2 flex shrink-0 items-center gap-3 text-sm text-red-600">
            <span>{{ productCategoryError }}</span>
            <button type="button" class="shrink-0 rounded-md bg-slate-100 px-3 py-1 text-sm text-slate-700 disabled:opacity-50" :disabled="archiveLoading || archiveSaving" @click="reloadProductCategories">重新加载分类</button>
          </div>
          <div v-for="draft in productCategoryUnavailableEdits" :key="draft.kind" class="mb-2 flex shrink-0 items-center gap-2 text-sm text-slate-600">
            <span>{{ draft.label }}已被移除，未保存的名称：</span>
            <input :aria-label="`未保存的${draft.label}名称`" :value="draft.name" readonly class="h-8 min-w-0 rounded-md border border-slate-200 bg-white px-2 text-sm" />
            <button type="button" :disabled="archiveSaving" class="shrink-0 rounded-md bg-slate-100 px-3 py-1 text-sm disabled:opacity-50" @click="discardUnavailableCategoryEdit(draft.kind)">放弃此修改</button>
          </div>
          <fieldset aria-label="产品分类管理" :disabled="archiveLoading || archiveSaving || productCategoryNeedsReload" :aria-busy="productCategorySaving" class="m-0 flex min-h-0 min-w-0 flex-1 overflow-hidden rounded-lg border border-slate-200 bg-white p-0 shadow-sm">
            <aside v-if="!moduleDomainName" class="flex w-1/4 min-w-0 shrink-0 flex-col border-r border-slate-100">
              <header class="shrink-0 border-b border-slate-100 px-4 py-3">
                <div class="flex items-center justify-between">
                  <div class="text-sm font-bold text-slate-900">产品域</div>
                  <div class="text-xs font-medium text-slate-400">{{ productCategoryManagerSummary.firstLevel }} 类</div>
                </div>
              </header>

              <div class="min-h-0 flex-1 overflow-auto p-2">
	                <div
	                  v-for="item in filteredProductCategoryRows"
	                  :key="item.id"
	                  class="mb-2 cursor-pointer select-none rounded-md border bg-white transition-colors"
	                  :class="[selectedProductCategoryId === item.id ? 'border-blue-200 bg-blue-50 text-blue-700 shadow-sm' : 'border-slate-100 text-slate-700 hover:border-slate-200 hover:bg-slate-50', productCategoryDragClass('productDomain', item.id)]"
	                  @dragover="onProductCategoryDragOver('productDomain', item.id, '', $event)"
	                  @drop="dropProductCategory('productDomain', item.id, '', $event)"
	                  @click="selectProductCategory(item.id)"
                    role="group" tabindex="0" :aria-label="`选择产品域：${item.name}`"
                    @keydown.enter.self.prevent="selectProductCategory(item.id)"
	                >
	                  <div class="flex min-h-[60px] flex-col justify-start gap-1 px-3 py-2">
	                    <div class="flex flex-wrap items-start gap-x-2 gap-y-1 xl:flex-nowrap xl:gap-3">
	                      <span
	                        v-if="canDragProductCategory('productDomain', item.id)"
                        :aria-label="`拖动产品域：${item.name}`"
	                        class="category-drag-handle mt-0.5"
	                        draggable="true"
	                        title="拖拽排序"
	                        @dragstart.stop="startProductCategoryDrag('productDomain', item.id, '', $event)"
	                        @dragend="resetProductCategoryDrag"
	                        @click.stop
	                      >
	                        <GripVertical class="h-4 w-4" />
	                      </span>
	                      <div class="min-w-0 flex-1">
                      <input
                        v-if="editingProductCategoryId === item.id"
                        v-model.trim="editingProductCategoryName"
                        aria-label="产品域名称"
                        class="h-8 w-full rounded-md border border-blue-300 bg-white px-2 text-sm font-semibold text-slate-900 outline-none ring-2 ring-blue-100"
                        @keydown.enter="saveEditPrimaryProductCategory(item.id)"
                        @keydown.esc="cancelEditPrimaryProductCategory"
                        @click.stop
                      />
                      <div v-else class="break-words text-sm font-bold leading-6 xl:truncate xl:text-[17px]">{{ item.name }}</div>
                      </div>
                      <div class="flex w-full shrink-0 flex-col items-end xl:w-16">
                      <span v-if="isDefaultProductCategory(item)" class="text-xs leading-7 text-slate-400">固定</span>
                      <div v-else-if="editingProductCategoryId === item.id" class="flex items-center gap-1">
                        <button type="button" class="flex h-7 w-7 items-center justify-center rounded-md bg-blue-600 text-white hover:bg-blue-700" aria-label="保存产品域名称" @click.stop="saveEditPrimaryProductCategory(item.id)">
                          <Check class="h-3.5 w-3.5" />
                        </button>
                        <button type="button" class="flex h-7 w-7 items-center justify-center rounded-md bg-orange-500 text-white hover:bg-orange-600" aria-label="取消编辑产品域" @click.stop="cancelEditPrimaryProductCategory">
                          <X class="h-3.5 w-3.5" />
                        </button>
                      </div>
                      <div v-else-if="pendingDeleteProductCategoryId === item.id" class="flex items-center gap-1">
                        <button type="button" class="rounded-md bg-red-600 px-2 py-1 text-xs font-semibold text-white hover:bg-red-700" @click.stop="confirmRemovePrimaryProductCategory(item.id)">确认</button>
                        <button type="button" class="rounded-md bg-orange-500 px-2 py-1 text-xs font-semibold text-white hover:bg-orange-600" @click.stop="cancelRemovePrimaryProductCategory">取消</button>
                      </div>
                      <div v-else-if="selectedProductCategoryId === item.id" class="flex items-center gap-1">
                        <button type="button" :aria-label="`编辑产品域：${item.name}`" class="flex h-7 w-7 items-center justify-center rounded-md text-blue-600 hover:bg-blue-100" @click.stop="startEditPrimaryProductCategory(item)">
                          <Edit3 class="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          class="flex h-7 w-7 items-center justify-center rounded-md text-red-500 hover:bg-red-50 disabled:cursor-not-allowed disabled:text-slate-300 disabled:hover:bg-transparent"
                          :disabled="!canRemoveProductCategoryLevel('productDomain')"
                          :aria-label="`删除产品域：${item.name}`" @click.stop="requestRemovePrimaryProductCategory(item.id)"
                        >
                          <Trash2 class="h-3.5 w-3.5" />
                        </button>
                      </div>
                      <div v-else class="h-7"></div>
                      </div>
                    </div>
                    <div class="flex items-center justify-between whitespace-nowrap text-[11px] font-medium leading-4 text-slate-400">
                      <span>{{ item.children.length }} 个分类</span>
                      <span>{{ productCategoryProductCount(item.name) }} 个产品</span>
                    </div>
                  </div>
                </div>
                <div v-if="!filteredProductCategoryRows.length" class="py-16 text-center text-sm text-slate-400">暂无匹配分类</div>
              </div>

              <footer class="shrink-0 border-t border-slate-100 p-3">
                <form class="flex flex-col items-stretch gap-2 xl:flex-row xl:items-center" @submit.prevent="addPrimaryProductCategory">
                  <input v-model.trim="productCategoryDraft.name" class="h-8 min-w-0 w-full shrink-0 rounded-md xl:flex-1 border border-slate-200 bg-white px-2 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" placeholder="新增产品域" />
                  <button type="submit" class="flex h-8 shrink-0 items-center justify-center gap-1 rounded-md bg-blue-600 px-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-300" :disabled="!productCategoryDraft.name.trim()">
                    <Plus class="h-3.5 w-3.5" />新增
                  </button>
                </form>
              </footer>
            </aside>

            <aside :class="moduleDomainName ? 'flex-1' : 'w-1/4'" class="flex min-w-0 shrink-0 flex-col border-r border-slate-100">
              <header class="shrink-0 border-b border-slate-100 px-4 py-3">
                <div class="flex items-center justify-between gap-3">
                  <div class="min-w-0">
                    <div class="text-sm font-bold text-slate-900">一级分类</div>
                  </div>
                  <div class="shrink-0 text-xs font-medium text-slate-400">{{ selectedProductCategory?.children?.length || 0 }} 类</div>
                </div>
              </header>

              <div v-if="selectedProductCategory" class="min-h-0 flex-1 overflow-auto p-2">
	                <div
	                  v-for="child in filteredSelectedProductCategoryChildren"
	                  :key="child.id"
	                  class="mb-2 cursor-pointer select-none rounded-md border bg-white transition-colors"
	                  :class="[selectedProductChildCategoryId === child.id ? 'border-blue-200 bg-blue-50 text-blue-700 shadow-sm' : 'border-slate-100 text-slate-700 hover:border-slate-200 hover:bg-slate-50', productCategoryDragClass('levelTwo', child.id, selectedProductCategory.id)]"
	                  @dragover="onProductCategoryDragOver('levelTwo', child.id, selectedProductCategory.id, $event)"
	                  @drop="dropProductCategory('levelTwo', child.id, selectedProductCategory.id, $event)"
	                  @click="selectProductChildCategory(child.id)"
                    role="group" tabindex="0" :aria-label="`选择一级分类：${child.name}`"
                    @keydown.enter.self.prevent="selectProductChildCategory(child.id)"
	                >
	                  <div class="flex min-h-[60px] flex-col justify-start gap-1 px-3 py-2">
	                    <div class="flex flex-wrap items-start gap-x-2 gap-y-1 xl:flex-nowrap xl:gap-3">
	                      <span
	                        v-if="canDragProductCategory('levelTwo', child.id)"
                        :aria-label="`拖动一级分类：${child.name}`"
	                        class="category-drag-handle mt-0.5"
	                        draggable="true"
	                        title="拖拽排序"
	                        @dragstart.stop="startProductCategoryDrag('levelTwo', child.id, selectedProductCategory.id, $event)"
	                        @dragend="resetProductCategoryDrag"
	                        @click.stop
	                      >
	                        <GripVertical class="h-4 w-4" />
	                      </span>
	                      <div class="min-w-0 flex-1">
                      <input
                        v-if="editingProductChildCategoryId === child.id"
                        v-model.trim="editingProductChildCategoryName"
                        aria-label="一级分类名称"
                        class="h-8 w-full rounded-md border border-blue-300 bg-white px-2 text-sm font-semibold text-slate-900 outline-none ring-2 ring-blue-100"
                        @keydown.enter="saveEditChildProductCategory(selectedProductCategory, child.id)"
                        @keydown.esc="cancelEditChildProductCategory"
                        @click.stop
                      />
                      <div v-else class="break-words text-sm font-bold leading-6 xl:truncate xl:text-[17px]">{{ child.name }}</div>
                      </div>
                      <div class="flex w-full shrink-0 flex-col items-end xl:w-16">
                      <span v-if="isDefaultProductCategory(child)" class="text-xs leading-7 text-slate-400">固定</span>
                      <div v-else-if="editingProductChildCategoryId === child.id" class="flex items-center gap-1">
                        <button type="button" class="flex h-7 w-7 items-center justify-center rounded-md bg-blue-600 text-white hover:bg-blue-700" aria-label="保存一级分类名称" @click.stop="saveEditChildProductCategory(selectedProductCategory, child.id)">
                          <Check class="h-3.5 w-3.5" />
                        </button>
                        <button type="button" class="flex h-7 w-7 items-center justify-center rounded-md bg-orange-500 text-white hover:bg-orange-600" aria-label="取消编辑一级分类" @click.stop="cancelEditChildProductCategory">
                          <X class="h-3.5 w-3.5" />
                        </button>
                      </div>
                      <div v-else-if="pendingDeleteProductChildCategoryId === child.id" class="flex items-center gap-1">
                        <button type="button" class="rounded-md bg-red-600 px-2 py-1 text-xs font-semibold text-white hover:bg-red-700" @click.stop="confirmRemoveChildProductCategory(selectedProductCategory, child.id)">确认</button>
                        <button type="button" class="rounded-md bg-orange-500 px-2 py-1 text-xs font-semibold text-white hover:bg-orange-600" @click.stop="cancelRemoveChildProductCategory">取消</button>
                      </div>
                      <div v-else-if="selectedProductChildCategoryId === child.id" class="flex items-center gap-1">
                        <button type="button" :aria-label="`编辑一级分类：${child.name}`" class="flex h-7 w-7 items-center justify-center rounded-md text-blue-600 hover:bg-blue-100" @click.stop="startEditChildProductCategory(child)">
                          <Edit3 class="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          class="flex h-7 w-7 items-center justify-center rounded-md text-red-500 hover:bg-red-50 disabled:cursor-not-allowed disabled:text-slate-300 disabled:hover:bg-transparent"
                          :disabled="!canRemoveProductCategoryLevel('levelTwo', selectedProductCategory)"
                          :aria-label="`删除一级分类：${child.name}`" @click.stop="requestRemoveChildProductCategory(child.id)"
                        >
                          <Trash2 class="h-3.5 w-3.5" />
                        </button>
                      </div>
                      <div v-else class="h-7"></div>
                      </div>
                    </div>
                    <div class="flex items-center justify-between whitespace-nowrap text-[11px] font-medium leading-4 text-slate-400">
                      <span>{{ child.children.length }} 个分类</span>
                      <span>{{ productCategoryProductCount(selectedProductCategory.name, child.name) }} 个产品</span>
                    </div>
                  </div>
                </div>
                <div v-if="!filteredSelectedProductCategoryChildren.length" class="py-16 text-center text-sm text-slate-400">暂无一级分类</div>
              </div>
              <div v-else class="flex flex-1 items-center justify-center text-sm text-slate-400">请先选择产品域</div>

              <footer class="shrink-0 border-t border-slate-100 p-3">
                <form class="flex flex-col items-stretch gap-2 xl:flex-row xl:items-center" @submit.prevent="addChildProductCategory">
                  <input v-model.trim="productChildCategoryDraft.name" class="h-8 min-w-0 w-full shrink-0 rounded-md xl:flex-1 border border-slate-200 bg-white px-2 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100 disabled:bg-slate-100" :disabled="!selectedProductCategory" placeholder="新增一级分类" />
                  <button type="submit" class="flex h-8 shrink-0 items-center justify-center gap-1 rounded-md bg-blue-600 px-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-300" :disabled="!selectedProductCategory || !productChildCategoryDraft.name.trim()">
                    <Plus class="h-3.5 w-3.5" />新增
                  </button>
                </form>
              </footer>
            </aside>

            <section :class="moduleDomainName ? 'flex-1' : 'w-1/4'" class="flex min-w-0 flex-col border-r border-slate-100">
              <header class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-100 px-4 py-3">
                <div class="min-w-0">
                  <div class="text-sm font-bold text-slate-900">二级分类</div>
                </div>
                <div class="shrink-0 text-xs font-medium text-slate-400">{{ selectedProductChildCategory?.children?.length || 0 }} 类</div>
              </header>

              <div v-if="selectedProductCategory && selectedProductChildCategory" class="min-h-0 flex-1 overflow-auto p-2">
	                <div
	                  v-for="third in filteredSelectedProductChildCategoryChildren"
	                  :key="third.id"
	                  class="mb-2 cursor-pointer select-none rounded-md border transition-colors"
	                  :class="[selectedProductThirdCategoryId === third.id ? 'border-blue-200 bg-blue-50 text-blue-700 shadow-sm' : 'border-slate-100 bg-white text-slate-700 hover:border-slate-200 hover:bg-slate-50', productCategoryDragClass('levelThree', third.id, selectedProductChildCategory.id)]"
	                  @dragover="onProductCategoryDragOver('levelThree', third.id, selectedProductChildCategory.id, $event)"
	                  @drop="dropProductCategory('levelThree', third.id, selectedProductChildCategory.id, $event)"
	                  @click="selectProductThirdCategory(third.id)"
                    tabindex="0"
                    role="group"
                    :aria-label="`选择二级分类：${third.name}`"
                    @keydown.enter.self.prevent="selectProductThirdCategory(third.id)"
	                >
	                  <div class="flex min-h-[60px] flex-col justify-start gap-1 px-3 py-2">
	                    <div class="flex flex-wrap items-start gap-x-2 gap-y-1 xl:flex-nowrap xl:gap-3">
	                      <span
	                        v-if="canDragProductCategory('levelThree', third.id)"
                        :aria-label="`拖动二级分类：${third.name}`"
	                        class="category-drag-handle mt-0.5"
	                        draggable="true"
	                        title="拖拽排序"
	                        @dragstart.stop="startProductCategoryDrag('levelThree', third.id, selectedProductChildCategory.id, $event)"
	                        @dragend="resetProductCategoryDrag"
	                        @click.stop
	                      >
	                        <GripVertical class="h-4 w-4" />
	                      </span>
	                      <div class="min-w-0 flex-1">
                      <input
                        v-if="editingProductThirdCategoryId === third.id"
                        v-model.trim="editingProductThirdCategoryName"
                        aria-label="二级分类名称"
                        class="h-8 w-full rounded-md border border-blue-300 bg-white px-2 text-sm font-semibold text-slate-900 outline-none ring-2 ring-blue-100"
                        @keydown.enter="saveEditThirdProductCategory(selectedProductCategory, selectedProductChildCategory, third.id)"
                        @keydown.esc="cancelEditThirdProductCategory"
                        @click.stop
                      />
                      <div v-else class="break-words text-sm font-bold leading-6 xl:truncate xl:text-[17px]">{{ third.name }}</div>
                      </div>
                      <div class="flex w-full shrink-0 flex-col items-end xl:w-16">
                      <span v-if="isDefaultProductCategory(third)" class="text-xs leading-7 text-slate-400">固定</span>
                      <div v-else-if="editingProductThirdCategoryId === third.id" class="flex items-center gap-1">
                        <button type="button" class="flex h-7 w-7 items-center justify-center rounded-md bg-blue-600 text-white hover:bg-blue-700" aria-label="保存二级分类名称" @click.stop="saveEditThirdProductCategory(selectedProductCategory, selectedProductChildCategory, third.id)">
                          <Check class="h-3.5 w-3.5" />
                        </button>
                        <button type="button" class="flex h-7 w-7 items-center justify-center rounded-md bg-orange-500 text-white hover:bg-orange-600" aria-label="取消编辑二级分类" @click.stop="cancelEditThirdProductCategory">
                          <X class="h-3.5 w-3.5" />
                        </button>
                      </div>
                      <div v-else-if="pendingDeleteProductThirdCategoryId === third.id" class="flex items-center gap-1">
                        <button type="button" class="rounded-md bg-red-600 px-2 py-1 text-xs font-semibold text-white hover:bg-red-700" @click.stop="confirmRemoveThirdProductCategory(selectedProductCategory, selectedProductChildCategory, third.id)">确认</button>
                        <button type="button" class="rounded-md bg-orange-500 px-2 py-1 text-xs font-semibold text-white hover:bg-orange-600" @click.stop="cancelRemoveThirdProductCategory">取消</button>
                      </div>
                      <div v-else class="flex items-center gap-1">
                        <button type="button" :aria-label="`编辑二级分类：${third.name}`" class="flex h-7 w-7 items-center justify-center rounded-md text-blue-600 hover:bg-blue-100" @click.stop="startEditThirdProductCategory(third)">
                          <Edit3 class="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          class="flex h-7 w-7 items-center justify-center rounded-md text-red-500 hover:bg-red-50 disabled:cursor-not-allowed disabled:text-slate-300 disabled:hover:bg-transparent"
                          :disabled="!canRemoveProductCategoryLevel('levelThree', selectedProductCategory, selectedProductChildCategory)"
                          :aria-label="`删除二级分类：${third.name}`" @click.stop="requestRemoveThirdProductCategory(third.id)"
                        >
                          <Trash2 class="h-3.5 w-3.5" />
                        </button>
                      </div>
                      </div>
                    </div>
                    <div class="flex items-center justify-between whitespace-nowrap text-[11px] font-medium leading-4 text-slate-400">
                      <span>{{ third.children?.length || 0 }} 个分类</span>
                      <span>{{ productCategoryProductCount(selectedProductCategory.name, selectedProductChildCategory.name, third.name) }} 个产品</span>
                    </div>
                  </div>
                </div>
                <div v-if="!filteredSelectedProductChildCategoryChildren.length" class="py-16 text-center text-sm text-slate-400">暂无二级分类</div>
              </div>
              <div v-else class="flex flex-1 items-center justify-center text-sm text-slate-400">请先选择一级分类</div>

              <footer class="shrink-0 border-t border-slate-100 p-3">
                <form class="flex flex-col items-stretch gap-2 xl:flex-row xl:items-center" @submit.prevent="addThirdProductCategory">
                  <input v-model.trim="productThirdCategoryDraft.name" class="h-8 min-w-0 w-full shrink-0 rounded-md xl:flex-1 border border-slate-200 bg-white px-2 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100 disabled:bg-slate-100" :disabled="!selectedProductChildCategory" placeholder="新增二级分类" />
                  <button type="submit" class="flex h-8 shrink-0 items-center justify-center gap-1 rounded-md bg-blue-600 px-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-300" :disabled="!selectedProductChildCategory || !productThirdCategoryDraft.name.trim()">
                    <Plus class="h-3.5 w-3.5" />新增
                  </button>
                </form>
              </footer>
            </section>

            <section :class="moduleDomainName ? 'flex-1' : 'w-1/4'" class="flex min-w-0 flex-col">
              <header class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-100 px-4 py-3">
                <div class="min-w-0">
                  <div class="text-sm font-bold text-slate-900">三级分类</div>
                </div>
                <div class="shrink-0 text-xs font-medium text-slate-400">{{ selectedProductThirdCategory?.children?.length || 0 }} 类</div>
              </header>

              <div v-if="selectedProductCategory && selectedProductChildCategory && selectedProductThirdCategory" class="min-h-0 flex-1 overflow-auto p-2">
	                <div
	                  v-for="third in filteredSelectedProductThirdCategoryChildren"
	                  :key="third.id"
	                  class="mb-2 cursor-pointer select-none rounded-md border border-slate-100 bg-white text-slate-700 transition-colors hover:border-slate-200 hover:bg-slate-50"
	                  :class="productCategoryDragClass('levelFour', third.id, selectedProductThirdCategory.id)"
	                  @dragover="onProductCategoryDragOver('levelFour', third.id, selectedProductThirdCategory.id, $event)"
	                  @drop="dropProductCategory('levelFour', third.id, selectedProductThirdCategory.id, $event)"
	                  @click="openFourthProductCategoryDetail(third)"
                    tabindex="0"
                    role="group"
                    :aria-label="`查看三级分类：${third.name}`"
                    @keydown.enter.self.prevent="openFourthProductCategoryDetail(third)"
	                >
	                  <div class="flex min-h-[60px] flex-col justify-start gap-1 px-3 py-2">
	                    <div class="flex flex-wrap items-start gap-x-2 gap-y-1 xl:flex-nowrap xl:gap-3">
	                      <span
	                        v-if="canDragProductCategory('levelFour', third.id)"
                        :aria-label="`拖动三级分类：${third.name}`"
	                        class="category-drag-handle mt-0.5"
	                        draggable="true"
	                        title="拖拽排序"
	                        @dragstart.stop="startProductCategoryDrag('levelFour', third.id, selectedProductThirdCategory.id, $event)"
	                        @dragend="resetProductCategoryDrag"
	                        @click.stop
	                      >
	                        <GripVertical class="h-4 w-4" />
	                      </span>
	                      <div class="min-w-0 flex-1">
                      <input
                        v-if="editingProductFourthCategoryId === third.id"
                        v-model.trim="editingProductFourthCategoryName"
                        aria-label="三级分类名称"
                        class="h-8 w-full rounded-md border border-blue-300 bg-white px-2 text-sm font-semibold text-slate-900 outline-none ring-2 ring-blue-100"
                        @keydown.enter="saveEditFourthProductCategory(selectedProductCategory, selectedProductChildCategory, selectedProductThirdCategory, third.id)"
                        @keydown.esc="cancelEditFourthProductCategory"
                        @click.stop
                      />
                      <div v-else class="break-words text-sm font-bold leading-6 xl:truncate xl:text-[17px]">{{ third.name }}</div>
                      </div>
                      <div class="flex w-full shrink-0 flex-col items-end xl:w-16">
                      <span v-if="isDefaultProductCategory(third)" class="text-xs leading-7 text-slate-400">固定</span>
                      <div v-else-if="editingProductFourthCategoryId === third.id" class="flex items-center gap-1">
                        <button type="button" class="flex h-7 w-7 items-center justify-center rounded-md bg-blue-600 text-white hover:bg-blue-700" aria-label="保存三级分类名称" @click.stop="saveEditFourthProductCategory(selectedProductCategory, selectedProductChildCategory, selectedProductThirdCategory, third.id)">
                          <Check class="h-3.5 w-3.5" />
                        </button>
                        <button type="button" class="flex h-7 w-7 items-center justify-center rounded-md bg-orange-500 text-white hover:bg-orange-600" aria-label="取消编辑三级分类" @click.stop="cancelEditFourthProductCategory">
                          <X class="h-3.5 w-3.5" />
                        </button>
                      </div>
                      <div v-else-if="pendingDeleteProductFourthCategoryId === third.id" class="flex items-center gap-1">
                        <button type="button" class="rounded-md bg-red-600 px-2 py-1 text-xs font-semibold text-white hover:bg-red-700" @click.stop="confirmRemoveFourthProductCategory(selectedProductCategory, selectedProductChildCategory, selectedProductThirdCategory, third.id)">确认</button>
                        <button type="button" class="rounded-md bg-orange-500 px-2 py-1 text-xs font-semibold text-white hover:bg-orange-600" @click.stop="cancelRemoveFourthProductCategory">取消</button>
                      </div>
                      <div v-else class="flex items-center gap-1">
                        <button type="button" :aria-label="`编辑三级分类：${third.name}`" class="flex h-7 w-7 items-center justify-center rounded-md text-blue-600 hover:bg-blue-100" @click.stop="startEditFourthProductCategory(third)">
                          <Edit3 class="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          class="flex h-7 w-7 items-center justify-center rounded-md text-red-500 hover:bg-red-50 disabled:cursor-not-allowed disabled:text-slate-300 disabled:hover:bg-transparent"
                          :disabled="!canRemoveProductCategoryLevel('levelFour', selectedProductCategory, selectedProductChildCategory, selectedProductThirdCategory)"
                          :aria-label="`删除三级分类：${third.name}`" @click.stop="requestRemoveFourthProductCategory(third.id)"
                        >
                          <Trash2 class="h-3.5 w-3.5" />
                        </button>
                      </div>
                      </div>
                    </div>
                    <div class="flex items-center justify-end whitespace-nowrap text-[11px] font-medium leading-4 text-slate-400">
                      <span>{{ productCategoryProductCount(selectedProductCategory.name, selectedProductChildCategory.name, selectedProductThirdCategory.name, third.name) }} 个产品</span>
                    </div>
                  </div>
                </div>
                <div v-if="!filteredSelectedProductThirdCategoryChildren.length" class="py-16 text-center text-sm text-slate-400">暂无三级分类</div>
              </div>
              <div v-else class="flex flex-1 items-center justify-center text-sm text-slate-400">请先选择二级分类</div>

              <footer class="shrink-0 border-t border-slate-100 p-3">
                <form class="flex flex-col items-stretch gap-2 xl:flex-row xl:items-center" @submit.prevent="addFourthProductCategory">
                  <input v-model.trim="productFourthCategoryDraft.name" class="h-8 min-w-0 w-full shrink-0 rounded-md xl:flex-1 border border-slate-200 bg-white px-2 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100 disabled:bg-slate-100" :disabled="!selectedProductThirdCategory" placeholder="新增三级分类" />
                  <button type="submit" class="flex h-8 shrink-0 items-center justify-center gap-1 rounded-md bg-blue-600 px-2.5 text-sm font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-300" :disabled="!selectedProductThirdCategory || !productFourthCategoryDraft.name.trim()">
                    <Plus class="h-3.5 w-3.5" />新增
                  </button>
                </form>
              </footer>
            </section>
          </fieldset>
        </div>

        <div v-if="baseBomMaintenanceSettingsVisible" class="min-h-0 flex-1 overflow-hidden p-3">
          <section class="flex h-full min-h-0 flex-col overflow-hidden rounded-md border border-slate-200 bg-white shadow-sm">
            <header class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-100 bg-white px-5 py-3">
              <div class="min-w-0">
                <div class="truncate text-base font-bold text-slate-900">BOM权限</div>
              </div>
              <button
                type="button"
                class="inline-flex h-8 min-w-[82px] items-center justify-center gap-1 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-300"
                :disabled="baseBomMaintenanceSettingsSaving || baseBomMaintenanceSettingsLoading || !baseBomMaintenanceDirty"
                @click="saveBaseBomMaintenanceSettings"
              >
                <Loader2 v-if="baseBomMaintenanceSettingsSaving" class="h-3.5 w-3.5 animate-spin" />
                <span>{{ baseBomMaintenanceSaveButtonText }}</span>
              </button>
            </header>

            <div v-if="baseBomMaintenanceSettingsLoading" class="flex min-h-0 flex-1 items-center justify-center bg-slate-50 text-sm font-medium text-slate-400">
              BOM权限加载中...
            </div>
            <div v-else class="min-h-0 flex-1 overflow-auto bg-slate-50">
              <div class="grid h-full min-h-[520px] min-w-[1120px] grid-cols-[240px_390px_minmax(490px,1fr)] overflow-hidden">
                <aside class="flex min-h-0 flex-col border-r border-slate-200 bg-white">
                  <header class="shrink-0 border-b border-slate-100 px-4 py-3">
                    <div class="text-sm font-bold text-slate-900">权限选择</div>
                  </header>
                  <div class="min-h-0 flex-1 space-y-2 overflow-auto p-3">
                    <button
                      v-for="permission in baseBomPermissionCards"
                      :key="permission.key"
                      type="button"
                      class="w-full rounded-md border px-3 py-3 text-left transition-colors"
                      :class="selectedBaseBomPermissionKey === permission.key ? 'border-blue-300 bg-blue-50 text-blue-700 shadow-sm' : 'border-slate-200 bg-white text-slate-700 hover:border-blue-200 hover:bg-slate-50'"
                      @click="selectBaseBomPermission(permission.key)"
                    >
                      <div class="flex items-center justify-between gap-2">
                        <div class="flex min-w-0 items-center gap-2">
                          <ShieldCheck v-if="permission.key === 'administrator'" class="h-4 w-4 shrink-0" />
                          <UserRound v-else class="h-4 w-4 shrink-0" />
                          <span class="truncate text-sm font-bold">{{ permission.label }}</span>
                        </div>
                        <span class="shrink-0 rounded bg-white px-1.5 py-0.5 text-[11px] font-bold text-slate-500">{{ permission.memberCount }} 人</span>
                      </div>
                      <div class="mt-2 text-xs font-medium leading-5 text-slate-500">{{ permission.description }}</div>
                      <div class="mt-1 text-[11px] font-medium text-slate-400">配置来源 {{ permission.sourceCount }}</div>
                    </button>
                  </div>
                </aside>

                <section class="flex min-h-0 flex-col border-r border-slate-200 bg-slate-50/60">
                  <header class="flex shrink-0 items-center justify-between border-b border-slate-100 bg-white px-4 py-3">
                    <div class="min-w-0">
                      <div class="text-sm font-bold text-slate-900">人员配置</div>
                      <div class="mt-0.5 truncate text-xs font-medium text-slate-400">{{ selectedBaseBomPermission.label }}</div>
                    </div>
                  </header>
                  <div class="min-h-0 flex-1 overflow-auto bg-white">
                    <section
                      v-for="section in BOM_GROUP_SCOPE_SECTIONS"
                      :key="`base-bom-permission-${selectedBaseBomPermissionKey}-${section.key}`"
                      class="border-b border-slate-100"
                    >
                      <header class="flex items-center justify-between bg-slate-50 px-3 py-2.5">
                        <div class="flex items-center gap-2 text-sm font-bold text-slate-800">
                          <component :is="section.icon" class="h-4 w-4 text-slate-500" />
                          <span>{{ section.label }}</span>
                        </div>
                        <button
                          type="button"
                          class="inline-flex h-7 items-center gap-1 rounded-md bg-blue-600 px-2.5 text-xs font-semibold text-white transition-colors hover:bg-blue-700"
                          @click="openBaseBomMaintenanceSourcePicker(section.key)"
                        >
                          <Plus class="h-3.5 w-3.5" />添加
                        </button>
                      </header>
                      <div class="min-h-[74px] px-3 py-3">
                        <div v-if="baseBomMaintenanceScopeItems(section.key).length" class="flex flex-wrap gap-2">
                          <span
                            v-for="item in baseBomMaintenanceScopeItems(section.key)"
                            :key="`base-bom-permission-${selectedBaseBomPermissionKey}-${section.key}-${item.id}`"
                            class="inline-flex min-h-8 max-w-full items-center gap-2 rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-semibold text-slate-700"
                          >
                            <span class="truncate">{{ baseBomMaintenanceScopeLabel(section.key, item) }}</span>
                            <span
                              v-if="section.key === 'departments' && productPermissionScopeItemIncludesSubDepartments(item)"
                              class="shrink-0 rounded-sm border border-amber-300 bg-amber-100 px-1.5 py-0.5 text-[11px] font-semibold leading-none text-amber-700"
                            >含下级</span>
                            <button
                              type="button"
                              class="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-sm text-slate-400 hover:bg-red-50 hover:text-red-500"
                              title="移除配置来源"
                              @click="removeBaseBomMaintenanceScope(section.key, item)"
                            >
                              <X class="h-3 w-3" />
                            </button>
                          </span>
                        </div>
                        <div v-else class="py-2 text-sm font-medium text-slate-400">{{ section.empty }}</div>
                      </div>
                    </section>

                    <section v-if="baseBomMaintenanceExcludedMemberRows.length" class="border-b border-slate-100">
                      <header class="bg-slate-50 px-3 py-2.5 text-sm font-bold text-slate-800">已排除人员</header>
                      <div class="flex flex-wrap gap-2 px-3 py-3">
                        <span
                          v-for="member in baseBomMaintenanceExcludedMemberRows"
                          :key="`excluded-${selectedBaseBomPermissionKey}-${member.id}`"
                          class="inline-flex min-h-8 max-w-full items-center gap-2 rounded-md border border-slate-200 bg-slate-100 px-2.5 py-1 text-xs font-semibold text-slate-400 line-through"
                        >
                          <span class="truncate">{{ member.name }}</span>
                          <button
                            type="button"
                            class="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded text-blue-600 hover:bg-blue-50"
                            title="恢复人员"
                            @click="restoreBaseBomMaintenanceMember(member)"
                          >
                            <RotateCcw class="h-3.5 w-3.5" />
                          </button>
                        </span>
                      </div>
                    </section>
                  </div>
                </section>

                <section class="flex min-h-0 min-w-0 flex-col overflow-hidden bg-white">
                  <header class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-100 px-4 py-3">
                    <div class="flex min-w-0 items-center gap-2">
                      <UserRound class="h-4 w-4 text-blue-600" />
                      <div class="min-w-0">
                        <div class="truncate text-sm font-bold text-slate-900">具体人员</div>
                        <div class="mt-0.5 truncate text-xs font-medium text-slate-400">{{ selectedBaseBomPermission.label }}</div>
                      </div>
                    </div>
                    <div class="shrink-0 rounded-md bg-slate-100 px-2 py-1 text-xs font-semibold text-slate-500">{{ baseBomMaintenanceMemberRows.length }} 人</div>
                  </header>
                  <div class="min-h-0 flex-1 overflow-auto bg-white">
                    <table class="w-full min-w-[640px] table-fixed border-collapse text-sm">
                      <colgroup>
                        <col class="w-[190px]" />
                        <col />
                        <col class="w-[118px]" />
                        <col class="w-[72px]" />
                      </colgroup>
                      <thead class="sticky top-0 z-10 bg-slate-50">
                        <tr class="text-xs text-slate-500">
                          <th class="border-b border-slate-200 px-4 py-2 text-left font-semibold">姓名</th>
                          <th class="border-b border-slate-200 px-3 py-2 text-left font-semibold">所在部门</th>
                          <th class="border-b border-slate-200 px-3 py-2 text-center font-semibold">来源</th>
                          <th class="border-b border-slate-200 px-3 py-2 text-center font-semibold">操作</th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr
                          v-for="(member, memberIndex) in baseBomMaintenanceMemberRows"
                          :key="member.id"
                          class="transition-colors hover:bg-blue-50/50"
                          :class="memberIndex % 2 === 1 ? 'bg-slate-50/45' : 'bg-white'"
                        >
                          <td class="border-b border-slate-100 px-4 py-2">
                            <div class="flex min-w-0 items-center gap-3">
                              <span class="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-blue-50 text-xs font-bold text-blue-700">
                                {{ String(member.name || member.id || '-').slice(0, 1) }}
                              </span>
                              <div class="min-w-0">
                                <div class="truncate text-[14px] font-semibold leading-5 text-slate-900">{{ member.name }}</div>
                                <div class="truncate text-[11px] font-medium text-slate-400">{{ member.id }}</div>
                              </div>
                            </div>
                          </td>
                          <td class="border-b border-slate-100 px-3 py-2">
                            <div class="truncate text-xs font-medium text-slate-600" :title="member.meta">{{ member.meta }}</div>
                          </td>
                          <td class="border-b border-slate-100 px-3 py-2 text-center">
                            <span
                              class="inline-flex h-6 items-center rounded-md border px-2 text-[11px] font-bold"
                              :class="member.sourceLabel === '人员' ? 'border-emerald-200 bg-emerald-50 text-emerald-700' : (member.sourceLabel === '部门' ? 'border-blue-200 bg-blue-50 text-blue-700' : 'border-amber-200 bg-amber-50 text-amber-700')"
                              :title="member.sourceTitle"
                            >{{ member.sourceLabel }}</span>
                          </td>
                          <td class="border-b border-slate-100 px-3 py-2 text-center">
                            <button
                              type="button"
                              class="inline-flex h-7 w-7 items-center justify-center rounded-md text-slate-400 hover:bg-red-50 hover:text-red-600"
                              title="移除人员"
                              @click="removeBaseBomMaintenanceMember(member)"
                            >
                              <X class="h-4 w-4" />
                            </button>
                          </td>
                        </tr>
                        <tr v-if="!baseBomMaintenanceMemberRows.length">
                          <td colspan="4" class="px-3 py-12 text-center text-sm font-medium text-slate-400">暂无人员</td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </section>
              </div>
            </div>
          </section>
        </div>

        <div v-if="bomGroupSettingsVisible" class="min-h-0 flex-1 overflow-hidden p-3">
          <section class="flex h-full min-h-0 overflow-hidden rounded-md border border-slate-200 bg-white shadow-sm">
            <aside class="flex w-[300px] shrink-0 flex-col border-r border-slate-200 bg-slate-50/80">
              <header class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-100 bg-white px-4 py-3">
                <div class="min-w-0">
                  <div class="truncate text-sm font-bold text-slate-900">BOM部门</div>
                </div>
                <div class="shrink-0 text-xs font-semibold text-slate-400">{{ bomGroupSettings.groups.length }} 个</div>
              </header>
              <div class="min-h-0 flex-1 space-y-2 overflow-auto p-3">
                <button
                  v-for="group in bomGroupSettings.groups"
                  :key="group.id"
                  type="button"
                  class="group flex w-full items-center gap-2 rounded-md border px-3 py-2 text-left transition-colors"
                  :class="selectedBomGroup?.id === group.id ? 'border-blue-200 bg-blue-50 text-blue-700 shadow-sm' : 'border-slate-200 bg-white text-slate-700 hover:border-blue-200 hover:bg-white'"
                  @click="selectBomGroup(group)"
                >
                  <span class="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-blue-100 bg-blue-50 text-blue-600">
                    <Package class="h-3.5 w-3.5" />
                  </span>
                  <input
                    v-model.trim="group.name"
                    class="block h-7 min-w-0 flex-1 rounded border border-transparent bg-transparent px-1 text-sm font-bold outline-none transition-colors focus:border-blue-300 focus:bg-white focus:ring-2 focus:ring-blue-100"
                    placeholder="BOM部门名称"
                    @click.stop
                    @focus="selectBomGroup(group)"
                    @keydown.enter.prevent="$event.target.blur()"
                  />
                  <span class="shrink-0 rounded border border-slate-200 bg-white px-1.5 py-0.5 text-[11px] font-bold text-slate-500">来源 {{ bomGroupScopeItems(group, 'departments').length + bomGroupScopeItems(group, 'employees').length }}</span>
                  <button
                    type="button"
                    class="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-slate-400 hover:bg-red-50 hover:text-red-600"
                    @click.stop="removeBomGroup(group)"
                  >
                    <Trash2 class="h-3.5 w-3.5" />
                  </button>
                </button>
                <div v-if="!bomGroupSettings.groups.length" class="rounded-md border border-dashed border-slate-200 bg-white px-4 py-10 text-center text-sm font-medium text-slate-400">
                  暂无BOM部门
                </div>
              </div>
              <footer class="shrink-0 border-t border-slate-100 bg-white p-3">
                <form class="flex items-center gap-2" @submit.prevent="addBomGroup">
                  <input
                    v-model.trim="bomGroupDraftName"
                    class="h-9 min-w-0 flex-1 rounded-md border border-slate-200 bg-white px-2.5 text-sm font-medium text-slate-900 outline-none transition-colors placeholder:text-slate-400 focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
                    placeholder="新增BOM部门"
                  />
                  <button
                    type="submit"
                    class="inline-flex h-9 shrink-0 items-center gap-1 rounded-md bg-blue-600 px-3 text-sm font-semibold text-white transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-300"
                    :disabled="bomGroupSettingsSaving"
                  >
                    <Plus class="h-3.5 w-3.5" />新增
                  </button>
                </form>
              </footer>
            </aside>

            <section class="flex min-w-0 flex-1 flex-col">
              <header class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-100 bg-white px-5 py-3">
                <div class="min-w-0 flex-1">
                  <input
                    v-if="selectedBomGroup"
                    v-model.trim="selectedBomGroup.name"
                    class="h-9 w-full min-w-0 rounded-md border border-slate-200 bg-white px-3 text-base font-semibold text-slate-950 outline-none transition-colors placeholder:text-slate-400 focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
                    placeholder="BOM部门名称"
                    @keydown.enter.prevent="$event.target.blur()"
                  />
                  <div v-else class="truncate text-base font-medium text-slate-900">选择BOM部门</div>
                </div>
                <button
                  v-if="selectedBomGroup || bomGroupDirty"
                  type="button"
                  class="inline-flex h-8 min-w-[82px] items-center justify-center gap-1 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-300"
                  :disabled="bomGroupSettingsSaving || bomGroupSettingsLoading || !bomGroupDirty"
                  @click="saveBomGroupSettings"
                >
                  <Loader2 v-if="bomGroupSettingsSaving" class="h-3.5 w-3.5 animate-spin" />
                  <span>{{ bomGroupSaveButtonText }}</span>
                </button>
              </header>

              <div v-if="bomGroupSettingsLoading" class="flex min-h-0 flex-1 items-center justify-center bg-slate-50 text-sm font-medium text-slate-400">
                BOM分组加载中...
              </div>
              <div v-else-if="selectedBomGroup" class="grid min-h-0 flex-1 grid-cols-[minmax(340px,0.42fr)_minmax(520px,0.58fr)] gap-4 overflow-hidden bg-slate-50 p-4">
                <section class="flex min-h-0 flex-col gap-3 overflow-auto pr-1">
                  <section
                    v-for="section in BOM_GROUP_SCOPE_SECTIONS"
                    :key="section.key"
                    class="overflow-hidden rounded-md border border-slate-200 bg-white shadow-sm"
                  >
                    <header class="flex items-center justify-between border-b border-slate-100 bg-slate-50 px-3 py-2.5">
                      <div class="flex items-center gap-2 text-sm font-bold text-slate-900">
                        <component :is="section.icon" class="h-4 w-4 text-slate-500" />
                        <span>{{ section.label }}</span>
                      </div>
                      <button
                        type="button"
                        class="inline-flex h-7 items-center gap-1 rounded-md bg-blue-600 px-2.5 text-xs font-semibold text-white transition-colors hover:bg-blue-700"
                        @click="openBomGroupSourcePicker(section.key)"
                      >
                        <Plus class="h-3.5 w-3.5" />
                        添加
                      </button>
                    </header>
                    <div class="min-h-[82px] px-3 py-3">
                      <div v-if="bomGroupScopeItems(selectedBomGroup, section.key).length" class="flex flex-wrap gap-2">
                        <span
                          v-for="item in bomGroupScopeItems(selectedBomGroup, section.key)"
                          :key="`${section.key}-${item.id}`"
                          class="inline-flex h-8 max-w-full items-center gap-2 rounded-md border border-slate-200 bg-slate-50 px-2.5 text-xs font-semibold text-slate-700"
                        >
                          <span class="truncate">{{ bomGroupScopeLabel(section.key, item) }}</span>
                          <span
                            v-if="section.key === 'departments' && productPermissionScopeItemIncludesSubDepartments(item)"
                            class="shrink-0 rounded-sm border border-amber-300 bg-amber-100 px-1.5 py-0.5 text-[11px] font-semibold leading-none text-amber-700"
                          >
                            含下级
                          </span>
                          <button
                            type="button"
                            class="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-sm text-slate-400 hover:bg-red-50 hover:text-red-500"
                            @click="removeBomGroupScope(section.key, item)"
                          >
                            <X class="h-3 w-3" />
                          </button>
                        </span>
                      </div>
                      <div v-else class="py-2 text-sm font-medium text-slate-400">{{ section.empty }}</div>
                    </div>
                  </section>
                </section>

                <section class="flex min-h-0 min-w-0 flex-col overflow-hidden rounded-md border border-slate-200 bg-white shadow-sm">
                  <header class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-100 bg-white px-4 py-3">
                    <div class="flex min-w-0 items-center gap-2">
                      <UserRound class="h-4 w-4 text-blue-600" />
                      <div class="min-w-0">
                        <div class="truncate text-sm font-bold text-slate-900">部门成员</div>
                        <div class="mt-0.5 truncate text-xs font-medium text-slate-400">{{ selectedBomGroup?.name || '-' }}</div>
                      </div>
                    </div>
                    <div class="shrink-0 rounded-md bg-slate-100 px-2 py-1 text-xs font-semibold text-slate-500">成员 {{ bomGroupMemberRows.length }}</div>
                  </header>
                  <div class="min-h-0 flex-1 overflow-auto bg-white">
                    <table class="w-full min-w-[620px] table-fixed border-collapse text-sm">
                      <colgroup>
                        <col class="w-[190px]" />
                        <col />
                        <col class="w-[118px]" />
                      </colgroup>
                      <thead class="sticky top-0 z-10 bg-slate-50">
                        <tr class="text-xs text-slate-500">
                          <th class="border-b border-slate-200 px-4 py-2 text-left font-semibold">姓名</th>
                          <th class="border-b border-slate-200 px-3 py-2 text-left font-semibold">所在部门</th>
                          <th class="border-b border-slate-200 px-3 py-2 text-center font-semibold">来源</th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr
                          v-for="(member, memberIndex) in bomGroupMemberRows"
                          :key="member.id"
                          class="transition-colors hover:bg-blue-50/50"
                          :class="memberIndex % 2 === 1 ? 'bg-slate-50/45' : 'bg-white'"
                        >
                          <td class="border-b border-slate-100 px-4 py-2">
                            <div class="flex min-w-0 items-center gap-3">
                              <span class="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-blue-50 text-xs font-bold text-blue-700">
                                {{ String(member.name || member.id || '-').slice(0, 1) }}
                              </span>
                              <div class="min-w-0">
                                <div class="truncate text-[14px] font-semibold leading-5 text-slate-900">{{ member.name }}</div>
                                <div class="truncate text-[11px] font-medium text-slate-400">{{ member.id }}</div>
                              </div>
                            </div>
                          </td>
                          <td class="border-b border-slate-100 px-3 py-2">
                            <div class="truncate text-xs font-medium text-slate-600" :title="member.meta">{{ member.meta }}</div>
                          </td>
                          <td class="border-b border-slate-100 px-3 py-2 text-center">
                            <span
                              class="inline-flex h-6 items-center rounded-md border px-2 text-[11px] font-bold"
                              :class="member.sourceLabel === '人员' ? 'border-emerald-200 bg-emerald-50 text-emerald-700' : (member.sourceLabel === '部门' ? 'border-blue-200 bg-blue-50 text-blue-700' : 'border-amber-200 bg-amber-50 text-amber-700')"
                              :title="member.sourceTitle"
                            >
                              {{ member.sourceLabel }}
                            </span>
                          </td>
                        </tr>
                        <tr v-if="!bomGroupMemberRows.length">
                          <td colspan="3" class="px-3 py-12 text-center text-sm font-medium text-slate-400">暂无成员</td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </section>
              </div>
              <div v-else class="flex min-h-0 flex-1 items-center justify-center bg-slate-50 text-sm font-medium text-slate-400">请先新增或选择一个BOM部门</div>
            </section>
          </section>
        </div>

	        <div v-if="productPermissionSettingsVisible" class="product-permission-workbench min-h-0 flex-1 overflow-hidden p-3">
	          <section class="product-permission-layout flex h-full min-h-0 overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
	            <aside class="product-permission-groups flex min-h-0 w-[232px] shrink-0 flex-col border-r border-slate-100 bg-slate-50/70" :inert="productPermissionSaving || undefined">
		              <header class="flex shrink-0 items-center border-b border-slate-100 bg-white px-4 py-3">
		                <div>
		                  <div class="text-sm font-bold text-slate-900">{{ systemSettingsView === 'systemPermissions' ? '系统权限' : '产品权限组' }}</div>
		                </div>
		              </header>
	              <div v-if="systemSettingsView === 'productArchiveManagement'" class="shrink-0 border-b border-slate-100 bg-white p-2">
	                <div class="flex h-8 items-center gap-2 rounded-md border border-slate-200 bg-slate-50 px-2.5">
	                  <Search class="h-3.5 w-3.5 shrink-0 text-slate-400" />
	                  <input
	                    v-model.trim="productPermissionGroupSearch"
	                    class="min-w-0 flex-1 bg-transparent text-sm font-medium text-slate-900 outline-none placeholder:text-slate-400"
	                    placeholder="搜索权限组"
	                  />
	                </div>
	              </div>
			              <div class="min-h-0 flex-1 overflow-auto p-2">
	                <div
	                  v-if="systemSettingsView === 'systemPermissions' && systemProductPermissionGroup"
	                  class="mb-2 flex w-full items-center gap-2 rounded-md border px-2.5 py-2 text-left transition-colors"
	                  :class="productPermissionGroupCardClass(systemProductPermissionGroup)"
	                  @click="selectedProductPermissionGroupId = systemProductPermissionGroup.id"
	                >
	                  <ShieldCheck class="h-4 w-4 shrink-0 text-blue-600" />
	                  <span class="block h-7 min-w-0 flex-1 truncate px-1 text-sm font-bold leading-7">{{ systemProductPermissionGroup.name }}</span>
	                  <span class="inline-flex h-5 shrink-0 items-center rounded border border-blue-100 bg-white px-1.5 text-[11px] font-bold text-blue-600">固定</span>
	                </div>
	                <div
	                  v-else-if="systemSettingsView === 'systemPermissions'"
	                  class="rounded-md border border-dashed border-slate-200 bg-white px-4 py-10 text-center text-sm font-medium text-slate-400"
	                >
	                  系统管理员权限组不存在
	                </div>
	                <template v-if="systemSettingsView === 'productArchiveManagement'">
	                  <div
	                    v-for="group in filteredProductPermissionGroups"
	                    :key="group.id"
	                    class="mb-2 flex w-full items-center gap-2 rounded-md border px-2.5 py-2 text-left transition-colors"
	                    :class="productPermissionGroupCardClass(group)"
	                    @click="selectPermissionGroup(group)"
	                  >
	                    <ShieldCheck class="h-4 w-4 shrink-0 text-blue-600" />
	                    <input
	                      v-if="productPermissionEditing && group.name !== '系统管理员'"
	                      v-model="group.name"
	                      class="block h-7 min-w-0 flex-1 rounded border border-transparent bg-white/80 px-1 text-sm font-bold outline-none transition-colors focus:border-blue-300 focus:bg-white focus:ring-2 focus:ring-blue-100"
	                      @click.stop
	                      @focus="selectPermissionGroup(group); focusProductPermissionGroupName(group)"
	                      @blur="blurProductPermissionGroupName(group)"
	                      @keydown.enter.prevent="$event.target.blur()"
	                    />
	                    <span v-else class="block h-7 min-w-0 flex-1 truncate px-1 text-sm font-bold leading-7">{{ moduleDomainName && group.name === '系统管理员' ? '本模块管理员' : group.name }}</span>
	                  </div>
	                </template>
		                <div v-if="systemSettingsView === 'productArchiveManagement' && !regularProductPermissionGroups.length && !productPermissionGroupSearch" class="rounded-md border border-dashed border-slate-200 bg-white px-4 py-10 text-center text-sm font-medium text-slate-400">暂无产品权限组</div>
	                <div v-else-if="systemSettingsView === 'productArchiveManagement' && !filteredProductPermissionGroups.length && productPermissionGroupSearch" class="rounded-md border border-dashed border-slate-200 bg-white px-4 py-10 text-center text-sm font-medium text-slate-400">无匹配权限组</div>
		              </div>
	              <footer v-if="systemSettingsView === 'productArchiveManagement' && !productPermissionEditing" class="shrink-0 border-t border-slate-100 bg-white p-3">
	                <form class="flex items-center gap-2" @submit.prevent="addProductPermissionGroup">
	                  <input
	                    v-model.trim="productPermissionGroupDraftName"
	                    class="h-9 min-w-0 flex-1 rounded-md border border-slate-200 bg-white px-2.5 text-sm font-medium text-slate-900 outline-none transition-colors placeholder:text-slate-400 focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
	                    placeholder="新增权限组"
	                  />
	                  <button
	                    type="submit"
	                    class="inline-flex h-9 shrink-0 items-center gap-1 rounded-md bg-blue-600 px-3 text-sm font-semibold text-white transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-300"
	                    :disabled="productPermissionSaving || !productPermissionGroupDraftName.trim()"
	                  >
	                    <Plus class="h-3.5 w-3.5" />新增
	                  </button>
	                </form>
	              </footer>
	            </aside>

            <section class="flex min-h-0 min-w-0 flex-1 flex-col">
	              <header class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-100 px-5 py-3">
	                <div class="flex min-w-0 flex-1 items-center gap-3">
		                  <input
		                    v-if="productPermissionEditing && productPermissionSelectedGroup && !productPermissionSelectedGroupIsSystemAdmin"
		                    v-model="productPermissionSelectedGroup.name"
		                    :disabled="productPermissionSaving"
		                    class="h-10 min-w-0 flex-1 rounded-md border-2 border-blue-400 bg-blue-50/80 px-3 text-base font-semibold text-slate-950 shadow-[0_0_0_3px_rgba(59,130,246,0.10)] outline-none transition-colors placeholder:text-slate-400 focus:border-blue-600 focus:bg-white focus:ring-4 focus:ring-blue-100"
		                    placeholder="权限组名称"
		                    @focus="focusProductPermissionGroupName(productPermissionSelectedGroup)"
		                    @blur="blurProductPermissionGroupName(productPermissionSelectedGroup)"
		                    @keydown.enter.prevent="$event.target.blur()"
		                  />
		                  <div v-else class="flex min-w-0 items-center gap-2">
		                    <div class="truncate text-base font-medium text-slate-900">{{ moduleDomainName && productPermissionSelectedGroupIsSystemAdmin ? '本模块管理员' : productPermissionSelectedGroup?.name || '选择权限组' }}</div>
		                    <span v-if="productPermissionSelectedGroupIsSystemAdmin" class="inline-flex h-5 shrink-0 items-center rounded border border-blue-100 bg-blue-50 px-1.5 text-[11px] font-bold text-blue-600">固定</span>
		                  </div>
	                </div>
		                <div v-if="productPermissionSelectedGroup" class="flex shrink-0 items-center gap-2">
	                  <template v-if="productPermissionEditing">
	                    <button
	                      type="button"
	                      class="inline-flex h-8 items-center gap-1 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white transition-colors hover:bg-blue-700 disabled:bg-slate-300"
	                      :disabled="productPermissionSaving"
	                      @click="saveProductPermissionEdit"
	                    >
	                      <Save class="h-3.5 w-3.5" />{{ productPermissionSaving ? '保存中…' : '保存' }}
	                    </button>
	                    <button
	                      type="button"
	                      class="inline-flex h-8 items-center gap-1 rounded-md border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-600 transition-colors hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
	                      :disabled="productPermissionSaving"
	                      @click="cancelProductPermissionEdit"
	                    >
	                      <X class="h-3.5 w-3.5" />取消
	                    </button>
	                  </template>
	                  <template v-else>
			                  <button
			                    type="button"
			                    class="inline-flex h-8 items-center gap-1 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-300"
		                    :disabled="productPermissionSaving"
		                    @mousedown.prevent
		                    @click="startProductPermissionGroupEdit(productPermissionSelectedGroup)"
	                  >
	                    <Edit3 class="h-3.5 w-3.5" />编辑
	                  </button>
		                  <button
		                    v-if="!productPermissionSelectedGroupIsSystemAdmin"
		                    type="button"
		                    class="inline-flex h-8 items-center gap-1 rounded-md bg-slate-100 px-3 text-xs font-semibold text-slate-600 transition-colors hover:bg-slate-200 disabled:cursor-not-allowed disabled:bg-slate-200 disabled:text-slate-400"
		                    :disabled="productPermissionSaving"
		                    @mousedown.prevent
		                    @click="requestCopyProductPermissionGroup(productPermissionSelectedGroup)"
		                  >
		                    <Copy class="h-3.5 w-3.5" />复制
	                  </button>
		                  <button
		                    v-if="!productPermissionSelectedGroupIsSystemAdmin"
		                    type="button"
		                    class="inline-flex h-8 items-center gap-1 rounded-md bg-red-600 px-3 text-xs font-semibold text-white transition-colors hover:bg-red-700 disabled:cursor-not-allowed disabled:bg-slate-300"
		                    :disabled="productPermissionSaving"
	                    @mousedown.prevent
	                    @click="requestRemoveProductPermissionGroup(productPermissionSelectedGroup)"
		                  >
		                    <Trash2 class="h-3.5 w-3.5" />删除
		                  </button>
	                  </template>
		                </div>
		              </header>

              <div v-if="showFieldPermissions" class="flex shrink-0 gap-2 border-b border-slate-100 px-4 py-2" aria-label="权限组设置">
                <button type="button" class="rounded-md px-3 py-1.5 text-xs font-semibold" :aria-pressed="permissionPanel === 'members'" :class="permissionPanel === 'members' ? 'bg-blue-50 text-blue-700' : 'text-slate-600 hover:bg-slate-50'" @click="permissionPanel = 'members'">成员配置</button>
                <button type="button" class="rounded-md px-3 py-1.5 text-xs font-semibold" :aria-pressed="permissionPanel === 'fields'" :class="permissionPanel === 'fields' ? 'bg-blue-50 text-blue-700' : 'text-slate-600 hover:bg-slate-50'" @click="permissionPanel = 'fields'">{{ sharedPermissionsOnly ? '模块权限' : '字段权限' }}</button>
              </div>

		              <div v-if="productPermissionSelectedGroup" class="min-h-0 flex-1 overflow-auto bg-slate-50 p-3" :inert="productPermissionSaving || undefined">
		                  <section v-if="showFieldPermissions && permissionPanel === 'fields'" class="flex h-full min-h-0 min-w-0 flex-col gap-3 overflow-auto rounded-lg border border-slate-200 bg-white p-3">
			                    <section v-if="!moduleDomainName" class="shrink-0 overflow-hidden rounded-lg border border-blue-100 bg-blue-50/40">
			                      <div class="flex items-center justify-between gap-3 px-3 py-2.5">
			                        <div class="text-sm font-bold text-slate-900">一级模块权限</div>
			                        <div class="text-xs font-semibold text-slate-500">全局生效</div>
			                      </div>
			                      <table class="w-full table-fixed border-collapse bg-white text-sm">
		                        <colgroup>
		                          <col />
		                          <col class="w-[232px]" />
		                        </colgroup>
		                        <thead>
		                          <tr class="bg-blue-50 text-xs font-semibold text-slate-500">
		                            <th class="border-y border-r border-blue-100 px-3 py-2 text-left">模块</th>
		                            <th class="border-y border-blue-100 px-3 py-2 text-center">权限</th>
		                          </tr>
		                        </thead>
		                        <tbody>
		                          <tr v-for="field in productPermissionModuleFields" :key="field.key" class="hover:bg-blue-50/45">
		                            <td class="border-b border-r border-blue-50 px-3 py-2">
		                              <div class="truncate font-semibold text-slate-800">{{ field.label }}</div>
		                            </td>
		                            <td class="border-b border-blue-50 px-3 py-2">
		                              <div class="flex items-center justify-center gap-1.5">
		                                <template v-if="productPermissionEditing">
		                                  <button
		                                    v-for="option in productPermissionOptionsForField(field.key)"
		                                    :key="`${field.key}-${option.value}`"
		                                    type="button"
		                                    class="inline-flex h-7 w-16 items-center justify-center rounded-md border text-xs font-semibold transition-colors"
		                                    :class="productPermissionButtonClass(productPermissionSelectedGroup, field.key, option.value)"
		                                    @click="setProductGroupFieldPermission(productPermissionSelectedGroup, field.key, option.value)"
		                                  >
		                                    {{ option.label }}
		                                  </button>
		                                </template>
		                                <span
		                                  v-else
		                                  class="inline-flex h-7 min-w-16 items-center justify-center rounded-md border px-3 text-xs font-semibold"
		                                  :class="productPermissionDisplayClass(productPermissionSelectedGroup, field.key)"
		                                >
		                                  {{ productPermissionDisplayLabel(productPermissionSelectedGroup, field.key) }}
		                                </span>
		                              </div>
		                            </td>
		                          </tr>
	                              <tr v-if="!productPermissionModuleFields.length">
	                                <td colspan="2" class="px-3 py-8 text-center text-sm font-medium text-slate-400">暂无一级模块权限</td>
	                              </tr>
			                        </tbody>
			                      </table>
		                    </section>

			                    <section v-if="!sharedPermissionsOnly" class="flex min-h-0 flex-1 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white">
			                      <div class="shrink-0 border-b border-slate-100">
			                        <div class="flex items-center justify-between gap-3 px-3 py-2.5">
			                          <div class="text-sm font-bold text-slate-900">产品模块</div>
			                          <div v-if="!moduleDomainName" class="text-xs font-semibold text-slate-500">{{ productPermissionActiveDomainName || '-' }}</div>
			                        </div>
	                            <div v-if="!moduleDomainName" class="flex flex-wrap gap-2 border-t border-slate-100 bg-white px-3 py-2">
	                              <button
	                                v-for="domain in productPermissionDomainTabs"
	                                :key="domain.id"
	                                type="button"
	                                class="inline-flex h-8 max-w-[160px] items-center rounded-md border px-3 text-xs font-semibold transition-colors"
	                                :class="productPermissionActiveDomainName === domain.name ? 'border-blue-600 bg-blue-600 text-white shadow-sm' : 'border-slate-200 bg-white text-slate-600 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700'"
	                                @click="productPermissionActiveDomain = domain.name"
	                              >
	                                <span class="truncate">{{ domain.name }}</span>
	                              </button>
	                              <span v-if="!productPermissionDomainTabs.length" class="inline-flex h-8 items-center text-xs font-semibold text-slate-400">暂无产品域</span>
	                            </div>
			                      </div>
		                      <div class="min-h-0 flex-1 overflow-auto">
		                        <table class="w-full table-fixed border-collapse text-sm">
		                          <colgroup>
		                            <col class="w-[104px]" />
		                            <col />
		                            <col class="w-[232px]" />
		                          </colgroup>
		                          <thead>
		                            <tr class="bg-slate-50 text-xs font-semibold text-slate-500">
		                              <th class="border-b border-r border-slate-200 px-3 py-2 text-left">分组</th>
		                              <th class="border-b border-r border-slate-200 px-3 py-2 text-left">字段</th>
		                              <th class="border-b border-slate-200 px-3 py-2 text-center">权限</th>
		                            </tr>
		                          </thead>
		                          <tbody>
		                            <template v-for="fieldGroup in productPermissionFieldGroups" :key="fieldGroup.name">
		                              <tr
		                                v-for="(field, fieldIndex) in fieldGroup.fields"
		                                :key="field.key"
		                                class="hover:bg-slate-50/70"
		                              >
		                                <td
		                                  v-if="fieldIndex === 0"
		                                  :rowspan="fieldGroup.fields.length"
		                                  class="border-b border-r border-slate-200 bg-slate-50/55 px-3 py-2 align-middle text-xs font-bold text-slate-600"
		                                >
		                                  {{ fieldGroup.name }}
		                                </td>
		                                <td class="border-b border-r border-slate-100 px-3 py-2">
		                                  <div class="truncate font-semibold text-slate-800">{{ field.label }}</div>
		                                </td>
		                                <td class="border-b border-slate-100 px-3 py-2">
		                                  <div class="flex items-center justify-center gap-1.5">
		                                    <template v-if="productPermissionEditing">
		                                      <button
		                                        v-for="option in productPermissionOptionsForField(field.key)"
		                                        :key="`${field.key}-${option.value}`"
		                                        type="button"
		                                        class="inline-flex h-7 w-16 items-center justify-center rounded-md border text-xs font-semibold transition-colors"
		                                        :class="productPermissionButtonClass(productPermissionSelectedGroup, field.key, option.value)"
		                                        @click="setProductGroupFieldPermission(productPermissionSelectedGroup, field.key, option.value)"
		                                      >
		                                        {{ option.label }}
		                                      </button>
		                                    </template>
		                                    <span
		                                      v-else
		                                      class="inline-flex h-7 min-w-16 items-center justify-center rounded-md border px-3 text-xs font-semibold"
		                                      :class="productPermissionDisplayClass(productPermissionSelectedGroup, field.key)"
		                                    >
		                                      {{ productPermissionDisplayLabel(productPermissionSelectedGroup, field.key) }}
		                                    </span>
		                                  </div>
		                                </td>
		                              </tr>
		                            </template>
                                <tr v-if="!productPermissionFieldGroups.length">
                                  <td colspan="3" class="px-3 py-10 text-center text-sm font-medium text-slate-400">当前产品域未启用产品字段</td>
                                </tr>
		                          </tbody>
		                        </table>
		                      </div>
		                    </section>
	                  </section>

                <div v-else class="product-permission-members grid h-full min-h-0 gap-3">
                  <section class="flex min-h-0 min-w-0 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white" aria-label="人员配置">
                    <header class="flex h-11 shrink-0 items-center border-b border-slate-100 px-3 text-sm font-bold text-slate-900">人员配置</header>
                    <div class="min-h-0 flex-1 space-y-2.5 overflow-auto p-3">
                      <section
                        v-for="section in PRODUCT_PERMISSION_SCOPE_SECTIONS"
                        :key="section.key"
                        class="overflow-hidden rounded-lg border border-slate-200 bg-white"
                      >
                        <header class="flex items-center justify-between border-b border-slate-100 px-3 py-3">
                          <div class="flex items-center gap-2 text-sm font-bold text-slate-900">
                            <component :is="section.icon" class="h-4 w-4 text-blue-600" />
                            <span>{{ section.label }}</span>
                          </div>
	                          <button
	                            v-if="productPermissionEditing"
	                            type="button"
	                            class="inline-flex h-7 items-center gap-1 rounded-md border border-blue-100 bg-blue-50 px-2.5 text-xs font-semibold text-blue-700 hover:bg-blue-100"
	                            :aria-label="`添加${section.label}`"
	                            @click="openProductPermissionScopePicker(section.key)"
                          >
                            <Plus class="h-3.5 w-3.5" />添加
                          </button>
                        </header>
                        <div class="min-h-[46px] px-3 py-2.5">
                          <div v-if="productPermissionScopeItems(productPermissionSelectedGroup, section.key).length" class="flex flex-wrap gap-2">
                            <span
                              v-for="item in productPermissionScopeItems(productPermissionSelectedGroup, section.key)"
                              :key="`${section.key}-${item.id}`"
                              class="inline-flex h-7 max-w-full items-center gap-1 rounded-md border border-blue-100 bg-blue-50 px-2.5 text-xs font-semibold text-blue-700"
                            >
                              <span class="truncate">{{ productPermissionScopeLabel(section.key, item) }}</span>
                              <span
                                v-if="section.key === 'departments' && productPermissionScopeItemIncludesSubDepartments(item)"
                                class="shrink-0 rounded-sm border border-amber-300 bg-amber-100 px-1.5 py-0.5 text-[11px] font-semibold leading-none text-amber-700"
                              >
                                含下级
                              </span>
	                              <button
	                                v-if="productPermissionEditing"
	                                type="button"
	                                class="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded text-blue-400 hover:bg-blue-100 hover:text-blue-700"
	                                :aria-label="`移除${productPermissionScopeLabel(section.key, item)}`"
	                                @click="toggleProductPermissionScope(productPermissionSelectedGroup, section.key, item)"
                              >
                                <Trash2 class="h-3 w-3" />
                              </button>
                            </span>
                          </div>
                          <div v-else class="text-sm leading-6 text-slate-500">{{ section.empty }}</div>
                        </div>
                      </section>
                      <section class="overflow-hidden rounded-lg border border-slate-200 bg-white">
                        <header class="flex items-center gap-2 border-b border-slate-100 px-3 py-3 text-sm font-bold text-slate-900">
                          <UserMinus class="h-4 w-4 text-slate-500" />排除
                        </header>
                        <div class="px-3 py-2.5">
                          <div v-if="productPermissionScopeItems(productPermissionSelectedGroup, 'excludedEmployees').length" class="flex flex-wrap gap-2">
                            <span v-for="item in productPermissionScopeItems(productPermissionSelectedGroup, 'excludedEmployees')" :key="item.id" class="inline-flex min-h-7 max-w-full items-center gap-1.5 rounded-md border border-slate-200 bg-slate-50 px-2 text-xs font-semibold text-slate-600">
                              <span class="min-w-0 truncate">{{ productPermissionScopeLabel('excludedEmployees', item) }}</span>
                              <button v-if="productPermissionEditing && productFieldPermissions.supportsMemberExclusions" type="button" class="shrink-0 rounded px-1 py-0.5 text-blue-700 hover:bg-blue-50" :aria-label="`恢复${productPermissionScopeLabel('excludedEmployees', item)}`" @click="restoreProductPermissionMember(item)">恢复</button>
                            </span>
                          </div>
                          <p v-else class="text-sm leading-6 text-slate-500">未排除成员</p>
                          <p v-if="productPermissionEditing && !productFieldPermissions.supportsMemberExclusions" class="mt-1 text-xs leading-5 text-slate-500">后端更新后可排除部门成员</p>
                        </div>
                      </section>
                    </div>
                  </section>

                  <section class="flex min-h-0 min-w-0 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white" aria-label="生效成员">
                    <header class="flex h-11 shrink-0 items-center justify-between gap-2 border-b border-slate-100 px-3">
                      <h3 class="text-sm font-bold text-slate-900">生效成员</h3>
                      <span v-if="productPermissionDirectory.orgRevision !== null" class="rounded-md bg-slate-100 px-2 py-1 text-xs font-semibold tabular-nums text-slate-600">{{ productPermissionMemberRows.length }} 人</span>
                    </header>
                    <div v-if="productPermissionLoading" class="px-3 py-8 text-center text-sm text-slate-500" role="status">正在加载组织目录…</div>
                    <div v-else-if="productPermissionDirectory.orgRevision === null" class="px-3 py-8 text-center text-sm text-slate-500">
                      组织目录未加载
                      <button type="button" class="ml-2 rounded text-blue-700 hover:underline" @click="loadProductPermissionDirectory">重新加载</button>
                    </div>
                    <div v-else class="min-h-0 flex-1 overflow-auto">
                      <table class="w-full table-fixed border-collapse text-left text-sm">
                        <colgroup>
                          <col class="w-[25%]" />
                          <col class="w-[33%]" />
                          <col />
                          <col v-if="productPermissionEditing" class="w-16" />
                        </colgroup>
                        <thead class="sticky top-0 bg-slate-50 text-xs text-slate-600">
                          <tr>
                            <th scope="col" class="border-b border-slate-100 px-3 py-2">姓名</th>
                            <th scope="col" class="border-b border-slate-100 px-2 py-2">所在部门</th>
                            <th scope="col" class="border-b border-slate-100 px-2 py-2">权限来源</th>
                            <th v-if="productPermissionEditing" scope="col" class="border-b border-slate-100 px-2 py-2 text-center">操作</th>
                          </tr>
                        </thead>
                        <tbody>
                          <tr v-for="member in productPermissionMemberRows" :key="member.id" class="border-b border-slate-100 hover:bg-blue-50/50">
                            <td class="px-3 py-2"><div class="truncate font-medium text-slate-900" :title="`${member.name}（${member.id}）`">{{ member.name }}</div></td>
                            <td class="px-2 py-2"><div class="truncate text-xs text-slate-600" :title="member.department">{{ member.department }}</div></td>
                            <td class="px-2 py-2"><div class="truncate text-xs text-slate-600" :title="member.sources">{{ member.sources }}</div></td>
                            <td v-if="productPermissionEditing" class="px-2 py-2 text-center">
                              <button type="button" class="rounded px-1.5 py-0.5 text-xs font-medium text-red-600 hover:bg-red-50 disabled:text-slate-400 disabled:hover:bg-transparent" :disabled="member.byDepartment && !productFieldPermissions.supportsMemberExclusions" :aria-label="`${member.byDepartment ? '排除' : '移除'}${member.name}`" @click="removeProductPermissionMember(member)">{{ member.byDepartment ? '排除' : '移除' }}</button>
                            </td>
                          </tr>
                          <tr v-if="!productPermissionMemberRows.length">
                            <td :colspan="productPermissionEditing ? 4 : 3" class="px-3 py-8 text-center text-sm text-slate-500">暂无生效成员</td>
                          </tr>
                        </tbody>
                      </table>
                    </div>
                  </section>
                </div>
              </div>
              <div v-else class="flex flex-1 items-center justify-center text-sm font-medium text-slate-400">请先新增或选择一个权限组</div>
            </section>
          </section>
        </div>
</template>

<style scoped>
.product-permission-workbench {
  container-type: inline-size;
}

.product-permission-members {
  grid-template-columns: minmax(0, 0.85fr) minmax(0, 1.15fr);
}

@container (max-width: 850px) {
  .product-permission-members {
    height: auto;
    grid-template-columns: minmax(0, 1fr);
  }
}

@container (max-width: 600px) {
  .product-permission-layout {
    display: block;
    overflow: auto;
  }

  .product-permission-groups {
    width: 100%;
    max-height: 250px;
    border-right: 0;
    border-bottom: 1px solid var(--color-slate-200);
  }
}
</style>
