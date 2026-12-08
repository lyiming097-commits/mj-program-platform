import { HANDLING, canPurchase, today } from "../constants.js";
import { materialRows } from "../selectors.js";
import { requireValue, receipt, log, taskFor } from "../command-helpers.js";

export function splitBom(state, payload) {
  const task = taskFor(state, payload.taskId);
  requireValue(
    canPurchase(state.context.role),
    "当前角色不能进行 BOM 分流。",
  );
  requireValue(task.receivedAt, "接收任务后才能制作拆料单据。");
  for (const [key, value] of Object.entries(payload.actions || {}))
    requireValue(HANDLING.includes(value), `无效的处理方式：${key}`);
  const previousDocuments = structuredClone(task.documents);
  const validKeys = new Set(materialRows(state, task.id).map(r=>r.id));
  requireValue(Object.keys(payload.actions||{}).every(key=>validKeys.has(key)), "拆料明细已变化，请重新打开。");
  task.splitActions = { ...task.splitActions, ...payload.actions };
  const rows = materialRows(state, task.id).filter((row) => row.shortage > 0);
  const mapping = {
    制作采购合同: "purchase",
    下发生产任务单: "production",
    制作委外合同: "outsource",
  };
  for (const type of ["purchase", "production", "outsource"]) {
    const lines = rows
      .filter((row) => mapping[row.handling] === type)
      .map((row) => ({
        id: row.id,
        code: row.code,
        name: row.name,
        model: row.model,
        quantity: row.shortage,
        unit: row.unit,
        productId: row.product.id,
      }));
    if (!lines.length) continue;
    let doc = task.documents.find((d) => d.type === type);
    if (!doc) {
      doc = {
        id: receipt(
          state,
          type === "production"
            ? "MJ-SC"
            : type === "outsource"
              ? "MJ-WW"
              : "MJ-HT",
        ),
        type,
        status: "草稿待确认",
        createdAt: today(),
      };
      task.documents.push(doc);
    }
    doc.lines = lines;
  }
  // Remove obsolete drafts after the handling changes, keeping one document per type.
  task.documents = task.documents.filter((d) =>
    rows.some((row) => mapping[row.handling] === d.type),
  );
  for (const previous of previousDocuments) {
    const committed = !['草稿待确认','草稿','关联采购草稿'].includes(previous.status) || state.purchases.some(p=>p.taskId===task.id && p.documentId===previous.id && !['draft','returned'].includes(p.status));
    const current = task.documents.find(d=>d.id===previous.id);
    const signature = lines => JSON.stringify(lines?.map(l => [l.id,l.code,l.name,l.model,l.quantity,l.unit,l.productId]));
    requireValue(!committed || signature(previous.lines)===signature(current?.lines), "已提交采购审批或下单的单据不能重新分流覆盖。");
    if (committed) Object.assign(current, previous);
  }
  log(
    task,
    state,
    `确认 BOM 分流，生成或更新 ${task.documents.length} 类单据草稿。`,
  );
  return { taskId: task.id };
}
