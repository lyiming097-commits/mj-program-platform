import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import {
  requirementCardProduct,
  requirementCardProductLabel,
} from "./requirement-card-content.js";
import { projectRequirementMatchesSearch } from "./project-requirement-links.js";

const projects = readFileSync(new URL("./ProjectsBoard.vue", import.meta.url), "utf8");
const card = readFileSync(new URL("./ProjectRequirementCardContent.vue", import.meta.url), "utf8");

function sourceBetween(source, start, end) {
  const startIndex = source.indexOf(start);
  const endIndex = source.indexOf(end, startIndex);
  return startIndex >= 0 && endIndex >= 0 ? source.slice(startIndex, endIndex + end.length) : "";
}

test("project requirement cards distinguish concrete products, directory scopes and missing ownership", () => {
  const catalog = [{
    productArchiveId: 17,
    name: "产品全称",
    abbr: "产品简称",
    model: "MODEL-17",
    isActive: true,
  }];
  const concrete = {
    productSource: "archive",
    productScopeLevel: "product",
    productArchiveId: 17,
    productIsActive: true,
  };
  const directory = {
    productScopeLevel: "categoryB",
    productPath: [{ name: "产品域" }, { name: "产品系列" }, { name: "产品分类" }],
  };
  const customProduct = {
    productSource: "custom",
    productScopeLevel: "customProduct",
    customScopeNodeId: 73,
    customProduct: { name: "自定义全称", abbr: "自定义简称", model: "CUSTOM-73" },
  };
  const historicalProduct = {
    productSource: "archive",
    productScopeLevel: "product",
    productArchiveId: 18,
    productIsActive: false,
    product: "历史产品全称",
  };

  assert.equal(requirementCardProduct(concrete, catalog), "产品简称 MODEL-17");
  assert.equal(requirementCardProductLabel(concrete, catalog), "关联产品");
  assert.equal(requirementCardProduct(directory), "产品域 / 产品系列 / 产品分类");
  assert.equal(requirementCardProductLabel(directory), "目录范围");
  assert.equal(requirementCardProduct(customProduct), "自定义简称 CUSTOM-73");
  assert.equal(requirementCardProductLabel(customProduct), "关联产品");
  assert.equal(requirementCardProduct(historicalProduct), "历史产品全称");
  assert.equal(requirementCardProductLabel(historicalProduct), "关联产品");
  assert.equal(requirementCardProduct({}), "未指定产品归属");
  assert.equal(requirementCardProductLabel({}), "产品归属");
});

test("project requirement search follows current archive product content and card metadata", () => {
  const catalog = [{
    productArchiveId: 17,
    productDomain: "当前产品域",
    categoryA: "当前二级分类",
    categoryB: "当前产品分类",
    name: "当前产品全称",
    abbr: "当前简称",
    model: "MODEL-17",
    brand: "迈杰",
    kingdeeCode: "KD-CURRENT-17",
    lifecycle: "在售",
    isActive: true,
  }];
  const requirement = {
    id: 71,
    requirementNo: "REQ-071",
    title: "升级控制终端",
    customer: "示例客户",
    priority: "P2",
    requirementType: "产品优化",
    owner: "张三",
    ownerUserId: "user-zhang",
    stage: "开发中",
    productSource: "archive",
    productScopeLevel: "product",
    productArchiveId: 17,
    productIsActive: true,
    product: "旧产品全称",
    productKingdeeCode: "KD-OLD-17",
    productPath: [
      { name: "产品域" },
      { name: "二级分类" },
      { name: "产品分类" },
      { name: "旧产品全称" },
    ],
  };

  for (const query of [
    "当前产品全称",
    "当前简称",
    "MODEL-17",
    "当前简称 MODEL-17",
    "迈杰",
    "KD-CURRENT-17",
    "旧产品全称",
    "KD-OLD-17",
    "P2 张三 开发中",
    "REQ-071 产品优化",
    "产品域 / 二级分类 / 产品分类",
    "正式承接 已选择关联",
  ]) {
    assert.equal(
      projectRequirementMatchesSearch(
        requirement,
        query,
        catalog,
        ["正式承接", "已选择关联"],
      ),
      true,
      `expected ${query} to match`,
    );
  }
  assert.equal(projectRequirementMatchesSearch(requirement, "P1 张三", catalog), false);
});

