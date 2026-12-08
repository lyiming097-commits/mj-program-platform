export const PRODUCT_MATERIAL_MISSING_TEXT = "暂缺";

export function productMaterialDisplayValue(value) {
  const text = String(value ?? "").trim();
  return text || PRODUCT_MATERIAL_MISSING_TEXT;
}
