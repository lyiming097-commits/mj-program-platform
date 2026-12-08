import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { contentSummary, emptyStatisticsFilters, formatStatisticsTime, parseStatisticsLocation, statisticsFilterError,
  statisticsExportFilename, statisticsLocation, statisticsQuery, statisticsSubmitterOptions } from "./mall-statistics.js";

test("Excel download uses the server's readable filename with a safe fallback", () => {
  const filename = "商城提议明细_20261015_123456.xlsx";
  assert.equal(statisticsExportFilename(`attachment; filename*=utf-8''${encodeURIComponent(filename)}`), filename);
  assert.equal(statisticsExportFilename(`attachment; filename="${filename}"`), filename);
  for (const header of ["", "attachment; filename*=utf-8''%broken", 'attachment; filename="../../file.xlsx"']) {
    assert.equal(statisticsExportFilename(header), "商城提议明细.xlsx");
  }
});

test("statistics URL preserves other parameters, Unicode identities, range and page", () => {
  const filters = { ...emptyStatisticsFilters(), submitterId: ["用户/a&b", "same-2"], handlerId: ["actual"],
    reviewResult: ["通过", "驳回"], currentStage: ["开发中"], submittedFrom: "2026-10-01", submittedTo: "2026-10-14", handledTo: "2026-10-15", page: 2 };
  const location = statisticsLocation("https://example.com/dev-management/statistics/?other=value#section", filters);
  const url = new URL(location, "https://example.com");
  assert.equal(url.searchParams.get("other"), "value");
  assert.equal(url.hash, "#section");
  assert.deepEqual(parseStatisticsLocation(location), filters);
  assert.deepEqual(statisticsQuery(filters), { submitterId: filters.submitterId, handlerId: ["actual"], reviewResult: ["通过", "驳回"],
    currentStage: ["开发中"], submittedFrom: "2026-10-01", submittedTo: "2026-10-14", handledTo: "2026-10-15", page: 2, pageSize: 20 });
  assert.deepEqual(url.searchParams.getAll("submitterId"), filters.submitterId);
  assert.equal(new URL(statisticsLocation(location, { page: 1 }), url).searchParams.get("other"), "value");
  assert.deepEqual(parseStatisticsLocation("/dev-management/statistics/?page=invalid"), emptyStatisticsFilters());
  assert.deepEqual(parseStatisticsLocation("?submitterId=old&submitterId=old").submitterId, ["old"]);
  assert.equal(parseStatisticsLocation("?page=-1").page, 1);
});

test("invalid dates and ranges remain visible for correction", () => {
  assert.match(statisticsFilterError({ submittedFrom: "2026-02-30" }), /日期无效/);
  assert.match(statisticsFilterError({ submittedFrom: "2026-10-15", submittedTo: "2026-10-14" }), /晚于/);
  assert.equal(statisticsFilterError({ submittedFrom: "2024-02-29", submittedTo: "2024-02-29" }), "");
  assert.equal(statisticsFilterError({}), "");
  assert.match(statisticsFilterError({ handledFrom: "2026-10-15", handledTo: "2026-10-14" }), /处理开始日期不能晚于/);
  assert.match(statisticsFilterError({ handledTo: "invalid" }), /处理日期无效/);
  assert.match(statisticsFilterError({ reviewResult: ["通过", "invalid"] }), /审核结果/);
  assert.match(statisticsFilterError({ reviewResult: ["历史未记录"] }), /审核结果/);
  assert.match(statisticsFilterError({ currentStage: ["归档"] }), /当前需求阶段/);
  assert.match(statisticsFilterError({ handlerId: ["x".repeat(65)] }), /处理人/);
});

