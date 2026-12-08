<script setup>
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { Check, History, Loader2, RefreshCw, Send, X } from "@lucide/vue";
import { PlatformDetailDrawer } from "@platform-ui";
import { useProductArchiveWorkspaceContext } from "./ProductArchiveWorkspaceContext_web";
import ProductArchivePriceModificationPage from "./ProductArchivePriceModificationPage_web.vue";

const props = defineProps({ historyOnly: { type: Boolean, default: false } });
const PRICE_KEYS = ["bomPrice", "a0Factor", "a1Factor", "a1Approved", "salespersonFactor", "dealerFactor", "budgetFactor", "marketFactor"];
const context = useProductArchiveWorkspaceContext();
const mode = ref("");
const domain = ref("");
const loading = ref(false);
const error = ref("");
const failed = ref(false);
const pending = ref([]);
const reviewChanges = ref({});
const reviewEditingProductId = ref(null);
const reviewDraft = ref({});
const versions = ref([]);
const selectedId = ref("");
const selected = ref(null);
const page = ref(1);
const totalPages = ref(1);
const saving = context.priceModificationInlineSaving;
const canReview = computed(() => context.productFieldPermissions.canManage === true);
const canSubmit = computed(() => PRICE_KEYS.some(key => context.productFieldEditable(`priceInfo.${key}`, context.productFilters.productDomain)));
const toolbarDisabled = computed(() => saving.value || !context.productFilters.productDomain);
const editing = computed(() => Boolean(context.priceModificationEditingProductId.value));
const title = computed(() => mode.value === "submit" ? "发版提交" : mode.value === "review" ? "发版核验" : selected.value ? `价格版本 ${selected.value.version}` : "历史版本");
const products = computed(() => ["submit", "review"].includes(mode.value) ? pending.value.map(item => ({ ...item, after: { ...item.after, ...reviewChanges.value[item.productId], ...(reviewEditingProductId.value === item.productId ? reviewDraft.value : {}) } }))
  : selected.value?.products || []);
const actionDisabled = computed(() => loading.value || saving.value || failed.value || reviewEditingProductId.value !== null || !pending.value.length || (mode.value === "submit" && pending.value.some(item => item.sourceChanged)));
const dirty = computed(() => ["submit", "review"].includes(mode.value) && (Object.keys(reviewChanges.value).length > 0 || Object.entries(reviewDraft.value).some(([key, value]) => {
  const item = pending.value.find(row => row.productId === reviewEditingProductId.value);
  return item && !equalValue(value, { ...item.after, ...reviewChanges.value[item.productId] }[key]);
})));
let sequence = 0;

function cancelReview() { reviewEditingProductId.value = null; reviewDraft.value = {}; if (!failed.value) error.value = ""; }
function discardReview() { reviewChanges.value = {}; cancelReview(); }
watch(dirty, value => context.setPriceReleaseReviewGuard(value, discardReview), { flush: "sync" });
const equalValue = (left, right) => {
  const empty = value => value === "" || value === null || value === undefined;
  return empty(left) || empty(right) ? empty(left) && empty(right) : Number(left) === Number(right);
};
function startReview(productId) {
  if (saving.value || loading.value || !["submit", "review"].includes(mode.value) || reviewEditingProductId.value !== null) return;
  const item = pending.value.find(row => row.productId === productId);
  if (!item || (mode.value === "review" ? !canReview.value : !canSubmit.value)) return;
  reviewDraft.value = Object.fromEntries(PRICE_KEYS.filter(key => context.productFieldEditable(`priceInfo.${key}`, item.productDomain))
    .map(key => [key, { ...item.after, ...reviewChanges.value[productId] }[key] ?? ""]));
  if (!Object.keys(reviewDraft.value).length) return;
  reviewEditingProductId.value = productId;
  error.value = "";
}
function changeReview({ productId, key, value }) {
  if (saving.value || loading.value || reviewEditingProductId.value !== productId || !Object.hasOwn(reviewDraft.value, key)) return;
  reviewDraft.value = { ...reviewDraft.value, [key]: value };
}
function resetReview() {
  if (saving.value || loading.value) return;
  const item = pending.value.find(row => row.productId === reviewEditingProductId.value);
  if (!item) return;
  reviewDraft.value = Object.fromEntries(Object.keys(reviewDraft.value).map(key => [key, item.before[key] ?? ""]));
}
function validPrices(prices) {
  return Object.values(prices).every(value => {
    if (value === "" || value == null) return true;
    const number = Number(value);
    return Number.isFinite(number) && Math.abs(number) <= 999999999999.99 && number === Number(number.toFixed(2));
  });
}
async function saveReview({ confirmSourceChange = false } = {}) {
  if (saving.value || loading.value) return;
  const productId = reviewEditingProductId.value;
  const item = pending.value.find(row => row.productId === productId);
  if (!item) return;
  if (!validPrices(reviewDraft.value)) { error.value = "价格及系数须为有效数字，最多保留两位小数"; return; }
  if (mode.value === "submit") {
    if (item.sourceChanged && !confirmSourceChange) {
      context.askConfirm({
        title: "确认已核对价格草稿",
        message: "请对照表中的最新正式价格核对修改值。确认后仅保存草稿，仍需点击“确认提交”，并由系统管理员核验发布。",
        confirmText: "确认核对并保存",
        cancelText: "继续核对",
        tone: "primary",
        action: () => saveReview({ confirmSourceChange: true }),
      });
      return;
    }
    error.value = "";
    try {
      await context.savePriceSubmissionDraft(item, { ...reviewDraft.value }, { confirmSourceChange });
      cancelReview();
      await load();
    } catch (cause) {
      error.value = context.formatApiError(cause);
      failed.value = true;
    }
    return;
  }
  const changes = Object.fromEntries(Object.entries(reviewDraft.value).filter(([key, value]) => !equalValue(value, item.after[key])));
  const next = { ...reviewChanges.value };
  if (Object.keys(changes).length) next[productId] = changes;
  else delete next[productId];
  reviewChanges.value = next;
  cancelReview();
  error.value = "";
}

