export function normalizeVersionLabel(value) {
  const label = String(value ?? "").trim();
  if (!label) return "";
  return /^[Vv]/.test(label) ? `V${label.slice(1)}` : `V${label}`;
}

export function versionLabelBody(value) {
  return normalizeVersionLabel(value).slice(1);
}
