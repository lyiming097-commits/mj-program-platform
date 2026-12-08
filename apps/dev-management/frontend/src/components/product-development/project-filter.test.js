import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import {
  PROJECT_TEMPLATE_LIFECYCLE_FILTERS,
  buildProjectListTypes,
  buildProjectLifecyclePeriodFilterOptions,
  currentProjectLifecyclePeriod,
  currentProjectStageName,
  matchesProjectLifecyclePeriod,
  projectLifecyclePeriodFilterValue,
  resolveProjectListType,
} from "../../data/project-filters.js";

const projectsBoard = readFileSync(new URL("./ProjectsBoard.vue", import.meta.url), "utf8");
test("project list types hide unused templates and preserve active then historical order", () => {
  const projects = [
    { id: 1, type: "硬件开发", status: "进行中" },
    { id: 2, type: "历史定制", status: "已完成" },
    { id: 3, type: "硬件开发", status: "已完成" },
    { id: 4, type: "  ", status: "进行中" },
  ];

  assert.deepEqual(
    buildProjectListTypes(["软件开发", "硬件开发", "硬件开发", "产品优化"], projects),
    ["硬件开发", "历史定制"],
  );
  assert.deepEqual(buildProjectListTypes(["软件开发"], []), []);
  assert.deepEqual(buildProjectListTypes(null, [{ type: "历史定制" }]), ["历史定制"]);
});

test("project list type visibility ignores lifecycle and search filters", () => {
  const projects = [
    { type: "历史类型", status: "已完成", name: "历史项目" },
    { type: "当前类型", status: "进行中", name: "当前项目" },
  ];

  assert.deepEqual(
    buildProjectListTypes(["空模板", "当前类型", "历史类型"], projects),
    ["当前类型", "历史类型"],
  );
});

test("project list type selection stays valid as the visible types change", () => {
  assert.equal(resolveProjectListType("硬件开发", ["软件开发", "硬件开发"]), "硬件开发");
  assert.equal(resolveProjectListType("已移除类型", ["软件开发", "硬件开发"]), "软件开发");
  assert.equal(resolveProjectListType("已删除类型", []), "");
  assert.equal(resolveProjectListType("", ["首个项目类型"]), "首个项目类型");
});

test("current project stage uses the linked stage before the legacy status and stage index", () => {
  const project = {
    currentStageId: 22,
    stageIndex: 0,
    status: "开发立项",
    stages: [
      { id: 11, name: "需求分析" },
      { id: 22, name: "客户试用" },
    ],
  };

  assert.equal(currentProjectStageName(project), "客户试用");
  assert.equal(currentProjectStageName({ ...project, currentStageId: null, stageIndex: 0 }), "需求分析");
});

test("template lifecycle options preserve metadata order and use an all option", () => {
  assert.deepEqual(buildProjectLifecyclePeriodFilterOptions([
    { value: "early", label: "前期" },
    { value: "middle", label: "中期" },
    { value: "early", label: "重复前期" },
  ]), [
    { value: PROJECT_TEMPLATE_LIFECYCLE_FILTERS.ALL, label: "全部项目周期" },
    { value: "early", label: "前期" },
    { value: "middle", label: "中期" },
  ]);
  assert.deepEqual(buildProjectLifecyclePeriodFilterOptions(null), [
    { value: PROJECT_TEMPLATE_LIFECYCLE_FILTERS.ALL, label: "全部项目周期" },
  ]);
});

test("template lifecycle matching uses the current linked stage before stage index", () => {
  const project = {
    currentStageId: 22,
    stageIndex: 0,
    stages: [
      { id: 11, lifecyclePeriod: "early" },
      { id: 22, lifecyclePeriod: "middle_late" },
    ],
  };

  assert.equal(currentProjectLifecyclePeriod(project), "middle_late");
  assert.equal(matchesProjectLifecyclePeriod(project, "middle_late"), true);
  assert.equal(matchesProjectLifecyclePeriod(project, "early"), false);
  assert.equal(currentProjectLifecyclePeriod({ ...project, currentStageId: null }), "early");
  assert.equal(matchesProjectLifecyclePeriod({ stages: [] }, "early"), false);
  assert.equal(matchesProjectLifecyclePeriod({ stages: [] }, PROJECT_TEMPLATE_LIFECYCLE_FILTERS.ALL), true);
});

test("template lifecycle filter values reset to all when metadata no longer contains the selection", () => {
  const options = buildProjectLifecyclePeriodFilterOptions([{ value: "early", label: "前期" }]);
  assert.equal(projectLifecyclePeriodFilterValue("early", options), "early");
  assert.equal(projectLifecyclePeriodFilterValue("late", options), PROJECT_TEMPLATE_LIFECYCLE_FILTERS.ALL);
  assert.equal(projectLifecyclePeriodFilterValue("", options), PROJECT_TEMPLATE_LIFECYCLE_FILTERS.ALL);
});




test("projects board exposes lifecycle and progress filters without node tags", () => {
  assert.match(projectsBoard, /filters = reactive\(\{[\s\S]*templateLifecycle: PROJECT_TEMPLATE_LIFECYCLE_FILTERS\.ALL/);
  assert.match(projectsBoard, /fetch: \(\) => listProjectCards\(\)/);
  assert.doesNotMatch(projectsBoard, /节点标签|filters\.tag|projectStageTags/);
  assert.match(projectsBoard, /label="项目周期" aria-label="项目周期筛选"/);
  assert.match(projectsBoard, /label="项目进度" aria-label="项目进度筛选"/);
  assert.doesNotMatch(projectsBoard, /watch\(\s*\(\) => filters\.status/);
  assert.doesNotMatch(projectsBoard, /listProjects\(requestedStatus/);
});

test("projects board renders only used project types while keeping all types selectable", () => {
  assert.match(
    projectsBoard,
    /const projectListTypes = computed\(\(\) => buildProjectListTypes\(projectTypeOptions\.value, state\.value\.projects\)\);/,
  );
  assert.match(
    projectsBoard,
    /projectTypeCounts = computed\(\(\) => Object\.fromEntries\(projectListTypes\.value\.map/,
  );
  assert.match(
    projectsBoard,
    /v-if="!initialLoading && projectListTypes\.length" class="pd-type-tabs" role="tablist" aria-label="项目类型"/,
  );
  assert.match(projectsBoard, /v-for="type in projectListTypes"/);
  assert.match(
    projectsBoard,
    /watch\(projectListTypes, \(types\) => \{\s*typeView\.value = resolveProjectListType\(typeView\.value, types\);\s*}\);/,
  );
  assert.match(
    projectsBoard,
    /<span>项目类型<\/span><ProductFilterSelect v-model="selectedProject\.type" :options="projectTypes"/,
  );
  assert.match(projectsBoard, /<ProjectCreateDialog[\s\S]*:initial-project-type="typeView"/);
});
