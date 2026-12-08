export const PROJECT_CARD_GALLERY_MAX_VISIBLE = 4;

const PRODUCT_TILE_WIDTH = 38;
const TILE_GAP = 5;
const MORE_TILE_WIDTH = 48;
export const PROJECT_CARD_GALLERY_FIXED_MORE_WIDTH = PRODUCT_TILE_WIDTH;
export const PROJECT_CARD_GALLERY_SLOT_WIDTH = PRODUCT_TILE_WIDTH * 4 + TILE_GAP * 3;
export const PROJECT_CARD_GALLERY_PROGRESS_GAP = 8.4;

export function projectCardGalleryVisibleCount(availableWidth, totalProducts, moreTileWidth = MORE_TILE_WIDTH) {
  const total = Math.max(0, Math.floor(Number(totalProducts) || 0));
  if (!total) return 0;

  const width = Math.max(0, Number(availableWidth) || 0);
  const upperBound = Math.min(total, PROJECT_CARD_GALLERY_MAX_VISIBLE);
  for (let visible = upperBound; visible >= 0; visible -= 1) {
    const hidden = total - visible;
    const productWidth = visible * PRODUCT_TILE_WIDTH + Math.max(0, visible - 1) * TILE_GAP;
    const moreWidth = hidden ? TILE_GAP + moreTileWidth : 0;
    if (productWidth + moreWidth <= width + 0.5) return visible;
  }
  return 0;
}
