const NON_EXPORTABLE_PRODUCT_FIELD_KEYS = new Set([
  "imageData",
  "productCreateDelete",
  "parameterInfo",
  "certificateInfo",
  "commodityInfo",
]);

const PRODUCT_EXPORT_CATEGORY_FIELDS = [
  { key: "productDomain", label: "产品域", type: "text", group: "分类", permissionKey: "categoryInfo" },
  { key: "levelTwo", label: "一级分类", type: "text", group: "分类", permissionKey: "categoryInfo" },
  { key: "category", label: "二级分类", type: "text", group: "分类", permissionKey: "categoryInfo" },
  { key: "levelFour", label: "三级分类", type: "text", group: "分类", permissionKey: "categoryInfo" },
];

export function buildProductExportFields(fieldDefinitions = [], isVisible = () => true) {
  const result = [];
  const seen = new Set();
  for (const rawField of Array.isArray(fieldDefinitions) ? fieldDefinitions : []) {
    const key = String(rawField?.key || "").trim();
    let candidates = [];
    if (key === "categoryInfo") candidates = PRODUCT_EXPORT_CATEGORY_FIELDS;
    else if (key && !["versionBranch", "attachments"].includes(rawField.type) && !NON_EXPORTABLE_PRODUCT_FIELD_KEYS.has(key)) {
      candidates = [{ ...rawField, key, permissionKey: key }];
    }
    for (const candidate of candidates) {
      if (!candidate.key || seen.has(candidate.key) || !isVisible(candidate.permissionKey)) continue;
      seen.add(candidate.key);
      result.push({
        key: candidate.key,
        label: String(candidate.label || candidate.key),
        type: String(candidate.type || "text"),
        group: String(candidate.group || "自定义字段"),
        permissionKey: candidate.permissionKey,
      });
    }
  }
  return result;
}

export function defaultProductExportFieldKeys(fields = []) {
  return fields
    .filter(field => String(field?.group || "") === "基础资料")
    .map(field => field.key);
}

export function productExportFilename(contentDisposition, fallback = "产品档案.xlsx") {
  const disposition = String(contentDisposition || "");
  const encoded = disposition.match(/filename\*\s*=\s*UTF-8''([^;]+)/i)?.[1];
  let filename = "";
  if (encoded) {
    try {
      filename = decodeURIComponent(encoded.trim().replace(/^"|"$/g, ""));
    } catch {
      filename = "";
    }
  }
  if (!filename) {
    filename = disposition.match(/filename\s*=\s*"([^"]+)"/i)?.[1]
      || disposition.match(/filename\s*=\s*([^;]+)/i)?.[1]?.trim()
      || fallback;
  }
  return String(filename || fallback).split(/[\\/]/).pop() || fallback;
}
