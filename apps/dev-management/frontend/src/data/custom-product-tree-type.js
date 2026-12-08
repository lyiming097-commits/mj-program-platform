export const CUSTOM_PRODUCT_TREE_TYPE_HARDWARE = "hardware";
export const CUSTOM_PRODUCT_TREE_TYPE_SOFTWARE = "software";

export const CUSTOM_PRODUCT_TREE_TYPE_OPTIONS = Object.freeze([
  { value: CUSTOM_PRODUCT_TREE_TYPE_HARDWARE, label: "硬件" },
  { value: CUSTOM_PRODUCT_TREE_TYPE_SOFTWARE, label: "软件" },
]);

const CUSTOM_PRODUCT_TREE_TYPES = new Set(
  CUSTOM_PRODUCT_TREE_TYPE_OPTIONS.map((option) => option.value),
);

export function normalizeCustomProductTreeType(
  value,
  fallback = CUSTOM_PRODUCT_TREE_TYPE_HARDWARE,
) {
  const normalized = String(value || "").trim();
  return CUSTOM_PRODUCT_TREE_TYPES.has(normalized) ? normalized : fallback;
}

export function customProductTreeTypeLabel(value) {
  const normalized = normalizeCustomProductTreeType(value);
  return CUSTOM_PRODUCT_TREE_TYPE_OPTIONS.find((option) => option.value === normalized)?.label || "硬件";
}

export function customProductTreeMatchesType(tree, expectedType) {
  return Boolean(tree)
    && normalizeCustomProductTreeType(tree.productType) === expectedType;
}
