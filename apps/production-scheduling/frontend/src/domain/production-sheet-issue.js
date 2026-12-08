/** Source identity is retained even when the task sheet groups equal materials. */
export function pendingProductionLines(lines = []) {
  return [...new Map(lines.filter(line => line.productionStatus === 'draft')
    .map(line => [line.productionLineId, line])).values()];
}

export function groupIssueProblem(sources, drafts, workshop) {
  if (!sources.length) return '当前分组没有待下达的生产来源。';
  for (const source of sources) {
    const draft = drafts[source.id];
    if (source.materialAvailability?.canIssue === false)
      return `${source.number}：${source.materialAvailability.reasons.join('；')}`;
    if (source.routes.some(route => route.unitMismatch))
      return `${source.number}：工艺单位与任务基本单位不一致，请先核对。`;
    const processes = new Map(source.processes.map(process => [process.code, process]));
    // Incomplete editable routes are reported on submit by the form controller.
    if (!draft?.routes?.length || draft.routes.some(route => !route.steps.length || route.steps.some(step => !step.processCode))) continue;
    if (!draft.routes.some(route => route.steps.some(step => processes.get(step.processCode)?.workshopCode === workshop)))
      return `${source.number}：实际工艺不经过当前车间，请切换车间核对。`;
  }
  return '';
}

export function groupIssueInput(context, drafts, operationId) {
  return { operationId, expectedVersion: context.sheetVersion,
    productionLineIds: context.productionLineIds,
    sources: context.sources.map(source => ({ sourceId: source.id,
      expectedVersion: drafts[source.id].expectedVersion,
      routeSignature: drafts[source.id].routeSignature,
      routes: drafts[source.id].routes, feedingPlan: drafts[source.id].feedingPlan })),
  };
}
