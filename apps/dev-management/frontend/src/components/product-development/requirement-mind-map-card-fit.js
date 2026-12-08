export const REQUIREMENT_MIND_MAP_CARD_FIT_LEVELS = Object.freeze([
  Object.freeze({ name: "normal", titleFontSize: 12, metadataFontSize: 9 }),
  Object.freeze({ name: "compact", titleFontSize: 11, metadataFontSize: 8.5 }),
  Object.freeze({ name: "dense", titleFontSize: 10, metadataFontSize: 8 }),
]);

function finiteDimension(value, fallback = 0) {
  const dimension = Number(value);
  return Number.isFinite(dimension) && dimension >= 0 ? dimension : fallback;
}

export function nextRequirementMindMapCardFit(currentFit) {
  const index = REQUIREMENT_MIND_MAP_CARD_FIT_LEVELS.findIndex(
    (level) => level.name === currentFit,
  );
  if (index < 0) return REQUIREMENT_MIND_MAP_CARD_FIT_LEVELS[0].name;
  return REQUIREMENT_MIND_MAP_CARD_FIT_LEVELS[index + 1]?.name || "";
}

export function expandedRequirementMindMapCardHeight({
  current,
  available,
  required,
  minimum,
} = {}) {
  const min = finiteDimension(minimum);
  const currentDimension = Math.max(min, finiteDimension(current, min));
  const overflow = Math.max(0, finiteDimension(required) - finiteDimension(available));
  return Math.max(min, Math.ceil(currentDimension + overflow));
}
