export const TASK_STATUS_HIGHLIGHTED_SURFACES = Object.freeze({
  未开始: "#eef2f6",
  进行中: "#e9f0ff",
  完成: "#e3f7ef",
  提前完成: "#e3f7ef",
  延期完成: "#fff0ef",
  待评审: "#fff3d8",
  阻塞: "#fff0ef",
});

export function taskStatusHighlightedSurface(status) {
  return TASK_STATUS_HIGHLIGHTED_SURFACES[String(status || "")] || "";
}

export function taskStatusToneClass(status) {
  return {
    未开始: "pd-task-status-tone--pending",
    进行中: "pd-task-status-tone--active",
    完成: "pd-task-status-tone--done",
    提前完成: "pd-task-status-tone--done",
    延期完成: "pd-task-status-tone--blocked",
    待评审: "pd-task-status-tone--review",
    阻塞: "pd-task-status-tone--blocked",
  }[status] || "pd-task-status-tone--pending";
}
