<script setup>
import { isNamedCategory, useDesktopCategoryControls } from '../utils/categoryDesktop'
import { computed, onMounted, onUnmounted, reactive, shallowRef, watch } from "vue";
import { Edit3, FileSpreadsheet, PackagePlus, Plus, Search, Send, ShoppingBag, Trash2 } from "lucide-vue-next";
import { ElMessage, ElMessageBox } from "element-plus";
import { useRoute, useRouter } from "vue-router";
import api from "../api";
import { useAuthStore } from "../stores/auth";
import { missingTempProductReviewFields } from "../utils/tempProductReview";
import TempProductBatchImportDialog from "../components/TempProductBatchImportDialog.vue";

const desktopCategories = useDesktopCategoryControls()

const router = useRouter();
const route = useRoute();
const authStore = useAuthStore();
const loading = shallowRef(false);
const submittingId = shallowRef(null);
const products = shallowRef([]);
const categoryPaths = shallowRef([]);
const total = shallowRef(0);
const activeScope = shallowRef("mine");
const createModeDialogVisible = shallowRef(false);
const batchImportDialogVisible = shallowRef(false);
const CATEGORY_FILTER_ALL = "all";
const CATEGORY_FILTER_UNCATEGORIZED = "__uncategorized__";
const PAGE_SIZES = [20, 50, 100];
function positiveRouteNumber(value, fallback) {
  const parsed = Number.parseInt(String(value || ""), 10);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : fallback;
}
const requestedPageSize = Math.min(positiveRouteNumber(route.query.page_size, 20), 100);
const pagination = reactive({
  page: positiveRouteNumber(route.query.page, 1),
  pageSize: PAGE_SIZES.includes(requestedPageSize) ? requestedPageSize : 20,
});
const filters = reactive({
  keyword: String(route.query.q || ""),
  status: ["temp", "pending", "rejected", "converted"].includes(String(route.query.status || route.query.conversion_status || ""))
    ? String(route.query.status || route.query.conversion_status)
    : "all",
  category1: String(route.query.category1 || CATEGORY_FILTER_ALL),
  category2: String(route.query.category2 || CATEGORY_FILTER_ALL),
  category3: String(route.query.category3 || CATEGORY_FILTER_ALL),
  category4: String(route.query.category4 || CATEGORY_FILTER_ALL),
});
let filterUrlTimer = null;
let loadSequence = 0;
let mounted = false;
const canAccessAllTempProducts = computed(() => authStore.hasPermission("product.admin"));
const scopeTabs = computed(() => [
  { key: "mine", label: "我的临时商品" },
  ...(canAccessAllTempProducts.value ? [{ key: "all", label: "全部临时商品" }] : []),
]);
const scopeDescription = computed(() => activeScope.value === "all"
  ? "查看并维护所有用户新增的临时商品。"
  : "这里只展示你新增的临时商品，可继续维护并提交转正式商品申请。");

function categoryValue(path, level) {
  return Array.isArray(path) ? String(path[level] || "").trim() : "";
}

function matchesCategory(path, level, selected) {
  if (selected === CATEGORY_FILTER_ALL) return true;
  const value = categoryValue(path, level);
  return selected === CATEGORY_FILTER_UNCATEGORIZED ? !value : value === selected;
}

function categoryOptions(level) {
  const rows = categoryPaths.value.filter((path) => {
    for (let parentLevel = 0; parentLevel < level; parentLevel += 1) {
      if (!matchesCategory(path, parentLevel, filters[`category${parentLevel + 1}`])) return false;
    }
    return true;
  });
  return [...new Set(rows.map((path) => categoryValue(path, level)).filter(Boolean))];
}

const category1Options = computed(() => categoryOptions(0));
const category2Options = computed(() => categoryOptions(1));
const category3Options = computed(() => categoryOptions(2));
const category4Options = computed(() => categoryOptions(3).filter(isNamedCategory));
const showSubcategoryColumn = computed(() => desktopCategories.value && category4Options.value.length > 0)
const hasConcreteCategory1 = computed(() => ![
  CATEGORY_FILTER_ALL,
  CATEGORY_FILTER_UNCATEGORIZED,
].includes(filters.category1));
const hasConcreteCategory2 = computed(() => hasConcreteCategory1.value && ![
  CATEGORY_FILTER_ALL,
  CATEGORY_FILTER_UNCATEGORIZED,
].includes(filters.category2));

