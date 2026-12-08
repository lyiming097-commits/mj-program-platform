import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";

import { chromium } from "playwright";

import { installPlatformApiMocks, TEST_PLATFORM_SESSION } from "./browser-test-helpers.mjs";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4182/production-order-new/";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const screenshotPath = process.env.SETTINGS_SCREENSHOT_PATH || "";
const screenshotDirectory = process.env.SETTINGS_SCREENSHOT_DIR || "";
const browser = await chromium.launch({ headless: true, executablePath });

const sectionTemplates = {
  section2: "2.1 产品质量及技术标准按双方确认的技术文件执行。",
  section3: "3.1 合同签订后，甲方按约定向乙方支付货款。",
  section4: "4.1 交货时间：〔deliveryDays〕。\n4.2 交货地点：〔deliveryAddress〕。",
  section5: "5.1 违约方应承担合同约定的违约责任。",
  section6: "6.1 因本合同引起的争议由双方协商解决。",
  section7: "7.1 本合同未尽事宜由双方另行书面约定。",
};
const settingsState = [{
  key: "contract_template",
  group: "contract",
  label: "合同模板",
  valueType: "object",
  value: {
    version: "v1.0",
    templateName: "销售合同标准模板",
    templateBody: "",
    externalSections: [],
    internalSections: [],
    clauses: {},
    sectionTemplates: structuredClone(sectionTemplates),
  },
  description: "订单合同使用的标准模板。",
  sortOrder: 10,
}];
const departments = [{
  deptId: 1,
  name: "总部",
  parentDeptId: null,
  pinyinInitials: "zb",
  children: [
    { deptId: 2, name: "销售部", parentDeptId: 1, pinyinInitials: "xsb", children: [] },
    { deptId: 3, name: "运营部", parentDeptId: 1, pinyinInitials: "yyb", children: [] },
    { deptId: 4, name: "财务部", parentDeptId: 1, pinyinInitials: "cwb", children: [] },
  ],
}];
const employees = [
  directoryEmployee("employee-1", "设置验收员工", 2, "销售部"),
  directoryEmployee("employee-2", "角色验收员工乙", 3, "运营部"),
  directoryEmployee("employee-3", "角色验收员工丙", 4, "财务部"),
];
const approvalEmployees = employees.map((employee) => ({
  id: employee.userId,
  name: employee.name,
  departments: employee.departments.map((department) => department.name),
}));

let permissionRules = [permissionRule({
  id: 1,
  scopeType: "employee",
  targetId: "employee-1",
  targetName: "设置验收员工",
}), permissionRule({ id: 2, permission: "handler", scopeType: "employee", targetId: "employee-2", targetName: "角色验收员工乙" }), permissionRule({ id: 3, permission: "sales", scopeType: "employee", targetId: "employee-1", targetName: "设置验收员工" })];
let permissionRevision = "permission-r1";
const orgRevision = "org-r1";
const permissionPayloads = [];
const settingPayloads = [];
const applicationRequests = [];

let permissionMode = "success";
let businessRolePermissions = true;
let currentSession = { ...TEST_PLATFORM_SESSION, userId: "employee-3", actorUserId: "employee-3", businessRoles: [] };
let appSessionGets = 0;
let permissionGate = null;
let templateGate = null;
let permissionGets = 0;
let permissionDirectoryGets = 0;
let permissionPosts = 0;
let settingsGets = 0;
let settingPuts = 0;

