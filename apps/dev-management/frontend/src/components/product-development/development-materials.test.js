import test from "node:test";
import assert from "node:assert/strict";
import {
  materialTabFromSearch,
  materialTabUrl,
} from "./material-navigation.js";

test("资料页签默认生产资料，开发资料仅接受明确值", () => {
  for (const search of [
    "",
    "?q=test",
    "?materialTab=invalid",
    "?materialTab=production",
  ])
    assert.equal(materialTabFromSearch(search), "production");
  assert.equal(
    materialTabFromSearch("?materialTab=development&product=42"),
    "development",
  );
});

test("页签地址保留兼容路径、其他查询参数及定位", () => {
  const current = "https://example.test/dev-management/versions/?q=abc#file-2";
  const development = materialTabUrl(current, "development");
  assert.equal(development.pathname, "/dev-management/versions/");
  assert.equal(development.searchParams.get("q"), "abc");
  assert.equal(development.hash, "#file-2");
  assert.equal(materialTabFromSearch(development.search), "development");
  assert.equal(materialTabUrl(development.href, "production").href, current);
});