const hasConcreteCategory3 = computed(() => hasConcreteCategory2.value && ![
  CATEGORY_FILTER_ALL, CATEGORY_FILTER_UNCATEGORIZED,
].includes(filters.category3));

async function loadData() {
  const sequence = ++loadSequence;
  loading.value = true;
  try {
    const response = await api.get("/temp-products", {
      params: {
        scope: activeScope.value,
        page: pagination.page,
        page_size: pagination.pageSize,
        keyword: filters.keyword.trim() || undefined,
        conversion_status: filters.status === "all" ? undefined : filters.status,
        category1: filters.category1 === CATEGORY_FILTER_ALL ? undefined : filters.category1,
        category2: filters.category2 === CATEGORY_FILTER_ALL ? undefined : filters.category2,
        category3: filters.category3 === CATEGORY_FILTER_ALL ? undefined : filters.category3,
        category4: filters.category4 === CATEGORY_FILTER_ALL ? undefined : filters.category4,
      },
    });
    if (sequence !== loadSequence) return;
    const data = response.data || {};
    products.value = Array.isArray(data.items) ? data.items : [];
    categoryPaths.value = Array.isArray(data.category_paths) ? data.category_paths : [];
    total.value = Number(data.total || 0);
    const lastPage = Math.max(1, Math.ceil(total.value / pagination.pageSize));
    if (pagination.page > lastPage) {
      pagination.page = lastPage;
      syncFilterUrl();
      await loadData();
    }
  } finally {
    if (sequence === loadSequence) loading.value = false;
  }
}

function currentListQuery() {
  const query = {};
  if (activeScope.value === "all") query.scope = "all";
  if (filters.keyword) query.q = filters.keyword;
  if (filters.status !== "all") query.status = filters.status;
  if (filters.category1 !== CATEGORY_FILTER_ALL) query.category1 = filters.category1;
  if (filters.category2 !== CATEGORY_FILTER_ALL) query.category2 = filters.category2;
  if (filters.category3 !== CATEGORY_FILTER_ALL) query.category3 = filters.category3;
  if (filters.category4 !== CATEGORY_FILTER_ALL) query.category4 = filters.category4;
  query.page = pagination.page;
  query.page_size = pagination.pageSize;
  return query;
}

async function selectScope(scope) {
  if (scope === "all" && !canAccessAllTempProducts.value) return;
  activeScope.value = scope;
  pagination.page = 1;
  const query = currentListQuery();
  await router.replace({ path: route.path, query });
  await loadData();
}

function handleCategoryChange(level) {
  if (level < 2) filters.category2 = CATEGORY_FILTER_ALL;
  if (level < 4) filters.category4 = CATEGORY_FILTER_ALL;
  if (level < 3) filters.category3 = CATEGORY_FILTER_ALL;
}

function syncFilterUrl() {
  router.replace({ path: route.path, query: currentListQuery() });
}

async function handlePageChange(page) {
  pagination.page = page;
  syncFilterUrl();
  await loadData();
}

async function handlePageSizeChange(pageSize) {
  pagination.pageSize = pageSize;
  pagination.page = 1;
  syncFilterUrl();
  await loadData();
}

function listRoute(path, extraQuery = {}) {
  return { path, query: { ...currentListQuery(), ...extraQuery } };
}

function statusLabel(item) {
  if (item.converted) return "已转正式";
  if (item.conversion_status === "pending") return "待审核";
  if (item.conversion_status === "rejected") return "已驳回";
  return "待提交";
}

function formatPrice(value) {
  if (value == null) return "--";
  return `¥${Number(value).toLocaleString("zh-CN", { minimumFractionDigits: 2 })}`;
}

function formatDate(value) {
  if (!value) return "--";
  return String(value).replace("T", " ").substring(0, 16);
}

