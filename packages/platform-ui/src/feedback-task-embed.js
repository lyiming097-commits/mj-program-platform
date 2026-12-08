export const FEEDBACK_TASK_STATE_MESSAGE = "platform-feedback-task-state";
export const FEEDBACK_TASK_CLOSE_MESSAGE = "platform-feedback-task-close";
export const FEEDBACK_TASK_CLOSED_MESSAGE = "platform-feedback-task-closed";
export const FEEDBACK_TASK_CHANGED_MESSAGE = "platform-feedback-workflow-changed";

export function isFeedbackTaskEmbedded() {
  try {
    return window.parent !== window
      && window.parent.location.origin === window.location.origin
      && window.frameElement?.hasAttribute("data-platform-feedback-task")
      && new URLSearchParams(window.location.search).get("presentation") === "drawer"
      && /^\/feedback\/items\/\d+\/$/.test(window.location.pathname);
  } catch {
    return false;
  }
}
