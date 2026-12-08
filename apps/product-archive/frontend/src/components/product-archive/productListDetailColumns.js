import { PRODUCT_MATERIAL_FIELDS } from "./productMaterialFields.js";
import { DEVELOPMENT_VERSION_FIELDS } from "./developmentVersionFields.js";

const BASE_DETAIL_COLUMNS = [
  { key: "productDomain", label: "产品域", width: 140, detailSection: "base" },
  { key: "unit", label: "单位", width: 88, detailSection: "base" },
  { key: "brand", label: "品牌", width: 120, detailSection: "base" },
  { key: "productAttribute", label: "产品属性", width: 112, detailSection: "base" },
  { key: "status", label: "产品状态", width: 104, detailSection: "base" },
  { key: "configInfo", label: "配置信息", width: 220, align: "left", detailSection: "base" },
  { key: "optionalProducts", label: "选配件", width: 280, type: "optionalSummary", align: "left", detailSection: "base" },
];

const PRICE_DETAIL_COLUMNS = [
  { key: "priceInfo.bomPrice", label: "BOM价格", width: 112, type: "money", align: "right", detailSection: "price" },
  { key: "priceInfo.a0Factor", label: "A0系数", width: 96, type: "number", align: "right", detailSection: "price" },
  { key: "priceInfo.a1Factor", label: "A1系数", width: 96, type: "number", align: "right", detailSection: "price" },
  { key: "priceInfo.salespersonFactor", label: "业务员系数", width: 112, type: "number", align: "right", detailSection: "price" },
  { key: "priceInfo.dealerFactor", label: "经销商系数", width: 112, type: "number", align: "right", detailSection: "price" },
  { key: "priceInfo.budgetFactor", label: "预算系数", width: 104, type: "number", align: "right", detailSection: "price" },
  { key: "priceInfo.marketFactor", label: "市场参考系数", width: 128, type: "number", align: "right", detailSection: "price" },
  { key: "priceInfo.a0Auto", label: "A0参考价", width: 112, type: "money", align: "right", detailSection: "price" },
  { key: "priceInfo.a1Auto", label: "A1参考价", width: 112, type: "money", align: "right", detailSection: "price" },
  { key: "priceInfo.bomLink", label: "BOM链接", width: 120, type: "resource", detailSection: "price" },
  { key: "priceInfo.costDescription", label: "成本说明", width: 220, align: "left", detailSection: "price" },
];

const SIZE_PACKAGING_DETAIL_COLUMNS = [
  { key: "sizeImage", label: "尺寸图", width: 84, type: "detailImage", detailSection: "sizePackaging" },
  { key: "packageInfo", label: "包装方式", width: 200, align: "left", detailSection: "sizePackaging" },
  { key: "packageSize", label: "包装尺寸(长*宽*高)", width: 220, type: "dimensions", detailSection: "sizePackaging" },
  { key: "productSize", label: "产品尺寸(长*宽*高)", width: 220, type: "dimensions", detailSection: "sizePackaging" },
  { key: "grossWeight", label: "产品毛重(kg)", width: 120, detailSection: "sizePackaging" },
  { key: "netWeight", label: "产品净重(kg)", width: 120, detailSection: "sizePackaging" },
];

const DOCUMENT_DETAIL_COLUMNS = [
  { key: "documentUrls.brochure", label: "产品彩页", width: 120, type: "resource", detailSection: "documents" },
  { key: "documentUrls.render", label: "渲染图", width: 120, type: "resource", detailSection: "documents" },
  { key: "documentUrls.spec", label: "产品介绍", width: 120, type: "resource", detailSection: "documents" },
  { key: "documentUrls.video", label: "产品动画", width: 120, type: "resource", detailSection: "documents" },
  { key: "introductionVideo", label: "介绍视频", width: 140, type: "attachment", detailSection: "documents" },
];

const INSTRUCTION_DETAIL_COLUMNS = [
  { key: "documentUrls.productManual", label: "产品说明书", width: 130, type: "resource", detailSection: "instructions" },
  { key: "documentUrls.installManual", label: "安装调试说明书", width: 150, type: "resource", detailSection: "instructions" },
  { key: "documentUrls.manual", label: "使用说明书", width: 130, type: "resource", detailSection: "instructions" },
];

