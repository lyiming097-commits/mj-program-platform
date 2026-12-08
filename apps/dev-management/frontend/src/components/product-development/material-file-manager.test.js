import test from "node:test";
import assert from "node:assert/strict";
import {
  readMaterialLocation,
  materialLocationUrl,
  materialDescendants,
  legacyMaterialEntries,
  collectDirectoryHandle,
  collectInputFiles,
  materialTypeError,
} from "./material-file-manager.js";
test("资料目录 URL 按产品隔离，保留兼容路径、页签及其他参数", () => {
  const href =
    "https://example.test/dev-management/versions/?materialTab=development&x=1#item";
  const state = { folderId: 123, search: "图纸", sort: "size-desc" };
  const url = materialLocationUrl(href, "custom:5", state);
  assert.deepEqual(readMaterialLocation(url, "custom:5"), state);
  assert.deepEqual(readMaterialLocation(url, "archive:5"), {
    folderId: null,
    search: "",
    sort: "name-asc",
  });
  assert.equal(url.pathname, "/dev-management/versions/");
  assert.equal(url.hash, "#item");
  assert.equal(url.searchParams.get("x"), "1");
});
test("目录搜索包括子目录并能回溯所在路径，空目录仍显示", () => {
  const data = {
    folders: [
      { id: 1, name: "A", parentFolderId: null, files: [] },
      {
        id: 2,
        name: "B",
        parentFolderId: 1,
        files: [{ id: 3, originalName: "file.txt" }],
      },
      { id: 4, name: "C", parentFolderId: null, files: [] },
    ],
  };
  assert.deepEqual([...materialDescendants(data.folders, 1)], [1, 2]);
  const search = legacyMaterialEntries(data, {
    folderId: 1,
    search: "file",
    sort: "name-asc",
  });
  assert.equal(search.entries.length, 1);
  assert.deepEqual(search.entries[0].path, ["A", "B"]);
  assert.deepEqual(
    legacyMaterialEntries(data, {
      folderId: null,
      search: "",
      sort: "name-asc",
    }).entries.map((e) => e.name),
    ["A", "C"],
  );
});
test("目录句柄读取保留空目录和原始层级，文件选择回退生成目录路径", async () => {
  const file = { name: "readme.txt", type: "text/plain" };
  const root = {
    name: "资料",
    kind: "directory",
    async *values() {
      yield { kind: "directory", name: "空目录", async *values() {} };
      yield { kind: "file", name: file.name, getFile: async () => file };
    },
  };
  const manifest = await collectDirectoryHandle(root);
  assert.deepEqual(manifest.paths, ["资料", "资料/空目录"]);
  assert.equal(manifest.files[0].path, "资料/readme.txt");
  const fallback = collectInputFiles([
    { ...file, webkitRelativePath: "目录/子目录/readme.txt" },
  ]);
  assert.deepEqual(fallback.paths, ["目录", "目录/子目录"]);
});
test("文件类型校验遵循已有附件选择范围", () => {
  for (const name of ["x.pdf", "x.docx", "x.xlsx", "x.txt", "x.zip"])
    assert.equal(materialTypeError({ name }), "");
  assert.ok(
    materialTypeError({ name: "run.exe", type: "application/octet-stream" }),
  );
});
