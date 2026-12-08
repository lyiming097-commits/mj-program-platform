import { decimal, scaled } from '../data/server/decimals.js';
import { productionStatus } from './production-preparation.js';

const labels = { sheet: '钣金车间', wood: '木工车间', assembly: '装配车间', electronics: '电子车间' };

function sourcesFor(row) {
  const execution = row.part.execution;
  if (execution.productionSources) return execution.productionSources;
  // Older snapshots can only establish a workshop through real execution.
  return (execution.productionLineIds || []).map(id => ({ productionLineId: id,
    workshopCodes: [...new Set((execution.workshops || []).filter(workshop => workshop.status !== 'cancelled'
      && (!workshop.productionLineId || workshop.productionLineId === id)).map(workshop => workshop.workshopCode).filter(Boolean))],
    workshopBasis: 'actual' }));
}

export function taskProductionWorkshopGroups(rows) {
  const groups = new Map();
  for (const row of rows) {
    const subsets = new Map();
    for (const source of sourcesFor(row)) {
      const codes = source.workshopCodes.filter(code => labels[code]);
      for (const code of codes.length ? codes : ['unassigned']) {
        if (!subsets.has(code)) subsets.set(code, new Map());
        subsets.get(code).set(source.productionLineId, source);
      }
    }
    // Missing identities remain visible, with no group export allowed.
    if (!subsets.size) subsets.set('unassigned', new Map());
    for (const [code, entries] of subsets) {
      if (!groups.has(code)) groups.set(code, { key: code, name: labels[code] || '车间待确定', rows: [], productionLineIds: [] });
      const group = groups.get(code);
      const sources = [...entries.values()].filter(source => !group.productionLineIds.includes(source.productionLineId));
      if (entries.size && !sources.length) continue;
      const ids = sources.map(source => source.productionLineId);
      const orderIds = new Set(sources.map(source => source.productionOrderId).filter(Boolean));
      const relatedWorkshops = (row.part.execution.workshops || []).filter(workshop => workshop.status !== 'cancelled'
        && (!workshop.productionLineId || ids.includes(workshop.productionLineId)));
      const workshops = relatedWorkshops.filter(workshop => workshop.workshopCode === code);
      const exact = sources.length && sources.every(source => source.quantity != null);
      const execution = { ...row.part.execution, productionLineIds: ids, workshops: relatedWorkshops,
        ...(exact ? { completedQuantity: decimal(sources.reduce((sum, source) => sum + scaled(source.completedQuantity), 0n)) } : {}) };
      const part = { ...row.part, execution,
        ...(exact ? { quantity: decimal(sources.reduce((sum, source) => sum + scaled(source.quantity), 0n)) } : {}) };
      group.rows.push({ ...row, id: `${code}:${row.id}`, part,
        number: [...new Set(sources.map(source => source.productionNumber).filter(Boolean))].join('、') || row.number,
        status: exact && workshops.length ? productionStatus(part, { ...execution, workshops }) : row.status,
        workshops: [...new Set(workshops.map(workshop => workshop.workshopName).filter(Boolean))].join('、'),
        planned: sources.some(source => source.workshopBasis === 'configured'),
        pendingIssues: row.pendingIssues.filter(part => !orderIds.size || orderIds.has(part.productionId)),
        sheetWorkshops: ['sheet', 'wood'].includes(code) ? [code] : row.sheetWorkshops });
      group.productionLineIds.push(...ids);
    }
  }
  return ['sheet', 'wood', 'assembly', 'electronics', 'unassigned'].filter(code => groups.has(code)).map(code => {
    const group = groups.get(code);
    return { ...group, productionLineIds: [...new Set(group.productionLineIds)],
      exportable: ['sheet', 'wood'].includes(code) && group.rows.every(row => row.canView && row.part.execution.productionLineIds.length) };
  });
}

export function exactWorkshopSheets(documents, ids) {
  const scope = new Set(ids);
  return documents.filter(sheet => {
    const saved = new Set(sheet.lines.map(line => line.productionLineId));
    return saved.size === scope.size && [...saved].every(id => scope.has(id));
  }).sort((a, b) => String(b.updatedAt || b.createdAt || '').localeCompare(String(a.updatedAt || a.createdAt || '')));
}

export const exactWorkshopSheet = (documents, ids) => exactWorkshopSheets(documents, ids)[0];
