import assert from "node:assert/strict";
import test from "node:test";

import {
  customDirectoryDepth,
  customDirectoryLevelLabel,
  customProductNodeLevelLabel,
  customProductNodeOptionLabel,
  customProductNodeStructuralLabel,
} from "./custom-product-level.js";

test("custom product nodes expose stable structural labels", () => {
  assert.equal(customProductNodeStructuralLabel({ kind: "domain", depth: 0 }), "产品域");
  assert.equal(customProductNodeStructuralLabel({ kind: "product", depth: 4 }), "产品");
  assert.equal(customDirectoryLevelLabel({ kind: "directory", depth: 1 }), "一级目录");
  assert.equal(customDirectoryLevelLabel({ kind: "directory", depth: 10 }), "十级目录");
  assert.equal(customDirectoryLevelLabel({ kind: "directory", depth: 11 }), "第 11 级目录");
});

test("custom directory labels combine custom meaning with physical depth without duplicates", () => {
  assert.equal(
    customProductNodeLevelLabel({ kind: "directory", depth: 1, levelLabel: "产品系列" }),
    "产品系列 · 一级目录",
  );
  assert.equal(
    customProductNodeLevelLabel({ kind: "directory", depth: 2, levelLabel: "二级目录" }),
    "二级目录",
  );
  assert.equal(
    customProductNodeLevelLabel({ kind: "directory", depth: 1, levelLabel: "产品系列 · 一级目录" }),
    "产品系列 · 一级目录",
  );
  assert.equal(
    customProductNodeOptionLabel({ kind: "directory", name: "讲台", depth: 1, levelLabel: "产品系列" }),
    "讲台 · 产品系列 · 一级目录",
  );
});

test("missing directory depth is inferred from the full custom path", () => {
  const path = [
    { id: 1, kind: "domain", name: "教学终端" },
    { id: 2, kind: "directory", name: "讲台" },
    { id: 3, kind: "directory", name: "尊贵款" },
  ];
  assert.equal(customDirectoryDepth(path[1], path), 1);
  assert.equal(customDirectoryDepth(path[2], path), 2);
  assert.equal(customProductNodeLevelLabel({ ...path[2], levelLabel: "产品分组" }, path), "产品分组 · 二级目录");
});