try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const problems = [];
  page.on("console", (message) => {
    if (["warning", "error"].includes(message.type())) problems.push(`console: ${message.text()}`);
  });
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) => problems.push(`requestfailed: ${request.url()}`));
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (url.pathname.startsWith("/api/production-order-new/")) {
      applicationRequests.push({ method: request.method(), path: url.pathname.replace(/\/+$/, "") });
    }
  });

  await page.route("**/api/production-order-new/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname.replace(/\/+$/, "");
    const method = request.method();

    if (path === "/api/production-order-new/dashboard" && method === "GET") {
      await json(route, { ok: true, totalOrders: 0, stageCounts: {}, stepCounts: {}, overdueCount: 0, openUrges: 0, activeWorkshopTasks: 0, amountSummary: 0, filters: { sales: [], owners: [], customers: [] } });
      return;
    }
    if (path === "/api/production-order-new/orders" && method === "GET") {
      await json(route, { ok: true, items: [], total: 0, page: 1, pageSize: 100 });
      return;
    }
    if (path === "/api/production-order-new/crm-parity/permissions/current" && method === "GET") {
      await json(route, { ok: true, canAccessCrm: true, canManageCrm: false, permission: "user" });
      return;
    }
    if (path === "/api/production-order-new/business-settings" && method === "GET") {
      settingsGets += 1;
      await json(route, { ok: true, items: structuredClone(settingsState) });
      return;
    }
    if (path.startsWith("/api/production-order-new/business-settings/") && method === "PUT") {
      settingPuts += 1;
      const key = decodeURIComponent(path.split("/").at(-1));
      const payload = request.postDataJSON() || {};
      settingPayloads.push({ key, value: structuredClone(payload.value) });
      if (templateGate) await templateGate.promise;
      const item = settingsState.find((entry) => entry.key === key);
      assert.ok(item, `settings PUT should target a known key: ${key}`);
      item.value = structuredClone(payload.value);
      await json(route, { ok: true, item: structuredClone(item) });
      return;
    }
    if (path === "/api/production-order-new/contract-approval/directory" && method === "GET") {
      await json(route, { ok: true, items: structuredClone(approvalEmployees), orgRevision });
      return;
    }
    if (path === "/api/production-order-new/permissions" && method === "GET") {
      permissionGets += 1;
      await json(route, { items: structuredClone(permissionRules.filter(item => businessRolePermissions || item.permission === "admin")), revision: permissionRevision, ...(businessRolePermissions ? { capabilities: { businessRolePermissions: true } } : {}) });
      return;
    }
    if (path === "/api/production-order-new/permissions/directory" && method === "GET") {
      permissionDirectoryGets += 1;
      await json(route, {
        departments: structuredClone(departments),
        roles: [],
        employees: structuredClone(employees),
        directorySource: "auth",
        orgRevision,
      });
      return;
    }
    if (path === "/api/production-order-new/permissions" && method === "POST") {
      permissionPosts += 1;
      const payload = request.postDataJSON();
      permissionPayloads.push(structuredClone(payload));
      assert.equal(payload.revision, permissionRevision, "all permission saves must use the current configuration revision");
      assert.equal(payload.orgRevision, orgRevision, "all permission saves must use the current organization revision");
      if (permissionMode === "fail") {
        await json(route, { ok: false, error: "专项权限保存失败" }, 500);
        return;
      }
      if (permissionMode === "conflict") {
        await json(route, { ok: false, error: "权限或组织版本已变更，请重新加载后再保存" }, 409);
        return;
      }
      if (permissionMode === "delay") await permissionGate.promise;
      permissionRules = [...(businessRolePermissions ? [] : permissionRules.filter(item => item.permission !== "admin")), ...payload.items.map((item, index) => permissionRule({ ...item, id: index + 1 }))];
      permissionRevision = "permission-r2";
      currentSession = { ...currentSession, businessRoles: ["handler"] };
      await json(route, {
        ok: true,
        items: structuredClone(permissionRules.filter(item => businessRolePermissions || item.permission === "admin")),
        revision: permissionRevision,
        orgRevision,
        ...(businessRolePermissions ? { capabilities: { businessRolePermissions: true } } : {}),
      });
      return;
    }
    await json(route, { ok: true, items: [], total: 0 });
  });
  await installPlatformApiMocks(page);
  await page.addInitScript(session => sessionStorage.setItem("mj_program_login_session", JSON.stringify(session)), currentSession);
  await page.route(/\/api\/auth\/session\/validate\/?(?:\?.*)?$/, route => json(route, currentSession));
  await page.route(/\/api\/production-order-new\/session\/?(?:\?.*)?$/, route => { appSessionGets += 1; return json(route, currentSession); });

  await page.goto(baseUrl, { waitUntil: "load" });
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  await page.locator(".production-order-shell > .platform-sidebar.is-fixed").getByRole("button", { name: "设置", exact: true }).click();
  await page.waitForFunction(() => window.location.hash === "#/settings");

  const settingsPage = page.locator(".settings-page");
  await settingsPage.waitFor();
  const settingsTabs = page.getByRole("tablist", { name: "设置页面", exact: true });
  const permissionTab = settingsTabs.getByRole("tab", { name: "权限分配", exact: true });
  const contractSettingsTab = settingsTabs.getByRole("tab", { name: "合同设置", exact: true });
  const permissionPanel = settingsPage.getByRole("tabpanel", { name: "权限分配", exact: true });
  const contractSettingsPanel = settingsPage.getByRole("tabpanel", { name: "合同设置", exact: true });
  const contractCategoryTabs = contractSettingsPanel.getByRole("tablist", { name: "合同设置分类", exact: true });
  const templateCategoryTab = contractCategoryTabs.getByRole("tab", { name: "合同模板设置", exact: true });
  const templatePanel = contractSettingsPanel.getByRole("tabpanel", { name: "合同模板设置", exact: true });
  const permissionSave = permissionPanel.locator('[data-ai-action="production-order.settings.permissions.save"]');

  await permissionPanel.getByText("权限分配", { exact: true }).waitFor();
  assert.equal(await settingsTabs.getByRole("tab").count(), 2, "settings must expose only the two supported pages");
  assert.deepEqual(
    await settingsTabs.getByRole("tab").allTextContents(),
    ["权限分配", "合同设置"],
    "settings tabs must keep their application-template order",
  );
  assert.equal(await settingsTabs.getByRole("tab", { name: "合同模板设置", exact: true }).count(), 0, "the contract template category must not remain a first-level settings tab");
  assert.equal(await permissionTab.getAttribute("aria-selected"), "true");
  assert.equal(new URL(page.url()).searchParams.get("settings-view"), null, "the default settings page should keep a clean URL");
  for (const removedLabel of ["全部设置", "合同", "订单表单", "发货", "财务", "产品与流程", "提成", "车间"]) {
    assert.equal(await settingsPage.getByRole("tab", { name: removedLabel, exact: true }).count(), 0, `${removedLabel} must stay removed`);
  }
  assert.equal(await settingsPage.locator(".setting-row").count(), 0, "the retired generic setting rows must not render");
  assert.equal(await settingsPage.getByRole("searchbox", { name: /搜索设置项|费用类别/ }).count(), 0, "the retired settings search must not render");
  assert.equal(permissionGets, 1, "the administrator UI must load the permission snapshot");
  assert.equal(permissionDirectoryGets, 1, "the administrator UI must load the Auth organization directory");
  assert.ok(settingsGets >= 1, "the contract template must load from business settings");
  assert.equal(await permissionSave.isDisabled(), true, "the permission baseline must start clean");
  assert.equal(requestCount(applicationRequests, "/api/production-order-new/business-roles"), 0, "the removed business-role API must not be requested");

  const addPeople = permissionPanel.getByRole("button", { name: "添加人员管理员" });
  const addDepartment = permissionPanel.getByRole("button", { name: "添加部门管理员" });
  const adminTable = permissionPanel.getByRole("table", { name: "管理员权限具体人员" });

  await addPeople.click();
  let picker = page.getByRole("dialog", { name: "添加人员", exact: true });
  await picker.waitFor();
  await expectFocused(picker.getByRole("textbox", { name: "搜索人员" }), "the people picker must focus search when opened");
  await page.keyboard.press("Escape");
  await picker.waitFor({ state: "detached" });
  assert.equal(await addPeople.evaluate((button) => document.activeElement === button), true, "Escape must return focus to the people trigger");

  await addPeople.click();
  picker = page.getByRole("dialog", { name: "添加人员", exact: true });
  await picker.getByRole("textbox", { name: "搜索人员" }).fill("员工乙");
  await picker.getByRole("checkbox", { name: "角色验收员工乙管理员" }).check();
  assert.equal(await picker.getByRole("checkbox", { name: "角色验收员工丙管理员" }).count(), 0, "people search must filter unrelated employees");
  await page.keyboard.press("Escape");
  await picker.waitFor({ state: "detached" });
  await adminMemberRow(adminTable, "角色验收员工乙").waitFor();

  await addDepartment.click();
  picker = page.getByRole("dialog", { name: "添加部门", exact: true });
  await picker.getByRole("textbox", { name: "搜索部门" }).fill("总部");
  await picker.getByRole("checkbox", { name: "总部部门" }).check();
  await picker.getByRole("checkbox", { name: "总部包含子部门" }).check();
  await page.keyboard.press("Escape");
  await picker.waitFor({ state: "detached" });
  await permissionPanel.getByText("含下级", { exact: true }).waitFor();
  await adminMemberRow(adminTable, "角色验收员工丙").waitFor();

  await adminTable.getByRole("button", { name: "排除设置验收员工" }).click();
  await adminMemberRow(adminTable, "设置验收员工").waitFor({ state: "hidden" });
  const restoreEmployeeOne = permissionPanel.getByRole("button", { name: "恢复设置验收员工" });
  await restoreEmployeeOne.click();
  await adminMemberRow(adminTable, "设置验收员工").waitFor();

  const roleButton = label => permissionPanel.getByRole("button", { name: label, exact: true });
  for (const label of ["管理员权限", "商务人员", "销售人员"]) assert.equal(await roleButton(label).count(), 1, `${label} must be an independent permission category`);
  assert.equal(await roleButton("管理员权限").getAttribute("aria-pressed"), "true");
  await roleButton("管理员权限").focus();
  await roleButton("管理员权限").press("ArrowDown");
  assert.equal(await roleButton("商务人员").getAttribute("aria-pressed"), "true");
  assert.equal(new URL(page.url()).searchParams.get("settings-permission"), "handler");
  await expectFocused(roleButton("商务人员"), "keyboard role selection must move focus");
  await roleButton("商务人员").press("End");
  assert.equal(await roleButton("销售人员").getAttribute("aria-pressed"), "true");
  await roleButton("销售人员").press("Home");
  assert.equal(new URL(page.url()).searchParams.has("settings-permission"), false);
  await roleButton("商务人员").click();
  assert.equal(await roleButton("商务人员").getAttribute("aria-pressed"), "true");
  const handlerTable = permissionPanel.getByRole("table", { name: "商务人员具体人员", exact: true });
  await adminMemberRow(handlerTable, "角色验收员工乙").waitFor();
  await permissionPanel.getByRole("button", { name: "添加部门商务人员", exact: true }).click();
  picker = page.getByRole("dialog", { name: "添加部门", exact: true });
  await picker.getByRole("textbox", { name: "搜索部门", exact: true }).fill("总部");
  await picker.getByRole("checkbox", { name: "总部部门", exact: true }).check();
  await picker.getByRole("checkbox", { name: "总部包含子部门", exact: true }).check();
  await page.keyboard.press("Escape");
  await picker.waitFor({ state: "detached" });
  await adminMemberRow(handlerTable, "角色验收员工丙").waitFor();
  await handlerTable.getByRole("button", { name: "排除设置验收员工", exact: true }).click();
  await adminMemberRow(handlerTable, "设置验收员工").waitFor({ state: "hidden" });
  await permissionPanel.getByRole("button", { name: "恢复设置验收员工", exact: true }).waitFor();
  await roleButton("销售人员").click();
  const salesTable = permissionPanel.getByRole("table", { name: "销售人员具体人员", exact: true });
  await adminMemberRow(salesTable, "设置验收员工").waitFor();
  assert.equal(await permissionPanel.getByRole("button", { name: "恢复设置验收员工", exact: true }).count(), 0, "a handler exclusion must not remove sales permission");
  await permissionPanel.getByRole("button", { name: "添加人员销售人员", exact: true }).click();
  picker = page.getByRole("dialog", { name: "添加人员", exact: true });
  await picker.getByRole("textbox", { name: "搜索人员", exact: true }).fill("员工乙");
  await picker.getByRole("checkbox", { name: "角色验收员工乙销售人员", exact: true }).check();
  await page.keyboard.press("Escape");
  await picker.waitFor({ state: "detached" });
  await adminMemberRow(salesTable, "角色验收员工乙").waitFor();
  await roleButton("管理员权限").click();
  await adminMemberRow(adminTable, "设置验收员工").waitFor();

  permissionMode = "fail";
  const postsBeforeFailure = permissionPosts;
  await permissionSave.click();
  await waitForCount(() => permissionPosts, postsBeforeFailure + 1);
  const permissionAlert = permissionPanel.getByRole("alert");
  await permissionAlert.waitFor();
  assert.match(await permissionAlert.textContent(), /^\s*专项权限保存失败\s/);
  assert.equal(await permissionSave.isEnabled(), true, "a failed permission save must preserve the dirty draft");
  const getsBeforeReloadCancel = permissionGets;
  await permissionAlert.getByRole("button", { name: "重新加载", exact: true }).click();
  const reloadConfirm = page.getByRole("alertdialog", { name: "是否放弃修改", exact: true });
  await reloadConfirm.getByRole("button", { name: "继续编辑", exact: true }).click();
  assert.equal(permissionGets, getsBeforeReloadCancel, "cancelled reload must not overwrite the failed permission draft");

  permissionMode = "delay";
  permissionGate = deferred();
  const postsBeforeSuccess = permissionPosts;
  const sessionsBeforeSuccess = appSessionGets;
  await permissionSave.evaluate((button) => {
    button.click();
    button.click();
  });
  await waitForCount(() => permissionPosts, postsBeforeSuccess + 1);
  assert.equal(await permissionSave.getAttribute("aria-busy"), "true", "the permission save button must expose its busy state");
  await expectEnabledState(permissionTab, false);
  await expectEnabledState(contractSettingsTab, false);
  permissionGate.resolve();
  permissionGate = null;
  await permissionPanel.getByRole("button", { name: "已保存", exact: true }).waitFor();
  assert.equal(permissionPosts, postsBeforeSuccess + 1, "rapid permission save must issue one POST");
  await page.waitForFunction(() => JSON.parse(sessionStorage.getItem("mj_program_login_session") || "{}").businessRoles?.includes("handler"));
  assert.ok(appSessionGets > sessionsBeforeSuccess, "successful permission save must refresh the current app session without a page reload");

  const savedPermissionPayload = permissionPayloads.at(-1);
  assert.equal(savedPermissionPayload.revision, "permission-r1", "the permission revision must be carried into the save request");
  assert.equal(savedPermissionPayload.orgRevision, orgRevision, "the organization revision must be carried into the save request");
  assert.equal(savedPermissionPayload.businessRolePermissions, true, "the save must explicitly opt in to the full three-role permission contract");
  assert.deepEqual([...new Set(savedPermissionPayload.items.map(item => item.permission))].sort(), ["admin", "handler", "sales"]);
  assert.ok(savedPermissionPayload.items.some((item) => item.permission === "admin" && item.scopeType === "employee" && item.targetId === "employee-2"), "the directly added administrator must be saved");
  for (const permission of ["admin", "handler"]) assert.ok(savedPermissionPayload.items.some((item) => item.permission === permission && item.scopeType === "departmentSub" && item.targetId === "1" && item.includeSubDepartments === true), `${permission} department and include-subdepartment choice must be saved`);
  assert.ok(savedPermissionPayload.items.some(item => item.permission === "handler" && item.scopeType === "excludedEmployee" && item.targetId === "employee-1"), "the handler exclusion must be saved independently");
  for (const targetId of ["employee-1", "employee-2"]) assert.ok(savedPermissionPayload.items.some(item => item.permission === "sales" && item.scopeType === "employee" && item.targetId === targetId), "legacy and newly added sales personnel must be retained");
  assert.equal(savedPermissionPayload.items.filter(item => item.scopeType === "excludedEmployee" && item.permission !== "handler").length, 0, "role-specific exclusions must not leak to other roles");
  assert.deepEqual(permissionPayloads[0], savedPermissionPayload, "a failed save must preserve all three role drafts for retry");
  if (screenshotDirectory) {
    await mkdir(screenshotDirectory, { recursive: true });
    for (const [id, label] of [["admin", "管理员权限"], ["handler", "商务人员"], ["sales", "销售人员"]]) {
      await roleButton(label).click();
      for (const width of [1440, 1024]) {
        await page.setViewportSize({ width, height: width === 1440 ? 900 : 768 });
        await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false, `${label} must fit the ${width}px desktop viewport`);
        await page.screenshot({ path: `${screenshotDirectory}/permissions-${id}-${width}.png` });
      }
    }
    await page.setViewportSize({ width: 1440, height: 900 });
    await roleButton("管理员权限").click();
  }

  const removeEmployeeTwo = permissionPanel.getByRole("button", { name: "移除角色验收员工乙" });
  await removeEmployeeTwo.click();
  permissionMode = "conflict";
  const postsBeforeConflict = permissionPosts;
  await permissionSave.click();
  await waitForCount(() => permissionPosts, postsBeforeConflict + 1);
  await permissionAlert.waitFor();
  assert.match(await permissionAlert.textContent(), /权限或组织版本已变更/);
  assert.equal(await permissionSave.isDisabled(), true, "a 409 must stop another save with the stale revisions");
  await permissionSave.evaluate(button => button.click());
  assert.equal(permissionPosts, postsBeforeConflict + 1);
  assert.equal(await removeEmployeeTwo.count(), 0, "a version conflict must retain the changed source draft");
  await permissionAlert.getByRole("button", { name: "重新加载", exact: true }).click();
  await reloadConfirm.getByRole("button", { name: "继续编辑", exact: true }).click();
  assert.equal(await removeEmployeeTwo.count(), 0, "cancelling reload must retain the conflicted draft");
  assert.equal(await permissionSave.isDisabled(), true, "cancelled reload must not unlock a stale save");
  const getsBeforeConflictReload = permissionGets;
  await permissionAlert.getByRole("button", { name: "重新加载", exact: true }).click();
  await reloadConfirm.getByRole("button", { name: "确认放弃", exact: true }).click();
  await waitForCount(() => permissionGets, getsBeforeConflictReload + 1);
  await removeEmployeeTwo.waitFor();
  assert.equal(await permissionSave.isDisabled(), true, "confirmed reload must restore a clean permission snapshot");
  permissionMode = "success";
  await removeEmployeeTwo.click();
  await page.evaluate(() => {
    const permissionUrl = new URL(window.location.href);
    permissionUrl.searchParams.delete("settings-view");
    const templateUrl = new URL(permissionUrl);
    templateUrl.searchParams.set("settings-view", "contract-settings");
    window.history.replaceState(window.history.state, "", `${templateUrl.pathname}${templateUrl.search}${templateUrl.hash}`);
    window.history.pushState(window.history.state, "", `${permissionUrl.pathname}${permissionUrl.search}${permissionUrl.hash}`);
  });
  await page.evaluate(() => window.history.back());
  let switchDialog = page.getByRole("alertdialog", { name: "是否切换设置页面", exact: true });
  await switchDialog.waitFor();
  await switchDialog.getByRole("button", { name: "继续编辑", exact: true }).click();
  assert.equal(await permissionTab.getAttribute("aria-selected"), "true", "cancelling browser Back must preserve the dirty permission page");
  assert.equal(new URL(page.url()).searchParams.get("settings-view"), null, "cancelling browser Back must restore the active permission URL");
  assert.equal(await removeEmployeeTwo.count(), 0, "cancelling browser Back must preserve permission edits");

  await contractSettingsTab.click();
  switchDialog = page.getByRole("alertdialog", { name: "是否切换设置页面", exact: true });
  await switchDialog.waitFor();
  await switchDialog.getByRole("button", { name: "继续编辑", exact: true }).click();
  assert.equal(await permissionTab.getAttribute("aria-selected"), "true", "cancelling a page switch must preserve the dirty permission page");
  assert.equal(await removeEmployeeTwo.count(), 0, "cancelling a page switch must preserve permission edits");

  await contractSettingsTab.click();
  await switchDialog.waitFor();
  await switchDialog.getByRole("button", { name: "确认放弃", exact: true }).click();
  await expectSelected(contractSettingsTab, true);
  assert.equal(new URL(page.url()).searchParams.get("settings-view"), "contract-settings", "the contract settings page must be reflected in the URL");
  const section2Editor = templatePanel.getByRole("textbox", { name: "第二条质量与技术标准内容", exact: true });
  await section2Editor.waitFor();

  assert.equal(await contractCategoryTabs.getAttribute("aria-orientation"), "vertical", "contract settings categories must use a vertical tab rail");
  assert.equal(await contractCategoryTabs.getByRole("tab").count(), 1, "contract settings must currently expose only one category");
  await expectSelected(templateCategoryTab, true);
  await assertTabPanelLink(templateCategoryTab, templatePanel, "contract template category");
  assert.equal(new URL(page.url()).searchParams.has("contract-settings-category"), false, "the default contract category must keep a clean URL");

  const structureTabs = templatePanel.getByRole("tablist", { name: "合同模板编辑区", exact: true });
  assert.equal(await structureTabs.getByRole("tab").count(), 6, "the template editor must expose clauses 2 through 7 only");
  for (const label of ["第二条", "第三条", "第四条", "第五条", "第六条", "第七条"]) {
    assert.equal(await structureTabs.getByRole("tab", { name: new RegExp(label) }).count(), 1, `${label} must have one template editor tab`);
  }
  assert.equal(await structureTabs.getByRole("tab", { name: /基础信息/ }).count(), 0, "basic information must not be part of the contract structure");
  assert.equal(await templatePanel.getByRole("textbox", { name: "模板名称", exact: true }).count(), 0, "template name must not be editable in the clause template settings");
  assert.equal(await templatePanel.getByRole("textbox", { name: "模板版本", exact: true }).count(), 0, "template version must not be editable in the clause template settings");
  const previewText = await templatePanel.getByRole("article", { name: "合同模板预览", exact: true }).innerText();
  assert.equal(previewText.includes("销售合同标准模板"), false, "the clause preview must not render the stored template name");
  assert.equal(previewText.includes("版本 v1.0"), false, "the clause preview must not render the stored template version");
  const secondStructureTab = structureTabs.getByRole("tab", { name: /第二条/ });
  const thirdStructureTab = structureTabs.getByRole("tab", { name: /第三条/ });
  await templateCategoryTab.focus();
  await templateCategoryTab.press("ArrowDown");
  await expectSelected(templateCategoryTab, true);
  await expectSelected(secondStructureTab, true);
  await secondStructureTab.focus();
  await secondStructureTab.press("ArrowDown");
  await expectSelected(thirdStructureTab, true);
  await expectSelected(templateCategoryTab, true);
  await secondStructureTab.click();
  await expectSelected(secondStructureTab, true);

  assert.equal(await section2Editor.textContent(), sectionTemplates.section2);
  await section2Editor.fill("2.1 尚未保存的质量条款。");
  await permissionTab.click();
  switchDialog = page.getByRole("alertdialog", { name: "是否切换设置页面", exact: true });
  await switchDialog.waitFor();
  await switchDialog.getByRole("button", { name: "继续编辑", exact: true }).click();
  assert.equal(await contractSettingsTab.getAttribute("aria-selected"), "true");
  assert.equal(await section2Editor.textContent(), "2.1 尚未保存的质量条款。", "cancelled switching must keep the clause draft");

  await permissionTab.click();
  await switchDialog.waitFor();
  await switchDialog.getByRole("button", { name: "确认放弃", exact: true }).click();
  await expectSelected(permissionTab, true);
  assert.equal(new URL(page.url()).searchParams.get("settings-view"), null, "returning to the default settings page must remove settings-view");
  await expectEnabledState(contractSettingsTab, true);
  await contractSettingsTab.click();
  await expectSelected(contractSettingsTab, true);
  await section2Editor.waitFor();
  assert.equal(await section2Editor.textContent(), sectionTemplates.section2, "confirmed switching must reload the stored clause");

  const section2Tab = secondStructureTab;
  await section2Tab.click();
  await expectSelected(section2Tab, true);
  await section2Editor.fill("2.1 自动化模板质量条款〔projectName〕。");

  const templateSave = contractSettingsPanel.locator('[data-ai-action="production-order.settings.contract-template.save"]');
  assert.equal(await templateSave.isEnabled(), true, "a valid changed template must be saveable");
  templateGate = deferred();
  const putsBeforeSave = settingPuts;
  await templateSave.evaluate((button) => {
    button.click();
    button.click();
  });
  await waitForCount(() => settingPuts, putsBeforeSave + 1);
  assert.equal(await templateSave.getAttribute("aria-busy"), "true", "the template save action must expose its busy state");
  await expectEnabledState(permissionTab, false);
  await expectEnabledState(contractSettingsTab, false);
  assert.equal(await contractSettingsPanel.getByRole("button", { name: "刷新合同模板", exact: true }).isDisabled(), true, "refresh must be frozen while the template is saving");
  templateGate.resolve();
  templateGate = null;
  await contractSettingsPanel.getByRole("button", { name: "已保存", exact: true }).waitFor();
  assert.equal(settingPuts, putsBeforeSave + 1, "rapid template save must issue one PUT");

  const savedTemplate = settingPayloads.at(-1);
  assert.equal(savedTemplate.key, "contract_template");
  assert.equal(savedTemplate.value.templateName, "销售合同标准模板", "saving clauses must preserve the stored template name");
  assert.equal(savedTemplate.value.version, "v1.0", "saving clauses must preserve the stored template version");
  assert.equal(savedTemplate.value.sectionTemplates.section2, "2.1 自动化模板质量条款〔projectName〕。");
  for (const key of ["section3", "section4", "section5", "section6", "section7"]) {
    assert.equal(savedTemplate.value.sectionTemplates[key], sectionTemplates[key], `${key} must be preserved in the template PUT`);
  }
  assert.equal(await contractSettingsPanel.getByText("合同模板已保存", { exact: true }).count(), 1, "successful save must expose an assistive status");

  const viewportMetrics = await page.evaluate(() => {
    const settings = document.querySelector(".settings-page");
    return {
      viewportWidth: document.documentElement.clientWidth,
      documentWidth: document.documentElement.scrollWidth,
      bodyWidth: document.body.scrollWidth,
      settingsClientWidth: settings?.clientWidth || 0,
      settingsScrollWidth: settings?.scrollWidth || 0,
    };
  });
  assert.equal(viewportMetrics.viewportWidth, 1440, "settings smoke must run at the desktop acceptance width");
  assert.ok(viewportMetrics.documentWidth <= viewportMetrics.viewportWidth, `settings document must not overflow horizontally (${viewportMetrics.documentWidth}px > ${viewportMetrics.viewportWidth}px)`);
  assert.ok(viewportMetrics.bodyWidth <= viewportMetrics.viewportWidth, `settings body must not overflow horizontally (${viewportMetrics.bodyWidth}px > ${viewportMetrics.viewportWidth}px)`);
  assert.ok(viewportMetrics.settingsScrollWidth <= viewportMetrics.settingsClientWidth, `settings workspace must contain its own horizontal overflow (${viewportMetrics.settingsScrollWidth}px > ${viewportMetrics.settingsClientWidth}px)`);

  assert.equal(requestCount(applicationRequests, "/api/production-order-new/business-roles"), 0, "no interaction may call the removed business-role endpoint");
  if (screenshotPath) await page.screenshot({ path: screenshotPath });

  businessRolePermissions = false;
  permissionMode = "success";
  const legacyUrl = new URL(page.url());
  legacyUrl.searchParams.delete("settings-view");
  legacyUrl.searchParams.set("settings-permission", "sales");
  await page.goto(legacyUrl.toString());
  await permissionPanel.getByRole("table", { name: "销售人员具体人员", exact: true }).waitFor();
  assert.equal(await roleButton("销售人员").getAttribute("aria-pressed"), "true", "the permission role URL must restore the active category");
  await permissionPanel.getByText("商务、销售权限配置尚未上线，当前仅可预览，暂不能保存。", { exact: true }).waitFor();
  const postsBeforeLegacy = permissionPosts;
  for (const label of ["商务人员", "销售人员"]) {
    await roleButton(label).click();
    for (const scope of ["部门", "人员"]) assert.equal(await permissionPanel.getByRole("button", { name: `添加${scope}${label}`, exact: true }).isDisabled(), true, "old APIs must not allow lossy business-role edits");
    assert.equal(await permissionSave.isDisabled(), true);
  }
  assert.equal(permissionPosts, postsBeforeLegacy);
  await roleButton("管理员权限").click();
  await permissionPanel.getByRole("button", { name: "移除角色验收员工乙", exact: true }).click();
  await permissionSave.click();
  await permissionPanel.getByRole("button", { name: "已保存", exact: true }).waitFor();
  assert.equal(permissionPosts, postsBeforeLegacy + 1, "old APIs must retain administrator maintenance");
  const legacyPayload = permissionPayloads.at(-1);
  assert.ok(legacyPayload.items.every(item => item.permission === "admin"));
  assert.notEqual(legacyPayload.businessRolePermissions, true, "old APIs must never receive the business-role replacement contract");
  await page.evaluate(() => { window.location.hash = "/orders"; });
  await page.getByRole("heading", { name: "订单列表", exact: true }).waitFor();
  await page.getByRole("button", { name: "订单申请", exact: true }).waitFor();
  assert.equal(await page.getByRole("button", { name: "订单申请", exact: true }).count(), 1, "combined roles share one application entry");
  assert.equal(await page.getByRole("button", { name: "订单确认", exact: true }).count(), 0, "confirmation is available only within an existing application");

  const expectedFailureLogs = problems.filter((item) => item.includes("Failed to load resource") && /500|409/.test(item));
  const unexpectedProblems = problems.filter((item) => !expectedFailureLogs.includes(item));
  assert.equal(expectedFailureLogs.filter(item => item.includes("500")).length, 1, "the intentional permission failure must remain observable");
  assert.equal(expectedFailureLogs.filter(item => item.includes("409")).length, 1, "the intentional revision conflict must remain observable");
  assert.deepEqual(unexpectedProblems, []);
  console.log(JSON.stringify({
    ok: true,
    settingsGets,
    settingPuts,
    permissionGets,
    permissionDirectoryGets,
    permissionPosts,
    appSessionGets,
    verified: ["two-settings-pages-only", "three-independent-permission-categories", "legacy-role-personnel-preserved", "role-exclusions-isolated", "role-keyboard-and-url", "no-business-role-api", "people-and-department-permissions", "full-role-capability-and-dual-revision-save", "old-api-business-roles-read-only", "old-api-admin-edit-preserved", "permission-save-refreshes-session-and-order-access", "failed-permission-save-dirty", "cancel-reload-preserves-draft", "revision-conflict-lock-and-confirmed-reload", "permission-duplicate-submit-lock", "settings-view-url", "browser-back-url-restore", "template-switch-discard-confirm", "template-clauses-only", "template-duplicate-submit-lock", "template-put-contract", "desktop-overflow"],
  }));
} finally {
  permissionGate?.resolve?.();
  templateGate?.resolve?.();
  await browser.close();
}

