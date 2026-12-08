import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import {
  buildSoftwareDefectDirectorySearch,
  parseSoftwareDefectDirectoryNavigation,
} from "./software-defect-navigation.js";
import { buildCustomSoftwareDefectSourceTree } from "./software-defect-product-tree.js";
import { groupSoftwareDefectsByProductSeries } from "./software-defect-series-lanes.js";

const directory = path.dirname(fileURLToPath(import.meta.url));
const source = (name) => fs.readFileSync(path.join(directory, name), "utf8");
const appSource = fs.readFileSync(path.join(directory, "..", "..", "App.vue"), "utf8");
const apiSource = fs.readFileSync(path.join(directory, "..", "..", "api", "dev-management.js"), "utf8");
const generalSettingsSource = fs.readFileSync(path.join(directory, "..", "GeneralSettingsBoard.vue"), "utf8");
const stackSource = source("WorkspacePageStack.vue");
const boardSource = source("SoftwareDefectsBoard.vue");
const customTreeWorkspaceSource = source("SoftwareDefectCustomTreesWorkspace.vue");
const projectsSource = source("ProjectsBoard.vue");

function treeFixture() {
  return {
    id: 7,
    name: "软件产品目录",
    nodes: [
      {
        id: 10, parentId: null, kind: "domain", name: "A 系列", sortOrder: 0,
        path: [{ id: 10, kind: "domain", name: "A 系列" }],
        active: true, effectiveActive: true,
      },
      {
        id: 11, parentId: 10, kind: "directory", name: "桌面端", sortOrder: 0,
        path: [
          { id: 10, kind: "domain", name: "A 系列" },
          { id: 11, kind: "directory", name: "桌面端" },
        ],
        active: true, effectiveActive: true,
      },
      {
        id: 12, parentId: 11, kind: "product", name: "桌面客户端", sortOrder: 0,
        abbreviation: "客户端", model: "V2", internalCode: "SW-12",
        path: [
          { id: 10, kind: "domain", name: "A 系列" },
          { id: 11, kind: "directory", name: "桌面端" },
          { id: 12, kind: "product", name: "桌面客户端" },
        ],
        active: true, effectiveActive: true,
      },
      {
        id: 20, parentId: null, kind: "domain", name: "B 系列", sortOrder: 1,
        path: [{ id: 20, kind: "domain", name: "B 系列" }],
        active: true, effectiveActive: true,
      },
    ],
  };
}

function defect(id, nodeId, productPath, values = {}) {
  return {
    id,
    title: `缺陷 ${id}`,
    productSource: "custom",
    customTreeId: 7,
    customScopeNodeId: nodeId,
    productPath,
    requirementType: "问题修复",
    ...values,
  };
}

test("software defect navigation is custom-tree-only and restores all five lane views", () => {
  for (const view of ["priority", "month", "stage", "type", "self-made"]) {
    const search = buildSoftwareDefectDirectorySearch(
      "source=archive&domain=hardware&productId=99",
      { view, treeId: 7, nodeId: 11 },
    );
    const params = new URLSearchParams(search);
    assert.equal(params.get("view"), view);
    assert.equal(params.get("source"), "custom");
    assert.equal(params.get("treeId"), "7");
    assert.equal(params.get("nodeId"), "11");
    assert.equal(params.has("domain"), false);
    assert.equal(params.has("productId"), false);
    assert.deepEqual(parseSoftwareDefectDirectoryNavigation(search), {
      view,
      source: "custom",
      treeId: 7,
      nodeId: 11,
      domain: "",
      categoryA: "",
      categoryB: "",
      productId: null,
      needsNormalization: false,
    });
  }
  const normalized = parseSoftwareDefectDirectoryNavigation("view=product&source=archive");
  assert.equal(normalized.source, "custom");
  assert.equal(normalized.needsNormalization, true);
});

test("software defect mind map and product-series lanes use only the selected custom tree", () => {
  const tree = treeFixture();
  const defects = [
    defect(1, 12, tree.nodes[2].path),
    defect(2, 10, tree.nodes[0].path, { requirementType: "产品优化" }),
    defect(3, 20, tree.nodes[3].path),
    defect(4, 12, tree.nodes[2].path, { customTreeId: 999 }),
    defect(5, 12, tree.nodes[2].path, { productSource: "archive" }),
  ];

  const sourceTree = buildCustomSoftwareDefectSourceTree(tree, defects);
  assert.equal(sourceTree.requirementCount, 3);
  assert.deepEqual(sourceTree.catalogChildren.map((item) => item.title), ["A 系列", "B 系列"]);
  assert.equal(sourceTree.catalogChildren[0].requirementCount, 2);
  assert.equal(sourceTree.catalogChildren[1].requirementCount, 1);

  const groups = groupSoftwareDefectsByProductSeries(tree, defects.slice(0, 3));
  assert.deepEqual(groups.map((group) => group.label), ["A 系列", "B 系列"]);
  assert.deepEqual(groups.map((group) => group.items.map((item) => item.id)), [[1, 2], [3]]);

  const searched = buildCustomSoftwareDefectSourceTree(tree, defects, { searchQuery: "缺陷 1" });
  assert.equal(searched.requirementCount, 1);
  const scoped = buildCustomSoftwareDefectSourceTree(tree, defects, { scopeNodeId: 11 });
  assert.equal(scoped.requirementCount, 1);
  assert.equal(scoped.catalogChildren[0].catalogChildren[0].title, "桌面端");
});

