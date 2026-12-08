export function normalizeSearchOption(option) {
  if (typeof option !== "object" || option === null) {
    const value = String(option ?? "");
    return { value, label: value, disabled: false, source: option };
  }
  return {
    value: String(option.value ?? option.id ?? ""),
    label: String(option.label ?? option.name ?? option.value ?? option.id ?? ""),
    disabled: Boolean(option.disabled),
    disabledReason: option.disabledReason || option.reason || '',
    source: option.source ?? option,
  };
}

export function mergeSearchOptions(localOptions, remoteOptions, query = "") {
  const byValue = new Map();
  const keyword = String(query).trim().toLocaleLowerCase();
  for (const option of localOptions) {
    const normalized = normalizeSearchOption(option);
    const searchable = `${normalized.label} ${normalized.value} ${option?.code || ""}`.toLocaleLowerCase();
    if ((!keyword || searchable.includes(keyword)) && !byValue.has(normalized.value)) byValue.set(normalized.value, normalized);
  }
  // Remote search already matches codes, specifications and other server fields.
  // Filtering its labels again would discard legitimate matches.
  for (const option of remoteOptions) {
    const normalized = normalizeSearchOption(option);
    if (normalized.value && !byValue.has(normalized.value)) byValue.set(normalized.value, normalized);
  }
  return [...byValue.values()];
}
