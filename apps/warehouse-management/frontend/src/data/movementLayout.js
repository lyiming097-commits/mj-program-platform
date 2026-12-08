export const MOVEMENT_DEFAULT_LAYOUT = Object.freeze({ focus: "inbound", ratio: 0.5 });

export function clampMovementRatio(value) {
  return Math.min(0.99, Math.max(0.01, Number(value) || 0.5));
}

export function movementLayoutFromPosition({ leftWidth, availableWidth, focus = "split", hysteresis = true }) {
  const width = Math.max(1, Number(availableWidth) || 1);
  const left = Math.min(width, Math.max(0, Number(leftWidth) || 0));
  const threshold = Math.min(180, width * 0.2);
  const reopenMargin = hysteresis ? Math.min(28, width * 0.04) : 0;
  if (left <= threshold + (focus === "outbound" ? reopenMargin : 0)) return { focus: "outbound", ratio: clampMovementRatio(left / width) };
  if (width - left <= threshold + (focus === "inbound" ? reopenMargin : 0)) return { focus: "inbound", ratio: clampMovementRatio(left / width) };
  return { focus: "split", ratio: clampMovementRatio(left / width) };
}

export function movementLayoutFromKey({ focus, ratio, key }) {
  if (key === "Home") return { focus: "outbound", ratio: clampMovementRatio(ratio) };
  if (key === "End") return { focus: "inbound", ratio: clampMovementRatio(ratio) };
  if (key === "Enter") return { focus: "split", ratio: 0.5 };
  if (focus === "inbound" && key === "ArrowLeft") return { focus: "split", ratio: 0.7 };
  if (focus === "outbound" && key === "ArrowRight") return { focus: "split", ratio: 0.3 };
  if (focus !== "split" || !["ArrowLeft", "ArrowRight"].includes(key)) return { focus, ratio: clampMovementRatio(ratio) };
  return { focus: "split", ratio: clampMovementRatio(Number(ratio) + (key === "ArrowLeft" ? -0.05 : 0.05)) };
}
