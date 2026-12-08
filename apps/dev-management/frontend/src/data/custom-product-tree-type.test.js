import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import {
  CUSTOM_PRODUCT_TREE_TYPE_HARDWARE,
  CUSTOM_PRODUCT_TREE_TYPE_SOFTWARE,
  customProductTreeMatchesType,
  customProductTreeTypeLabel,
  normalizeCustomProductTreeType,
} from "./custom-product-tree-type.js";

const dataDirectory = path.dirname(fileURLToPath(import.meta.url));
const sourceRoot = path.join(dataDirectory, "..");
const readSource = (...parts) => fs.readFileSync(path.join(sourceRoot, ...parts), "utf8");
const apiSource = readSource("api", "dev-management.js");
const dialogSource = readSource("components", "product-development", "CustomProductTreeDialog.vue");
const settingsSource = readSource("components", "GeneralSettingsBoard.vue");
const requirementsSource = readSource("components", "product-development", "RequirementsBoard.vue");
const softwareSource = readSource("components", "product-development", "SoftwareDefectsBoard.vue");
const appSource = readSource("App.vue");
const workspaceSource = readSource("components", "product-development", "WorkspacePageStack.vue");

test("custom product tree types normalize old responses without conflating software", () => {
  assert.equal(normalizeCustomProductTreeType(), CUSTOM_PRODUCT_TREE_TYPE_HARDWARE);
  assert.equal(normalizeCustomProductTreeType("software"), CUSTOM_PRODUCT_TREE_TYPE_SOFTWARE);
  assert.equal(normalizeCustomProductTreeType("firmware"), CUSTOM_PRODUCT_TREE_TYPE_HARDWARE);
  assert.equal(customProductTreeTypeLabel("hardware"), "硬件");
  assert.equal(customProductTreeTypeLabel("software"), "软件");
  assert.equal(customProductTreeMatchesType(null, CUSTOM_PRODUCT_TREE_TYPE_HARDWARE), false);
  assert.equal(customProductTreeMatchesType({}, CUSTOM_PRODUCT_TREE_TYPE_HARDWARE), true);
  assert.equal(customProductTreeMatchesType({}, CUSTOM_PRODUCT_TREE_TYPE_SOFTWARE), false);
  assert.match(apiSource, /productType: normalizeCustomProductTreeType\(item\.productType\)/);
});

test("general settings requires a type and confirms every persisted type switch", () => {
  assert.match(settingsSource, /allow-product-type-edit/);
  assert.match(settingsSource, /<th scope="col">类型<\/th>/);
  assert.match(settingsSource, /data-label="类型"[\s\S]*>硬件<\/span>/);
  assert.match(settingsSource, /customProductTreeTypeLabel\(tree\.productType\)/);
  assert.match(dialogSource, /productType: props\.tree\?\.productType \|\| ""/);
  assert.match(dialogSource, /name="customProductTreeProductType"/);
  assert.match(dialogSource, /type="radio"[\s\S]*CUSTOM_PRODUCT_TREE_TYPE_HARDWARE/);
  assert.match(dialogSource, /type="radio"[\s\S]*CUSTOM_PRODUCT_TREE_TYPE_SOFTWARE/);
  assert.match(dialogSource, /productTypeChanged\.value[\s\S]*typeChangeConfirmOpen\.value = true/);
  assert.match(dialogSource, /title="切换产品目录树适用类型？"/);
  assert.match(dialogSource, /cancel-text="继续编辑"/);
  assert.match(dialogSource, /confirm-text="确认切换并保存"/);
  assert.match(dialogSource, /:error-message="error"/);
  assert.match(dialogSource, /:busy="saving"/);
});

test("hardware and software pages isolate navigation, creation, and wrong-type restoration", () => {
  assert.match(requirementsSource, /productType: CUSTOM_PRODUCT_TREE_TYPE_HARDWARE/);
  assert.match(softwareSource, /productType: CUSTOM_PRODUCT_TREE_TYPE_SOFTWARE/);
  assert.match(requirementsSource, /customProductTreeMatchesType\(historicalTree, CUSTOM_PRODUCT_TREE_TYPE_HARDWARE\)/);
  assert.match(softwareSource, /customProductTreeMatchesType\(historicalTree, CUSTOM_PRODUCT_TREE_TYPE_SOFTWARE\)/);


  assert.match(requirementsSource, /createdCustomTree[\s\S]*CUSTOM_PRODUCT_TREE_TYPE_HARDWARE/);
  assert.match(softwareSource, /createdCustomTree[\s\S]*CUSTOM_PRODUCT_TREE_TYPE_SOFTWARE/);
  assert.match(requirementsSource, /if \(!customProductTreeMatchesType\(tree, CUSTOM_PRODUCT_TREE_TYPE_HARDWARE\)\)[\s\S]*customTreeOptions\.value = customTreeOptions\.value[\s\S]*\.filter/);
  assert.match(softwareSource, /if \(!customProductTreeMatchesType\(tree, CUSTOM_PRODUCT_TREE_TYPE_SOFTWARE\)\)[\s\S]*customTreeOptions\.value = customTreeOptions\.value[\s\S]*\.filter/);
  assert.match(requirementsSource, /已不再用于硬件需求，请重新选择/);

});

test("settings node management opens the matching requirement page", () => {
  assert.match(settingsSource, /emit\("open-custom-tree", tree\)/);
  assert.match(appSource, /const softwareTree = tree\?\.productType === "software"/);
  assert.match(appSource, /const targetPath = softwareTree \? SOFTWARE_DEFECTS_PATH : REQUIREMENTS_PATH/);
  assert.match(appSource, /openSoftwareCustomProductTree/);
  assert.match(workspaceSource, /openSoftwareCustomProductTree: \(treeId\) => callPageEditor\("software-defects", "openCustomProductTree", treeId\)/);
});