test("legacy review selection is removed while other filters survive and pagination resets", () => {
  for (const reviewResults of [["历史未记录"], ["通过", "历史未记录", "驳回"]]) {
    const url = new URL("https://example.com/dev-management/statistics/?submitterId=jiang&handlerId=actual&currentStage=开发中&submittedFrom=2026-10-01&page=3&other=retained#section");
    reviewResults.forEach(value => url.searchParams.append("reviewResult", value));
    const filters = parseStatisticsLocation(url.href);
    assert.deepEqual(filters.reviewResult, reviewResults.filter(value => value !== "历史未记录"));
    assert.deepEqual(filters.submitterId, ["jiang"]);
    assert.deepEqual(filters.handlerId, ["actual"]);
    assert.deepEqual(filters.currentStage, ["开发中"]);
    assert.equal(filters.submittedFrom, "2026-10-01");
    assert.equal(filters.page, 1);
    assert.equal(statisticsFilterError(filters), "");
    const migrated = new URL(statisticsLocation(url.href, filters), url);
    assert.equal(migrated.searchParams.get("page"), null);
    assert.equal(migrated.searchParams.get("other"), "retained");
    assert.equal(migrated.hash, "#section");
    assert.deepEqual(parseStatisticsLocation(migrated.href), filters);
    assert.deepEqual(statisticsQuery(filters).reviewResult || [], filters.reviewResult);
  }
  const invalid = parseStatisticsLocation("?reviewResult=历史未记录&reviewResult=invalid&page=2");
  assert.deepEqual(invalid.reviewResult, ["invalid"]);
  assert.match(statisticsFilterError(invalid), /审核结果/);
  assert.equal(parseStatisticsLocation("?reviewResult=通过&page=2").page, 2);
});

test("times use Beijing seconds and missing snapshots never fall back to current content", () => {
  assert.equal(formatStatisticsTime("2026-10-13T16:00:01Z"), "2026-10-14 00:00:01");
  assert.equal(formatStatisticsTime(null), "历史未记录");
  assert.equal(formatStatisticsTime(null, "—"), "—");
  assert.equal(contentSummary(null), "历史未记录");
  assert.equal(contentSummary({ title: "提议", description: "说明", expectedOutcome: "预期" }), "提议；说明；预期");
});

test("submitter candidates keep distinct IDs and history while enriching only visible people", () => {
  const options = statisticsSubmitterOptions([
    { submitterId: "1", submitterName: "同名" }, { submitterId: "2", submitterName: "同名" },
    { submitterId: "former", submitterName: "历史人员" },
  ], [{ userId: "1", pinyin: "tong ming", pinyinInitials: "tm" }, { userId: "invisible", name: "范围外人员" }]);
  assert.deepEqual(options.map(item => item.label), ["同名（1）", "同名（2）", "历史人员"]);
  assert.equal(options[0].pinyin, "tong ming");
  assert.equal(options[2].value, "former");
  assert.equal(statisticsSubmitterOptions([{ handlerId: "former", handlerName: "历史处理人" }], [], "handler")[0].label, "历史处理人");
});

test("filters live in six table headers, remain available without data and encode repeated query parameters locally", async () => {
  const board = await readFile(new URL("./MallStatisticsBoard.vue", import.meta.url), "utf8");
  const menu = await readFile(new URL("./StatisticsTableFilter.vue", import.meta.url), "utf8");
  const api = await readFile(new URL("../api/dev-management.js", import.meta.url), "utf8");
  assert.doesNotMatch(board, /statistics-filters|ProductFilterSelect|ProductDatePicker/);
  assert.equal((board.match(/<StatisticsTableFilter /g) || []).length, 6);
  assert.doesNotMatch(board, /<template v-if="data">/);
  assert.match(menu, /Teleport to="body"/);
  assert.match(menu, /type="date"/);
  assert.match(menu, /event.key === "Escape"/);
  assert.match(api.slice(api.indexOf("function mallStatisticsQuery"), api.indexOf("export async function getRequirement")), /query.append/);
});

test("page route is lazy, desktop only, permission checked and outside workspace data stack", async () => {
  const app = await readFile(new URL("../App.vue", import.meta.url), "utf8");
  assert.match(app, /defineAsyncComponent\(\(\) => import\("@\/components\/MallStatisticsBoard.vue"\)\)/);
  assert.match(app, /item.id === "statistics" \? canViewStatistics.value/);
  assert.match(app, /APP_CAPABILITIES.REQUIREMENT_VIEW/);
  assert.ok(app.indexOf('id: "settings"') < app.indexOf('id: "statistics"'));
  const workspace = await readFile(new URL("./product-development/WorkspacePageStack.vue", import.meta.url), "utf8");
  assert.doesNotMatch(workspace, /MallStatisticsBoard/);
});
