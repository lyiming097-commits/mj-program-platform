export const REQUIREMENT_MAP_STATS_MAX_FONT_SIZE = 10;
export const REQUIREMENT_MAP_STATS_MIN_FONT_SIZE = 7;

export function fitRequirementMapStatsFontSize(
  contentWidth,
  availableWidth,
  maximumFontSize = REQUIREMENT_MAP_STATS_MAX_FONT_SIZE,
) {
  const content = Number(contentWidth);
  const available = Number(availableWidth);
  const maximum = Number(maximumFontSize) || REQUIREMENT_MAP_STATS_MAX_FONT_SIZE;
  if (!Number.isFinite(content) || !Number.isFinite(available) || content <= 0 || available <= 0) {
    return maximum;
  }
  if (content <= available) return maximum;
  const fitted = Math.floor(maximum * (available / content) * 10) / 10;
  return Math.max(REQUIREMENT_MAP_STATS_MIN_FONT_SIZE, fitted);
}
