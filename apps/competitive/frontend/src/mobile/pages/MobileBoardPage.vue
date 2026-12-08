<script setup>
import AppSelect from "@/shared/AppSelect.vue";
import { computed, onBeforeUnmount, onMounted, reactive, shallowRef, watch } from "vue";
import { PackageOpen, Search } from "lucide-vue-next";

import {
  fetchCompetitorBoardSummary,
  fetchProducts,
  productImageUrl,
} from "@/features/competitiveApi";
import MobileProductDrawer from "@/mobile/components/MobileProductDrawer.vue";
import MobileCompetitorLibrary from "@/mobile/components/MobileCompetitorLibrary.vue";

const props = defineProps({ access: { type: Object, required: true } });
const emit = defineEmits(["notify"]);
const products = shallowRef([]);
const options = shallowRef({ domains: [], levelTwosByDomain: {}, categoriesByPath: {} });
const selectedProduct = shallowRef(null);
const view = shallowRef("products");
const loading = shallowRef(false);
const loadingMore = shallowRef(false);
const productPage = shallowRef(1);
const productPages = shallowRef(0);
const productTotal = shallowRef(0);
const competitorIndex = shallowRef(new Map());
const filters = reactive({ q: "", productDomain: "自制设备", levelTwo: "", category: "" });
const levelTwos = computed(() => options.value.levelTwosByDomain?.[filters.productDomain] || []);
const categories = computed(() => options.value.categoriesByPath?.[`${filters.productDomain}\u0000${filters.levelTwo}`] || []);
let timer;
let productRequestVersion = 0;
let competitorRequestVersion = 0;

async function loadProducts(force = false, includeOptions = false) {
  const requestVersion = ++productRequestVersion;
  loadingMore.value = false;
  loading.value = true;
  try {
    const first = await fetchProducts(
      { ...filters, page: 1, pageSize: 60, includeOptions: includeOptions ? "true" : undefined },
      { force },
    );
    if (requestVersion !== productRequestVersion) return;
    products.value = first.items;
    productPage.value = first.page;
    productPages.value = first.pages;
    productTotal.value = first.total;
    if (first.options) options.value = first.options;
  } catch (reason) {
    if (requestVersion === productRequestVersion) emit("notify", reason.message || "产品加载失败");
  } finally {
    if (requestVersion === productRequestVersion) loading.value = false;
  }
}