async function load() {
  const requestId = ++sequence;
  loading.value = true;
  error.value = "";
  failed.value = false;
  try {
    const response = mode.value === "submit" ? await context.loadPriceReleaseSubmission(domain.value)
      : mode.value === "review" ? await context.loadPriceReleasePending()
        : selectedId.value ? await context.loadPriceReleaseDetail(selectedId.value)
          : await context.loadPriceReleaseHistory(domain.value, page.value);
    if (requestId !== sequence) return;
    if (["submit", "review"].includes(mode.value)) { pending.value = response.items || []; discardReview(); }
    else if (selectedId.value) selected.value = response.release;
    else {
      versions.value = response.items || [];
      page.value = response.page || 1;
      totalPages.value = response.totalPages || 1;
    }
  } catch (cause) {
    if (requestId !== sequence) return;
    error.value = context.formatApiError(cause);
    failed.value = true;
  } finally {
    if (requestId === sequence) loading.value = false;
  }
}
function guarded(action) {
  if (saving.value) return;
  if (dirty.value) context.requestNavigationWithDiscard(action);
  else action();
}
function reload() { guarded(load); }
function open(nextMode) {
  if (toolbarDisabled.value || (nextMode !== "history" && editing.value)
    || (nextMode === "review" && !canReview.value) || (nextMode === "submit" && !canSubmit.value)) return;
  domain.value = context.productFilters.productDomain;
  mode.value = nextMode;
  selectedId.value = "";
  selected.value = null;
  pending.value = [];
  versions.value = [];
  discardReview();
  page.value = 1;
  load();
}
function closeNow() { ++sequence; discardReview(); mode.value = ""; loading.value = false; }
function close() { guarded(closeNow); }
function selectVersion(version) { selectedId.value = version.id; selected.value = null; load(); }
function back() { selectedId.value = ""; selected.value = null; load(); }
function turnPage(nextPage) { page.value = nextPage; load(); }

async function confirmAction() {
  if (actionDisabled.value) return;
  error.value = "";
  if (mode.value === "review") {
    for (const changes of Object.values(reviewChanges.value)) {
      if (!validPrices(changes)) {
        error.value = "价格及系数须为有效数字，最多保留两位小数";
        return;
      }
    }
  }
  try {
    if (mode.value === "submit") {
      await context.submitPriceRelease({ productDomain: domain.value,
        items: pending.value.map(({ productId, revision, productRevision, submissionRevision }) => ({ productId, revision, productRevision, submissionRevision })),
      });
      closeNow();
    } else {
      const response = await context.publishPriceRelease({
        items: pending.value.map(({ productId, revision, productRevision }) => ({ productId, revision, productRevision, priceInfo: { ...reviewChanges.value[productId] } })),
      });
      discardReview();
      const release = response.releases?.find(item => item.productDomain === domain.value) || response.release;
      if (!release) { closeNow(); return; }
      domain.value = release.productDomain;
      mode.value = "history";
      selectedId.value = release.id;
      selected.value = null;
      await load();
    }
  } catch (cause) {
    error.value = context.formatApiError(cause);
    failed.value = true;
  }
}
function time(value) {
  if (!value) return "-";
  return new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", dateStyle: "short", timeStyle: "medium", hour12: false }).format(new Date(value));
}
onBeforeUnmount(() => { ++sequence; context.setPriceReleaseReviewGuard(false); });
</script>