function directoryEmployee(userId, name, deptId, departmentName) {
  return {
    userId,
    name,
    rawName: name,
    status: "在职",
    accountStatus: "启用",
    pinyinInitials: "",
    departments: [{ deptId, name: departmentName, departmentPathText: `总部 / ${departmentName}` }],
  };
}

function permissionRule({ id, permission = "admin", scopeType, targetId, targetName, sortOrder = 0, includeSubDepartments = false }) {
  return {
    id,
    permission,
    permissionLabel: { admin: "管理员权限", handler: "商务人员", sales: "销售人员" }[permission],
    scopeType,
    targetId: String(targetId),
    targetName,
    sortOrder,
    ...(scopeType === "departmentSub" || includeSubDepartments ? { includeSubDepartments: true } : {}),
  };
}

function adminMemberRow(table, name) {
  return table.getByRole("row").filter({ hasText: name }).first();
}

async function expectSelected(locator, selected) {
  const expected = String(selected);
  const deadline = Date.now() + 3000;
  while (Date.now() < deadline) {
    if ((await locator.getAttribute("aria-selected")) === expected) return;
    await new Promise((resolve) => setTimeout(resolve, 20));
  }
  assert.equal(await locator.getAttribute("aria-selected"), expected);
}

async function waitForCount(read, expected) {
  const deadline = Date.now() + 3000;
  while (Date.now() < deadline) {
    if (read() === expected) return;
    await new Promise((resolve) => setTimeout(resolve, 20));
  }
  assert.equal(read(), expected);
}

