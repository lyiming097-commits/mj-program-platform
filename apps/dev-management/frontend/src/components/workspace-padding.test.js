import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const styles = readFileSync(new URL("../styles.css", import.meta.url), "utf8");
const workspaceStack = readFileSync(
  new URL("./product-development/WorkspacePageStack.vue", import.meta.url),
  "utf8",
);
const requirementsBoard = readFileSync(
  new URL("./product-development/RequirementsBoard.vue", import.meta.url),
  "utf8",
);
const softwareDefectsBoard = readFileSync(
  new URL("./product-development/SoftwareDefectsBoard.vue", import.meta.url),
  "utf8",
);
const projectsBoard = readFileSync(
  new URL("./product-development/ProjectsBoard.vue", import.meta.url),
  "utf8",
);

function extractCssBlock(source, marker) {
  const markerIndex = source.indexOf(marker);
  assert.notEqual(markerIndex, -1, `Missing CSS marker: ${marker}`);
  const openingBraceIndex = source.indexOf("{", markerIndex);
  assert.notEqual(openingBraceIndex, -1, `Missing opening brace after: ${marker}`);

  let depth = 0;
  for (let index = openingBraceIndex; index < source.length; index += 1) {
    if (source[index] === "{") depth += 1;
    if (source[index] === "}") depth -= 1;
    if (depth === 0) return source.slice(markerIndex, index + 1);
  }
  assert.fail(`Missing closing brace after: ${marker}`);
}

test("all desktop business workspaces use the shared ten pixel inset", () => {
  assert.match(styles, /--app-desktop-workspace-inset:\s*10px;/);

  const expectedSelectors = [
    ".app-workspace-page > .product-requirements-board:not(.product-requirements-board--detail-only)",
    ".app-workspace-page > .pd-schedule-board",
    ".app-workspace-page > .pd-projects-board:not(.pd-projects-board--detail-only)",
    ".app-workspace-page > .pd-tasks-board",
    ".app-workspace-page > .pd-versions-board",
  ];
  const workspaceRule = extractCssBlock(styles, expectedSelectors[0]);

  for (const selector of expectedSelectors) {
    assert.ok(workspaceRule.includes(selector), `Desktop inset does not cover ${selector}`);
  }
  assert.match(workspaceRule, /padding:\s*var\(--app-desktop-workspace-inset\);/);

  const nonDesktopStyles = styles.replace(workspaceRule, "");
  assert.doesNotMatch(nonDesktopStyles, /padding:\s*var\(--app-desktop-workspace-inset\);/);
  for (const settingsSelector of [
    ".pd-template-workspace",
    ".app-settings-general-page",
    ".app-settings-permission-page",
    ".app-settings-audit-page",
  ]) {
    assert.equal(
      workspaceRule.includes(settingsSelector),
      false,
      `System settings must keep their existing inset: ${settingsSelector}`,
    );
  }
});

test("workspace coverage includes every business page and preserves detail-only layouts", () => {
  for (const page of [
    "requirements",
    "software-defects",
    "schedule",
    "projects",
    "tasks",
    "versions",
  ]) {
    assert.match(
      workspaceStack,
      new RegExp(`v-show="currentPage === '${page}'" class="app-workspace-page"`),
    );
  }

  assert.match(requirementsBoard, /'product-requirements-board--detail-only': detailOnly/);
  assert.match(softwareDefectsBoard, /'product-requirements-board--detail-only': detailOnly/);
  assert.match(projectsBoard, /'pd-projects-board--detail-only': detailOnly/);
});

test("requirement workspaces do not reserve a redundant root scrollbar gutter", () => {
  for (const board of [requirementsBoard, softwareDefectsBoard]) {
    const rootRule = extractCssBlock(board, ".product-requirements-board");
    assert.doesNotMatch(rootRule, /scrollbar-gutter/);
    assert.match(rootRule, /overflow:\s*hidden/);
    assert.match(board, /\.dimension-board \{[^}]*overflow:\s*auto/);
  }
});
