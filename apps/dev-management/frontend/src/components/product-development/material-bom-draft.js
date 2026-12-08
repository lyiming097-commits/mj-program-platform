export const STANDARD_BOM_API = "/api/material-management/standard-bom/";
export const STANDARD_BOM_MAX_NODES = 1000;

export function indexBomTree(roots) {
  const index = new Map();
  function visit(siblings, parent = null) {
    siblings.forEach((node, position) => {
      const id = String(node.id);
      index.set(id, { node, parent, siblings, position });
      if (node.children?.length) visit(node.children, id);
    });
  }
  visit(roots);
  return index;
}

export function copyBomTree(nodes) {
  return nodes.map(node => ({ ...node, children: copyBomTree(node.children || []) }));
}

export function bomDraftSnapshot(index) {
  return JSON.stringify([...index].map(([id, { node, parent }]) => [id, parent, String(node.quantity).trim()]));
}

export function bomQuantityError(value) {
  const quantity = String(value ?? "").trim();
  if (!/^(?:\d+(?:\.\d*)?|\.\d+)$/.test(quantity) || !/[1-9]/.test(quantity)) return "数量须大于 0";
  if ((quantity.split(".")[1]?.length || 0) > 6) return "最多 6 位小数";
  if (Number(quantity) > 9999999999) return "数量超出上限";
  return "";
}

export function bomDraftTotals(index, quantityErrors) {
  const totals = new Map();
  const unit = { digits: 1n, decimalPlaces: 0 };
  // The index visits each parent first. Integer multiplication preserves small decimal quantities.
  for (const [id, { node, parent }] of index) {
    const multiplier = parent === null ? unit : totals.get(parent);
    if (!multiplier || quantityErrors.has(id)) continue;
    const [whole, fraction = ""] = String(node.quantity).trim().split(".");
    totals.set(id, {
      digits: multiplier.digits * BigInt(whole + fraction),
      decimalPlaces: multiplier.decimalPlaces + fraction.length,
    });
  }
  return totals;
}

export function bomTotalText(total) {
  if (!total) return "-";
  const { digits, decimalPlaces } = total;
  const value = digits.toString().padStart(decimalPlaces + 1, "0");
  if (!decimalPlaces) return value;
  return `${value.slice(0, -decimalPlaces)}.${value.slice(-decimalPlaces)}`.replace(/\.?0+$/, "");
}

export function isRetiredBomMaterial(material) {
  return material.deleted === true || material.materialStatus === "废弃";
}

export function newBomNode(material, id) {
  const nodeType = material.materialCategory === "组件" ? "component"
    : material.materialCategory === "原材料" ? "material"
    : material.supplyType === "外购" ? "purchased" : "part";
  return {
    ...material,
    id,
    materialId: Number(material.id),
    materialRevision: material.revision,
    nodeType,
    quantity: "1",
    remark: "",
    sourceFields: {},
    children: [],
  };
}

export function serializeBomNodes(index) {
  return [...index].map(([clientId, { node, parent, position }]) => {
    const quantity = String(node.quantity).trim();
    const sourceFields = { ...node.sourceFields };
    // Follow the material editor's import-field convention and let the service recalculate saved totals.
    if (Object.keys(sourceFields).length) {
      sourceFields["基本数量"] = quantity;
      delete sourceFields["本级数量"];
      delete sourceFields["累计数量"];
      delete sourceFields["合计数量"];
    }
    return {
      clientId,
      parentClientId: parent || "",
      materialId: node.materialId,
      materialRevision: node.materialRevision,
      nodeType: node.nodeType || "part",
      quantity,
      sortOrder: position + 1,
      remark: node.remark || "",
      sourceFields,
    };
  });
}