test("project requirement search covers custom product names, models and codes", () => {
  const requirement = {
    requirementNo: "REQ-CUSTOM",
    title: "自定义产品需求",
    productSource: "custom",
    productScopeLevel: "customProduct",
    customTreeId: 9,
    customScopeNodeId: 73,
    customProduct: {
      name: "自定义产品全称",
      abbreviation: "自定义简称",
      model: "CUSTOM-73",
      brand: "定制品牌",
      internalCode: "CUSTOM-CODE-73",
      lifecycle: "试产",
    },
    productPath: [
      { name: "自定义产品域" },
      { name: "行业目录" },
      { name: "自定义产品全称" },
    ],
  };

  for (const query of [
    "自定义产品全称",
    "自定义简称 CUSTOM-73",
    "定制品牌",
    "CUSTOM-CODE-73",
    "自定义产品域 / 行业目录 / 自定义产品全称",
    "自定义产品树",
  ]) {
    assert.equal(
      projectRequirementMatchesSearch(requirement, query),
      true,
      `expected ${query} to match`,
    );
  }
});

test("linked and selectable project requirements share the redesigned card content", () => {
  const linkedSection = sourceBetween(projects, "<template v-if=\"attributeSection.id === 'hardware'\">", "暂无关联硬件需求</div>");
  const pickerSection = sourceBetween(projects, ':aria-label="requirementPickerTitle"', "</DevManagementLayerTransition>");

  assert.match(projects, /import ProjectRequirementCardContent/);
  assert.match(linkedSection, /<ProjectRequirementCardContent/);
  assert.match(linkedSection, /:relation-labels="requirementRelationLabels\(requirement\)"/);
  assert.match(linkedSection, /:show-description="true"/);
  assert.match(linkedSection, /:compact="true"/);
  assert.match(pickerSection, /<ProjectRequirementCardContent/);
  assert.match(pickerSection, /:state-label="requirementPickerState\(requirement\)\.label"/);
  assert.doesNotMatch(pickerSection, /show-description/);
  assert.doesNotMatch(pickerSection, /:compact=/);
  assert.match(projects, /历史关联，可取消；取消后不能重新添加/);
  assert.match(projects, /\.pd-requirement-option \{[^}]*border-left: 4px solid var\(--pd-requirement-accent\)/);
  assert.doesNotMatch(linkedSection, /requirement\.requirementNo|requirement\.customer|productSourceLabel\(requirement\)/);
  assert.doesNotMatch(pickerSection, /requirement\.requirementNo|requirement\.customer|productSourceLabel\(requirement\)/);
});

test("project requirement picker delegates visible card searches to the shared matcher", () => {
  assert.match(projects, /projectRequirementMatchesSearch\(\s*item,\s*requirementSearch\.value,\s*catalogProducts\.value,/);
  assert.match(projects, /placeholder="搜索标题、编号、负责人、阶段或产品"/);
});

test("project requirement card exposes the requested fields and badge dimensions", () => {
  for (const text of [
    "未命名硬件需求",
    "未指定优先级",
    "硬件需求类型",
    "未指定类型",
    "负责人",
    "未指定负责人",
    "未指定阶段",
    "详情",
    "暂无详情",
  ]) assert.match(card, new RegExp(text));

  assert.match(card, /requirementCardProductLabel/);
  assert.match(card, /requirementCardDescription\(props\.requirement\)/);
  assert.match(card, /showDescription: \{ type: Boolean, default: false \}/);
  assert.match(card, /compact: \{ type: Boolean, default: false \}/);
  assert.match(card, /v-if="showDescription" class="pd-project-requirement-card-description"/);
  assert.match(card, /white-space: pre-wrap/);
  assert.doesNotMatch(card, /v-html/);
  assert.match(card, /requirementStageToneClass\(stage\)/);
  assert.match(card, /\.pd-project-requirement-priority\s*\{[\s\S]*?width:\s*30px;[\s\S]*?height:\s*22px;[\s\S]*?border-radius:\s*4px;/);
  assert.doesNotMatch(card, /requirementNo|customer|未指定客户|productSourceLabel/);
});
