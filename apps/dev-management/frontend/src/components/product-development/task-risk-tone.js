const TASK_RISK_TONES = Object.freeze({
  正常: Object.freeze({ className: "pd-task-risk-tone--normal", surface: "#e3f7ef" }),
  关注: Object.freeze({ className: "pd-task-risk-tone--attention", surface: "#fff3d8" }),
  风险: Object.freeze({ className: "pd-task-risk-tone--danger", surface: "#fff0ef" }),
});

const DEFAULT_TASK_RISK_TONE = Object.freeze({
  className: "pd-task-risk-tone--neutral",
  surface: "#eef2f6",
});

function taskRiskTone(risk) {
  return TASK_RISK_TONES[String(risk || "")] || DEFAULT_TASK_RISK_TONE;
}

export function taskRiskHighlightedSurface(risk) {
  return taskRiskTone(risk).surface;
}

export function taskRiskToneClass(risk) {
  return taskRiskTone(risk).className;
}
