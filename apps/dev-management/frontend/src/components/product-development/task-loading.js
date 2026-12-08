import { businessPersonName, isExternalPersonId } from "../../data/business-person.js";

// A background list must not erase hydrated attachment details or uploads.
export function mergeTaskRecord(previous, incoming) {
  if (!previous || incoming._attachmentsLoaded !== false) return { ...incoming };
  return {
    ...incoming,
    attachments: previous.attachments || [],
    _attachmentsLoaded: previous._attachmentsLoaded,
  };
}

export function mergeTaskList(previous, incoming) {
  const byId = new Map(previous.map((task) => [String(task.id), task]));
  return incoming.map((task) => mergeTaskRecord(byId.get(String(task.id)), task));
}

export function buildTaskBoardProjects(projects, tasks) {
  const tasksByProject = new Map();
  for (const task of tasks) {
    const key = String(task.projectId);
    if (!tasksByProject.has(key)) tasksByProject.set(key, []);
    tasksByProject.get(key).push(task);
  }
  return projects.map((project) => {
    const stageIndices = new Map((project.stages || []).map((stage, index) => [String(stage.id), index]));
    return {
      ...project,
      tasks: (tasksByProject.get(String(project.id)) || []).map((task) => ({
        ...task,
        stageIndex: stageIndices.get(String(task.stageId)) ?? task.stageIndex,
      })),
    };
  });
}

export function buildTaskEmployeeIndex(employees, options) {
  const byId = new Map(employees.map((employee) => [employee.userId, employee]));
  const idsByName = new Map();
  for (const employee of employees) {
    if (employee.isExternal || isExternalPersonId(employee.userId)) continue;
    if (!idsByName.has(employee.name)) idsByName.set(employee.name, []);
    idsByName.get(employee.name).push(employee.userId);
  }
  const optionIds = new Set(options.map((option) => option.value));
  const historicalOptions = new Map();
  const selectValue = (id, name = "") => {
    const userId = String(id ?? "").trim();
    if (userId) return userId;
    const snapshot = String(name ?? "").trim();
    if (!snapshot) return "";
    const matches = idsByName.get(snapshot) || [];
    return matches.length === 1 ? matches[0] : `snapshot:${snapshot}`;
  };
  return {
    byId,
    selectValue,
    optionsFor(id = "", name = "") {
      const value = selectValue(id, name);
      if (!value || optionIds.has(value)) return options;
      const key = JSON.stringify([value, name]);
      if (!historicalOptions.has(key)) historicalOptions.set(key, [
        { value, label: businessPersonName(id, name), keywords: "历史负责人" }, ...options,
      ]);
      return historicalOptions.get(key);
    },
  };
}
