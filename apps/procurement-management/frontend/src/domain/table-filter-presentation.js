const TYPE_PLACEHOLDERS = {
  text: (label) => `筛选${label}`,
  search: (label) => `筛选${label}`,
  select: (label) => `全部${label}`,
  "search-select": (label) => `全部${label}`,
  multi: (label) => `选择${label}`,
  date: (label) => `选择${label}`,
  "date-range": (label) => `选择${label}范围`,
  "number-range": (label) => `筛选${label}范围`,
  checkbox: (label) => `仅看${label}`,
};

export function filterPlaceholder(column = {}, definition = {}) {
  const label = String(column.label ?? column.key ?? "").trim();
  const explicit = String(definition.placeholder ?? "").trim();
  if (explicit && explicit !== label) return explicit;
  if (!label || definition.type === "none") return explicit;

  const type = definition.multiple ? "multi" : definition.type || "text";
  return (TYPE_PLACEHOLDERS[type] || TYPE_PLACEHOLDERS.text)(label);
}
