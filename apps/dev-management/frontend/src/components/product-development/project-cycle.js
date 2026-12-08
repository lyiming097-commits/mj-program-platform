export const PROJECT_CYCLE_OPTIONS = ["长周期", "短周期"];

const defaultCycles = new Map([
  ["硬件新品开发", "长周期"],
  ["软件新品开发", "长周期"],
  ["硬件优化修复", "短周期"],
  ["软件需求迭代", "短周期"],
  ["软件缺陷修复", "短周期"],
]);

export function defaultProjectCycle(projectType) {
  return defaultCycles.get(projectType) || "";
}

const cycleBadgeStyles = {
  长周期: { backgroundColor: "#F3E8FF", color: "#7E22CE" },
  短周期: { backgroundColor: "#ECFEFF", color: "#0E7490" },
};

export function projectCycleBadgeStyle(cycle) {
  return cycleBadgeStyles[cycle] || {};
}

export function projectCycle(project = {}) {
  const value = project.cycle ?? project.extension?.cycle;
  return PROJECT_CYCLE_OPTIONS.includes(value) ? value : "";
}
