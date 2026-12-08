import { getProductCatalog, getProductCatalogMeta } from "@/api/dev-management";
import { createProductCatalogPoller } from "@/data/useProductCatalogPolling";
import { createProductCatalogSnapshotLoader } from "@/data/useProductCatalogSnapshot";

const productCatalog = createProductCatalogSnapshotLoader(() => getProductCatalog());
const productCatalogPoller = createProductCatalogPoller({
  fetchMeta: () => getProductCatalogMeta(),
  onMeta: (meta) => productCatalog.ensureGeneration(meta?.generation, meta),
});

export function useSharedProductCatalog() {
  return productCatalog;
}

export function startProductCatalogPolling() {
  return productCatalogPoller.start();
}

export function stopProductCatalogPolling() {
  productCatalogPoller.stop();
}
