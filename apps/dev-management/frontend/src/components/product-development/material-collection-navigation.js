import { materialTabFromSearch, materialTabUrl } from "./material-navigation.js";

export function readMaterialSelection(href) {
  const params = new URL(href).searchParams;
  const match = /^(archive|custom):([1-9]\d*)$/.exec(params.get('materialProduct') || '');
  if (!match) return null;
  const positive = value => /^[1-9]\d*$/.test(value || '') && Number.isSafeInteger(Number(value)) ? Number(value) : null;
  const productId = positive(match[2]);
  if (!productId) return null;
  const tab = materialTabFromSearch(params);
  return {
    source: match[1],
    productId,
    treeId: positive(params.get('materialTree')),
    tab,
    collectionId: tab === 'bom' ? null : positive(params.get('materialCollection')),
  };
}
export function materialSelectionUrl(href, { source, productId, treeId, tab = 'production', collectionId = null }) {
  const url = materialTabUrl(href, tab);
  for (const key of ['materialFolder', 'materialSearch', 'materialSort', 'materialCollection', 'materialTree']) url.searchParams.delete(key);
  if (productId) url.searchParams.set('materialProduct', `${source}:${productId}`);
  else url.searchParams.delete('materialProduct');
  if (treeId && source === 'custom') url.searchParams.set('materialTree', treeId);
  if (tab !== 'bom' && collectionId) url.searchParams.set('materialCollection', collectionId);
  return url;
}
