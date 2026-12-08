import { filterRows } from "./table-filters.js";
import { progressFilterDefinitions } from "./table-filter-definitions.js";
import fields from "../data/progress-fields.json" with { type: "json" };
import presets from "../data/progress-presets.json" with { type: "json" };
export const PROGRESS_FIELDS = fields;
export const DEFAULT_COLUMNS = [
  "orderDate",
  "customer",
  "business",
  "sales",
  "due",
  "buyer",
  "production",
  "expectedDelivery",
  "warning",
  "drawing",
  "technical",
  "custom",
  "category",
  "communication",
  "docNo",
  "product",
  "quantity",
];
export const OPERATORS = [
  ["contains", "包含"],
  ["notContains", "不包含"],
  ["in", "属于（逗号分隔）"],
  ["eq", "等于"],
  ["neq", "不等于"],
  ["empty", "为空"],
  ["notEmpty", "不为空"],
  ["gt", "大于"],
  ["lt", "小于"],
  ["gte", "大于等于"],
  ["lte", "小于等于"],
];
export function defaultTableConfig() {
  return { active: "delivery", views: structuredClone(presets), labels: {}, options: {}, customFields: [] };
}
export function tableFields(config = {}) {
  const base = [...fields, ...(config.customFields || []).filter(f => /^custom_/.test(f.key) && ['text','date','number','select','person'].includes(f.type))];
  return base.map(f => ({...f,label:config.labels?.[f.key] || f.label, options:config.options?.[f.key] || f.options || []}));
}
export function validTableConfig(config) {
  if (!config?.views?.length) return defaultTableConfig();
  const keys = new Set(tableFields(config).map((f) => f.key));
  const fallback = defaultTableConfig().views[0];
  const views = config.views
    .filter((v) => v.id && v.label)
    .map((v) => ({
      ...fallback,
      ...v,
      columns: [
        ...new Set(
          (v.columns?.some((k) => keys.has(k))
            ? v.columns
            : DEFAULT_COLUMNS
          ).filter((k) => keys.has(k)),
        ),
      ],
      rules: (v.rules || []).filter(
        (r) => keys.has(r.field) && OPERATORS.some(([op]) => op === r.op),
      ),
      ...(v.columnFilters && typeof v.columnFilters === "object" && !Array.isArray(v.columnFilters)
        ? { columnFilters: Object.fromEntries(Object.entries(v.columnFilters).filter(([key]) => keys.has(key))) } : {}),
      groups: (v.groups || []).filter((k) => keys.has(k)),
      sorts: (v.sorts || []).filter((s) => keys.has(s.field)),
      widths: v.widths || {},
      freeze: Math.max(
        0,
        Math.min(Number(v.freeze) || 0, (v.columns || DEFAULT_COLUMNS).length),
      ),
    }));
  if (!views.length) return defaultTableConfig();
  return {
    labels:config.labels || {}, options:config.options || {}, customFields:config.customFields || [],
    views,
    active: views.some((v) => v.id === config.active)
      ? config.active
      : views[0].id,
  };
}
export function matchesRule(row, rule) {
  const value = row[rule.field],
    query = String(rule.value ?? "").toLocaleLowerCase(),
    text = String(value ?? "").toLocaleLowerCase();
  if (rule.op === "empty") return value == null || text === "";
  if (rule.op === "notEmpty") return value != null && text !== "";
  if (rule.op === "contains") return text.includes(query);
  if (rule.op === "notContains") return !text.includes(query);
  if (rule.op === "in")
    return (
      Array.isArray(rule.value)
        ? rule.value
        : String(rule.value || "").split(/[,，、]/)
    )
      .map((v) => String(v).trim().toLocaleLowerCase())
      .includes(text);
  if (rule.op === "eq") return text === query;
  if (rule.op === "neq") return text !== query;
  if (value == null || value === "") return false;
  const isNumber = fields.find((f) => f.key === rule.field)?.type === "number";
  const a = isNumber ? Number(value) : text,
    b = isNumber ? Number(rule.value) : query;
  return (
    { gt: () => a > b, lt: () => a < b, gte: () => a >= b, lte: () => a <= b }[
      rule.op
    ]?.() ?? true
  );
}
export function viewRows(rows, view, query = "", definitions = progressFilterDefinitions(fields, rows)) {
  const q = query.trim().toLocaleLowerCase();
  return (definitions ? filterRows(rows, view.columnFilters || {}, definitions) : rows)
    .filter(
      (row) =>
        (!q ||
          Object.values(row).some(
            (v) =>
              typeof v !== "object" &&
              String(v).toLocaleLowerCase().includes(q),
          )) &&
        (!view.rules.length ||
          (view.match === "any"
            ? view.rules.some((r) => matchesRule(row, r))
            : view.rules.every((r) => matchesRule(row, r)))),
    )
    .sort((a, b) => {
      for (const sort of [...view.groups.map(field => view.sorts.find(s=>s.field===field)||{field,direction:"asc"}), ...view.sorts.filter(s=>!view.groups.includes(s.field))]) {
        const emptyA = a[sort.field] == null || a[sort.field] === "",
          emptyB = b[sort.field] == null || b[sort.field] === "";
        if (emptyA !== emptyB) return emptyA ? 1 : -1;
        const result = String(a[sort.field] ?? "").localeCompare(
          String(b[sort.field] ?? ""),
          "zh-CN",
          { numeric: true },
        );
        if (result) return sort.direction === "desc" ? -result : result;
      }
      return 0;
    });
}
export function groupedRows(rows, groups, definitions = fields) {
 const result=[];
 function walk(items,depth,path) {
  if(depth>=groups.length){result.push({key:JSON.stringify(path),label:'',rows:items,ancestors:path.map((_,i)=>JSON.stringify(path.slice(0,i+1))),depth});return;}
  const field=groups[depth],buckets=new Map();
  for(const row of items){const value=row[field] === '' || row[field] == null?'未填写':String(row[field]);if(!buckets.has(value))buckets.set(value,[]);buckets.get(value).push(row);}
  for(const [value,items] of buckets){const next=[...path,`${field}:${value}`],key=JSON.stringify(next);result.push({key,label:`${definitions.find(f=>f.key===field)?.label||{supplier:'供应商',purpose:'采购用途',taskId:'关联任务'}[field]||field}：${value}`,rows:[],count:items.length,completion:items.some(r=>r.production!=null)?Math.round(items.filter(r=>r.production==='已完成').length/items.length*100):undefined,depth,ancestors:path.map((_,i)=>JSON.stringify(path.slice(0,i+1)))});walk(items,depth+1,next);}
 }
 if(!groups.length)return [{key:'',label:'',rows}];
 walk(rows,0,[]);return result;
}
export function csvContent(columns, rows) {
  const escape = (value) =>
    `"${String(value ?? "")
      .replace(/^[=+@-]/, "'$&")
      .replaceAll('"', '""')}"`;
  return (
    "\ufeff" +
    [
      columns.map((c) => c.label),
      ...rows.map((row) => columns.map((c) => row.warehouseExact?.[c.key] ?? row[c.key] ?? "")),
    ]
      .map((cells) => cells.map(escape).join(","))
      .join("\r\n")
  );
}
export function downloadCsv(columns, rows, name) {
  const url = URL.createObjectURL(
    new Blob([csvContent(columns, rows)], { type: "text/csv;charset=utf-8" }),
  );
  const a = document.createElement("a");
  a.href = url;
  a.download = `${name}.csv`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
