function countValue(value) {
  const count = Number(value);
  return Number.isFinite(count) ? Math.max(0, Math.trunc(count)) : 0;
}

export function displayedHardwareRequirementCount(hardwareCount, linkedSoftwareCount = 0) {
  // The archive and linked-software totals overlap; use the larger ready source.
  return Math.max(countValue(hardwareCount), countValue(linkedSoftwareCount));
}