const OTHER_INFO_DETAIL_COLUMNS = [
  { key: "hasDebuggingFee", label: "是否有调试费", width: 120, type: "boolean", detailSection: "otherInfo" },
  { key: "debuggingFee", label: "调试费", width: 104, type: "money", align: "right", detailSection: "otherInfo" },
  { key: "hasInstallationFee", label: "是否有安装费", width: 120, type: "boolean", detailSection: "otherInfo" },
  { key: "installationFee", label: "安装费", width: 104, type: "money", align: "right", detailSection: "otherInfo" },
];

export const PRODUCT_LIST_REMAINING_DETAIL_COLUMN_DEFINITIONS = [
  ...BASE_DETAIL_COLUMNS,
  ...PRICE_DETAIL_COLUMNS,
  ...SIZE_PACKAGING_DETAIL_COLUMNS,
  ...DOCUMENT_DETAIL_COLUMNS,
  ...DEVELOPMENT_VERSION_FIELDS.map(field => ({ ...field, width: 120, type: "versionBranch", detailSection: "developmentVersions" })),
  ...PRODUCT_MATERIAL_FIELDS.map(field => ({ key: field.key, label: field.label, width: 160, type: "attachments", detailSection: field.key === "testFiles" ? "developmentVersions" : field.key })),
  ...INSTRUCTION_DETAIL_COLUMNS,
  ...OTHER_INFO_DETAIL_COLUMNS,
];

const PRODUCT_LIST_COLUMN_VISIBILITY_GROUP_DEFINITIONS = Object.freeze([
  { id: "base", label: "基础资料" },
  { id: "commodity", label: "商品属性" },
  { id: "custom", label: "自定义字段" },
  { id: "parameters", label: "产品参数" },
  { id: "price", label: "价格信息" },
  { id: "sizePackaging", label: "尺寸包装" },
  { id: "documents", label: "产品资料" },
  { id: "developmentVersions", label: "生产资料" },
  { id: "developmentFiles", label: "开发资料" },
  { id: "instructions", label: "说明书" },
  { id: "otherInfo", label: "其他信息" },
]);

const PRODUCT_LIST_INSTRUCTION_KEYS = new Set([
  "documentUrls.productManual",
  "documentUrls.installManual",
  "documentUrls.manual",
]);

const PRODUCT_LIST_SIZE_PACKAGING_KEYS = new Set([
  "sizeImage",
  "packageInfo",
  "packageSize",
  "productSize",
  "grossWeight",
  "netWeight",
]);

const PRODUCT_LIST_OTHER_INFO_KEYS = new Set([
  "hasDebuggingFee",
  "debuggingFee",
  "hasInstallationFee",
  "installationFee",
]);

function productListColumnVisibilityGroupId(column = {}) {
  const key = text(column.key);
  if (column.type === "commoditySummary" || column.type === "commodityField" || key.startsWith("commodity.")) return "commodity";
  if (column.type === "custom" || key.startsWith("customFields.")) return "custom";
  if (column.type === "parameter" || key.startsWith("parameter.")) return "parameters";
  if (key.startsWith("priceInfo.")) return "price";
  if (PRODUCT_LIST_SIZE_PACKAGING_KEYS.has(key)) return "sizePackaging";
  if (PRODUCT_LIST_INSTRUCTION_KEYS.has(key)) return "instructions";
  if (key.startsWith("documentUrls.") || key === "introductionVideo") return "documents";
  if (PRODUCT_LIST_OTHER_INFO_KEYS.has(key)) return "otherInfo";
  return column.detailSection || "base";
}

export function normalizeProductListHiddenFields(value) {
  const result = [];
  const seen = new Set();
  (Array.isArray(value) ? value : []).forEach(rawKey => {
    if (typeof rawKey !== "string") return;
    const key = rawKey.trim();
    if (!key || seen.has(key)) return;
    seen.add(key);
    result.push(key);
  });
  return result;
}

