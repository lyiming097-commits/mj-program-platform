<script setup>
import AppSelect from "@/shared/AppSelect.vue";
import { computed, onBeforeUnmount, onMounted, reactive, shallowRef, watch } from "vue";
import { Bell, Search } from "lucide-vue-next";

import { fetchCompetitorBoardSummary, fetchProducts, productImageUrl } from "@/features/competitiveApi";
import DesktopProductDrawer from "@/desktop/components/DesktopProductDrawer.vue";
import DesktopCompetitorLibrary from "@/desktop/components/DesktopCompetitorLibrary.vue";
import DesktopPagination from "@/desktop/components/DesktopPagination.vue";

const props = defineProps({ access: { type: Object, required: true }, expiry: { type: Object, default: null } });
const emit = defineEmits(["notify", "open-expiry"]);
const products = shallowRef([]);
const options = shallowRef({ domains: [], levelTwosByDomain: {}, categoriesByPath: {} });
const selectedProduct = shallowRef(null);
const view = shallowRef("products");
const loading = shallowRef(false);
const filters = reactive({ q: "", productDomain: "自制设备", levelTwo: "", category: "", page: 1, pageSize: 20 });
const pages = shallowRef(0);
const total = shallowRef(0);
const competitorIndex = shallowRef(new Map());
let timer;
let productRequestVersion = 0;
let competitorRequestVersion = 0;
const levelTwos = computed(() => options.value.levelTwosByDomain?.[filters.productDomain] || []);
const categories = computed(() => options.value.categoriesByPath?.[`${filters.productDomain}\u0000${filters.levelTwo}`] || []);

function competitorSummary(productId) {
  return competitorIndex.value.get(productId) || null;
}

function competitorCount(productId) {
  return competitorSummary(productId)?.count || 0;
}

function regionCount(productId) {
  return competitorSummary(productId)?.regionCount || 0;
}

function latestUpdate(productId) {
  return competitorSummary(productId)?.latestUpdate || "-";
}

async function loadCompetitors(force = false) {
  const requestVersion = ++competitorRequestVersion;
  const index = new Map();
  const items = await fetchCompetitorBoardSummary({ force });
  if (requestVersion !== competitorRequestVersion) return;
  for (const item of items) {
    index.set(item.productId, item);
  }
  if (requestVersion !== competitorRequestVersion) return;
  competitorIndex.value = index;
}

async function load(force = false, includeOptions = false) {
  const requestVersion = ++productRequestVersion;
  loading.value = true;
  try {
    const result = await fetchProducts(
      { ...filters, includeOptions: includeOptions ? "true" : undefined },
      { force },
    );
    if (requestVersion !== productRequestVersion) return;
    products.value = result.items; pages.value = result.pages; total.value = result.total;
    if (result.options) options.value = result.options;
  } catch (reason) {
    if (requestVersion === productRequestVersion) emit("notify", reason.message || "产品数据加载失败");
  } finally {
    if (requestVersion === productRequestVersion) loading.value = false;
  }
}

watch(() => [filters.q, filters.productDomain, filters.levelTwo, filters.category], () => {
  const changedPage = filters.page !== 1;
  filters.page = 1;
  window.clearTimeout(timer);
  if (!changedPage) timer = window.setTimeout(load, 220);
});
watch(() => filters.page, () => load());
watch(() => filters.productDomain, () => {
  if (!levelTwos.value.includes(filters.levelTwo)) filters.levelTwo = "";
  filters.category = "";
});
watch(() => filters.levelTwo, () => {
  if (!categories.value.includes(filters.category)) filters.category = "";
});
async function reloadBoard() {
  await Promise.all([load(true), loadCompetitors(true)]);
}

onMounted(async () => {
  try {
    await Promise.all([
      loadCompetitors(),
      load(false, true),
    ]);
  } catch (reason) {
    emit("notify", reason.message || "看板数据加载失败");
  }
});
onBeforeUnmount(() => {
  window.clearTimeout(timer);
  productRequestVersion += 1;
  competitorRequestVersion += 1;
});
</script>