function imageUrls(item) {
  if (Array.isArray(item?.image_urls)) return item.image_urls.filter(Boolean);
  const value = item?.image_url;
  if (Array.isArray(value)) return value.filter(Boolean);
  if (!value) return [];
  const text = String(value).trim();
  if (!text.startsWith("[")) return [text];
  try {
    const parsed = JSON.parse(text);
    return Array.isArray(parsed) ? parsed.filter(Boolean) : [];
  } catch { return []; }
}

function firstImage(item) {
  return imageUrls(item)[0] || "";
}

function categoryLevel(item, level) {
  if (level === 3 && !isNamedCategory(item?.category_path?.[3])) return "";
  if (Array.isArray(item?.category_path) && item.category_path[level]) return item.category_path[level];
  if (level === 2 && !item?.category_path?.length && item?.category) return item.category;
  return "--";
}

async function submitConversion(item) {
  if (item.conversion_status === "pending") {
    ElMessage.info("该商品已提交，正在等待产品档案审核");
    return;
  }
  const missing = missingTempProductReviewFields(item);
  if (missing.length) {
    try {
      await ElMessageBox.confirm(
        `提交审核前需要补齐：${missing.join("、")}`,
        "商品资料未完整",
        { confirmButtonText: "去完善资料", cancelButtonText: "取消", type: "warning" },
      );
      router.push(listRoute(`/temp-products/edit/${item.id}`, { submit: "1" }));
    } catch {}
    return;
  }
  try {
    await ElMessageBox.confirm(
      `确定把「${item.name}」提交转正式商品审核吗？`,
      item.conversion_status === "rejected" ? "重新提交审核" : "提交转正审核",
      { confirmButtonText: "提交审核", cancelButtonText: "取消", type: "warning" },
    );
  } catch { return; }
  submittingId.value = item.id;
  try {
    const response = await api.post(`/temp-products/${item.id}/conversion-request`, {
      note: item.conversion_status === "rejected" ? "根据审核意见完善后重新提交" : "从临时商品列表提交",
      target_category_id: item.target_category_id || undefined,
      target_mall_catalog_id: item.target_mall_catalog_id || undefined,
    });
    ElMessage.success(response.message || "已提交转正式审核");
    await loadData();
  } finally { submittingId.value = null; }
}

async function removeProduct(item) {
  try {
    await ElMessageBox.confirm(`确定删除临时商品「${item.name}」吗？`, "删除临时商品", {
      confirmButtonText: "删除", cancelButtonText: "取消", type: "warning",
    });
  } catch { return; }
  await api.delete(`/temp-products/${item.id}`);
  ElMessage.success("已删除临时商品");
  await loadData();
}

function openCreateModeDialog() {
  createModeDialogVisible.value = true;
}

function chooseManualCreate() {
  createModeDialogVisible.value = false;
  router.push('/temp-products/edit');
}

function chooseBatchCreate() {
  createModeDialogVisible.value = false;
  batchImportDialogVisible.value = true;
}

async function handleBatchCompleted() {
  await loadData();
}

onMounted(() => {
  if (route.query.scope === "all" && canAccessAllTempProducts.value) activeScope.value = "all";
  if (!hasConcreteCategory1.value) {
    filters.category2 = CATEGORY_FILTER_ALL;
    filters.category3 = CATEGORY_FILTER_ALL;
  } else if (!hasConcreteCategory2.value) {
    filters.category3 = CATEGORY_FILTER_ALL;
  }
  if (!hasConcreteCategory3.value || !isNamedCategory(filters.category4)) filters.category4 = CATEGORY_FILTER_ALL;
  mounted = true;
  loadData();
});

watch(filters, () => {
  if (!mounted) return;
  window.clearTimeout(filterUrlTimer);
  filterUrlTimer = window.setTimeout(() => {
    pagination.page = 1;
    syncFilterUrl();
    loadData();
  }, 300);
}, { deep: true, flush: "sync" });

onUnmounted(() => window.clearTimeout(filterUrlTimer));
</script>

