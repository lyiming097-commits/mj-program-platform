import assert from "node:assert/strict";
import { register } from "node:module";
import test from "node:test";

const sourceRoot = new URL("./", import.meta.url).href;
const apiStubUrl = `data:text/javascript,${encodeURIComponent(`
  const unused = () => { throw new Error("API calls are not available in normalization tests"); };
  export const apiDelete = unused;
  export const apiFetchRaw = unused;
  export const apiGet = unused;
  export const apiPatch = unused;
  export const apiPost = unused;
  export const apiUpload = unused;
`)}`;
const loaderUrl = `data:text/javascript,${encodeURIComponent(`
  const sourceRoot = ${JSON.stringify(sourceRoot)};
  const apiStubUrl = ${JSON.stringify(apiStubUrl)};

  export async function resolve(specifier, context, nextResolve) {
    if (specifier === "@/api") return { url: apiStubUrl, shortCircuit: true };
    if (specifier.startsWith("@/")) {
      return {
        url: new URL(\`${"${specifier.slice(2)}"}.js\`, sourceRoot).href,
        shortCircuit: true,
      };
    }
    return nextResolve(specifier, context);
  }
`)}`;

register(loaderUrl, import.meta.url);

const {
  normalizeCategory,
  normalizeTask,
  normalizeTaskNode,
  normalizeWorkspace,
  normalizeMember,
  normalizeTaskMember,
  taskNodePlacementPayload,
  taskTreeKey,
  treeNodesBatchTransferPayload,
  writeContext,
} = await import("./taskApi.js");
const { projectCategoriesForView, projectTasksForView, composeTaskTreeNodes } = await import("./taskTreeProjection.js");
const { taskNodeActualCompletionDate, taskNodeDateFields } = await import("./taskNodeDates.js");
const { taskWorkflowDisplayLabel } = await import("./taskWorkflow.js");

test("global task archive survives repeated API normalization and preserves the terminal outcome", () => {
  for (const workflowStage of ["completed", "terminated"]) {
    const task = normalizeTask(normalizeTask({ id: "51", workflowStage, isArchived: true,
      availableProcessActions: ["restarted", "task_unarchived", "progress"] }));
    assert.equal(task.isArchived, true);
    assert.equal(task.workflowStage, workflowStage);
    assert.equal(task.workflowState, workflowStage);
    assert.equal(task.workflowStateLabel, "归档");
    assert.equal(taskWorkflowDisplayLabel(task), "归档");
    assert.deepEqual(task.availableProcessActions, ["restarted", "task_unarchived", "progress"]);
    assert.deepEqual(taskNodeActualCompletionDate({ ...task, timelineEndDate: "2026-11-27" }, "2026-11-30"),
      taskNodeActualCompletionDate({ ...task, isArchived: false, timelineEndDate: "2026-11-27" }, "2026-11-30"));
  }
  assert.equal(normalizeTask({ id: "old", workflowStage: "completed" }).isArchived, false);
  assert.equal(normalizeTask({ id: "active", workflowStage: "processing", isArchived: true }).isArchived, false);
});

test("intervention leader names survive repeated summary normalization without needing task details", () => {
  const task = normalizeTask(normalizeTask({ id: "51", workflowStage: "processing",
    acceptanceState: "accepted", workflowState: "leader_intervention", leaderInterventionName: "介入主管" }));
  assert.equal(task.leaderIntervention, null);
  assert.equal(taskWorkflowDisplayLabel(task), "领导介入 · 介入主管");
  assert.equal(taskWorkflowDisplayLabel({ ...task, leaderInterventionName: "" }), "领导介入");
  assert.equal(taskWorkflowDisplayLabel({ ...task, leaderIntervention: { pending: null } }), "待开始");
  for (const workflowStage of ["completed", "terminated"]) {
    assert.equal(taskWorkflowDisplayLabel({ ...task, workflowStage }), workflowStage === "completed" ? "已完成" : "已终止");
  }
});

test("recipient promises remain separate from required deadlines and preserve workflow capabilities", () => {
  const raw = { id: "51", startDate: "2026-11-24", estimatedCompletionDate: "2026-11-25",
    promisedCompletionDate: "2026-12-02", deadlineWorkflowSupported: true,
    canEditRequiredCompletionDate: false,
    deadlineExtension: { supported: true, pending: { id: "9", requestedCompletionDate: "2026-12-02" } },
    leaderIntervention: { supported: true, canRequest: true, pending: null } };
  const task = normalizeTask(normalizeTask(raw));
  assert.equal(task.estimatedCompletionDate, "2026-11-25");
  assert.equal(task.requiredCompletionDate, "2026-11-25");
  assert.equal(task.promisedCompletionDate, "2026-12-02");
  assert.equal(task.deadlineWorkflowSupported, true);
  assert.deepEqual(task.deadlineExtension, raw.deadlineExtension);
  assert.deepEqual(task.leaderIntervention, raw.leaderIntervention);
  assert.equal(taskNodeDateFields(task, "2026-11-24")[1].value, "2026-11-25");
  assert.equal(taskNodeDateFields(task, "2026-11-24")[1].editable, false);
  assert.equal(normalizeTask({ id: "old" }).deadlineWorkflowSupported, false);
  assert.equal(normalizeTask({ id: "old" }).promisedCompletionDate, "");
});

test("intervention display survives normalization while the underlying stage and authority stay unchanged", () => {
  const metadata = { supported: true, pending: { id: "iv-1", taskId: "task-1", status: "pending" } };
  const raw = { id: "task-1", workflowStage: "pending_confirmation", acceptanceState: "accepted",
    startDate: "2000-01-01", leader_intervention: metadata,
    availableProcessActions: ["progress", "intervention_continued"] };
  const task = normalizeTask(raw);
  for (const normalized of [task, normalizeTask(task)]) {
    assert.equal(normalized.workflowState, "leader_intervention");
    assert.equal(normalized.workflowStateLabel, "领导介入");
    assert.equal(normalized.workflowStage, "pending_confirmation");
    assert.deepEqual(normalized.leaderIntervention, metadata);
    assert.deepEqual(normalized.availableProcessActions, raw.availableProcessActions);
  }
  assert.equal(normalizeTask({ ...task, leaderIntervention: { supported: true, pending: null } }).workflowState,
    "pending_confirmation");
  const summary = normalizeTask({ id: "summary", workflowStage: "processing", workflowState: "leader_intervention" });
  assert.equal(summary.workflowState, "leader_intervention");
  assert.equal(normalizeTask(summary).workflowState, "leader_intervention");
  assert.deepEqual(summary.availableProcessActions, ["progress"]);
  assert.equal(normalizeTask({ ...raw, workflowStage: "completed" }).workflowState, "completed");
});

test("completed task dates use the planned-date year rule and preserve the Shanghai business day", () => {
  const today = "2026-11-24";
  const completed = fields => ({ workflowStage: "completed", ...fields });
  const currentYear = taskNodeActualCompletionDate(completed({ timelineEndDate: "2026-11-23" }), today);
  assert.deepEqual(currentYear, { date: "2026-11-23", label: "11-23", title: "实际完成日期：2026-11-23" });
  assert.equal(taskNodeActualCompletionDate(completed({ timelineEndDate: "2025-11-23" }), today).label, "25-11-23");
  assert.equal(taskNodeActualCompletionDate(completed({ completedAt: "2026-11-23T16:30:00Z" }), today).label, "11-24");
  assert.equal(taskNodeActualCompletionDate(completed({ endedAt: "2025-12-31T17:00:00Z" }), today).label, "01-01");
  assert.equal(taskNodeActualCompletionDate(completed({ actualCompletionDate: "2024/2/29" }), today).label, "24-02-29");
  assert.equal(taskNodeDateFields({ startDate: "2026-11-23" }, today)[0].label, currentYear.label);
  assert.equal(taskNodeActualCompletionDate(normalizeTask(completed({ timelineEndDate: "2026-11-23" })), today).label, "11-23");
});

test("completion metadata never fabricates a date or appears in another workflow stage", () => {
  const today = "2026-11-24";
  for (const timelineEndDate of [undefined, "", "invalid", "2026-02-29", "2026-02-30T08:00:00Z"]) {
    assert.equal(taskNodeActualCompletionDate({ workflowStage: "completed", timelineEndDate,
      estimatedCompletionDate: "2026-11-24", updatedAt: "2026-11-24", createdAt: "2026-11-23" }, today), null);
  }
  for (const workflowStage of ["not_started", "processing", "pending_confirmation", "terminated"]) {
    assert.equal(taskNodeActualCompletionDate({ workflowStage, timelineEndDate: today }, today), null);
  }
});

test("empty label text survives workspace normalization without becoming its ID", () => {
  assert.equal(normalizeCategory({ id: "blank", name: "" }).name, "");
  const result = normalizeWorkspace({ todoCategories: [{ id: "blank", name: "" }],
    todoTimelineVersions: [{ effectiveDate: "2026-11-20", categories: [{ id: "blank", name: "" }] }] });
  assert.equal(result.todoCategories[0].name, "");
  assert.equal(result.todoTimelineVersions[0].categories[0].name, "");
});

test("provider status survives detail and summary normalization regardless of local start date", () => {
  for (const workflowState of ["not_started", "processing", "pending_confirmation", "completed", "terminated"]) {
    for (const meta of [{ recordOrigin: "external" }, { external: { status: workflowState } }]) {
      const task = normalizeTask({ ...meta, workflowState, startDate: workflowState === "not_started" ? "2020-01-01" : null });
      assert.equal(task.recordOrigin, "external");
      assert.equal(task.workflowState, workflowState);
      assert.equal(normalizeTask(task).workflowState, workflowState);
    }
  }
});

test("acceptance contracts survive repeated normalization without granting legacy actions", () => {
  const stamp = "2026-11-21T08:00:00Z";
  const task = normalizeTask({ id: "new", acceptanceState: "pending_acceptance", startDate: "2000-01-01",
    deadlineWorkflowSupported: true, independentAcceptanceSupported: true,
    acceptedAt: stamp, acceptedByUserId: "owner", acceptedByName: "负责人", availableProcessActions: ["accepted", "abort_requested"] });
  assert.equal(task.workflowState, "pending_acceptance");
  assert.equal(task.scheduleState, "processing");
  assert.equal(task.acceptanceSupported, true);
  assert.deepEqual(task.availableProcessActions, ["accepted", "abort_requested"]);
  const normalizedAgain = normalizeTask(task);
  assert.equal(normalizedAgain.acceptanceState, "pending_acceptance");
  assert.equal(normalizedAgain.acceptedAt, stamp);
  assert.equal(normalizedAgain.acceptedByUserId, "owner");
  assert.equal(normalizedAgain.acceptedByName, "负责人");
  assert.equal(normalizedAgain.independentAcceptanceSupported, true);
  assert.deepEqual(normalizedAgain.availableProcessActions, ["accepted", "abort_requested"]);
  assert.deepEqual(normalizeTask({ acceptanceState: "pending_acceptance" }).availableProcessActions, [], "new service must authorize actions explicitly");
  const old = normalizeTask({ id: "old", availableProcessActions: ["accepted", "progress"] });
  assert.equal(old.acceptanceSupported, false);
  assert.equal(old.acceptanceState, "accepted");
  assert.deepEqual(old.availableProcessActions, ["progress"]);
  assert.equal(normalizeTask(old).acceptanceSupported, false);
  assert.deepEqual(normalizeTask(old).availableProcessActions, ["progress"]);
});

test("deadline support alone cannot authorize acceptance through the old placement protocol", () => {
  const raw = { id: "old-deadline", acceptanceState: "pending_acceptance", deadlineWorkflowSupported: true,
    availableProcessActions: ["accepted", "extension_requested", "intervention_requested", "progress"] };
  for (const independentAcceptanceSupported of [undefined, false, "true"]) {
    const task = normalizeTask({ ...raw, independentAcceptanceSupported });
    assert.equal(task.acceptanceSupported, true, "acceptance status still displays on older services");
    assert.equal(task.deadlineWorkflowSupported, true);
    assert.equal(task.independentAcceptanceSupported, false);
    assert.deepEqual(task.availableProcessActions, ["extension_requested", "intervention_requested", "progress"]);
    assert.deepEqual(normalizeTask(task).availableProcessActions, task.availableProcessActions);
  }
  const noDeadline = normalizeTask({ ...raw, independentAcceptanceSupported: true, deadlineWorkflowSupported: false });
  assert.equal(noDeadline.availableProcessActions.includes("accepted"), false);
});

test("normalization removes stale active actions from ended tasks without granting registration or restart", () => {
  for (const workflowStage of ["completed", "terminated"]) {
    const task = normalizeTask({ id: "ended", workflowStage, workflowState: "processing",
      acceptanceState: "pending_acceptance", independentAcceptanceSupported: true, deadlineWorkflowSupported: true,
      availableProcessActions: ["accepted", "completed", "archived", "abort_approved", "aborted_by_creator",
        "extension_requested", "extension_approved", "intervention_requested", "intervention_continued", "progress", "restarted"] });
    assert.equal(task.workflowState, workflowStage);
    assert.deepEqual(task.availableProcessActions, ["progress", "restarted"]);
    assert.deepEqual(normalizeTask(task).availableProcessActions, ["progress", "restarted"]);
    assert.deepEqual(normalizeTask({ ...task, availableProcessActions: ["extension_requested"] }).availableProcessActions, []);
  }
});

test("business employee departments consolidate without changing permission memberships", () => {
  const member = { userId: "worker", departments: [{ deptId: 2, name: "结构组" }], departmentIds: ["2"],
    taskDepartments: [{ deptId: 1, name: "硬件研发部" }] };
  assert.deepEqual(normalizeTaskMember(member).departmentIds, ["1"]);
  assert.equal(normalizeTaskMember(member).departments[0].name, "硬件研发部");
  assert.deepEqual(normalizeMember(member).departmentIds, ["2"]);
  assert.deepEqual(normalizeWorkspace({ employees: [member] }).employees[0].departmentIds, ["1"]);
  assert.deepEqual(normalizeTaskMember({ ...member, taskDepartments: [] }).departmentIds, []);
  assert.deepEqual(normalizeTaskMember({ userId: "old", departments: member.departments }).departmentIds, ["2"]);
});

test("task normalization preserves the assignment receipt timestamp without using last edit time", () => {
  const stamp = "2026-11-08T16:30:00Z";
  const task = normalizeTask({ id: "1", assigneeAssignedAt: stamp });
  assert.equal(task.assigneeAssignedAt, stamp);
  assert.equal(normalizeTask(task).assigneeAssignedAt, stamp);
  assert.equal(normalizeTask({ id: "1", updatedAt: stamp }).assigneeAssignedAt, "");
});

test("task cycle never manufactures free labels and legacy label editing stays disabled", () => {
  assert.deepEqual(normalizeTask({ taskLabels: [], planningHorizon: "long" }).taskLabels, []);
  assert.equal(normalizeTask({ taskLabels: [] }).taskLabelsSupported, true);
  const old = normalizeTask({ planningHorizon: "long" });
  assert.deepEqual(old.taskLabels, []);
  assert.equal(old.planningHorizon, "long");
  assert.equal(old.taskLabelsSupported, false);
  assert.equal(normalizeTask(old).taskLabelsSupported, false);
});

test("workspace preserves both generated fallback roles through API normalization", () => {
  const categories = [{ id: "1", name: "改名", defaultRole: "external-created" },
    { id: "2", name: "交办", defaultRole: "incoming" },
    { id: "3", name: "普通", defaultRole: "unknown" }];
  const result = normalizeWorkspace({ todoCategories: categories, todoTimelineVersions: [
    { effectiveDate: "0001-01-01", categories, version: 1, sharedTree: true }], personalCollectionVersions: [
    { effectiveDate: "0001-01-01", categories, version: 1, sharedTree: true }] });
  for (const rows of [result.todoCategories, result.todoTimelineVersions[0].categories,
    result.personalCollectionVersions[0].categories]) {
    assert.equal(rows[0].defaultRole, "external-created");
    assert.equal(rows[1].defaultRole, "incoming");
    assert.equal(rows[2].defaultRole, undefined);
  }
});

test("workspace normalization preserves scoped personal plan capability and year metadata", () => {
  const scoped = normalizeWorkspace({ view: "personal_work", personalPlan: {
    mode: "calendar", ranges: [["2026-11-30", "2027-01-10"], ["2026-11-30", "2026-12-06"]],
    selectedDate: "2026-12-02", history: false, collection: false,
  }, personalPlanYears: [2024, 2026] });
  assert.equal(scoped.personalPlanSupported, true);
  assert.equal(scoped.personalPlan.mode, "calendar");
  assert.equal(scoped.personalPlan.selectedDate, "2026-12-02");
  assert.deepEqual(scoped.personalPlanYears, [2024, 2026]);
  const legacy = normalizeWorkspace({ view: "personal_work" });
  assert.equal(legacy.personalPlanSupported, false);
  assert.equal(legacy.personalPlan, null);
});

test("unified memo capability, fixed root and legacy occurrence identity survive normalization", () => {
  const categories = [{ id: "1", name: "备忘录", defaultRole: "memo" },
    { id: "2", name: "旧位置", parentId: "1", contentTaskId: "20", displayType: "task",
      legacyMemoNodeId: "100", isOriginal: false }];
  const version = { effectiveDate: "0001-01-01", categories, version: 1, sharedTree: true };
  const result = normalizeWorkspace({ personalUnifiedTree: true, todoCategories: categories,
    todoTimelineVersions: [version], personalCollectionVersions: [version] });
  assert.equal(result.personalUnifiedTree, true);
  for (const rows of [result.todoCategories, result.todoTimelineVersions[0].categories,
    result.personalCollectionVersions[0].categories]) {
    assert.equal(rows[0].defaultRole, "memo");
    assert.equal(rows[1].legacyMemoNodeId, "100");
    assert.equal(rows[1].isOriginal, false);
  }
  assert.equal(normalizeWorkspace({}).personalUnifiedTree, false);
});

test("source management permits global deletion only at the original occurrence", () => {
  const task = normalizeTask({ id: "1", originalNodeId: "10", originalTodoCategoryId: "20",
    sourceScope: "person", sourceViewId: "7", canDeleteTask: true, canEditTask: true });
  const nodes = [normalizeTaskNode({ id: "10", taskId: "1", isOriginal: true, canEditTask: true }),
    normalizeTaskNode({ id: "11", taskId: "1", isReference: true, canEditTask: true, canRemoveNode: true })];
  const [original, reference] = composeTaskTreeNodes([task], nodes);
  assert.equal(task.sourceViewId, "7");
  assert.equal(task.originalTodoCategoryId, "20");
  assert.equal(original.canDeleteTask, true);
  assert.equal(original.isReference, false);
  assert.equal(reference.canDeleteTask, false);
  assert.equal(reference.canRemoveNode, true);
  assert.equal(reference.isReference, true);
});

test("an explicit empty estimated completion date never falls back to legacy dueDate", () => {
  for (const estimatedCompletionDate of ["", null]) {
    const task = normalizeTask({
      id: "task-1",
      estimatedCompletionDate,
      dueDate: "2026-09-30",
    });

    assert.equal(task.estimatedCompletionDate, "");
  }
});

test("completion confirmation defaults off and preserves the explicit task contract", () => {
  const legacyTask = normalizeTask({ id: "task-legacy" });
  const directCompletionTask = normalizeTask({
    id: "task-direct",
    completionConfirmationRequired: false,
    completionRequiresReview: false,
    canEditCompletionConfirmation: true,
  });
  const snakeCaseTask = normalizeTask({
    id: "task-snake",
    completion_confirmation_required: false,
    completion_requires_review: true,
    can_edit_completion_confirmation: true,
  });
  const confirmationTask = normalizeTask({ id: "task-reviewed", completionConfirmationRequired: true });

  assert.equal(legacyTask.completionConfirmationRequired, false);
  assert.equal(confirmationTask.completionConfirmationRequired, true);
  assert.equal(legacyTask.canEditCompletionConfirmation, false);
  assert.equal(directCompletionTask.completionConfirmationRequired, false);
  assert.equal(directCompletionTask.completionRequiresReview, false);
  assert.equal(directCompletionTask.canEditCompletionConfirmation, true);
  assert.equal(snakeCaseTask.completionConfirmationRequired, false);
  assert.equal(snakeCaseTask.completionRequiresReview, true);
  assert.equal(snakeCaseTask.canEditCompletionConfirmation, true);
});

test("workspace and write context preserve the organization revision", () => {
  const workspace = normalizeWorkspace({
    revision: "8",
    orgRevision: 21,
  });

  assert.deepEqual(writeContext(workspace), {
    revision: "8",
    orgRevision: "21",
  });
});

test("the all-tasks workspace keeps its projection identity", () => {
  const workspace = normalizeWorkspace({
    view: "all",
    tasks: [{ id: "23", content: "待办任务" }],
    nodes: [],
    todoCategories: [{ id: 7, name: "客户事项", sortOrder: 2 }],
    todoTaskCategories: [{ taskId: 23, categoryId: 7 }],
    todoTimelineVersions: [{ effectiveDate: "2026-10-09", categories: [{ id: 7, name: "当天标签" }], taskCategories: [{ taskId: 23, categoryId: 7 }] }],
  });

  assert.equal(workspace.view, "all");
  assert.deepEqual(workspace.tasks.map((task) => task.id), ["23"]);
  assert.deepEqual(workspace.todoCategories, [{ id: "7", parentId: "", parentTaskId: "", parentOther: false, name: "客户事项", sortOrder: 2 }]);
  assert.deepEqual(workspace.todoTaskCategories, [{ taskId: "23", categoryId: "7" }]);
  assert.deepEqual(workspace.todoTimelineVersions, [{ effectiveDate: "2026-10-09", dateOnly: false, sharedTree: false, dailyArrangement: false, version: 0,
    categories: [{ id: "7", name: "当天标签", parentId: "", parentTaskId: "", parentOther: false, sortOrder: 0 }],
    taskCategories: [{ taskId: "23", categoryId: "7" }], taskPlacements: [] }]);
});

test("timeline placement normalization preserves persisted Other references", () => {
  const workspace = normalizeWorkspace({ view: "personal_work", todoTimelineVersions: [{
    effectiveDate: "2026-10-09", version: 3, taskPlacements: [
      { taskId: 23, categoryId: 7, sortOrder: 1, retainInOther: true, otherSortOrder: 4 },
      { taskId: 24, categoryId: 7, sortOrder: 2 },
    ],
  }] });
  assert.deepEqual(workspace.todoTimelineVersions[0].taskPlacements, [
    { taskId: "23", categoryId: "7", parentTaskId: "", sortOrder: 1, retainInOther: true, otherSortOrder: 4 },
    { taskId: "24", categoryId: "7", parentTaskId: "", sortOrder: 2 },
  ]);
});

test("custom person trees retain view identity in nodes, categories and placement writes", () => {
  const workspace = normalizeWorkspace({
    view: "person", treeUserId: "owner-1", treeViewId: "9",
    tasks: [{ id: "23", content: "共享任务" }],
    nodes: [{ id: "101", taskId: "23", treeScope: "person", treeUserId: "owner-1", treeViewId: "9" }],
    categories: [{ id: "11", name: "标签", treeScope: "person", treeUserId: "owner-1", treeViewId: "9" }],
    projectionRoots: [{ treeScope: "person", treeUserId: "owner-1", treeViewId: "9", renameViewId: "9", canRenameRoot: true }],
  });
  assert.equal(workspace.treeViewId, "9");
  assert.equal(workspace.nodes[0].treeViewId, "9");
  assert.equal(workspace.categories[0].treeViewId, "9");
  assert.equal(workspace.projectionRoots[0].treeViewId, "9");
  assert.equal(workspace.projectionRoots[0].renameViewId, "9");
  assert.equal(workspace.projectionRoots[0].canRenameRoot, true);
  assert.equal(taskTreeKey(workspace.nodes[0]), "person:owner-1:view:9");
  assert.equal(taskTreeKey({ treeScope: "person", treeUserId: "owner-1" }), "person:owner-1");
  assert.equal(taskNodePlacementPayload(workspace.nodes[0]).treeViewId, "9");
});

test("a text node with a visible task parent is not marked as parent-hidden", () => {
  const category = normalizeCategory({
    id: "11",
    name: "任务下文本",
    parentNodeId: "101",
    hasParent: true,
  });

  assert.equal(category.parentNodeId, "101");
  assert.equal(category.hasParent, true);
  assert.equal(category.parentHidden, false);
});

test("batch tree transfer keeps ordered sources and one shared destination contract", () => {
  assert.deepEqual(treeNodesBatchTransferPayload({
    mode: "copy",
    copyBehavior: "independent",
    includeDescendants: false,
    sources: [
      { kind: "category", id: "12", sourceTreeKey: "company" },
      { kind: "task", nodeId: "45", nodeVersion: 3, sourceTreeKey: "company" },
    ],
    placement: "before",
    targetType: "category",
    targetId: "88",
    treeScope: "person",
    treeUserId: "user-1",
    treeViewId: "9",
  }, {
    revision: "10",
    orgRevision: "20",
  }), {
    mode: "copy",
    copyBehavior: "independent",
    includeDescendants: false,
    sources: [
      { kind: "category", id: "12", sourceTreeKey: "company", nodeVersion: null },
      { kind: "task", id: "45", sourceTreeKey: "company", nodeVersion: 3 },
    ],
    placement: "before",
    parentNodeId: null,
    categoryId: null,
    targetNodeId: null,
    targetType: "category",
    targetId: "88",
    treeScope: "person",
    treeDepartmentId: null,
    treeUserId: "user-1",
    treeViewId: "9",
    targetCategoryId: "88",
    revision: "10",
    orgRevision: "20",
  });
});

test("node transfer preserves personal department ordering in the same write", () => {
  const payload = treeNodesBatchTransferPayload({
    mode: "move", sources: [{ kind: "task", id: "12", sourceTreeKey: "department:1" }],
    departmentPositions: [{ id: 2, layoutIndex: 0, layoutVersion: 3, userId: "not-an-owner" }],
  });
  assert.deepEqual(payload.departmentPositions, [{ id: "2", layoutIndex: 0, layoutVersion: 3 }]);
});

test("single and batch position writes preserve destination version guards including empty roots", () => {
  for (const versions of [{}, { "20": 3, "21": 4 }]) {
    const destination = { parentNodeId: "20", targetNodeId: "21", destinationNodeVersions: versions };
    assert.deepEqual(taskNodePlacementPayload(destination).destinationNodeVersions, versions);
    assert.deepEqual(treeNodesBatchTransferPayload(destination).destinationNodeVersions, versions);
  }
  assert.equal("destinationNodeVersions" in taskNodePlacementPayload({}), false);
});

test("personal projection retains authorized external node and category capabilities", () => {
  const workspace = normalizeWorkspace({
    tasks: [{ id: "23", content: "准备合同", canEditTask: true, projectionRole: "direct" }],
    nodes: [{
      id: "101", taskId: "23", treeScope: "department", treeDepartmentId: "7",
      categoryId: "11", viewScopes: ["personal"], directViewScopes: ["personal"],
      projectionRole: "direct", canViewDetails: true, canEditTask: true,
      canMoveNode: true, canRemoveNode: true, canCreateNode: true,
    }],
    categories: [{
      id: "11", name: "合同", treeScope: "department", treeDepartmentId: "7",
      viewScopes: ["personal"], directViewScopes: ["personal"],
      projectionRole: "direct", canView: true, canManage: true,
    }],
  });

  const [node] = projectTasksForView(
    composeTaskTreeNodes(workspace.tasks, workspace.nodes), "personal",
  );
  const [category] = projectCategoriesForView(workspace.categories, [node], "personal");
  assert.equal(node.treeScope, "department");
  assert.equal(node.canEditTask, true);
  assert.equal(node.canMoveNode, true);
  assert.equal(node.canCreateNode, true);
  assert.equal(category.canManage, true);
  assert.equal(category.isProjectionContext, undefined);
});

test("a context-only occurrence stays read-only when another occurrence of the task is editable", () => {
  const workspace = normalizeWorkspace({
    tasks: [{ id: "23", content: "准备合同", canEditTask: true, projectionRole: "direct" }],
    nodes: [
      {
        id: "101", taskId: "23", treeScope: "company",
        viewScopes: ["personal"], directViewScopes: ["personal"],
        projectionRole: "direct", canViewDetails: true,
        canEditTask: true, canMoveNode: true, canCreateNode: true,
      },
      {
        id: "205", taskId: "23", treeScope: "department", treeDepartmentId: "7", categoryId: "11",
        viewScopes: ["personal"], ancestorViewScopes: ["personal"],
        projectionRole: "context", detailsRedacted: true,
        canEditTask: false, canMoveNode: false, canCreateNode: false,
      },
    ],
    categories: [{
      id: "11", name: "只读路径", treeScope: "department", treeDepartmentId: "7",
      viewScopes: ["personal"], ancestorViewScopes: ["personal"],
      projectionRole: "context", canView: true, canManage: false,
    }],
  });

  const nodes = projectTasksForView(
    composeTaskTreeNodes(workspace.tasks, workspace.nodes), "personal",
  );
  const direct = nodes.find((node) => node.nodeId === "101");
  const context = nodes.find((node) => node.nodeId === "205");
  const [category] = projectCategoriesForView(workspace.categories, nodes, "personal");
  assert.equal(direct.canMoveNode, true);
  assert.equal(context.isProjectionContext, true);
  assert.equal(context.canViewDetails, false);
  assert.equal(context.canMoveNode, false);
  assert.equal(context.canCreateNode, false);
  assert.equal(category.isProjectionContext, true);
  assert.equal(category.canManage, false);
});

test("the others view only projects authorized other-person locations and categories", () => {
  const workspace = normalizeWorkspace({
    view: "others",
    tasks: [
      { id: "21", content: "他人交来的任务" },
      { id: "22", content: "我的个人任务" },
    ],
    nodes: [
      {
        id: "201", taskId: "21", treeScope: "person", treeUserId: "sender-1",
        categoryId: "31", viewScopes: ["others"], directViewScopes: ["others"],
      },
      {
        id: "202", taskId: "22", treeScope: "person", treeUserId: "viewer-1",
        categoryId: "32", viewScopes: ["personal"], directViewScopes: ["personal"],
      },
    ],
    categories: [
      { id: "31", name: "他人的标签", treeScope: "person", treeUserId: "sender-1", viewScopes: ["others"], directViewScopes: ["others"], canView: true },
      { id: "32", name: "我的标签", treeScope: "person", treeUserId: "viewer-1", viewScopes: ["personal"], directViewScopes: ["personal"], canView: true },
    ],
    projectionRoots: [{ id: "scope-root:personal", treeScope: "person", canCreateTask: false }],
  });
  const nodes = composeTaskTreeNodes(workspace.tasks, workspace.nodes);
  const others = projectTasksForView(nodes, "others");
  const personal = projectTasksForView(nodes, "personal");

  assert.equal(workspace.view, "others");
  assert.deepEqual(others.map((node) => node.nodeId), ["201"]);
  assert.deepEqual(personal.map((node) => node.nodeId), ["202"]);
  assert.deepEqual(projectCategoriesForView(workspace.categories, others, "others").map((category) => category.id), ["31"]);
  assert.deepEqual(projectCategoriesForView(workspace.categories, personal, "personal").map((category) => category.id), ["32"]);
  assert.equal(workspace.projectionRoots[0].canCreateTask, false);
});

test("aggregate department roots preserve per-department capabilities without inventing permissions", () => {
  const workspace = normalizeWorkspace({
    view: "department",
    departmentRoots: [
      { id: 7, name: "产品部", canCreateCategory: true, canCreateTask: true, canAcceptDrop: true, layoutIndex: 0 },
      { id: 8, name: "设计部", canCreateCategory: false, canCreateTask: false, canAcceptDrop: false },
      { id: 9, name: "外部授权部门" },
    ],
  });

  assert.equal(workspace.view, "department");
  assert.equal(workspace.departmentId, "");
  assert.equal(workspace.departmentRoots[0].layoutIndex, 0);
  assert.equal(workspace.departmentRoots[1].layoutIndex, null);
  assert.deepEqual(workspace.departmentRoots.map((root) => ({
    id: root.id,
    canCreateCategory: root.canCreateCategory,
    canCreateTask: root.canCreateTask,
    canAcceptDrop: root.canAcceptDrop,
  })), [
    { id: "7", canCreateCategory: true, canCreateTask: true, canAcceptDrop: true },
    { id: "8", canCreateCategory: false, canCreateTask: false, canAcceptDrop: false },
    { id: "9", canCreateCategory: false, canCreateTask: false, canAcceptDrop: false },
  ]);
});
