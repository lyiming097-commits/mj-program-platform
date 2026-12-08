function editKind(comment) {
  if (comment.action === "edit_item" || comment.type === "修改费用") return "item";
  if (comment.action === "edit_basic" || ["修改基本信息", "修改报销基本信息"].includes(comment.type)) return "basic";
  return "";
}

function itemNumber(comment) {
  return comment.text?.match(/第\s*(\d+)\s*条费用/)?.[1];
}

// Group presentation only. Every original event and its before/after values
// remain available, including edits interleaved with somebody else's changes.
export function groupExpenseComments(comments = []) {
  const rows = [], people = new Map();
  comments.forEach((comment, index) => {
    const kind = editKind(comment);
    if (!kind) {
      rows.push({ ...comment, displayKey: `record-${comment.id ?? index}`, order: index });
      return;
    }
    const actorId = comment.changes?.actorId;
    const authorId = comment.authorId || (actorId && (!comment.changes.actorName || comment.changes.actorName === comment.author) ? actorId : comment.author);
    const identity = [authorId || `unknown-${index}`, actorId || authorId || `unknown-${index}`];
    const key = JSON.stringify([comment.nodeId || comment.role, comment.submissionRound ?? 1, ...identity]);
    let group = people.get(key);
    if (!group) {
      group = { ...comment, displayKey: `person-${key}`, changeEntries: [], itemKeys: new Set(), hasBasic: false, hasItems: false, unknownItem: false };
      people.set(key, group);
      rows.push(group);
    }
    const number = itemNumber(comment);
    const itemKey = comment.changes?.stableId || comment.changes?.itemId || (number ? `number-${number}` : "");
    if (kind === "item") {
      group.hasItems = true;
      if (itemKey) group.itemKeys.add(String(itemKey));
      else group.unknownItem = true;
    } else group.hasBasic = true;
    group.changeEntries.push({ key: `change-${comment.id ?? index}`, time: comment.time,
      label: kind === "basic" ? "报销基础信息" : number ? `第 ${number} 条费用` : "费用明细",
      text: comment.text, changes: comment.changes });
    group.time = comment.time;
    group.author = comment.author;
    group.order = index;
    group.type = group.hasItems ? group.hasBasic ? "修改报销" : "修改费用" : "修改基本信息";
    const itemSummary = group.unknownItem ? "已修改费用明细" : `累计修改 ${group.itemKeys.size} 条费用`;
    group.text = group.hasItems ? itemSummary + (group.hasBasic ? "及报销基础信息" : "") : "已修改报销基础信息";
  });
  return rows.sort((a, b) => a.order - b.order).map(({ order, itemKeys, hasBasic, hasItems, unknownItem, ...comment }) => comment);
}