test("software defects keep their own workspace and reuse hardware details only for archive references", () => {
  assert.match(appSource, /const SOFTWARE_DEFECTS_PATH = "\/dev-management\/software-defects\/"/);
  assert.match(appSource, /id: "requirements",\s*label: "硬件需求",\s*path: REQUIREMENTS_PATH,\s*icon: Cpu/);
  assert.match(appSource, /id: "software-defects",\s*label: "软件需求",\s*path: SOFTWARE_DEFECTS_PATH,\s*icon: Code2/);
  assert.doesNotMatch(appSource, /icon: (?:ClipboardList|Bug)/);
  assert.match(stackSource, /"software-defects": \(\) => import\("@\/components\/product-development\/SoftwareDefectsBoard\.vue"\)/);
  assert.match(stackSource, /v-show="currentPage === 'software-defects'"[\s\S]*:is="pageComponents\['software-defects'\]"/);
  assert.match(stackSource, /page === "software-defects"[\s\S]*softwareDefectsBoardRef/);
  assert.match(boardSource, /<RequirementsBoard v-if="archiveDetailId"[^>]*detail-only/);
  assert.match(boardSource, /:detail-requirement-id="archiveDetailId"/);
  assert.doesNotMatch(boardSource, /import\s+RequirementMindMapCanvas|<RequirementMindMapCanvas/);
  assert.match(boardSource, /RequirementProductOwnershipPicker/);
  assert.match(boardSource, /source: selectedRequirement\.value\?\.productSource === "archive" \? "archive" : "custom"/);
  assert.match(boardSource, /domain: selectedRequirement\.value\?\.productDomain,[\s\S]*categoryA: selectedRequirement\.value\?\.productCategoryA,[\s\S]*productId: selectedRequirement\.value\?\.productArchiveId/);
  assert.match(boardSource, /选择软件自定义目录或已被软件产品关联的档案范围保留为软件需求/);
  assert.doesNotMatch(boardSource, /requirement\.change-product|RequirementChangeProductDialog/);
  assert.doesNotMatch(boardSource, /listProductCatalog|listProductCatalogNodes|refreshProductCatalog/);
  assert.match(boardSource, /SoftwareDefectCustomTreesWorkspace/);
  assert.match(boardSource, /SoftwareDefectProductDirectoryFilter/);
  assert.match(boardSource, /SoftwareDefectMindMapLoadingPlaceholder/);
  assert.match(boardSource, /选择软件需求分组策略/);
  assert.match(boardSource, /aria-label="搜索软件需求"/);
  assert.match(boardSource, /role="alert"/);
  assert.match(boardSource, /正在加载软件需求|没有匹配的软件需求/);
});

test("software defect background catalog refresh keeps the mounted mind map", () => {
  assert.match(
    boardSource,
    /activeView\.value === "product"\s*&& customTreeNavigationLoading\.value\s*&& !customTreeNavigationLoaded\.value/,
  );
  assert.match(
    boardSource,
    /activeView\.value === "self-made"\s*&& customTreeNavigationLoading\.value\s*&& !customTreeNavigationLoaded\.value/,
  );
  assert.match(customTreeWorkspaceSource, /const refreshingSelectedTree = Number\(selectedTree\.value\?\.id\) === normalizedId/);
  assert.match(customTreeWorkspaceSource, /v-if="error && !selectedTree"/);
  assert.match(customTreeWorkspaceSource, /v-else-if="!selectedTree"/);
  assert.doesNotMatch(customTreeWorkspaceSource, /v-else-if="loading \|\| !selectedTree"/);
  assert.match(customTreeWorkspaceSource, /v-if="loading && selectedTree"[\s\S]*正在更新自定义产品目录树/);
});

test("API, project details, and catalog settings keep defects separate from requirements", () => {
  assert.match(apiSource, /`\$\{API_ROOT\}\/software-defects`/);
  assert.match(apiSource, /uploadAttachment\(entityType, entityId/);
  assert.match(apiSource, /`\$\{API_ROOT\}\/projects\/\$\{id\}\/software-defects`/);
  assert.match(projectsSource, /<h3\b[^>]*>关联硬件需求<\/h3>[\s\S]*<h3\b[^>]*>关联软件需求<\/h3>/);
  assert.match(projectsSource, /projectSoftwareDefects\(selectedProject\)\.length/);
  assert.match(projectsSource, /:aria-label="softwareDefectPickerTitle"/);
  assert.match(projectsSource, /listSoftwareDefects\(\)/);
  assert.doesNotMatch(generalSettingsSource, /tree\.requirementCount|tree\.softwareDefectCount/);
  assert.match(generalSettingsSource, /未删除的需求、项目或版本线仍有引用时不能删除；仅有历史引用时保留历史归属/);
});