<template>
  <div class="temp-products-page">
    <header class="page-head">
      <div>
        <span class="eyebrow">个人商品库</span>
        <h1><PackagePlus :size="21" />我的临时商品</h1>
        <p>{{ scopeDescription }}</p>
      </div>
      <el-button type="primary" size="large" @click="openCreateModeDialog"><Plus :size="16" />新增临时商品</el-button>
    </header>

    <section class="list-panel">
      <nav v-if="canAccessAllTempProducts" class="scope-tabs" aria-label="临时商品查看范围">
        <button
          v-for="tab in scopeTabs"
          :key="tab.key"
          type="button"
          class="scope-tab"
          :class="{ active: activeScope === tab.key }"
          :aria-current="activeScope === tab.key ? 'page' : undefined"
          @click="selectScope(tab.key)"
        >
          {{ tab.label }}
        </button>
      </nav>
      <div class="panel-head">
        <strong>{{ activeScope === 'all' ? '全部临时商品' : '我的临时商品' }}</strong>
        <span>共 {{ total }} 件</span>
      </div>

      <div class="table-scroll" v-loading="loading">
        <table class="product-table">
          <thead>
            <tr><th>序号</th><th>临时商品</th><th scope="col" class="desktop-product-type">产品类型（临时）</th><th>一级分类</th><th>二级分类</th><th>三级分类</th><th v-if="showSubcategoryColumn">子分类</th><th>价格</th><th>创建人 / 提交</th><th>状态</th><th>更新时间</th><th>操作</th></tr>
            <tr class="table-filter-row">
              <th></th>
              <th><label class="column-search"><Search :size="13" /><input v-model="filters.keyword" type="search" placeholder="搜索商品、品牌或型号" aria-label="搜索商品名称、品牌、型号、分类或产品类型（临时）" /></label></th>
              <th class="desktop-product-type"></th>
              <th>
                <el-select v-model="filters.category1" class="column-select" aria-label="按一级分类筛选" @change="handleCategoryChange(1)">
                  <el-option label="全部一级分类" :value="CATEGORY_FILTER_ALL" />
                  <el-option label="未分类" :value="CATEGORY_FILTER_UNCATEGORIZED" />
                  <el-option v-for="option in category1Options" :key="option" :label="option" :value="option" />
                </el-select>
              </th>
              <th>
                <el-select v-model="filters.category2" class="column-select" aria-label="按二级分类筛选" :disabled="!hasConcreteCategory1" @change="handleCategoryChange(2)">
                  <el-option label="全部二级分类" :value="CATEGORY_FILTER_ALL" />
                  <el-option label="未分类" :value="CATEGORY_FILTER_UNCATEGORIZED" />
                  <el-option v-for="option in category2Options" :key="option" :label="option" :value="option" />
                </el-select>
              </th>
              <th>
                <el-select v-model="filters.category3" class="column-select" aria-label="按三级分类筛选" :disabled="!hasConcreteCategory2" @change="handleCategoryChange(3)">
                  <el-option label="全部三级分类" :value="CATEGORY_FILTER_ALL" />
                  <el-option label="未分类" :value="CATEGORY_FILTER_UNCATEGORIZED" />
                  <el-option v-for="option in category3Options" :key="option" :label="option" :value="option" />
                </el-select>
              </th>
              <th v-if="showSubcategoryColumn">
                <el-select v-model="filters.category4" class="column-select" aria-label="按子分类筛选" :disabled="!hasConcreteCategory3">
                  <el-option label="全部子分类" :value="CATEGORY_FILTER_ALL" />
                  <el-option label="不细分" :value="CATEGORY_FILTER_UNCATEGORIZED" />
                  <el-option v-for="option in category4Options" :key="option" :label="option" :value="option" />
                </el-select>
              </th>
              <th></th>
              <th></th>
              <th>
                <el-select v-model="filters.status" class="column-select" aria-label="按状态筛选">
                  <el-option label="全部状态" value="all" />
                  <el-option label="待提交" value="temp" />
                  <el-option label="待审核" value="pending" />
                  <el-option label="已驳回" value="rejected" />
                  <el-option label="已转正式" value="converted" />
                </el-select>
              </th>
              <th></th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(item, index) in products" :key="item.id" @click="router.push(listRoute(`/temp-products/${item.id}`))">
              <td class="index-cell">{{ (pagination.page - 1) * pagination.pageSize + index + 1 }}</td>
              <td><div class="product-cell"><div class="thumb"><el-image v-if="firstImage(item)" :src="firstImage(item)" fit="cover" /><PackagePlus v-else :size="20" /></div><div><strong>{{ item.name }}</strong><span>{{ [item.brand, item.model, item.sku].filter(Boolean).join(' · ') || '品牌型号待补充' }}</span></div></div></td>
              <td class="desktop-product-type"><strong class="plain-value category-path">{{ item.product_type || '未填写' }}</strong></td>
              <td><strong class="plain-value category-path">{{ categoryLevel(item, 0) }}</strong></td>
              <td><strong class="plain-value category-path">{{ categoryLevel(item, 1) }}</strong></td>
              <td><strong class="plain-value category-path">{{ categoryLevel(item, 2) }}</strong></td>
              <td v-if="showSubcategoryColumn"><strong class="plain-value category-path">{{ categoryLevel(item, 3) }}</strong></td>
              <td><strong class="price-value">{{ formatPrice(item.guide_price) }}</strong><span class="sub-value">成本 {{ formatPrice(item.cost_price) }}</span></td>
              <td><strong class="plain-value">{{ item.creator_name || '--' }}</strong><span class="sub-value">{{ item.conversion_requester_name ? `提交：${item.conversion_requester_name}` : '尚未提交申请' }}</span></td>
              <td><span class="status-badge" :class="`is-${item.conversion_status}`">{{ statusLabel(item) }}</span></td>
              <td class="date-cell">{{ formatDate(item.updated_at) }}</td>
              <td><div class="row-actions" @click.stop>
                <el-tooltip v-if="!item.converted && item.conversion_status !== 'pending'" content="编辑" placement="top"><button type="button" @click="router.push(listRoute(`/temp-products/edit/${item.id}`))"><Edit3 :size="15" /></button></el-tooltip>
                <el-tooltip v-if="!item.converted" :content="item.conversion_status === 'pending' ? '等待审核' : '提交转正式审核'" placement="top"><button type="button" class="submit" :disabled="item.conversion_status === 'pending' || submittingId === item.id" @click="submitConversion(item)"><Send :size="15" /></button></el-tooltip>
                <el-tooltip v-else-if="item.converted_product_id" content="查看正式商品" placement="top"><button type="button" class="success" @click="router.push(`/product/${item.converted_product_id}`)"><ShoppingBag :size="15" /></button></el-tooltip>
                <el-tooltip v-if="!item.converted && item.conversion_status !== 'pending'" content="删除" placement="top"><button type="button" class="danger" @click="removeProduct(item)"><Trash2 :size="15" /></button></el-tooltip>
              </div></td>
            </tr>
            <tr v-if="!loading && !products.length"><td :colspan="showSubcategoryColumn ? 12 : 11" class="empty-cell">当前没有临时商品</td></tr>
          </tbody>
        </table>
      </div>
      <div v-if="total" class="pagination-bar">
        <el-pagination
          :current-page="pagination.page"
          :page-size="pagination.pageSize"
          :page-sizes="PAGE_SIZES"
          :total="total"
          layout="total, sizes, prev, pager, next, jumper"
          @current-change="handlePageChange"
          @size-change="handlePageSizeChange"
        />
      </div>
    </section>

    <el-dialog
      v-model="createModeDialogVisible"
      title="新增临时商品"
      width="520px"
      class="temp-product-create-mode-dialog"
      :close-on-click-modal="false"
    >
      <p class="create-mode-copy">请选择录入方式，手动录入会打开原来的临时商品编辑页。</p>
      <div class="create-mode-options">
        <button type="button" class="create-mode-option" @click="chooseManualCreate">
          <span class="create-mode-icon manual"><Plus :size="20" /></span>
          <span class="create-mode-text"><strong>手动录入</strong><small>逐个填写临时商品资料，适合少量新增</small></span>
          <span class="create-mode-arrow">进入</span>
        </button>
        <button type="button" class="create-mode-option" @click="chooseBatchCreate">
          <span class="create-mode-icon batch"><FileSpreadsheet :size="20" /></span>
          <span class="create-mode-text"><strong>批量新增</strong><small>下载 Excel 模板，一次新增多个临时商品</small></span>
          <span class="create-mode-arrow">选择文件</span>
        </button>
      </div>
    </el-dialog>

    <TempProductBatchImportDialog v-model="batchImportDialogVisible" @completed="handleBatchCompleted" />
  </div>
