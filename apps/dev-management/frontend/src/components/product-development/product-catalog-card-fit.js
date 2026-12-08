export const PRODUCT_CATALOG_CARD_FIT_LEVELS = Object.freeze([
  Object.freeze({ name: "normal", titleScale: 1, identityScale: 1, fullNameScale: 1 }),
  Object.freeze({ name: "compact", titleScale: 12 / 13, identityScale: 9 / 10, fullNameScale: 8.5 / 9 }),
  Object.freeze({ name: "dense", titleScale: 10 / 13, identityScale: 8 / 10, fullNameScale: 8 / 9 }),
]);

function finiteWidth(value) {
  const width = Number(value);
  return Number.isFinite(width) && width >= 0 ? width : 0;
}

function fits(requiredWidth, availableWidth, scale) {
  return finiteWidth(requiredWidth) * scale <= finiteWidth(availableWidth) + 0.5;
}

export function selectProductCatalogCardFit({ availableWidths = {}, textWidths = {} } = {}) {
  const fields = [
    ["title", "titleScale"],
    ["identity", "identityScale"],
    ["fullName", "fullNameScale"],
  ];
  const match = PRODUCT_CATALOG_CARD_FIT_LEVELS.find((level) => fields.every(
    ([field, scale]) => fits(textWidths[field], availableWidths[field], level[scale]),
  ));
  return match?.name || "wrapped";
}
