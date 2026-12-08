function finiteNumber(value, fallback = 0) {
  const number = Number(value);
  return Number.isFinite(number) ? number : fallback;
}

function nonNegativeNumber(value) {
  return Math.max(0, finiteNumber(value));
}

export function latestProjectProgressStage(records = []) {
  for (let index = records.length - 1; index >= 0; index -= 1) {
    if (records[index]?.recordType === "stage") return records[index];
  }
  return null;
}

export function projectProgressCenterPlan({
  containerTop = 0,
  scrollTop = 0,
  clientHeight = 0,
  scrollHeight = 0,
  targetTop = 0,
  targetHeight = 0,
  currentPaddingBefore = 0,
  currentPaddingAfter = 0,
  oversizedTargetInset = 0,
} = {}) {
  const viewportHeight = nonNegativeNumber(clientHeight);
  const itemHeight = nonNegativeNumber(targetHeight);
  const existingBefore = nonNegativeNumber(currentPaddingBefore);
  const existingAfter = nonNegativeNumber(currentPaddingAfter);
  if (!viewportHeight || !itemHeight) {
    return { paddingBefore: 0, paddingAfter: 0, scrollTop: 0 };
  }

  const targetOffset = finiteNumber(targetTop)
    - finiteNumber(containerTop)
    + nonNegativeNumber(scrollTop)
    - existingBefore;
  const baseScrollHeight = Math.max(
    viewportHeight,
    nonNegativeNumber(scrollHeight) - existingBefore - existingAfter,
  );
  const baseMaxScrollTop = Math.max(0, baseScrollHeight - viewportHeight);
  const desiredScrollTop = itemHeight >= viewportHeight
    ? targetOffset - nonNegativeNumber(oversizedTargetInset)
    : targetOffset - ((viewportHeight - itemHeight) / 2);
  const paddingBefore = Math.max(0, -desiredScrollTop);
  const paddingAfter = Math.max(0, desiredScrollTop - baseMaxScrollTop);
  const maxScrollTop = baseMaxScrollTop + paddingBefore + paddingAfter;
  const centeredScrollTop = Math.min(
    Math.max(desiredScrollTop + paddingBefore, 0),
    maxScrollTop,
  );

  return {
    paddingBefore,
    paddingAfter,
    scrollTop: centeredScrollTop,
  };
}
