import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const [api, hardwareBoard, softwareBoard, dialog] = await Promise.all([
  readFile(new URL("../../api/dev-management.js", import.meta.url), "utf8"),
  readFile(new URL("./RequirementsBoard.vue", import.meta.url), "utf8"),
  readFile(new URL("./SoftwareDefectsBoard.vue", import.meta.url), "utf8"),
  readFile(new URL("./RequirementDirectProcessDialog.vue", import.meta.url), "utf8"),
]);

test("direct process uses isolated hardware and software endpoints", () => {
  assert.match(api, /export async function directProcessRequirement\(id, stage\)[\s\S]*?requirements\/\$\{id\}\/direct-process/);
  assert.match(api, /export async function directProcessSoftwareDefect\(id, stage\)[\s\S]*?software-defects\/\$\{id\}\/direct-process/);
});

test("both detail footers place direct process at the right edge and preserve project control", () => {
  for (const [source, prefix, expectedActionGroups] of [
    [hardwareBoard, "requirement", 2],
    [softwareBoard, "software-defect", 1],
  ]) {
    assert.match(source, new RegExp(`data-ai-action="${prefix}\\.direct-process\\.open"`));
    const rightmostActionPattern = new RegExp(
      `<button[^>]+data-ai-action="${prefix}\\.direct-process\\.open"[\\s\\S]*?<\\/button>\\s*<\\/div>`,
      "g",
    );
    assert.equal([...source.matchAll(rightmostActionPattern)].length, expectedActionGroups);
    assert.match(source, /canEditRequirement\(selectedRequirement\.value\)[\s\S]*?!selectedRequirement\.value\?\.stageControlled[\s\S]*?!selectedRequirementIsConverted\.value/);
    assert.match(source, /stage !== selectedRequirement\.value\?\.stage/);
  }
});

test("shared dialog provides labelled stage selection, busy locking, and stable actions", () => {
  assert.match(dialog, /role="dialog"/);
  assert.match(dialog, /<ProductFilterSelect[\s\S]*?:options="stageOptions"[\s\S]*?:disabled="busy"/);
  assert.match(dialog, /placeholder="请选择目标阶段"/);
  assert.match(dialog, /:data-ai-action="`\$\{actionPrefix\}\.confirm`"/);
  assert.match(dialog, /:disabled="busy \|\| !targetStage \|\| targetStage === currentStage"/);
  assert.match(dialog, /if \(event\.key === "Escape"\)[\s\S]*?requestCancel\(\)/);
  assert.match(dialog, /focusTarget\?\.isConnected && !focusTarget\.closest\?\.\("\[inert\]"\)/);
});

test("successful direct processing updates server state before UI and hides rejected hardware", () => {
  assert.match(hardwareBoard, /await directProcessRequirement\(requirement\.id, targetStage\)[\s\S]*?replaceRequirementInState\(item\.id, item\)/);
  assert.match(hardwareBoard, /item\.stage === requirementWorkflow\.rejectedStage[\s\S]*?requirements\.value = requirements\.value\.filter[\s\S]*?closeDetail\(\)/);
  assert.match(softwareBoard, /await directProcessRequirement\(requirement\.id, targetStage\)[\s\S]*?replaceRequirementInState\(item\.id, item\)/);
  assert.match(hardwareBoard, /directProcessError\.value = toErrorMessage\(error, "硬件需求直接处理失败"\)/);
  assert.match(softwareBoard, /directProcessError\.value = toErrorMessage\(error, "软件需求直接处理失败"\)/);
});
