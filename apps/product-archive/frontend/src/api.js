import { createPlatformApiClient, loginSessionIdentityKey } from "@platform-ui";

import { API_BASE_URL } from "@/config";
import * as sessionStore from "@/session";
import { inject, onBeforeUnmount } from 'vue';
import { PRODUCT_DOMAIN_SCOPE, activeProductDomain, productDomainCertificatesReady, productDomainStorageReady, productDomainRequest, scopeLegacyDomainResponse } from './productDomains.js';

export function productArchiveIdentityKey(session) {
  if (!session?.sessionId && !session?.userId && !session?.actorUserId) return "";
  return [
    loginSessionIdentityKey(session),
    session.isSystemAdmin ? "system-admin" : "standard",
    session.canUseSystemAdmin ? "admin-enabled" : "admin-disabled",
  ].join(":");
}

const client = createPlatformApiClient({
  apiBaseUrl: API_BASE_URL,
  sessionStore,
  identityKey: productArchiveIdentityKey,
});


export const unscopedApiGet = client.apiGet;

function domainClient(method, domainId, isActive = () => true) {
  return async (path, ...args) => {
    if (!isActive()) throw new Error('页面已切换，请在当前产品域重新操作。');
    const scope = productDomainRequest(path, domainId);
    const read = method === 'apiGet' || (method === 'apiFetchRaw' && (!args[0]?.method || ['GET', 'HEAD'].includes(args[0].method)));
    if (scope.domain && scope.resource === 'certificates' && !productDomainCertificatesReady.value) {
      throw new Error('独立产品域证书服务尚未发布，当前不会读取公共证书数据。');
    }
    if (scope.domain && !productDomainStorageReady.value) {
      if (!read) throw new Error('独立产品域服务尚未发布，当前仅可查看；输入内容已保留。');
      if (scope.resource.startsWith('price-change') || scope.resource === 'price-workflow') {
        throw new Error('独立产品域价格流程将在配套服务发布后可用。');
      }
      if (method === 'apiGet' && ['products', 'history', 'recycle', 'product-thumbnails'].includes(scope.resource)) {
        args[0] = { ...(args[0] || {}), productDomain: scope.domain.name };
      }
      if (method === 'apiFetchRaw' && scope.resource === 'products') {
        const url = new URL(scope.path, window.location.origin);
        url.searchParams.set('productDomain', scope.domain.name);
        scope.path = url.pathname + url.search;
      }
      const result = await client[method](scope.path, ...args);
      return method === 'apiGet' ? scopeLegacyDomainResponse(result, scope.domain, scope.resource) : result;
    }
    return client[method](scope.path, ...args);
  };
}
// Capture the module at setup time. An old async continuation must never write
// into the newly selected module after Workspace has been remounted.
export function useProductArchiveApi(domainId = inject(PRODUCT_DOMAIN_SCOPE, activeProductDomain.value)) {
  let active = true;
  onBeforeUnmount(() => { active = false; });
  return Object.fromEntries(['apiGet', 'apiPost', 'apiPatch', 'apiPut', 'apiDelete', 'apiUpload', 'apiFetchRaw']
    .map(method => [method, domainClient(method, domainId, () => active)]));
}
export const apiGet = domainClient('apiGet');
export const apiPost = domainClient('apiPost');
export const apiPatch = domainClient('apiPatch');
export const apiPut = domainClient('apiPut');
export const apiDelete = domainClient('apiDelete');
export const apiUpload = domainClient('apiUpload');
export const apiFetchRaw = domainClient('apiFetchRaw');
