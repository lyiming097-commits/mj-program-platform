<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import Workspace from './ProductArchiveWorkspace_web.vue';
import { unscopedApiGet } from '@/api';
import { activeProductDomain, availableProductDomains, productDomainCertificatesReady, productDomainMaterialsReady, productDomainStorageReady, PRODUCT_DOMAINS } from '@/productDomains';
const loading = ref(true), error = ref(''), selection = ref(''), workspace = ref(null);
const desktop = window.matchMedia('(min-width: 768px)');
const desktopView = ref(desktop.matches);
const domain = computed(() => selection.value.startsWith('domain:') ? selection.value.split(':')[1] : '');
const module = computed(() => domain.value ? selection.value.split(':')[2] || 'products' : selection.value || 'products');
const domainManagementModules = ['commodities', 'parameters', 'certificates'];
function selectionFromUrl() {
  const requested = new URLSearchParams(location.search).get('module');
  if (['baseBom', 'systemSettings'].includes(requested)) return requested;
  const scopedMaterials = productDomainMaterialsReady.value;
  if (!scopedMaterials && ['commodities', 'parameterMaterials'].includes(requested)) return requested;
  const match = window.location.pathname.match(/^\/product-archive\/domains\/([^/]+)\//);
  const selectedDomain = availableProductDomains.value.find(item => item.id === match?.[1]) || availableProductDomains.value[0];
  if (!selectedDomain) return scopedMaterials ? 'certificates' : 'parameterMaterials';
  const area = requested === 'parameterMaterials' ? 'parameters' : requested;
  const certificatesAvailable = productDomainCertificatesReady.value;
  const scopedArea = domainManagementModules.includes(area)
    && (area !== 'certificates' || certificatesAvailable);
  return `domain:${selectedDomain.id}${scopedMaterials && scopedArea ? `:${area}` : ''}`;
}
function commit(next, push = true) {
  selection.value = next;
  activeProductDomain.value = domain.value;
  const url = domain.value
    ? `/product-archive/domains/${domain.value}/${module.value === 'products' ? '' : `?module=${encodeURIComponent(module.value)}`}`
    : `/product-archive/?module=${encodeURIComponent(next)}`;
  window.history[push ? 'pushState' : 'replaceState']({ ...history.state, productArchiveSelection: next }, '', url);
}
function navigate(next) { if (next !== selection.value) { commit(next); acceptedPath = location.href; } }
function updateDomainManagementLocation(area) {
  if (!domain.value || !productDomainMaterialsReady.value) return;
  const prefix = `domain:${domain.value}`;
  const scopedArea = domainManagementModules.includes(area)
    && (area !== 'certificates' || productDomainCertificatesReady.value);
  const next = scopedArea ? `${prefix}:${area}` : prefix;
  if (next === selection.value) return;
  commit(next, false);
  acceptedPath = location.href;
}
let acceptedPath = '';
function pop(event) {
  if (!desktopView.value) return;
  const next = event.state?.productArchiveSelection || selectionFromUrl();
  let done = false;
  workspace.value?.requestNavigationWithDiscard(() => { commit(next, done); done = true; acceptedPath = location.href; });
  if (!done) { history.pushState({ productArchiveSelection: selection.value }, '', acceptedPath); done = true; }
  acceptedPath = location.href;
}
async function load() {
  loading.value = true; error.value = '';
  if (!desktopView.value) { activeProductDomain.value = ''; loading.value = false; return; }
  try {
    try {
      const response = await unscopedApiGet('/api/product-archive/domains/');
      availableProductDomains.value = PRODUCT_DOMAINS.filter(domain => response.items?.some(item => item.id === domain.id));
      productDomainStorageReady.value = response.version === 1;
      productDomainMaterialsReady.value = productDomainStorageReady.value && response.capabilities?.domainMaterials === true;
      productDomainCertificatesReady.value = productDomainStorageReady.value && response.capabilities?.domainCertificates === true;
    } catch (failure) {
      if (![404, 503].includes(failure.status) && !/404|尚未发布|Not Found/.test(failure.message)) throw failure;
      const data = await unscopedApiGet('/api/product-archive/bootstrap/', { initial: 1 });
      availableProductDomains.value = PRODUCT_DOMAINS.filter(domain => data.categories?.some(category => category.name === domain.name)
        && (data.productFieldPermissions?.canManage || Object.values(data.productFieldPermissions?.effectiveByDomain?.[domain.name] || {}).some(value => ['edit', 'readonly', 'read'].includes(value))));
      productDomainStorageReady.value = false;
      productDomainMaterialsReady.value = false;
      productDomainCertificatesReady.value = false;
    }
    if (desktopView.value) commit(selectionFromUrl(), false);
    acceptedPath = location.href;
  } catch (failure) { error.value = failure.message || '产品域加载失败'; }
  finally { loading.value = false; }
}
function resize() {
  workspace.value?.requestNavigationWithDiscard(() => {
    desktopView.value = desktop.matches;
    activeProductDomain.value = desktop.matches ? domain.value : '';
    if (desktop.matches && !selection.value) load();
  });
}
onMounted(() => { load(); window.addEventListener('popstate', pop); desktop.addEventListener('change', resize); });
onBeforeUnmount(() => { window.removeEventListener('popstate', pop); desktop.removeEventListener('change', resize); activeProductDomain.value = ''; });
</script>
<template>
  <div v-if="loading" class="p-6 text-sm text-slate-500" role="status">正在加载产品档案…</div>
  <div v-else-if="error" class="p-6 text-sm text-red-700" role="alert">{{ error }} <button type="button" class="ml-3 text-blue-600" @click="load">重试</button></div>
  <Workspace v-else ref="workspace" :key="desktopView ? domain || selection : 'mobile'" :module-domain="desktopView ? domain : ''" :initial-module="desktopView ? module : 'products'" :domain-navigation="desktopView" @module-navigation="navigate" @domain-management-location="updateDomainManagementLocation" />
</template>
