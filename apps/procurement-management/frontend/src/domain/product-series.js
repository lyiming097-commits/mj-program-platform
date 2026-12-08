import catalog from "../data/product-series.json" with { type: "json" };

const key = (value) => String(value || "").trim().toLowerCase().replace(/\s+/g, "");
let activeCatalog = catalog;
export let seriesOwners = [...new Set(catalog.series.map((s) => s.owner))];
export function configureProductLibrary(library) {
  activeCatalog = library?.series && library?.products ? {...library,matchRules:catalog.matchRules.filter(rule=>library.series.some(series=>series.id===rule.seriesId))} : catalog;
  seriesOwners = [...new Set(activeCatalog.series.map(series=>series.owner))];
  libraryProducts.splice(0,libraryProducts.length,...catalogProducts(activeCatalog));
}
export function seriesHints(product) {
  return {
    explicit: product.productSeries || product.series || product.productLine || product.subCategoryLabel || product.subcategoryLabel || product.secondaryCategory || product.secondCategory || product.category2 || product['二级分类D'] || product['二级分类'] || product.procurementSeries || product.subCategory || '',
    seriesId: product.productSeriesId || product.seriesId || product.productLibrary?.seriesId || '',
    productId: product.libraryProductId || product.productLibraryId || product.catalogProductId || product.productLibrary?.id || product.id || '',
  };
}
export function resolveProductSeries(product, catalog = activeCatalog) {
  if(product.serverSeries)return product.serverSeries;
  const hints = seriesHints(product), explicit = key(hints.explicit);
  const series = (id) => catalog.series.find((s) => s.id === id);
  const result = (s, source = "product-library") => s && ({ series: s.name, owner: s.owner, seriesId: s.id, source });
  const linked = catalog.products.find((p) => p.id === hints.productId);
  if (linked) return result(series(linked.seriesId));
  const linkedSeries = series(hints.seriesId);
  if (linkedSeries) return result(linkedSeries);
  const code = product.code || product.productCode, name = product.name || product.productName, model = product.model || product.productModel;
  let matches = code ? catalog.products.filter((p) => p.variants.some((v) => key(v.code) === key(code))) : [];
  if (!matches.length && name) matches = catalog.products.filter((p) => key(p.name) === key(name));
  if (!matches.length && model) matches = catalog.products.filter((p) => p.variants.some((v) => key(v.model) === key(model)));
  if (matches.length) {
    const ids = [...new Set(matches.map((p) => p.seriesId))];
    const selected = ids.length === 1 ? series(ids[0]) : ids.map(series).find((s) => [key(s.name), key(s.sourceName)].includes(explicit));
    if (selected) return result(selected);
  }
  const exact = explicit && catalog.series.find((s) => [key(s.name), key(s.sourceName)].includes(explicit));
  if (exact) return result(exact);
  const text = key([explicit, name, model, product.specification].join(" "));
  // Saved product-library rules take effect in their configured order.
  const match = catalog.matchRules.find((r) => r.terms.some(term => text.includes(key(term))));
  if (match) return result(series(match.seriesId), "category-rule");
  const reference = explicit && catalog.series.find(s => explicit.includes(key(s.name)) || key(s.name).includes(explicit) && explicit.length > 3);
  if (reference) return result(reference, 'series-reference');
  return { series: "外购成品类", owner: "谢凯波", source: "reference-default" };
}

function catalogProducts(catalog) { return catalog.products.flatMap((p) => p.variants.map((v) => ({
  ...v, name: p.name, libraryProductId: p.id, seriesId: p.seriesId,
  series: catalog.series.find(s=>s.id===p.seriesId)?.name, category: catalog.series.find(s=>s.id===p.seriesId)?.category?.includes('自制')?'自制':'外购', price: 0,
}))); }
export const libraryProducts = catalogProducts(catalog);