<template>
  <button type="button" class="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-600 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700 disabled:opacity-50" aria-haspopup="dialog" :disabled="toolbarDisabled" @click="open('history')">
    <History class="h-3.5 w-3.5" />历史版本
  </button>
  <button v-if="!props.historyOnly && canReview" type="button" class="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-600 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700 disabled:opacity-50" aria-haspopup="dialog" :disabled="toolbarDisabled || editing" title="合并核验全部产品域最新提交的内容" @click="open('review')">
    <Check class="h-3.5 w-3.5" />发版核验
  </button>
  <button v-if="!props.historyOnly && canSubmit" type="button" class="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-300" aria-haspopup="dialog" :disabled="toolbarDisabled || editing" :title="editing ? '请先保存或取消正在编辑的修改' : '提交当前产品域全部最新保存的修改，等待核验'" @click="open('submit')">
    <Send class="h-3.5 w-3.5" />发版提交
  </button>

  <PlatformDetailDrawer :open="Boolean(mode)" labelled-by="price-release-title" :suspended="context.confirmDialog.open" :close-on-backdrop="!saving" :close-on-escape="!saving" @close="close">
    <div class="flex h-full min-h-0 flex-col bg-slate-50">
      <header class="flex shrink-0 items-center gap-3 border-b border-slate-200 bg-white px-5 py-4">
        <span class="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-blue-50 text-blue-600"><History class="h-5 w-5" /></span>
        <div class="min-w-0 flex-1">
          <h2 id="price-release-title" class="text-base font-semibold text-slate-900">{{ title }}</h2>
          <p class="mt-0.5 text-xs text-slate-500">{{ mode === 'review' ? '全部产品域' : domain }}<template v-if="context.priceModificationPreviewEnabled"> · 交互预览，刷新后重置</template></p>
        </div>
        <button type="button" class="flex h-8 w-8 items-center justify-center rounded-full text-slate-500 hover:bg-slate-100 disabled:opacity-50" :aria-label="`关闭${title}`" :disabled="saving" @click="close"><X class="h-4 w-4" /></button>
      </header>

      <div class="flex min-h-0 min-w-0 flex-1 flex-col gap-3 overflow-auto p-4">
        <div v-if="loading" role="status" class="flex items-center justify-center gap-2 py-12 text-sm text-slate-500"><Loader2 class="h-4 w-4 animate-spin" />正在加载</div>
        <div v-else-if="mode === 'history' && !selectedId" class="overflow-hidden rounded-lg border border-slate-200 bg-white">
          <table class="w-full text-left text-xs" aria-label="价格历史版本">
            <thead class="bg-slate-50 text-slate-500"><tr><th scope="col" class="px-3 py-3">版本</th><th scope="col" class="px-3 py-3">发版时间</th><th scope="col" class="px-3 py-3">发版人</th><th scope="col" class="px-3 py-3">产品数</th></tr></thead>
            <tbody><tr v-for="version in versions" :key="version.id" class="border-t border-slate-100"><td class="px-3 py-3"><button type="button" class="font-semibold text-blue-700 hover:underline" :aria-label="`查看价格版本${version.version}`" @click="selectVersion(version)">{{ version.version }}</button></td><td class="px-3 py-3">{{ time(version.publishedAt) }}</td><td class="px-3 py-3">{{ version.publishedByName || version.publishedBy }}</td><td class="px-3 py-3">{{ version.productCount }}</td></tr></tbody>
          </table>
          <p v-if="!versions.length && !error" class="px-4 py-12 text-center text-sm text-slate-400">暂无历史版本</p>
          <div v-if="totalPages > 1" class="flex items-center justify-center gap-3 border-t border-slate-100 p-3 text-xs"><button type="button" :disabled="page <= 1" class="text-blue-700 disabled:text-slate-300" @click="turnPage(page - 1)">上一页</button><span>{{ page }} / {{ totalPages }}</span><button type="button" :disabled="page >= totalPages" class="text-blue-700 disabled:text-slate-300" @click="turnPage(page + 1)">下一页</button></div>
        </div>
        <template v-else-if="!loading">
          <div class="shrink-0 rounded-lg border border-slate-200 bg-white p-4 text-sm text-slate-600">
            <template v-if="mode === 'submit'">共 {{ pending.length }} 个产品，汇总当前产品域待提交的修改。可点击右侧“编辑”统一核对修改，保存草稿后再确认提交，等待系统管理员核验。</template>
            <template v-else-if="mode === 'review'">共 {{ pending.length }} 个产品，已合并全部产品域尚未核验的最新提交。点击右侧“编辑”修改，保存后可一键发布，正式生效。</template>
            <template v-else-if="selected">{{ time(selected.publishedAt) }} · {{ selected.publishedByName || selected.publishedBy }} · {{ selected.productCount }} 个产品</template>
          </div>
          <p v-if="['submit', 'review'].includes(mode) && !pending.length && !error" class="py-8 text-center text-sm text-slate-400">{{ mode === 'review' ? '暂无待核验的提交' : '暂无需要提交的修改' }}</p>
          <p v-if="['submit', 'review'].includes(mode) && pending.some(item => item.sourceChanged)" role="alert" class="shrink-0 text-xs text-orange-700">{{ mode === 'review' ? '请对照表中最新正式价格，重新核验本次提交。' : '部分价格草稿需要核对。可直接点击本表右侧“编辑”，核对最新正式价格并保存后再提交。' }}</p>
          <p v-if="mode === 'submit' && pending.some(item => item.clearsPending)" role="status" class="shrink-0 text-xs text-orange-700">已重置的产品也会一并提交，撤销该产品尚未核验的修改。</p>
          <div v-if="products.length" class="flex min-h-0 min-w-0 flex-1 overflow-hidden rounded-lg border border-slate-200 bg-white">
            <ProductArchivePriceModificationPage :release-items="products" :release-domain="domain" :release-editable="['submit', 'review'].includes(mode)" :release-edit-label="mode === 'submit' ? '编辑' : '核验'" :release-editing-product-id="reviewEditingProductId" :release-busy="saving || loading" :release-all-domains="mode === 'review'" @release-price-change="changeReview" @release-edit="startReview" @release-save="saveReview" @release-cancel="cancelReview" @release-reset="resetReview" />
          </div>
        </template>
      </div>

      <div v-if="error" role="alert" class="shrink-0 border-t border-red-100 bg-red-50 px-5 py-3 text-sm text-red-700">{{ error }}<button type="button" class="ml-2 font-semibold underline" :disabled="saving || loading" @click="reload">重新加载核对</button></div>
      <footer class="flex shrink-0 items-center justify-center gap-3 border-t border-slate-200 bg-white px-5 py-4">
        <button v-if="mode === 'history' && selectedId" type="button" class="rounded-md border border-slate-200 px-4 py-2 text-sm text-slate-600" :disabled="loading" @click="back">返回版本列表</button>
        <button v-if="['submit', 'review'].includes(mode)" type="button" class="inline-flex items-center gap-1.5 rounded-md border border-slate-200 px-4 py-2 text-sm text-slate-600 disabled:opacity-50" :disabled="loading || saving" @click="reload"><RefreshCw class="h-4 w-4" />重新加载</button>
        <button type="button" class="rounded-md border border-slate-200 px-4 py-2 text-sm text-slate-600 disabled:opacity-50" :disabled="saving" @click="close">{{ mode === 'history' ? '关闭' : '取消' }}</button>
        <button v-if="['submit', 'review'].includes(mode)" type="button" class="inline-flex items-center gap-1.5 rounded-md bg-blue-600 px-5 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:bg-slate-300" :disabled="actionDisabled" :title="reviewEditingProductId !== null ? '请先保存或取消正在编辑的修改' : ''" @click="confirmAction"><Loader2 v-if="saving" class="h-4 w-4 animate-spin" />{{ saving ? (mode === 'submit' ? '正在提交' : '正在发布') : (mode === 'submit' ? '确认提交' : '一键发布') }}</button>
      </footer>
    </div>
  </PlatformDetailDrawer>
</template>
