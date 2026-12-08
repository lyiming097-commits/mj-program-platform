import { referencePriceText } from './material-suppliers.js';

export function commonPrePurchaseSuppliers(rows, coverage, choices = new Map()) {
  if (!rows.length) return [];
  let ids = null;
  for (const row of rows) {
    const choice = choices.get(row.id);
    const candidates = (coverage.get(row.id)?.candidates || [])
      .filter(candidate => !choice || candidate.supplierProfileId === choice);
    const current = new Set(candidates.map(candidate => candidate.supplierProfileId));
    ids = ids === null ? current : new Set([...ids].filter(id => current.has(id)));
  }
  return (coverage.get(rows[0].id)?.candidates || []).filter(candidate => ids.has(candidate.supplierProfileId));
}

export function prePurchaseSupplierTable(materials, coverage, columns) {
  const rows = [], rowSpans = {}, rowClasses = {};
  const merged = columns.filter(column => !['supplier', 'referencePrice'].includes(column.key));
  materials.forEach((source, group) => {
    const candidates = coverage.get(source.id)?.candidates || [];
    (candidates.length ? candidates : [null]).forEach((candidate, index, children) => {
      const id = `${source.id}/${candidate?.supplierProfileId || 'empty'}`;
      rows.push({ ...source, id, source, candidate });
      rowSpans[id] = Object.fromEntries(merged.map(column => [column.key, index === 0 ? children.length : 0]));
      rowClasses[id] = group % 2 ? 'pm-prepurchase-group-alt' : 'pm-prepurchase-group';
    });
  });
  return { rows, rowSpans, rowClasses };
}

export function prePurchaseReferencePrice(candidate) {
  return candidate?.unitPrice != null && candidate.unitPrice !== ''
    ? referencePriceText({ referencePrice: candidate.unitPrice }) : '—';
}

export function prePurchaseReferencePriceDescription(candidate) {
  if (!candidate || candidate.unitPrice == null || candidate.unitPrice === '') return '暂无可用参考价格';
  const source = candidate.priceSource === 'ledger_history' ? '当前账套历史采购价' : '供应商物料含税参考价';
  return `${source}${candidate.referencePriceDate ? ` · ${candidate.referencePriceDate}` : ''}，实际采购单价请在制单时确认。`;
}
