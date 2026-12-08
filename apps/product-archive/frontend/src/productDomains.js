import { ref } from 'vue';

export const PRODUCT_DOMAINS = Object.freeze([
  { id: 'self-equipment', name: '自制设备' },
  { id: 'self-furniture', name: '自制家具' },
  { id: 'partner-equipment', name: '合作设备' },
  { id: 'partner-furniture', name: '合作家具' },
  { id: 'supporting-projects', name: '配套工程' },
  { id: 'classroom-cables', name: '教室线材' },
  { id: 'software', name: '自有软件' },
  { id: 'services', name: '服务产品' },
]);
export const activeProductDomain = ref('');
export const PRODUCT_DOMAIN_SCOPE = Symbol('product-domain-scope');
export const productDomainStorageReady = ref(false);
export const productDomainMaterialsReady = ref(false);
export const productDomainCertificatesReady = ref(false);
export const availableProductDomains = ref([]);
export const productDomainById = id => PRODUCT_DOMAINS.find(domain => domain.id === id);
const DOMAIN_RESOURCES = new Set(['bootstrap', 'categories', 'product-field-permissions', 'price-factor-defaults',
  'price-review-preferences', 'product-list-preferences', 'product-thumbnails', 'products', 'files', 'history', 'recycle',
  'price-change-settings', 'price-change-flows', 'price-change-products', 'price-workflow', 'price-submissions',
  'price-releases', 'price-modifications', 'product-parameters', 'product-parameter-bindings']);
const DOMAIN_MATERIAL_RESOURCES = new Set(['commodities', 'parameters', 'parameter-bindings', 'certificates']);

export function productDomainRequest(path, domainId = activeProductDomain.value) {
  const domain = productDomainById(domainId);
  if (!domain || !path.startsWith('/api/product-archive/') || path.startsWith('/api/product-archive/domains/')) return { path };
  const resource = path.slice('/api/product-archive/'.length).split('/')[0].split('?')[0];
  if (!DOMAIN_RESOURCES.has(resource)
    && !(productDomainMaterialsReady.value && DOMAIN_MATERIAL_RESOURCES.has(resource))) return { path };
  return { domain, resource, path: productDomainStorageReady.value
    ? path.replace('/api/product-archive/', `/api/product-archive/domains/${domain.id}/`) : path };
}

export function scopeLegacyDomainResponse(data, domain, resource) {
  if (!domain || !data || typeof data !== 'object') return data;
  const result = structuredClone(data);
  if (resource === 'bootstrap') {
    result.products = (result.products || []).filter(product => product.productDomain === domain.name);
    result.categories = (result.categories || []).filter(category => category.name === domain.name);
  }
  if (resource === 'categories') result.items = (result.items || []).filter(category => category.name === domain.name);
  const permissions = resource === 'bootstrap' ? result.productFieldPermissions : resource === 'product-field-permissions' ? result : null;
  if (permissions) {
    permissions.effective = permissions.effectiveByDomain?.[domain.name] || permissions.effective || {};
    permissions.effectiveByDomain = { [domain.name]: permissions.effective };
    if (permissions.domainFieldConfig) {
      permissions.domainFieldConfig.domains = (permissions.domainFieldConfig.domains || []).filter(item => (item.name || item) === domain.name);
      permissions.domainFieldConfig.enabledByDomain = { [domain.name]: permissions.domainFieldConfig.enabledByDomain?.[domain.name] || {} };
    }
    permissions.groups = (permissions.groups || []).map(group => ({ ...group,
      domainFieldPermissions: { [domain.name]: group.domainFieldPermissions?.[domain.name] || group.fieldPermissions || {} },
    }));
  }
  return result;
}
