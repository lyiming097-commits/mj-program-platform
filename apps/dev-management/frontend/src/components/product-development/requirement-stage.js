const REQUIREMENT_STAGE_TONE_CLASSES = Object.freeze({
  待审核: "is-review",
  未排期: "is-review",
  待讨论: "is-review",
  排期中: "is-scheduled",
  暂停: "is-paused",
  开发中: "is-progress",
  已完成: "is-done",
});

export function requirementStageToneClass(stage) {
  return REQUIREMENT_STAGE_TONE_CLASSES[String(stage || "")] || "is-cleared";
}
