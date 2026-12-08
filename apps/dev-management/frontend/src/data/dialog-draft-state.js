function canonicalDraftValue(value) {
  if (Array.isArray(value)) return value.map(canonicalDraftValue);
  if (value && typeof value === "object") {
    return Object.fromEntries(
      Object.keys(value)
        .sort()
        .map((key) => [key, canonicalDraftValue(value[key])]),
    );
  }
  if (typeof value === "string") return value.trim();
  if (value === undefined) return null;
  return value;
}

export function dialogDraftSnapshot(value) {
  return JSON.stringify(canonicalDraftValue(value));
}

export function sortedDialogIds(values = []) {
  return [...new Set(values.map((value) => String(value ?? "").trim()).filter(Boolean))].sort();
}
