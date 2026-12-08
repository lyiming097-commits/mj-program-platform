import { apiGet } from "@/api";
import { taskApi } from "@/presalesTasksApi";

export const OUTPUT_PERIODS = [
  { value: "year", label: "本年" }, { value: "last_year", label: "上年" },
  { value: "quarter", label: "本季度" }, { value: "month", label: "本月" },
];
// Ratios come from the supplied prototype, not from existing financial records.
export const DESIGN_OUTPUT_NODES = [
  { value: "scheme", label: "方案确认", ratio: 30 },
  { value: "rendering", label: "效果图交付", ratio: 30 },
  { value: "construction", label: "施工图（含智能化）交付", ratio: 30 },
  { value: "balance", label: "尾款", ratio: 10 },
];
export const PRESALES_ACCRUAL_NODES = [
  { label: "需求调研", ratio: 2 }, { label: "方案制作", ratio: 2 }, { label: "招投标配合", ratio: 6 },
];

export function outputPeriodRange(period, today) {
  let [year, month] = today.split("-").map(Number);
  if (period === "last_year") year--;
  const firstMonth = period === "month" ? month : period === "quarter" ? Math.floor((month - 1) / 3) * 3 + 1 : 1;
  const months = period === "month" ? 1 : period === "quarter" ? 3 : 12;
  const end = new Date(Date.UTC(year, firstMonth - 1 + months, 0)).toISOString().slice(0, 10);
  return { year, month, quarter: Math.floor((month - 1) / 3) + 1,
    period: ["year", "last_year"].includes(period) ? "year" : period,
    start: `${year}-${String(firstMonth).padStart(2, "0")}-01`, end };
}

export function loadOutputProjects(range, paging = {}) {
  return apiGet("/api/after-sales/presales/project-query", {
    groupBy: "all", startedFrom: range.start, startedTo: range.end, ...paging,
  });
}

export function loadOutputPeople(range, paging = {}) {
  return taskApi.workload({ period: range.period, year: range.year, month: range.month, quarter: range.quarter, ...paging });
}

export function outputDepartments(person, directory) {
  const employee = (directory?.items || []).find(row => String(row.userId) === String(person.userId));
  return [...new Set((employee?.departments || []).map(row => row.name).filter(Boolean))].join(" / ");
}

export function validateOutputPage(result) {
  if (!Array.isArray(result?.items) || !Number.isInteger(result.total) || result.total < 0
      || !Number.isInteger(result.page) || result.page < 1 || !Number.isInteger(result.totalPages) || result.totalPages < 1) {
    throw new Error("数据返回不完整，请重新读取。");
  }
  return result;
}

export async function allOutputRows(loader, range, isCurrent) {
  let page = 1, total, rows = [];
  const ids = new Set();
  do {
    if (!isCurrent()) return null;
    const result = validateOutputPage(await loader(range, { page, pageSize: 100 }));
    if (!isCurrent()) return null;
    if (total === undefined) total = result.total;
    if (result.total !== total || result.page !== page || (page > 1 && !result.items.length)) {
      throw new Error("导出期间数据已变化，请重试。");
    }
    for (const row of result.items) {
      const id = String(row.id ?? row.userId ?? "");
      if (!id || ids.has(id)) throw new Error("导出数据不完整，请重试。");
      ids.add(id); rows.push(row);
    }
    if (rows.length >= total) break;
    page++;
    if (page > result.totalPages) throw new Error("导出数据不完整，请重试。");
  } while (true);
  if (rows.length !== total) throw new Error("导出数据不完整，请重试。");
  return rows;
}

export function outputCsv(projects, people, directory, range) {
  const rows = [
    ["产值分析", `${range.start} ~ ${range.end}`, "单位：万元"],
    ["数据说明", "项目按启动日期筛选；人员按任务计划开始日期及工时工作日期筛选。设计费、毛利、产值确认、计提及分摊记录待补充，金额留空。"],
    [], ["项目设计产值确认明细"],
    ["项目", "设计费", "方案确认30%", "效果图交付30%", "施工图交付30%", "尾款10%", "已确认金额", "确认率", "归属人", "项目设计负责人（参考）"],
    ...projects.map(row => [row.name, "", "", "", "", "", "", "", "", (row.designOwners || []).map(person => person.name).join("、")]),
    [], ["售前配合计提明细"],
    ["项目", "毛利", "需求调研2%", "方案制作2%", "招投标配合6%", "已计提金额", "归属人"],
    ...projects.map(row => [row.name, "", "", "", "", "", ""]),
    [], ["个人产值分摊汇总（任务相关人员）"],
    ["人员", "部门", "设计确认产值", "售前计提产值", "绩效产值合计", "产值占比", "主要贡献节点", "关联项目数（参考）", "负责的任务数（参考）", "本期工时（参考）"],
    ...people.map(row => [row.name, outputDepartments(row, directory), "", "", "", "", "", row.projectCount, row.taskCount, row.actualHours]),
  ];
  function cell(value) {
    let text = String(value ?? "");
    if (/^[\s]*[=+\-@\t\r]/.test(text)) text = "'" + text;
    return '"' + text.replaceAll('"', '""') + '"';
  }
  return "\ufeff" + rows.map(row => row.map(cell).join(",")).join("\r\n");
}