</template>

<style scoped>
.temp-products-page { min-height: 100%; color: #111827; --border: #e2e8f0; --muted: #64748b; --accent: #2563eb; }
.page-head { display: flex; min-height: 82px; align-items: center; justify-content: space-between; gap: 18px; margin-bottom: 12px; border: 1px solid var(--border); border-radius: 8px; background: #fff; padding: 14px 18px; }
.eyebrow { color: var(--accent); font-size: 12px; font-weight: 700; }
.page-head h1 { display: flex; align-items: center; gap: 8px; margin: 4px 0 0; font-size: 20px; }
.page-head p { margin: 5px 0 0; color: var(--muted); font-size: 13px; }
.page-head :deep(.el-button) { margin: 0; border-radius: 6px; font-weight: 700; }
.list-panel { overflow: hidden; border: 1px solid var(--border); border-radius: 8px; background: #fff; }
.scope-tabs { display: flex; min-height: 45px; align-items: end; gap: 22px; border-bottom: 1px solid var(--border); padding: 0 14px; }
.scope-tab { position: relative; height: 44px; border: 0; background: transparent; padding: 0 3px; color: #64748b; font-size: 13px; font-weight: 650; cursor: pointer; }
.scope-tab::after { position: absolute; right: 0; bottom: -1px; left: 0; height: 2px; background: transparent; content: ""; }
.scope-tab:hover { color: #2563eb; }
.scope-tab.active { color: #1d4ed8; font-weight: 750; }
.scope-tab.active::after { background: #2563eb; }
.panel-head { display: flex; min-height: 46px; align-items: center; justify-content: space-between; gap: 12px; border-bottom: 1px solid var(--border); background: #f8fafc; padding: 8px 12px; }
.panel-head strong { color: #1e293b; font-size: 14px; }
.panel-head span { color: var(--muted); font-size: 12px; font-weight: 700; }
.table-scroll { min-height: 390px; overflow: auto; }
.product-table { width: 100%; min-width: 1120px; border-collapse: separate; border-spacing: 0; text-align: left; }
.product-table th { position: sticky; top: 0; z-index: 2; border-bottom: 1px solid var(--border); background: #f8fafc; padding: 10px 12px; color: var(--muted); font-size: 11px; font-weight: 700; text-align: center; }
.table-filter-row th { top: 36px; height: 38px; padding: 5px 7px; background: #fff; }
.column-search { display: flex; height: 27px; align-items: center; gap: 6px; border: 1px solid #d8e0e9; border-radius: 5px; padding: 0 7px; color: #94a3b8; }
.column-search:focus-within { border-color: #93c5fd; box-shadow: 0 0 0 2px #dbeafe; }
.column-search input { min-width: 0; flex: 1; border: 0; outline: 0; color: #334155; background: transparent; font-size: 11px; text-align: center; }
.column-select { width: 100%; }
.column-select :deep(.el-select__wrapper) { min-height: 27px; border-radius: 5px; box-shadow: 0 0 0 1px #d8e0e9 inset; }
.column-select :deep(.el-select__selected-item) { font-size: 11px; font-weight: 600; text-align: center; }
.product-table td { border-bottom: 1px solid #f1f5f9; padding: 11px 12px; color: #475569; font-size: 12px; vertical-align: middle; }
.product-table tbody tr { cursor: pointer; transition: background .14s ease; }
.product-table tbody tr:nth-child(even) { background: #fafbfc; }
.product-table tbody tr:hover { background: #f3f7fc; }
.index-cell { width: 56px; text-align: center; color: #94a3b8 !important; }
.product-cell { display: flex; min-width: 250px; align-items: center; gap: 10px; }
.thumb { display: grid; width: 42px; height: 42px; flex-shrink: 0; place-items: center; overflow: hidden; border: 1px solid var(--border); border-radius: 6px; background: #f8fafc; color: #94a3b8; }
.thumb :deep(.el-image) { width: 100%; height: 100%; }
.product-cell strong, .product-cell span, .plain-value, .sub-value, .price-value { display: block; max-width: 250px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.product-cell strong { color: #17345e; font-size: 13px; }
.product-cell span, .sub-value { margin-top: 4px; color: var(--muted); font-size: 11px; }
.plain-value { color: #334155; font-weight: 650; }
.price-value { color: #be123c; font-size: 13px; font-variant-numeric: tabular-nums; }
.status-badge { display: inline-flex; border-radius: 999px; background: #f1f5f9; padding: 4px 8px; color: #475569; font-weight: 700; }
.status-badge.is-pending { background: #fff7ed; color: #c2410c; }
.status-badge.is-rejected { background: #fff1f2; color: #be123c; }
.status-badge.is-converted { background: #ecfdf5; color: #047857; }
.date-cell { color: #64748b !important; font-variant-numeric: tabular-nums; }
.product-table th:last-child,
.product-table td:last-child { width: 122px; min-width: 122px; text-align: center; }
.row-actions { display: flex; align-items: center; justify-content: center; gap: 4px; }
.row-actions button { display: grid; width: 30px; height: 30px; place-items: center; border: 1px solid #dbe3ec; border-radius: 6px; background: #fff; color: #475569; cursor: pointer; }
.row-actions button:hover { border-color: var(--accent); color: var(--accent); }
.row-actions button.submit { color: #c2410c; }
.row-actions button.success { color: #047857; }
.row-actions button.danger { color: #be123c; }
.row-actions button:disabled { cursor: not-allowed; opacity: .4; }
.empty-cell { height: 220px; text-align: center; color: var(--muted) !important; }
.pagination-bar { display: flex; min-height: 54px; align-items: center; justify-content: flex-end; overflow-x: auto; border-top: 1px solid var(--border); padding: 8px 12px; }
@media (max-width: 720px) {
  .page-head { align-items: stretch; flex-direction: column; }
  .pagination-bar { justify-content: center; }
  .pagination-bar :deep(.el-pagination__total),
  .pagination-bar :deep(.el-pagination__sizes),
  .pagination-bar :deep(.el-pagination__jump) { display: none; }
}
.create-mode-copy { margin: 0 0 14px; color: #64748b; font-size: 13px; }
.create-mode-options { display: grid; gap: 10px; }
.create-mode-option { display: flex; width: 100%; align-items: center; gap: 11px; border: 1px solid #e2e8f0; border-radius: 9px; background: #fff; padding: 12px; text-align: left; cursor: pointer; transition: border-color .16s, background .16s, box-shadow .16s; }
.create-mode-option:hover { border-color: #93c5fd; background: #f8fbff; box-shadow: 0 4px 14px rgba(37, 99, 235, .08); }
.create-mode-icon { display: grid; width: 38px; height: 38px; flex: 0 0 auto; place-items: center; border-radius: 8px; }
.create-mode-icon.manual { background: #dbeafe; color: #2563eb; }
.create-mode-icon.batch { background: #dcfce7; color: #15803d; }
.create-mode-text { display: flex; min-width: 0; flex: 1; flex-direction: column; gap: 4px; }
.create-mode-text strong { color: #1e293b; font-size: 14px; }
.create-mode-text small { color: #64748b; font-size: 12px; }
.create-mode-arrow { color: #2563eb; font-size: 12px; font-weight: 700; white-space: nowrap; }
@media (max-width: 720px) { .desktop-product-type { display: none; } }
</style>
