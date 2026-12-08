import { performance } from "node:perf_hooks";
import { gzipSync } from "node:zlib";
import { canvasTextTree } from "../src/textMindMap.js";
import { createTreeLayout } from "../src/treeLayout.js";

for (const count of [100, 1000, 5000]) {
  const nodes = [{ id: "root", parentId: "", text: "记录" },
    ...Array.from({ length: 10 }, (_, index) => ({ id: `group-${index}`, parentId: "root", text: `分组${index}` })),
    ...Array.from({ length: count }, (_, index) => ({ id: `node-${index}`, parentId: `group-${index % 10}`, text: `本次讨论记录第${index}项` }))];
  const document = { schemaVersion: 1, rootId: "root", nodes };
  const collapsed = new Set(Array.from({ length: 10 }, (_, index) => `group-${index}`));
  const timings = [];
  let layout;
  for (let run = 0; run < 7; run += 1) {
    const start = performance.now();
    layout = createTreeLayout(canvasTextTree(document, "benchmark"), collapsed);
    if (run > 1) timings.push(performance.now() - start);
  }
  const json = JSON.stringify(document);
  console.log(JSON.stringify({ nodes: nodes.length, visibleNodes: layout.nodes.length,
    jsonBytes: Buffer.byteLength(json), gzipBytes: gzipSync(json).length,
    medianProjectionAndLayoutMs: Number(timings.sort((a, b) => a - b)[2].toFixed(2)) }));
}
