export function clampProductCommentPosition(left, top, width, height, viewportWidth, viewportHeight, margin = 8) {
  return {
    left: Math.max(margin, Math.min(left, viewportWidth - width - margin)),
    top: Math.max(margin, Math.min(top, viewportHeight - height - margin)),
  };
}

export function positionProductCommentBeside(cardRect, width, height, viewportWidth, viewportHeight, margin = 8, gap = 7) {
  const right = cardRect.right + gap;
  const left = cardRect.left - gap - width;
  const rightSpace = viewportWidth - margin - right;
  const leftSpace = cardRect.left - gap - margin;
  const useRight = rightSpace >= width || (leftSpace < width && rightSpace >= leftSpace);
  return clampProductCommentPosition(
    useRight ? right : left, cardRect.top, width, height, viewportWidth, viewportHeight, margin,
  );
}
