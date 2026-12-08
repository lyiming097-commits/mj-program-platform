import assert from "node:assert/strict";
import test from "node:test";

import {
  PARAMETER_SIMILARITY_THRESHOLD,
  compareParameterItems,
  diffParameterText,
  normalizeParameterText,
  parameterItems,
  parameterTextSimilarity,
  splitParameterText,
} from "./competitorParameters.js";
import { competitorUpdatePayload } from "./competitorPayload.js";

test("keeps quantities and unit slashes inside numbered parameters", () => {
  const text = [
    "1、标配 19 寸国标机架；",
    "2、预留不少于 1 个 86 盒安装位置；",
    "3、升降速度35mm/s，密度720kg/立方米，符合QB/T 2454-2013。",
  ].join("\n");

  assert.deepEqual(splitParameterText(text), [
    "标配 19 寸国标机架",
    "预留不少于 1 个 86 盒安装位置",
    "升降速度35mm/s，密度720kg/立方米，符合QB/T 2454-2013。",
  ]);
});

test("treats every physical line as a parameter and preserves list markers", () => {
  const text = "一、结构\n1.桌面强\n度符合要求；\n▲2、升降速\n度35mm/s；\n二、音箱";
  assert.deepEqual(
    splitParameterText(text),
    ["一、结构", "桌面强", "度符合要求", "▲升降速", "度35mm/s", "二、音箱"],
  );
});

test("never splits parameters on slashes", () => {
  assert.deepEqual(
    splitParameterText("椅背：炭灰/灰/红 / 椅轮：60/25 / 协议：TCP/IP"),
    ["椅背：炭灰/灰/红 / 椅轮：60/25 / 协议：TCP/IP"],
  );
  assert.deepEqual(splitParameterText("保留结尾斜杠/"), ["保留结尾斜杠/"]);
});

test("splits numeric prefixes without treating decimals as list markers", () => {
  assert.deepEqual(
    splitParameterText("参数如下：1.额定功率：1.35W 2.无线频段：2.4GHz\n3.日期：2024-09-01"),
    ["额定功率：1.35W", "无线频段：2.4GHz", "日期：2024-09-01"],
  );
  assert.deepEqual(splitParameterText("15英寸\n1.35W"), ["15英寸", "1.35W"]);
});

test("splits explicit parameter labels without treating slashes as delimiters", () => {
  assert.deepEqual(
    splitParameterText("参数 1：1.规格：2400mm×1200mm / 参数2：2.接口：TCP/IP / 参数 3：3.速度：60/25mm/s"),
    ["规格：2400mm×1200mm", "接口：TCP/IP", "速度：60/25mm/s"],
  );
  assert.deepEqual(
    splitParameterText("基础参数 1：保持为正文 / 参数补充说明"),
    ["基础参数 1：保持为正文 / 参数补充说明"],
  );
});

test("serializes structured rows with unambiguous newlines", () => {
  assert.equal(
    normalizeParameterText([{ text: "参数一" }, { text: "参数二" }]),
    "参数一\n参数二",
  );
});

test("keeps manually edited structured rows intact", () => {
  const rows = ["功率：30W / 备用接口", "协议：QB/T 2454"];
  assert.deepEqual(parameterItems(rows), rows);

  const payload = competitorUpdatePayload({ competitorParameterText: rows });
  assert.deepEqual(payload.parameters, rows);
  assert.equal("competitorParameterText" in payload, false);
});

test("matches identical parameters even when their order changes", () => {
  const rows = compareParameterItems(
    "1. 尺寸：1200mm\n2. 颜色：蓝色\n3. 接口：TCP/IP",
    [{ text: "接口：TCP/IP" }, { text: "尺寸：1200mm" }, { text: "颜色：蓝色" }],
  );
  assert.deepEqual(rows.map((row) => row.status), ["same", "same", "same"]);
  assert.deepEqual(rows.map((row) => row.existingIndex), [2, 3, 1]);
});

test("treats punctuation-only parameter differences as equal", () => {
  const rows = compareParameterItems(
    ["椅背：PP镂空透气椅背（炭灰/灰/红）"],
    ["椅背: PP镂空透气椅背(炭灰，灰，红)。"],
  );
  assert.equal(rows.length, 1);
  assert.equal(rows[0].status, "same");
});

test("pairs highly similar parameters and marks only changed content", () => {
  const incoming = "显示器支架与桌体一体化设计，可安装不少于9台显示器。";
  const existing = "显示器支架与桌体一体化设计，可安装不少于6台显示器。";
  assert.ok(parameterTextSimilarity(incoming, existing) > PARAMETER_SIMILARITY_THRESHOLD);

  const [row] = compareParameterItems([incoming], [existing]);
  assert.equal(row.status, "different");
  assert.equal(
    row.incomingSegments.filter((segment) => segment.changed).map((segment) => segment.text).join(""),
    "9",
  );
  assert.equal(
    row.existingSegments.filter((segment) => segment.changed).map((segment) => segment.text).join(""),
    "6",
  );
});

test("keeps low-similarity parameters as independent extra and missing items", () => {
  const [row] = compareParameterItems(["输入电压：220V"], ["安装方式：壁挂"]);
  assert.equal(row.status, "unmatched");
  assert.equal(row.incomingStatus, "extra");
  assert.equal(row.existingStatus, "missing");
});

test("diffs changed characters without replacing the whole parameter", () => {
  const result = diffParameterText("支持 9 路输入", "支持 6 路输入");
  assert.equal(
    result.left.filter((segment) => segment.changed).map((segment) => segment.text).join(""),
    "9",
  );
  assert.equal(
    result.right.filter((segment) => segment.changed).map((segment) => segment.text).join(""),
    "6",
  );
});
