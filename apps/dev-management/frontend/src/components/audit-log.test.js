import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import {
  AUDIT_TEXT_FILTER_DEBOUNCE_MS,
  auditActionLabel,
  auditChangeSummary,
  auditFieldLabel,
  auditObjectTypeLabel,
  buildAuditChangeRows,
  buildAuditQuery,
  createAuditTextFilterScheduler,
  diffAuditCollection,
  formatAuditChangeValue,
  formatAuditDateTime,
  formatAuditJson,
  formatAuditValue,
  isLegacyAuditLog,
} from "./audit-log.js";

const auditBoardSource = readFileSync(new URL("./AuditLogBoard.vue", import.meta.url), "utf8");

test("audit labels translate known values and hide unknown technical codes", () => {
  const objectTypes = [{ value: "project", label: "项目" }, { value: "permission_configuration", label: "权限配置" }];
  const actions = [{ value: "replace_participants", label: "调整参与人" }, { value: "replace", label: "替换配置" }];
  assert.equal(auditObjectTypeLabel("project", objectTypes), "项目");
  assert.equal(auditActionLabel("replace_participants", actions), "调整参与人");
  assert.equal(auditObjectTypeLabel("permission_configuration", objectTypes), "权限配置");
  assert.equal(auditActionLabel("replace", actions), "替换配置");
  assert.equal(auditFieldLabel("requirementType"), "硬件需求类型");
  assert.equal(auditFieldLabel("source"), "硬件需求类型");
  assert.equal(auditFieldLabel("defectType"), "软件需求类型");
  assert.equal(auditFieldLabel("stage", "requirement"), "硬件需求阶段");
  assert.equal(auditFieldLabel("stage", "software_defect"), "软件需求阶段");
  assert.equal(auditFieldLabel("priority", "requirement"), "硬件需求优先级");
  assert.equal(auditFieldLabel("priority", "software_defect"), "软件需求优先级");
  assert.equal(auditFieldLabel("participants"), "项目参与人");
  assert.equal(auditFieldLabel("lifecyclePeriod"), "生命周期周期");
  assert.equal(auditFieldLabel("softDeleteDays"), "历史清理期限");
  assert.equal(auditFieldLabel("futureField"), "其他信息");
  assert.equal(auditObjectTypeLabel("future_type"), "其他业务对象");
  assert.equal(auditActionLabel("future_action"), "其他操作");
});

test("buildAuditQuery trims filters and omits empty values", () => {
  assert.deepEqual(buildAuditQuery({
    search: "  P-100  ",
    actor: " ",
    objectType: "project",
    action: "update",
    createdFrom: "2026-09-01",
    createdTo: "",
  }, 2, 20), {
    page: 2,
    pageSize: 20,
    search: "P-100",
    objectType: "project",
    action: "update",
    createdFrom: "2026-09-01",
  });
});

test("audit text filter scheduler coalesces input and supports flush and cancel", () => {
  const pending = new Map();
  const delays = [];
  const calls = [];
  let nextTimer = 0;
  const scheduler = createAuditTextFilterScheduler(
    () => calls.push("filtered"),
    {
      setTimer(callback, delay) {
        nextTimer += 1;
        pending.set(nextTimer, callback);
        delays.push(delay);
        return nextTimer;
      },
      clearTimer(timer) {
        pending.delete(timer);
      },
    },
  );

  scheduler.schedule();
  scheduler.schedule();
  assert.deepEqual(delays, [AUDIT_TEXT_FILTER_DEBOUNCE_MS, AUDIT_TEXT_FILTER_DEBOUNCE_MS]);
  assert.equal(pending.size, 1);
  const [scheduledTimer, scheduledCallback] = [...pending.entries()][0];
  pending.delete(scheduledTimer);
  scheduledCallback();
  assert.deepEqual(calls, ["filtered"]);

  scheduler.schedule();
  scheduler.flush();
  assert.equal(pending.size, 0);
  assert.deepEqual(calls, ["filtered", "filtered"]);

  scheduler.schedule();
  scheduler.cancel();
  assert.equal(pending.size, 0);
  assert.deepEqual(calls, ["filtered", "filtered"]);
});

