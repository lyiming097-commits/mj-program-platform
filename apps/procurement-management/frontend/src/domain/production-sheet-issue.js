/** A pending row is identified by the saved document UUID, never its label. */
export function pendingProductionLines(lines=[]) {
  return [...new Map(lines.filter(line=>!['pending','received','withdrawing'].includes(line.dispatchStatus)
    && (line.productionStatus==='draft'||line.schedulingHandoff)).map(line=>[line.id||line.productionLineId,line])).values()];
}