<template>
  <section class="board-page page-panel">
    <div class="board-toolbar">
      <nav class="view-tabs" aria-label="竞品看板视图"><button :class="{ active: view === 'products' }" @click="view = 'products'">产品视图</button><button :class="{ active: view === 'competitors' }" @click="view = 'competitors'">竞品视图</button></nav>
      <button v-if="access.canReview" type="button" class="expiry-button" @click="emit('open-expiry')">
        <Bell :size="16" aria-hidden="true" />到期提醒
        <span v-if="expiry && expiry.upcomingCount + expiry.expiredCount" class="expiry-count">{{ Math.min(99, expiry.upcomingCount + expiry.expiredCount) }}</span>
      </button>
    </div>
    <template v-if="view === 'products'">
      <div class="table-wrap board-table"><table class="data-table"><thead><tr><th>我司产品</th><th>一级分类</th><th>二级分类</th><th>三级分类</th><th>公司级竞品</th><th>地区覆盖</th><th>最近更新</th></tr><tr class="table-filter-row"><th><label class="table-filter-search"><Search :size="13" /><input v-model="filters.q" class="table-filter-control" placeholder="搜索简称、名称、编码、型号或品牌" /></label></th><th><AppSelect v-model="filters.productDomain" class="table-filter-control"><option value="">全部一级分类</option><option v-for="item in options.domains" :key="item">{{ item }}</option></AppSelect></th><th><AppSelect v-model="filters.levelTwo" class="table-filter-control" :disabled="!filters.productDomain"><option value="">全部二级分类</option><option v-for="item in levelTwos" :key="item">{{ item }}</option></AppSelect></th><th><AppSelect v-model="filters.category" class="table-filter-control" :disabled="!filters.levelTwo"><option value="">全部三级分类</option><option v-for="item in categories" :key="item">{{ item }}</option></AppSelect></th><th></th><th></th><th></th></tr></thead><tbody><tr v-for="product in products" :key="product.id" @click="selectedProduct = product"><td><div class="product-cell"><img v-if="product.hasImage" :src="productImageUrl(product.id)" :alt="product.name" loading="lazy" decoding="async" /><span v-else class="image-placeholder">无图</span><div><strong>{{ product.name }}</strong><small>{{ product.fullName || product.model || product.kingdeeCode || '-' }}</small></div></div></td><td>{{ product.productDomain || '-' }}</td><td>{{ product.levelTwo || '-' }}</td><td>{{ product.category || '-' }}</td><td><strong class="metric-value">{{ competitorCount(product.id) }}</strong><small class="metric-unit">条</small></td><td>{{ competitorCount(product.id) ? `${regionCount(product.id)} 个区域` : product.coverage }}</td><td class="date-cell">{{ latestUpdate(product.id) }}</td></tr><tr v-if="!loading && !products.length"><td colspan="7" class="table-empty">当前筛选条件下暂无匹配产品</td></tr><tr v-if="loading"><td colspan="7" class="table-empty">正在查询数据库...</td></tr></tbody></table></div>
      <DesktopPagination :page="filters.page" :pages="pages" :total="total" :page-size="filters.pageSize" @change="filters.page = $event" />
    </template>
    <DesktopCompetitorLibrary v-else :access="props.access" @notify="emit('notify', $event)" />
  </section>
  <DesktopProductDrawer :product="selectedProduct" :access="props.access" @close="selectedProduct = null" @notify="emit('notify', $event)" @deleted="reloadBoard" @updated="reloadBoard" />
</template>

<style scoped>
.board-page { display: flex; min-height: 100%; flex-direction: column; overflow: hidden; }
.board-toolbar { display: flex; min-height: 48px; align-items: center; justify-content: space-between; gap: 12px; border-bottom: 1px solid #dfe6ee; padding: 8px 12px; }
.view-tabs { display: flex; min-width: 0; align-items: center; gap: 8px; overflow-x: auto; }
.view-tabs button { display: inline-flex; height: 32px; flex: 0 0 auto; align-items: center; border: 0; border-radius: 6px; background: #f1f5f9; padding: 0 12px; color: #475569; font-size: 14px; font-weight: 500; }
.view-tabs button.active { background: #1e293b; color: #fff; }
.expiry-button { display: inline-flex; min-height: 32px; flex: 0 0 auto; align-items: center; gap: 6px; border: 1px solid #dbe3ee; border-radius: 6px; background: #fff; padding: 0 10px; color: #334155; font-size: 13px; }
.expiry-button:hover { border-color: #93c5fd; color: #1d4ed8; }
.expiry-count { min-width: 18px; border-radius: 4px; background: #eff6ff; padding: 1px 4px; color: #1d4ed8; text-align: center; font-size: 11px; }
.board-table { min-height: 0; flex: 1; }
.board-table table { min-width: 1160px; }
.board-table tbody tr { cursor: pointer; }
.product-cell { display: flex; min-width: 230px; align-items: center; gap: 10px; }
.product-cell img, .image-placeholder { display: grid; width: 56px; height: 48px; flex-shrink: 0; place-items: center; border: 1px solid #dbe5f0; border-radius: 8px; object-fit: contain; color: #a5b6ca; font-size: 9px; }
.product-cell strong, .product-cell small { display: block; }
.product-cell strong { color: #155eef; font-size: 12.5px; }
.product-cell small { margin-top: 3px; color: #94a3b8; font-size: 10px; }
.metric-value { color: #2563eb; font-size: 13px; }
.metric-unit { margin-left: 4px; color: #64748b; font-size: 10.5px; }
.date-cell { color: #64748b !important; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 11px; }
.table-empty { height: 120px !important; color: #94a3b8 !important; text-align: center; }
.table-filter-search { position: relative; display: block; }.table-filter-search svg { position: absolute; z-index: 1; top: 7px; left: 8px; color: #94a3b8; }.table-filter-search input { padding-left: 28px; }
</style>
