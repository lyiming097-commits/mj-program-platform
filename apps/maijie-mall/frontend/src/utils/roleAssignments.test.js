import assert from "node:assert/strict";
import test from "node:test";

import {
  apiErrorMessage,
  filterAvailableAssignmentRules,
} from "./roleAssignments.js";

test("saving a full assignment snapshot drops unavailable legacy targets", () => {
  const rules = [
    { roleCode: "salesperson", scopeType: "employee", targetId: "573043623126155694", targetName: "李婷婷" },
    { roleCode: "project_manager", scopeType: "excludedEmployee", targetId: "573043623126155694", targetName: "李婷婷" },
    { roleCode: "admin", scopeType: "employee", targetId: "08526426071172422", targetName: "郑婷" },
    { roleCode: "admin", scopeType: "department", targetId: "active-department", targetName: "管理部" },
    { roleCode: "admin", scopeType: "departmentSub", targetId: "removed-department", targetName: "已删除部门" },
  ];

  assert.deepEqual(
    filterAvailableAssignmentRules(rules, {
      departmentIds: ["active-department"],
      employeeIds: ["08526426071172422"],
    }),
    [rules[2], rules[3]],
  );
});

test("API error messages prefer the server detail over the Axios status text", () => {
  const error = Object.assign(new Error("Request failed with status code 422"), {
    response: {
      data: { detail: "授权人员不存在或账号不可用：573043623126155694" },
    },
  });

  assert.equal(
    apiErrorMessage(error, "商城权限保存失败"),
    "授权人员不存在或账号不可用：573043623126155694",
  );
  assert.equal(apiErrorMessage(null, "商城权限保存失败"), "商城权限保存失败");
});
