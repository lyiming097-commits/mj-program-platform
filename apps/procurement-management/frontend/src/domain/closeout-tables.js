import { money } from "./constants.js";
import { rangeDefinitions } from "./table-filter-definitions.js";

export const amountCell = value => ({ display: money(value), raw: value });

// Display text and comparison values travel together; formatted currency is never parsed.
export function closeoutTable(title, labels, values, { numbers = [], dates = [], selects = [], none = [] } = {}) {
  const key = index => `c${index}`;
  const schema = rangeDefinitions({ numbers: numbers.map(key), dates: dates.map(key), none: none.map(key) },
    Object.fromEntries(selects.map(index => [key(index), { type: "select" }])));
  return {
    title,
    columns: labels.map((label, index) => ({
      key: key(index), label, width: /附件|备注|内容|关联/.test(label) ? 230 : 160,
      filter: { type: "text", ...schema[key(index)], getValue: row => row.filterValues[key(index)] },
    })),
    rows: values.map((cells, index) => ({
      id: String(index),
      ...Object.fromEntries(cells.map((value, index) => [key(index), value && typeof value === "object" && "display" in value ? value.display : value ?? ""])),
      filterValues: Object.fromEntries(cells.map((value, index) => [key(index), value && typeof value === "object" && "raw" in value ? value.raw : value])),
    })),
  };
}
