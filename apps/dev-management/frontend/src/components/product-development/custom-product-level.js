function text(value) {
  return String(value ?? "").trim();
}

const DIRECTORY_LEVEL_NAMES = [
  "",
  "一级目录",
  "二级目录",
  "三级目录",
  "四级目录",
  "五级目录",
  "六级目录",
  "七级目录",
  "八级目录",
  "九级目录",
  "十级目录",
];

function pathDirectoryDepth(node, path) {
  if (!Array.isArray(path) || !path.length) return null;
  const nodeId = Number(node?.id);
  let directoryDepth = 0;
  for (const entry of path) {
    if (entry?.kind === "directory") directoryDepth += 1;
    if (Number.isInteger(nodeId) && nodeId > 0 && Number(entry?.id) === nodeId) {
      return directoryDepth || null;
    }
    if (entry === node) return directoryDepth || null;
  }
  return node?.kind === "directory" ? directoryDepth || null : null;
}

export function customDirectoryDepth(node = {}, path = node?.path) {
  const depth = Number(node?.depth);
  if (Number.isInteger(depth) && depth > 0) return depth;
  return pathDirectoryDepth(node, path);
}

export function customDirectoryLevelLabel(node = {}, path = node?.path) {
  const depth = customDirectoryDepth(node, path);
  if (!depth) return "目录";
  return DIRECTORY_LEVEL_NAMES[depth] || `第 ${depth} 级目录`;
}

export function customProductNodeStructuralLabel(node = {}, path = node?.path) {
  if (node?.kind === "domain") return "产品域";
  if (node?.kind === "product") return "产品";
  if (node?.kind === "directory") return customDirectoryLevelLabel(node, path);
  return "目录";
}

export function customProductNodeLevelLabel(node = {}, path = node?.path) {
  const structuralLabel = customProductNodeStructuralLabel(node, path);
  if (node?.kind !== "directory") return structuralLabel;
  const levelLabel = text(node?.levelLabel);
  if (!levelLabel || levelLabel === structuralLabel) return structuralLabel;
  if (levelLabel.endsWith(` · ${structuralLabel}`)) return levelLabel;
  return `${levelLabel} · ${structuralLabel}`;
}

export function customProductNodeOptionLabel(node = {}, path = node?.path) {
  const name = text(node?.name) || "未命名节点";
  return `${name} · ${customProductNodeLevelLabel(node, path)}`;
}