async function expectEnabledState(locator, enabled) {
  const deadline = Date.now() + 3000;
  while (Date.now() < deadline) {
    if ((await locator.isEnabled()) === enabled) return;
    await new Promise((resolve) => setTimeout(resolve, 20));
  }
  assert.equal(await locator.isEnabled(), enabled);
}

async function expectFocused(locator, message) {
  const deadline = Date.now() + 3000;
  while (Date.now() < deadline) {
    if (await locator.evaluate((element) => document.activeElement === element)) return;
    await new Promise((resolve) => setTimeout(resolve, 20));
  }
  assert.equal(await locator.evaluate((element) => document.activeElement === element), true, message);
}

async function assertTabPanelLink(tab, panel, label) {
  const tabId = await tab.getAttribute("id");
  const panelId = await panel.getAttribute("id");
  assert.ok(tabId, `${label} must expose a stable id`);
  assert.ok(panelId, `${label} panel must expose a stable id`);
  assert.equal(await tab.getAttribute("aria-controls"), panelId, `${label} must control its panel`);
  assert.equal(await panel.getAttribute("aria-labelledby"), tabId, `${label} panel must be labelled by its tab`);
}

function requestCount(requests, path) {
  return requests.filter((request) => request.path === path).length;
}

function deferred() {
  let resolve;
  const promise = new Promise((done) => { resolve = done; });
  return { promise, resolve };
}

async function json(route, body, status = 200) {
  await route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
}