test("audit board uses shared filters and applies filter changes without a query button", () => {
  assert.match(auditBoardSource, /import ProductFilterSelect/);
  assert.equal(auditBoardSource.match(/<ProductFilterSelect/g)?.length, 2);
  assert.equal(auditBoardSource.match(/<ProductDatePicker/g)?.length, 2);
  assert.match(auditBoardSource, /role="search" aria-label="筛选操作日志"/);
  assert.match(auditBoardSource, /createAuditTextFilterScheduler/);
  assert.match(auditBoardSource, /@change="applyImmediateFilter\('objectType', \$event\)"/);
  assert.match(auditBoardSource, /@change="applyImmediateFilter\('action', \$event\)"/);
  assert.match(auditBoardSource, /@change="applyImmediateFilter\('createdFrom', \$event\)"/);
  assert.match(auditBoardSource, /@change="applyImmediateFilter\('createdTo', \$event\)"/);
  assert.match(auditBoardSource, />\s*清空筛选\s*<\/button>/);
  assert.doesNotMatch(auditBoardSource, />\s*查询\s*<\/button>/);
});

test("audit value formatters handle empty and invalid data", () => {
  assert.equal(formatAuditDateTime("invalid"), "-");
  assert.equal(formatAuditJson({}), "无");
  assert.equal(formatAuditJson({ status: "完成" }), '{\n  "status": "完成"\n}');
  assert.equal(formatAuditValue(null), "未填写");
  assert.equal(formatAuditValue(""), "未填写");
  assert.equal(formatAuditValue(false), "否");
  assert.equal(formatAuditValue(undefined, false), "未填写");
  assert.equal(formatAuditValue({ id: 7, label: "研发平台", number: "P-7" }), "研发平台");
  assert.equal(formatAuditValue({ company: "麦捷科技", productCamp: "控制终端", product: "X1" }), "麦捷科技 / 控制终端 / X1");
  assert.equal(
    formatAuditValue({ id: 42, label: "智慧教室控制终端", kingdeeCode: "KD-001" }),
    "智慧教室控制终端（金蝶编码：KD-001）",
  );
  assert.equal(formatAuditValue({ futureKey: "futureValue" }), "内容已调整");
  assert.equal(
    formatAuditValue({
      permission: "requester",
      scopeType: "employee",
      target: { id: "u-1", label: "张三" },
    }),
    "需求方（历史） · 成员：张三",
  );
  assert.equal(
    formatAuditValue({
      permission: "project_admin",
      scopeType: "departmentSub",
      target: { id: "d-1", label: "研发中心" },
    }),
    "项目管理 · 部门及下级：研发中心",
  );
});

test("audit change rows preserve missing versus null and classify fields", () => {
  const rows = buildAuditChangeRows({
    changedFields: ["owner", "status", "summary"],
    beforeValues: { owner: null, status: "待评审" },
    afterValues: { owner: { id: "u-1", label: "张三" }, summary: null },
  });
  assert.deepEqual(rows.map((row) => [row.key, row.changeType]), [
    ["owner", "updated"],
    ["status", "deleted"],
    ["summary", "created"],
  ]);
  assert.equal(formatAuditValue(rows[2].afterValue, rows[2].afterPresent), "未填写");
});

test("collection differences report additions and removals", () => {
  const before = [{ id: "u-1", label: "张三" }, { id: "u-2", label: "李四" }];
  const after = [{ id: "u-2", label: "李四" }, { id: "u-3", label: "王五" }];
  assert.deepEqual(diffAuditCollection(before, after), {
    added: [{ id: "u-3", label: "王五" }],
    removed: [{ id: "u-1", label: "张三" }],
  });
});

test("audit summaries distinguish detailed and legacy records", () => {
  assert.equal(isLegacyAuditLog({ detailVersion: 0 }), true);
  assert.equal(auditChangeSummary({ detailVersion: 0 }), "旧日志未记录具体内容");
  assert.equal(auditChangeSummary({
    detailVersion: 1,
    changedFields: ["status", "owner", "participants", "summary"],
    changeCount: 4,
  }), "状态、负责人、项目参与人等 4 项变化");
});

test("unknown fields stay business-readable while technical keys remain available", () => {
  const rows = buildAuditChangeRows({
    changedFields: ["futureInternalField"],
    beforeValues: { futureInternalField: { internalId: 1 } },
    afterValues: { futureInternalField: { internalId: 2 } },
  });
  assert.equal(rows[0].key, "futureInternalField");
  assert.equal(rows[0].label, "其他信息");
  assert.equal(formatAuditChangeValue(rows[0], rows[0].beforeValue), "内容已调整");
  assert.equal(formatAuditChangeValue(rows[0], rows[0].afterValue), "内容已调整");
  assert.equal(formatAuditChangeValue(rows[0], "futureInternalCode"), "内容已调整");
});

test("user ID fields remain available technically but are omitted from business changes", () => {
  const rows = buildAuditChangeRows({
    changedFields: ["status", "completedByUserId"],
    beforeValues: { status: "进行中", completedByUserId: "internal-user-1" },
    afterValues: { status: "已完成", completedByUserId: "internal-user-2" },
  });
  assert.deepEqual(rows.map((row) => row.key), ["status"]);
});
