<script setup>
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { useProductArchiveApi } from '@/api';
const { apiGet } = useProductArchiveApi();

const props = defineProps({
  productId: { type: [String, Number], required: true },
  kind: { type: String, required: true },
  label: { type: String, required: true },
  initiallyOpen: { type: Boolean, default: false },
});
const expanded = ref(props.initiallyOpen);
const loading = ref(false);
const error = ref("");
const loaded = ref(false);
const branches = ref([]);
const versions = ref([]);
const progress = ref("");
let revision = 0;

const rows = computed(() => {
  const byId = new Map(branches.value.map(branch => [branch.id, branch]));
  const children = new Map();
  branches.value.forEach(branch => {
    if (!children.has(branch.parentBranchId)) children.set(branch.parentBranchId, []);
    children.get(branch.parentBranchId).push(branch);
  });
  const ordered = [];
  const visited = new Set();
  const pending = branches.value.filter(branch => !byId.has(branch.parentBranchId)).reverse();
  while (pending.length) {
    const branch = pending.pop();
    if (visited.has(branch.id)) continue;
    visited.add(branch.id);
    ordered.push(branch);
    pending.push(...[...(children.get(branch.id) || [])].reverse());
  }
  const grouped = new Map();
  versions.value.forEach(version => {
    if (!grouped.has(version.branchId)) grouped.set(version.branchId, []);
    grouped.get(version.branchId).push(version);
  });
  return ordered.map(branch => {
    const names = [branch.name];
    const seen = new Set([branch.id]);
    let parent = byId.get(branch.parentBranchId);
    while (parent && !seen.has(parent.id)) {
      seen.add(parent.id);
      names.unshift(parent.name);
      parent = byId.get(parent.parentBranchId);
    }
    return { ...branch, path: names.join(" / "), versions: grouped.get(branch.id) || [] };
  });
});
const branchTypes = { main: "主干", iterating: "迭代分支", frozen: "不迭代分支" };
const verificationLabels = { procurement: "采购", production: "生产", test: "测试" };

function verificationText(item) {
  if (!item.verified) return `${verificationLabels[item.kind] || item.kind}：未核验`;
  const date = item.verifiedAt ? new Date(item.verifiedAt) : null;
  const time = date && !Number.isNaN(date.valueOf())
    ? new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }).format(date)
    : "";
  return `${verificationLabels[item.kind] || item.kind}：已核验 ${item.userName || ""} ${time}`.trim();
}

function canPreview(file) {
  return /^(image\/(png|jpeg|gif|webp|bmp|svg\+xml)|application\/pdf|text\/|video\/(mp4|webm)|audio\/)/i.test(file.contentType || "");
}

async function load() {
  const current = ++revision;
  const productId = props.productId;
  const kind = props.kind;
  loading.value = true;
  error.value = "";
  loaded.value = false;
  branches.value = [];
  versions.value = [];
  try {
    const collected = new Map();
    let firstBranches = [];
    let page = 1;
    let totalPages = 1;
    do {
      progress.value = `正在加载第 ${page} 页`;
      const response = await apiGet(`/api/product-archive/products/${encodeURIComponent(productId)}/development-versions/${kind}/`, { page });
      if (current !== revision) return;
      const data = response.data;
      if (!data || data.page !== page || !Number.isInteger(data.totalPages) || data.totalPages < page || !Array.isArray(data.branches) || !Array.isArray(data.items)) {
        throw new Error("版本数据不完整，请重新加载");
      }
      if (page === 1) firstBranches = data.branches;
      data.items.forEach(item => collected.set(item.id, item));
      totalPages = data.totalPages;
      page += 1;
    } while (page <= totalPages);
    if (current !== revision) return;
    const branchIds = new Set(firstBranches.map(branch => branch.id));
    if ([...collected.values()].some(item => !branchIds.has(item.branchId))) throw new Error("分支数据已变化，请重新加载");
    branches.value = firstBranches;
    versions.value = [...collected.values()];
    loaded.value = true;
  } catch (failure) {
    if (current === revision) error.value = failure?.message || "加载失败，请重试";
  } finally {
    if (current === revision) loading.value = false;
  }
}

function toggle(event) {
  expanded.value = event.target.open;
  if (expanded.value && !loading.value && !loaded.value && !error.value) load();
}
watch(() => props.initiallyOpen, value => { if (value) expanded.value = true; });
watch(() => [props.productId, props.kind], () => {
  revision += 1;
  loading.value = false;
  loaded.value = false;
  error.value = "";
  branches.value = [];
  versions.value = [];
  if (expanded.value) load();
});
onBeforeUnmount(() => { revision += 1; });
</script>

