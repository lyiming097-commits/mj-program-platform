<script setup>
import { computed, onMounted, shallowRef, watch } from "vue";
import { PackageOpen, Search, X } from "lucide-vue-next";

import {
  fetchAllCompetitors,
  productImageUrl,
} from "@/features/competitiveApi";
import MobileCompetitorDrawer from "@/mobile/components/MobileCompetitorDrawer.vue";

const props = defineProps({ access: { type: Object, required: true } });
const emit = defineEmits(["notify"]);
const query = shallowRef("");
const rows = shallowRef([]);
const selectedId = shallowRef("");
const loading = shallowRef(false);
let timer;

const visibleRows = computed(() => rows.value);

function productLabel(item) {
  return item.product?.name || `历史产品（ID: ${item.productId}）`;
}

async function loadRows(force = false) {
  loading.value = true;
  try {
    rows.value = await fetchAllCompetitors(
      { q: query.value.trim() },
      { force },
    );
  } catch (reason) {
    rows.value = [];
    emit("notify", reason.message || "竞品资料加载失败");
  } finally {
    loading.value = false;
  }
}

watch(query, () => {
  window.clearTimeout(timer);
  timer = window.setTimeout(loadRows, 220);
});

onMounted(loadRows);
</script>

<template>
  <div class="mobile-library">
    <label class="mobile-search">
      <Search :size="15" />
      <input v-model="query" placeholder="搜索竞品资料" />
      <button v-if="query" type="button" aria-label="清除搜索" @click="query = ''"><X :size="14" /></button>
    </label>
    <div v-if="loading" class="empty-state">正在查询数据库...</div>
    <div v-else-if="visibleRows.length" class="library-list">
      <div class="list-head"><span>竞品资料</span><span>地区</span><span>来源</span></div>
      <button v-for="item in visibleRows" :key="item.id" type="button" class="competitor-row" @click="selectedId = item.id">
        <span class="identity">
          <span class="image-wrap">
            <PackageOpen :size="16" />
            <img v-if="item.product?.hasImage" :src="productImageUrl(item.productId)" :alt="productLabel(item)" loading="lazy" decoding="async" />
          </span>
          <span class="identity-copy">
            <strong>{{ item.brand }} · {{ item.name }}</strong>
            <small>{{ item.model || '型号待补充' }} · {{ productLabel(item) }}</small>
          </span>
        </span>
        <span class="metric"><strong>{{ item.regions.length }}</strong><small>个</small></span>
        <span class="metric source"><strong>{{ item.sources }}</strong><small>条</small></span>
      </button>
    </div>
    <div v-else class="empty-state">没有找到竞品资料</div>
  </div>
  <MobileCompetitorDrawer
    :id="selectedId"
    :access="props.access"
    @close="selectedId = ''"
    @deleted="loadRows(true)"
    @updated="loadRows(true)"
    @notify="emit('notify', $event)"
  />
</template>

<style scoped>
.mobile-library { display: flex; min-height: 0; flex: 1; flex-direction: column; }
.mobile-search { display: flex; min-height: 42px; align-items: center; gap: 8px; border: 1px solid #dbe4ef; border-radius: 6px; background: #f8fafc; padding: 0 11px; color: #94a3b8; }
.mobile-search input { min-width: 0; flex: 1; border: 0; background: transparent; color: #334155; font-size: 12px; outline: none; }
.mobile-search button { display: grid; width: 26px; height: 26px; place-items: center; border: 0; border-radius: 4px; background: transparent; color: #64748b; }
.library-list { min-height: 0; flex: 1; overflow-y: auto; border: 1px solid #dce5f0; border-radius: 6px; margin-top: 12px; background: #fff; }
.list-head, .competitor-row { display: grid; grid-template-columns: minmax(0, 1fr) 44px 44px; align-items: center; gap: 7px; }
.list-head { border-bottom: 1px solid #dce5f0; background: #f5f8fc; padding: 9px 10px; color: #7588a3; font-size: 9px; font-weight: 700; }
.list-head span:not(:first-child) { text-align: center; }
.competitor-row { width: 100%; min-height: 76px; border: 0; border-bottom: 1px solid #e8eef5; background: #fff; padding: 9px 10px; text-align: left; }
.competitor-row:last-child { border-bottom: 0; }
.identity { display: flex; min-width: 0; align-items: center; gap: 9px; }
.image-wrap { position: relative; display: grid; width: 44px; height: 44px; flex-shrink: 0; place-items: center; overflow: hidden; border: 1px solid #e1e9f3; border-radius: 6px; background: #f8fafc; color: #b6c2d2; }
.image-wrap img { position: absolute; inset: 0; width: 100%; height: 100%; background: #f8fafc; object-fit: contain; }
.identity-copy { min-width: 0; }
.identity-copy strong, .identity-copy small { display: block; overflow: hidden; text-overflow: ellipsis; }
.identity-copy strong { color: #1b3152; font-size: 11px; line-height: 16px; }
.identity-copy small { margin-top: 4px; color: #8a9ab1; font-size: 8px; white-space: nowrap; }
.metric { text-align: center; }
.metric strong, .metric small { display: block; }
.metric strong { color: #155eef; font-size: 12px; }
.metric small { margin-top: 2px; color: #9aa8ba; font-size: 8px; }
.metric.source strong { color: #16835b; }
</style>
