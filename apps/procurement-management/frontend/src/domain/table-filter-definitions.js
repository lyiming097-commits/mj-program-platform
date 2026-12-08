import { uniqueFilterOptions } from "./table-filters.js";

// Each caller declares its fields explicitly. Labels and sample values never determine types.
export function rangeDefinitions({ dates = [], numbers = [], none = [] } = {}, overrides = {}) {
  const result = Object.fromEntries([
    ...dates.map((key) => [key, { type: "date-range" }]),
    ...numbers.map((key) => [key, { type: "number-range" }]),
    ...none.map((key) => [key, { type: "none" }]),
  ]);
  for (const [key, definition] of Object.entries(overrides)) result[key] = { ...result[key], ...definition };
  return result;
}

export function resolveFilterDefinitions(legacy = {}, schema = {}) {
  const result = { ...legacy };
  for (const [key, definition] of Object.entries(schema)) {
    result[key] = { ...legacy[key], ...definition };
    if (definition.type && definition.type !== "multi") result[key].multiple = false;
  }
  return result;
}

export function progressFilterDefinitions(fields, rows) {
  return Object.fromEntries(fields.map((field) => [field.key, {
    type: ({ date: "date-range", number: "number-range", person: "multi", select: "multi" })[field.type] || "text",
    multiple: field.type === "person" || field.type === "select",
    options: uniqueFilterOptions(rows, field.key),
  }]));
}

export function columnFilterDefinitions(columns, rows, schema = {}) {
  return Object.fromEntries(columns.map(column => {
    const definition = { type: "text", ...column.filter, ...schema[column.key] };
    if (["select", "multi"].includes(definition.type)) definition.options = uniqueFilterOptions(rows, column.key, definition);
    return [column.key, definition];
  }));
}
