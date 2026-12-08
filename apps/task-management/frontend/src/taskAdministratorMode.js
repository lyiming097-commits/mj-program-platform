import { readonly, ref } from "vue";

// Each mounted view owns its workflow identity. Never persist it as a preference.
const scopes = new Map();
let nextScopeId = 0;
export const taskAdministratorApiKey = Symbol("task-administrator-api");
export function createTaskAdministratorContext() {
  const enabled = ref(false);
  let generation = 0;
  const context = {
    id: `task-view-${++nextScopeId}`,
    enabled: readonly(enabled),
    generation: () => generation,
    set(value) {
      const next = value === true;
      if (enabled.value === next) return;
      generation += 1;
      enabled.value = next;
    },
    dispose() { context.set(false); generation += 1; scopes.delete(context.id); },
  };
  scopes.set(context.id, context);
  return context;
}
export const defaultTaskAdministratorContext = createTaskAdministratorContext();
export const taskAdministratorMode = defaultTaskAdministratorContext.enabled;
export const setTaskAdministratorMode = defaultTaskAdministratorContext.set;
export const taskAdministratorModeGeneration = defaultTaskAdministratorContext.generation;

export function bindTaskAdministratorScope(task, context) {
  if (!task) return task;
  const sameScope = task.taskAdministratorScope === context.id;
  return { ...task, taskAdministratorScope: context.id,
    taskAdministratorGeneration: sameScope ? task.taskAdministratorGeneration
      : (task.taskAdministratorMode === true) === context.enabled.value ? context.generation() : -1 };
}

export function stampTaskAdministratorResponse(value, context, generation) {
  if (!value || typeof value !== "object") return value;
  if (typeof value.taskAdministratorMode === "boolean") {
    value.taskAdministratorScope = context.id;
    value.taskAdministratorGeneration = generation;
  }
  for (const item of Object.values(value)) {
    if (item && typeof item === "object") stampTaskAdministratorResponse(item, context, generation);
  }
  return value;
}

export function taskPermissionsMatchMode(task) {
  const context = task?.taskAdministratorScope ? scopes.get(task.taskAdministratorScope) : defaultTaskAdministratorContext;
  if (!context || (task?.taskAdministratorScope && task.taskAdministratorGeneration !== context.generation())) return false;
  return task?.taskAdministratorMode == null ? !context.enabled.value
    : task.taskAdministratorMode === context.enabled.value;
}
