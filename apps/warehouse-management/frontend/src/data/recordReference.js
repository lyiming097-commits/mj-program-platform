const DETAIL_KINDS = new Set(["inbound", "outbound", "stock", "count", "transfer", "purchaseReturn"]);

// A link needs identity only; the child detail owns loading the record.
export function recordReference(value) {
  const id = value?.record?.id;
  if (!DETAIL_KINDS.has(value?.kind) || !["string", "number"].includes(typeof id) || (typeof id === "number" && !Number.isFinite(id)) || !String(id).trim()) {
    throw new Error("关联单据引用无效，无法打开详情；请重新加载原单据");
  }
  return { kind: value.kind, record: { id: String(id).trim() } };
}
