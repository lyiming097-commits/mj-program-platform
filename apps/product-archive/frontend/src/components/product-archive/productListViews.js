import { DEVELOPMENT_VERSION_FIELDS } from "./developmentVersionFields.js";

export const DEFAULT_PRODUCT_LIST_VIEWS = Object.freeze([
  { id: "list", name: "综合视图" },
  { id: "archives", name: "产品资料" },
  { id: "optionals", name: "选配信息" },
  { id: "developmentVersions", name: "生产资料" },
  { id: "developmentMaterials", name: "开发资料" },
].map(view => ({ ...view, baseView: view.id, columnKeys: null, hiddenColumnKeys: [], revision: 0 })));

const BASE_PRODUCTION_DETAIL_KEYS = [
  "imageData", "shortName", "name", "model", "productDomain", "levelTwo", "category", "levelFour", "kingdeeCode", "lifecycle",
];

export const PRODUCT_LIST_DETAIL_DEFAULTS = Object.freeze({
  list: {
    sectionAnchors: ["base", "parameters", "custom", "price", "sizePackaging", "documents", "developmentVersions", "developmentFiles", "instructions", "otherInfo", "certificates"],
    visibleFieldKeys: null,
  },
  archives: {
    sectionAnchors: ["base", "sizePackaging", "documents", "developmentVersions", "developmentFiles", "instructions", "certificates"],
    visibleFieldKeys: null,
  },
  optionals: {
    sectionAnchors: ["base"],
    visibleFieldKeys: ["imageData", "shortName", "name", "model", "kingdeeCode", "unit", "optionalProducts"],
  },
  developmentVersions: {
    sectionAnchors: ["base", "developmentVersions"],
    visibleFieldKeys: [...BASE_PRODUCTION_DETAIL_KEYS, ...DEVELOPMENT_VERSION_FIELDS.map(field => field.key), "testFiles"],
  },
  developmentMaterials: {
    sectionAnchors: ["base", "developmentFiles"],
    visibleFieldKeys: [...BASE_PRODUCTION_DETAIL_KEYS, "developmentFiles"],
  },
});

const LEGACY_DETAIL_GROUPS = new Map([
  ["categoryInfo", ["productDomain", "levelTwo", "category", "levelFour"]],
  ["parameterInfo", ["parameter.scheme", "parameter.tender", "parameter.bid"]],
]);
const LEGACY_LIST_GROUPS = new Map([
  ["productDocuments", ["documentUrls.brochure", "documentUrls.render", "documentUrls.spec", "documentUrls.video"]],
  ["productInstructions", ["documentUrls.productManual", "documentUrls.installManual", "documentUrls.manual"]],
]);

function expandDetailFieldKeys(keys, availableKeys) {
  return [...new Set((keys || []).flatMap(key => LEGACY_DETAIL_GROUPS.get(key) || [key]))]
    .filter(key => availableKeys.has(key));
}

export function productListViewHiddenDetailKeys(view, availableKeys) {
  return expandDetailFieldKeys(view?.hiddenDetailFieldKeys, availableKeys);
}

export function productListViewDetailKeys(view, defaults, availableKeys) {
  const hidden = new Set(productListViewHiddenDetailKeys(view, availableKeys));
  const visibleDefaults = defaults.filter(key => !hidden.has(key));
  if (!Array.isArray(view?.detailFieldKeys)) {
    return visibleDefaults;
  }
  const keys = expandDetailFieldKeys(view.detailFieldKeys, availableKeys).filter(key => !hidden.has(key));
  if (view.id !== view.baseView || view.detailFieldsExplicitlyEmpty) return keys;
  return fillUnconfiguredDefaults(keys, visibleDefaults, keys);
}

export function productListViewOrderedColumnKeys(view, availableKeys) {
  const recorded = new Set([...(view.columnKeys || []), ...(view.hiddenColumnKeys || [])]);
  const expand = keys => [...new Set((keys || []).flatMap(key => {
    if (availableKeys.has(key)) return [key];
    return (LEGACY_LIST_GROUPS.get(key) || []).filter(field => availableKeys.has(field) && !recorded.has(field));
  }))];
  const hidden = expand(view.hiddenColumnKeys);
  const keys = expand(view.columnKeys).filter(key => !hidden.includes(key));
  return { visible: keys, hidden };
}

export function productListViewColumns(view, defaults, catalog) {
  if (!Array.isArray(view?.columnKeys)) return defaults;
  const definitions = new Map(catalog.map(column => [column.key, column]));
  const { visible: keys, hidden } = productListViewOrderedColumnKeys(view, definitions);
  if (view.id === view.baseView && !view.columnFieldsExplicitlyEmpty) {
    fillUnconfiguredDefaults(keys, defaults.map(column => column.key), keys, hidden);
  }
  return keys.map(key => definitions.get(key));
}

function fillUnconfiguredDefaults(keys, defaults, visible, hidden = []) {
  // An initial configuration may have been saved by a user who could only
  // see some of the default fields. Keep uncovered defaults in the view.
  const configuredKeys = new Set([...visible, ...hidden]);
  const defaultPositions = new Map(defaults.map((key, index) => [key, index]));
  for (const [index, key] of defaults.entries()) {
    if (configuredKeys.has(key)) continue;
    const nextIndex = keys.findIndex(item => defaultPositions.get(item) > index);
    keys.splice(nextIndex < 0 ? keys.length : nextIndex, 0, key);
  }
  return keys;
}

export function mergeProductListViewKeys(previous, next, editableKeys) {
  const remaining = next.values();
  const merged = [];
  for (const key of previous || []) {
    const value = editableKeys.has(key) ? remaining.next().value : key;
    if (value !== undefined) merged.push(value);
  }
  return [...merged, ...remaining];
}