async function loadMoreProducts() {
  if (loadingMore.value || productPage.value >= productPages.value) return;
  const requestVersion = ++productRequestVersion;
  loadingMore.value = true;
  try {
    const next = await fetchProducts({
      ...filters,
      page: productPage.value + 1,
      pageSize: 60,
    });
    if (requestVersion !== productRequestVersion) return;
    products.value = [...products.value, ...next.items];
    productPage.value = next.page;
    productPages.value = next.pages;
    productTotal.value = next.total;
  } catch (reason) {
    if (requestVersion === productRequestVersion) emit("notify", reason.message || "更多产品加载失败");
  } finally {
    if (requestVersion === productRequestVersion) loadingMore.value = false;
  }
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

function related(productId) {
  return competitorIndex.value.get(productId)?.count || 0;
}

function regionCount(productId) {
  return competitorIndex.value.get(productId)?.regionCount || 0;
}

async function reloadBoard() {
  await Promise.all([loadProducts(true), loadCompetitors(true)]);
}

watch(
  () => [filters.q, filters.productDomain, filters.levelTwo, filters.category],
  () => {
    window.clearTimeout(timer);
    timer = window.setTimeout(loadProducts, 220);
  },
);
watch(() => filters.productDomain, () => {
  if (!levelTwos.value.includes(filters.levelTwo)) filters.levelTwo = "";
  filters.category = "";
});
watch(() => filters.levelTwo, () => {
  if (!categories.value.includes(filters.category)) filters.category = "";
});

onMounted(async () => {
  try {
    await Promise.all([
      loadCompetitors(),
      loadProducts(false, true),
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
  <section class="mobile-board">
    <header><h1>竞品看板</h1></header>
    <nav class="view-tabs" aria-label="竞品看板视图">
      <button :class="{ active: view === 'products' }" @click="view = 'products'">产品视图</button>
      <button :class="{ active: view === 'competitors' }" @click="view = 'competitors'">竞品视图</button>
    </nav>
    <template v-if="view === 'products'">
      <label class="search">
        <Search :size="16" />
        <input v-model="filters.q" class="control" placeholder="搜索产品简称、名称、型号或编码" />
      </label>
      <div class="product-filters">
        <AppSelect v-model="filters.productDomain" class="control"><option value="">一级分类</option><option v-for="item in options.domains" :key="item">{{ item }}</option></AppSelect>
        <AppSelect v-model="filters.levelTwo" class="control" :disabled="!filters.productDomain"><option value="">二级分类</option><option v-for="item in levelTwos" :key="item">{{ item }}</option></AppSelect>
        <AppSelect v-model="filters.category" class="control" :disabled="!filters.levelTwo"><option value="">三级分类</option><option v-for="item in categories" :key="item">{{ item }}</option></AppSelect>
      </div>
      <div class="section-title"><strong>我司产品</strong><span>共 {{ productTotal }} 个</span></div>
      <div v-if="loading" class="empty-state">正在加载...</div>
      <div v-else-if="products.length" class="product-list">
        <div class="list-head"><span>我司产品</span><span>竞品</span><span>地区</span></div>
        <button v-for="product in products" :key="product.id" type="button" class="product-row" @click="selectedProduct = product">
          <span class="product-copy">
            <span class="product-image"><PackageOpen :size="16" /><img v-if="product.hasImage" :src="productImageUrl(product.id)" :alt="product.name" loading="lazy" decoding="async" /></span>
            <span><strong>{{ product.name }}</strong><small>{{ product.fullName || product.model || '-' }} · {{ product.category }}</small></span>
          </span>
          <span class="product-metric" :class="{ populated: related(product.id) }"><strong>{{ related(product.id) }}</strong><small>个</small></span>
          <span class="product-metric region" :class="{ populated: regionCount(product.id) }"><strong>{{ regionCount(product.id) }}</strong><small>个</small></span>
        </button>
        <button v-if="productPage < productPages" type="button" class="load-more" :disabled="loadingMore" @click="loadMoreProducts">{{ loadingMore ? '正在加载...' : `加载更多（剩余 ${productTotal - products.length} 个）` }}</button>
      </div>
      <div v-else class="empty-state">没有符合条件的产品</div>
    </template>
    <MobileCompetitorLibrary v-else :access="props.access" @notify="emit('notify', $event)" />
  </section>
  <MobileProductDrawer :product="selectedProduct" :access="props.access" @close="selectedProduct = null" @notify="emit('notify', $event)" @deleted="reloadBoard" @updated="reloadBoard" />
</template>

<style scoped>
.mobile-board { min-height: 100%; padding: 14px; }
.mobile-board header h1 { margin: 0 0 12px; color: #172d4e; font-size: 20px; }
.view-tabs { display: grid; grid-template-columns: 1fr 1fr; gap: 3px; border: 1px solid #dfe6ee; border-radius: 8px; background: #eaf0f8; padding: 3px; }
.view-tabs button { height: 36px; border: 0; border-radius: 6px; background: transparent; color: #62738e; font-size: 11px; font-weight: 700; }
.view-tabs button.active { background: #fff; color: #155eef; box-shadow: 0 1px 2px rgba(15, 23, 42, .08); }
.search { position: relative; display: block; margin-top: 10px; }
.search svg { position: absolute; z-index: 1; top: 13px; left: 12px; color: #94a3b8; }
.search input { padding-left: 36px; }
.product-filters { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 7px; margin-top: 8px; }
.section-title { display: flex; align-items: center; justify-content: space-between; margin: 20px 0 8px; }
.section-title strong { color: #1b3152; font-size: 13px; }
.section-title span { color: #8494ac; font-size: 10px; }
.product-list { overflow: hidden; border: 1px solid #dce5f0; border-radius: 8px; background: #fff; box-shadow: 0 2px 10px rgba(28, 62, 108, .04); }
.list-head, .product-row { display: grid; grid-template-columns: minmax(0, 1fr) 44px 42px; align-items: center; gap: 8px; }
.list-head { min-height: 36px; border-bottom: 1px solid #dce5f0; background: #f5f8fc; padding: 0 12px; color: #7588a3; font-size: 10px; font-weight: 600; }
.list-head span:not(:first-child) { text-align: center; }
.product-row { width: 100%; min-height: 76px; border: 0; border-bottom: 1px solid #e8eef5; background: #fff; padding: 10px 12px; text-align: left; }
.product-row:last-child { border-bottom: 0; }
.product-row:active { background: #edf4ff; }
.load-more { width: 100%; min-height: 44px; border: 0; border-top: 1px solid #e8eef5; background: #f8fafc; color: #155eef; font-size: 11px; font-weight: 700; }
.load-more:disabled { color: #94a3b8; }
.product-copy { display: flex; min-width: 0; align-items: center; gap: 10px; }
.product-image { position: relative; display: grid; width: 44px; height: 44px; flex: 0 0 auto; place-items: center; overflow: hidden; border: 1px solid #e1e9f3; border-radius: 8px; background: #f8fafc; color: #b6c2d2; }
.product-image img { position: absolute; inset: 0; width: 100%; height: 100%; background: #f8fafc; object-fit: contain; }
.product-copy > span:last-child { min-width: 0; }
.product-copy strong, .product-copy small { display: block; overflow: hidden; text-overflow: ellipsis; }
.product-copy strong { display: -webkit-box; color: #1b3152; font-size: 12px; font-weight: 600; line-height: 17px; -webkit-box-orient: vertical; -webkit-line-clamp: 2; }
.product-copy small { margin-top: 4px; color: #8a9ab1; font-size: 9px; white-space: nowrap; }
.product-metric { color: #9aa8ba; text-align: center; }
.product-metric.populated { color: #16835b; }
.product-metric.region.populated { color: #155eef; }
.product-metric strong, .product-metric small { display: block; }
.product-metric strong { font-size: 13px; font-variant-numeric: tabular-nums; }
.product-metric small { margin-top: 2px; color: #9aa8ba; font-size: 9px; }
</style>