export function filterProductListColumns(columns = [], hiddenFields = []) {
  const hidden = new Set(normalizeProductListHiddenFields(hiddenFields));
  return (Array.isArray(columns) ? columns : []).filter(column => !hidden.has(text(column?.key)));
}

export function productListColumnVisibilityGroups(columns = []) {
  const fieldsByGroup = new Map(
    PRODUCT_LIST_COLUMN_VISIBILITY_GROUP_DEFINITIONS.map(group => [group.id, []]),
  );
  const seen = new Set();
  (Array.isArray(columns) ? columns : []).forEach(column => {
    const key = text(column?.key);
    if (!key || seen.has(key)) return;
    seen.add(key);
    const groupId = productListColumnVisibilityGroupId(column);
    if (!fieldsByGroup.has(groupId)) fieldsByGroup.set(groupId, []);
    fieldsByGroup.get(groupId).push({ key, label: text(column?.label) || key });
  });
  return PRODUCT_LIST_COLUMN_VISIBILITY_GROUP_DEFINITIONS
    .map(group => ({ ...group, fields: fieldsByGroup.get(group.id) || [] }))
    .filter(group => group.fields.length);
}

function text(value) {
  return String(value ?? "").trim();
}

function commodityFields(product) {
  const fields = product?.commodity?.fields;
  return (Array.isArray(fields) ? fields : [])
    .filter(field => field && text(field.name))
    .map((field, index) => ({
      ...field,
      key: text(field.key),
      name: text(field.name),
      value: text(field.value),
      sortOrder: Number.isFinite(Number(field.sortOrder)) ? Number(field.sortOrder) : index,
    }));
}

export function productListCommodityColumns(products = [], { includeSummary = false } = {}) {
  const rows = Array.isArray(products) ? products : [];
  const hasCommodity = rows.some(product => product?.commodity?.id);
  if (!hasCommodity && !includeSummary) return [];

  const fieldNames = new Map();
  rows.forEach(product => {
    commodityFields(product).forEach(field => {
      const identity = field.name.toLocaleLowerCase();
      if (!fieldNames.has(identity)) fieldNames.set(identity, field.name);
    });
  });

  return [
    {
      key: "commodity.summary",
      label: "所属商品",
      width: 180,
      type: "commoditySummary",
      align: "left",
      detailSection: "commodity",
      permissionKeys: ["commodityInfo"],
    },
    ...[...fieldNames.entries()].map(([identity, name]) => ({
      key: `commodity.field.${encodeURIComponent(identity)}`,
      label: name,
      width: 140,
      type: "commodityField",
      commodityFieldName: name,
      detailSection: "commodity",
      permissionKeys: ["commodityInfo"],
    })),
  ];
}

export function productListCommodityCellValue(product, column = {}) {
  if (column.type === "commoditySummary") {
    const shortName = text(product?.commodity?.shortName);
    const name = text(product?.commodity?.name);
    return [shortName, name && name !== shortName ? name : ""].filter(Boolean).join(" / ");
  }
  if (column.type !== "commodityField") return "";
  const expectedName = text(column.commodityFieldName).toLocaleLowerCase();
  const field = commodityFields(product).find(item => item.name.toLocaleLowerCase() === expectedName);
  if (!field) return "";
  return field.value || text(product?.commodity?.commodityValueLabels?.[field.key]);
}

export function insertProductListCommodityColumns(systemColumns = [], commodityColumns = []) {
  const columns = Array.isArray(systemColumns) ? systemColumns : [];
  const commodity = Array.isArray(commodityColumns) ? commodityColumns : [];
  const priceIndex = columns.findIndex(column => column?.detailSection === "price");
  if (priceIndex < 0) return [...columns, ...commodity];
  return [...columns.slice(0, priceIndex), ...commodity, ...columns.slice(priceIndex)];
}

export function insertProductListCustomColumns(systemColumns = [], customColumns = []) {
  const columns = Array.isArray(systemColumns) ? systemColumns : [];
  const custom = Array.isArray(customColumns) ? customColumns : [];
  const priceIndex = columns.findIndex(column => column?.detailSection === "price");
  if (priceIndex < 0) return [...columns, ...custom];
  return [...columns.slice(0, priceIndex), ...custom, ...columns.slice(priceIndex)];
}