<template>
  <details :open="expanded" :data-development-version-field="kind" class="min-w-0 border-b border-slate-200 py-2 last:border-b-0" @toggle="toggle">
    <summary class="cursor-pointer rounded-md px-2 py-2 text-sm font-semibold text-slate-700 focus-visible:outline-blue-600">
      {{ label }} <span class="ml-2 text-xs font-normal text-blue-600">{{ expanded ? '收起版本' : '查看版本' }}</span>
    </summary>
    <div class="min-w-0 space-y-3 px-2 pb-2 pt-3" :aria-busy="loading" :aria-label="`${label}版本内容`">
      <p v-if="loading" role="status" class="text-sm text-slate-500">{{ progress }}…</p>
      <div v-else-if="error" role="alert" class="flex flex-wrap items-center gap-3 text-sm text-red-700">
        <span>{{ error }}</span>
        <button type="button" class="inline-flex h-8 items-center rounded-md border border-slate-200 bg-white px-3 text-xs font-medium text-slate-600 hover:bg-slate-50 focus-visible:outline-blue-600" :aria-label="`重新加载${label}`" @click="load">重试</button>
      </div>
      <template v-else-if="loaded">
        <div class="flex items-center justify-between gap-3 text-xs text-slate-500">
          <span>共 {{ branches.length }} 个分支，{{ versions.length }} 个版本 · 只读</span>
          <button type="button" class="inline-flex h-8 items-center rounded-md border border-slate-200 bg-white px-3 text-xs font-medium text-slate-600 hover:bg-slate-50 focus-visible:outline-blue-600" :aria-label="`刷新${label}`" @click="load">刷新</button>
        </div>
        <p v-if="!branches.length" role="status" class="text-sm text-slate-500">暂无分支和版本</p>
        <section v-for="branch in rows" :key="branch.id" class="min-w-0 border-t border-slate-100 pt-3" :aria-label="branch.path">
          <h4 class="break-words text-sm font-semibold text-slate-700">{{ branch.path }}</h4>
          <p class="mt-1 text-xs text-slate-500">{{ branchTypes[branch.branchType] || branch.branchType }} · {{ branch.versions.length }} 个版本<span v-if="branch.status === 'inactive'"> · 已停用</span></p>
          <p v-if="!branch.versions.length" class="mt-2 text-sm text-slate-400">暂无版本</p>
          <details v-for="version in branch.versions" :key="version.id" class="mt-2 min-w-0 rounded-md border border-slate-200 bg-white">
            <summary class="cursor-pointer break-words bg-slate-50 px-3 py-2 text-sm text-slate-700">
              <span class="font-semibold">{{ version.version || '未命名版本' }}</span>
              <span class="ml-2 text-xs">{{ version.releaseDate || '未设置发布日期' }}</span>
              <span class="ml-2">{{ version.initialRequirement }}</span>
            </summary>
            <div class="min-w-0 space-y-3 p-3 text-sm text-slate-700">
              <p class="text-xs text-slate-500">{{ version.logNo }} · {{ version.author || '未填写作者' }}</p>
              <div><div class="mb-1 text-xs text-slate-500">更新内容</div><p class="whitespace-pre-wrap break-words">{{ version.updates || '暂无更新内容' }}</p></div>
              <ul class="space-y-1 text-xs text-slate-600" aria-label="版本核验">
                <li v-for="item in version.verifications" :key="item.kind">{{ verificationText(item) }}</li>
              </ul>
              <div>
                <div class="mb-1 text-xs text-slate-500">版本附件</div>
                <p v-if="!version.attachments?.length" class="text-slate-400">暂无可读取附件</p>
                <ul v-else class="divide-y divide-slate-100">
                  <li v-for="file in version.attachments" :key="file.id" class="flex min-w-0 flex-wrap items-center gap-3 py-2">
                    <span class="min-w-0 flex-1 break-words">{{ file.name }}</span>
                    <a v-if="canPreview(file)" :href="file.previewUrl" target="_blank" rel="noopener noreferrer" class="text-blue-600 hover:underline" :aria-label="`预览 ${file.name}`">预览</a>
                    <a :href="file.downloadUrl" target="_blank" rel="noopener noreferrer" class="text-blue-600 hover:underline" :aria-label="`下载 ${file.name}`">下载</a>
                  </li>
                </ul>
              </div>
            </div>
          </details>
        </section>
      </template>
    </div>
  </details>
</template>
