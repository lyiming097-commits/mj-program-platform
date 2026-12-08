import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import {
  buildProjectDetailUrl,
  clearProjectDetailUrl,
  parseProjectDetailSearch,
} from "./project-detail-share.js";

const projectsBoard = readFileSync(new URL("./ProjectsBoard.vue", import.meta.url), "utf8");
const app = readFileSync(new URL("../../App.vue", import.meta.url), "utf8");

test("project detail URLs preserve unrelated state and encode the project context", () => {
  const url = buildProjectDetailUrl({
    currentUrl: "https://example.test/dev-management/projects/?filter=active#details",
    projectId: 7,
    stageId: 12,
  });

  assert.equal(
    url,
    "https://example.test/dev-management/projects/?filter=active&projectId=7&stageId=12#details",
  );

  const urlWithoutStage = new URL(buildProjectDetailUrl({
    currentUrl: "https://example.test/dev-management/tasks/?filter=active&stageId=old",
    projectId: 7,
  }));
  assert.equal(urlWithoutStage.pathname, "/dev-management/projects/");
  assert.equal(urlWithoutStage.searchParams.get("projectId"), "7");
  assert.equal(urlWithoutStage.searchParams.has("stageId"), false);
  assert.equal(urlWithoutStage.searchParams.get("filter"), "active");
});

test("project detail search parsing rejects incomplete or malformed context", () => {
  assert.deepEqual(parseProjectDetailSearch("?projectId=7&stageId=12&view=all"), {
    projectId: "7",
    stageId: "12",
    hasProjectParam: true,
    hasStageParam: true,
    valid: true,
  });
  assert.equal(parseProjectDetailSearch("?stageId=12").valid, false);
  assert.equal(parseProjectDetailSearch("?projectId=abc").valid, false);
  assert.equal(parseProjectDetailSearch("?projectId=7&stageId=%20").valid, false);
});

test("clearing project detail context leaves other query parameters intact", () => {
  assert.equal(
    clearProjectDetailUrl("https://example.test/dev-management/projects/?filter=active&projectId=7&stageId=12"),
    "https://example.test/dev-management/projects/?filter=active",
  );
});

test("project details expose a stable share action and isolate URL sync from nested drawers", () => {
  assert.match(projectsBoard, /<Share2 :size="14" aria-hidden="true"\s*\/>分享/);
  assert.match(projectsBoard, /data-ai-action="project\.detail\.share"/);
  assert.match(projectsBoard, /function shareProjectDetail\(\)[\s\S]*?项目详情链接已复制/);
  assert.match(projectsBoard, /navigator\.clipboard\?\.writeText/);
  assert.match(projectsBoard, /if \(detailOnly \|| typeof window === "undefined"\) return;/);
  assert.match(projectsBoard, /if \(!detailOnly\) window\.addEventListener\("popstate", handleProjectDetailPopState\)/);
  assert.match(app, /samePageProjectDetailNavigation = currentPage\.value === "projects" && workspaceDirty/);
});
