import { warehouseDecimal, warehouseScaled } from './warehouse-decimals.js';

function quantity(value) {
  if (value == null || value === '') return null;
  try { return warehouseScaled(value); } catch { return null; }
}

function display(value) {
  return warehouseDecimal(value).replace(/\.?0+$/, '');
}

function lineProgress(line, purchasesById) {
  const purchase = purchasesById.get(line.lineId || line.id);
  const facts = purchase?.warehouseFacts;
  // Qualified quantities and publication acknowledgements are not stock postings.
  const posted = quantity(facts?.postedQuantity);
  const returned = quantity(facts?.returnedPostedQuantity ?? '0');
  const net = posted == null || returned == null ? null : posted > returned ? posted - returned : 0n;
  const publication = purchase?.collaboration;
  const released = Boolean(publication?.released || purchase?.warehouseDocument
    || purchase?.server?.warehousePublication?.lineIds?.includes(line.lineId || line.id));
  const sync = released ? publication?.syncStatus || purchase?.server?.warehousePublication?.syncStatus : '';
  return {
    name: line.item || purchase?.name || line.itemCode || '物料',
    unit: purchase?.unit || line.unit || '',
    ordered: quantity(purchase?.quantity ?? line.quantity), net, released, sync,
    error: released ? publication?.syncError || purchase?.server?.warehousePublication?.syncError || '' : '',
  };
}

function status(lines) {
  if (lines.every(line => line.ordered > 0n && line.net != null && line.net >= line.ordered)) {
    return { label: '全部入库', tone: 'success' };
  }
  if (lines.some(line => line.net > 0n)) return { label: '部分入库', tone: 'info' };
  if (lines.some(line => line.net != null)) return { label: '未入库', tone: 'warning' };
  if (lines.some(line => line.sync === 'blocked')) return { label: '仓储同步失败', tone: 'danger' };
  if (lines.some(line => line.sync === 'pending')) return { label: '待仓储同步', tone: 'warning' };
  if (lines.some(line => line.released)) return { label: '待仓储回执', tone: 'warning' };
  return { label: '未下推仓库', tone: 'warning' };
}

function quantitySummary(lines) {
  const groups = new Map();
  for (const line of lines) {
    if (!groups.has(line.unit)) groups.set(line.unit, []);
    groups.get(line.unit).push(line);
  }
  return [...groups].map(([unit, rows]) => {
    const known = rows.filter(line => line.net != null);
    const net = known.reduce((sum, line) => sum + line.net, 0n);
    const posted = !known.length ? '—' : `${known.length < rows.length ? '≥' : ''}${display(net)}`;
    const ordered = rows.every(line => line.ordered != null)
      ? display(rows.reduce((sum, line) => sum + line.ordered, 0n)) : '—';
    return `${posted} / ${ordered}${unit ? ` ${unit}` : ''}`;
  });
}

/** Current contract lines only, preserving six decimals and separate units. */
export function contractInboundProgress(rows, purchasesById) {
  const unique = new Map(rows.map(line => [line.lineId || line.id, line]));
  const lines = [...unique.values()].map(line => lineProgress(line, purchasesById));
  if (!lines.length) return { label: '待仓储回执', tone: 'warning', quantities: [], title: '暂无可核对的采购明细。' };
  return {
    ...status(lines), quantities: quantitySummary(lines),
    title: ['按关联合同明细的实际入库扣除入库后实际退回统计；不同单位分别汇总。',
      ...lines.map(line => `${line.name}：${status([line]).label}，${quantitySummary([line])[0]}${line.error ? `；${line.error}` : ''}`),
      ...(lines.some(line => line.net == null) ? ['— 表示尚无实际入库回执，≥ 表示部分明细仍待回传。'] : []),
    ].join('\n'),
  };
}
