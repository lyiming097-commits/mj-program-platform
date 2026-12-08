import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { requirementStagePalette } from "../../../tests/fixtures/requirement-stage-colors/palette.js";

function luminance(hex) {
  const values = [1, 3, 5].map((offset) => Number.parseInt(hex.slice(offset, offset + 2), 16) / 255)
    .map((value) => value <= .04045 ? value / 12.92 : ((value + .055) / 1.055) ** 2.4);
  return values[0] * .2126 + values[1] * .7152 + values[2] * .0722;
}

test("desktop stage tokens give every canonical stage a distinct accessible palette", async () => {
  const source = await readFile(new URL("../../styles.css", import.meta.url), "utf8");
  const desktopBlock = source;
  assert.ok(desktopBlock, "stage tokens must be available at every width");
  assert.equal(new Set(requirementStagePalette.map((entry) => entry.background)).size, 8);
  assert.equal(source.match(/--pd-requirement-stage-background:/g)?.length, 9);
  for (const entry of requirementStagePalette) {
    const rule = desktopBlock.match(new RegExp(`\\[data-requirement-stage="${entry.stage}"\\] \\{([^}]+)\\}`))?.[1];
    assert.ok(rule, `${entry.stage} has a palette`);
    for (const [field, value] of [["background", entry.background], ["text", entry.text], ["border", entry.border]]) {
      assert.match(rule, new RegExp(`--pd-requirement-stage-${field}: ${value};`));
    }
    const values = [luminance(entry.background), luminance(entry.text)].sort((a, b) => a - b);
    assert.ok((values[1] + .05) / (values[0] + .05) >= 4.5, `${entry.stage} text contrast`);
  }
  const neutral = desktopBlock.match(/\[data-requirement-stage\] \{([^}]+)\}/)?.[1];
  assert.match(neutral, /--pd-requirement-stage-background: #f8fafc/);
  assert.match(neutral, /--pd-requirement-stage-text: #64748b/);
});

test("all requirement label surfaces consume shared tokens", async () => {
  const surfaces = [
    ["RequirementsBoard.vue", 2], ["SoftwareDefectsBoard.vue", 2],
    ["RequirementMindMapRequirementCard.vue", 1], ["SoftwareDefectMindMapCard.vue", 1],
    ["ProjectRequirementCardContent.vue", 1], ["SoftwareDefectScopeRequirementsDialog.vue", 1],
    ["ProjectsBoard.vue", 1],
  ];
  for (const [file, count] of surfaces) {
    const source = await readFile(new URL(file, import.meta.url), "utf8");
    assert.equal(source.match(/:data-requirement-stage=/g)?.length, count, file);
    assert.equal(source.match(/:class="requirementStageToneClass\(/g)?.length, count, file);
    for (const field of ["background", "text", "border"]) {
      assert.match(source, new RegExp(`var\\(--pd-requirement-stage-${field}, (?:#[0-9a-f]+|transparent)\\)`), file);
    }
    assert.doesNotMatch(source, /--pd-requirement-stage-(?:background|text|border):/,
      `${file} must not define its own desktop stage palette`);
  }
});
