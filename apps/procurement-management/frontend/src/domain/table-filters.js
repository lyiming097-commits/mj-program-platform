import { matchesRange } from "./filter-ranges.js";

function text(value) {
  return String(value ?? "").trim().toLocaleLowerCase();
}

function valueFor(row, key, definition = {}) {
  return typeof definition.getValue === "function" ? definition.getValue(row) : row?.[key];
}

function hasFilter(value) {
  if (Array.isArray(value)) return value.some((item) => item !== "" && item !== null && item !== undefined);
  if (value && typeof value === "object") return Object.values(value).some((item) => item !== "" && item !== null && item !== undefined);
  return value !== "" && value !== null && value !== undefined && value !== false;
}

export function filterRows(rows, filters = {}, definitions = {}) {
  return rows.filter((row) => Object.entries(filters).every(([key, filterValue]) => {
    if (!hasFilter(filterValue)) return true;
    const definition = definitions[key] || {};
    if (definition.type === "none") return true;
    if (typeof definition.matches === "function") return definition.matches(row, filterValue);
    const actualText = text(valueFor(row, key, definition));
    if (definition.type === "date-range" || definition.type === "number-range")
      return matchesRange(valueFor(row, key, definition), filterValue, definition);
    if (definition.type === "checkbox") return Boolean(valueFor(row, key, definition)) === Boolean(filterValue);
    if (Array.isArray(filterValue)) return filterValue.map(text).includes(actualText);
    if (definition.type === "select" || definition.type === "multi" || definition.type === "date") return actualText === text(filterValue);
    return actualText.includes(text(filterValue));
  }));
}

export function uniqueFilterOptions(rows, key, definition = {}) {
  if (Array.isArray(definition.options) && definition.options.length) return definition.options;
  const values = new Map();
  rows.forEach((row) => {
    const value = valueFor(row, key, definition);
    if (value === null || value === undefined || value === "") return;
    const stringValue = String(value);
    if (!values.has(stringValue)) values.set(stringValue, { value: stringValue, label: stringValue });
  });
  return [...values.values()].sort((a, b) => a.label.localeCompare(b.label, "zh-CN"));
}

export function activeFilterKeys(filters = {}) {
  return Object.entries(filters)
    .filter(([, value]) => hasFilter(value))
    .map(([key]) => key);
}

export function clearTableFilters(filters = {}) {
  return Object.fromEntries(Object.keys(filters).map((key) => {
    const value = filters[key];
    if (Array.isArray(value)) return [key, []];
    if (value && typeof value === "object") return [key, Object.fromEntries(Object.keys(value).map((field) => [field, ""]))];
    if (typeof value === "boolean") return [key, false];
    return [key, ""];
  }));
}
