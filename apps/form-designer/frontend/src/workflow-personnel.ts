import type { WorkflowCategorySettings, WorkflowNode, WorkflowSchema } from './types'

export function workflowRows(nodes: WorkflowNode[], branchPath: string[] = []): Array<{ node: WorkflowNode; branchPath: string[] }> {
  return nodes.flatMap(node => [
    { node, branchPath },
    ...(node.branches ?? []).flatMap(branch => workflowRows(branch.nodes ?? [], [...branchPath, branch.name])),
  ])
}

// Match workflow-personnel's current-flow scope: published definition first,
// otherwise the draft; each person counts once per workflow, including branches.
export function personnelWorkflowCounts(workflows: WorkflowSchema[], settings: WorkflowCategorySettings) {
  const categories = new Map(settings.items.filter(item => !item.deletedAt).map(item => [item.key, item]))
  const memberships = new Map<string, Set<string>>()
  for (const workflow of workflows) {
    if (workflow.deletedAt) continue
    const definition = workflow.publishedSnapshot || workflow
    const category = categories.get(definition.category?.trim() || '常用流程')
    if (!category) continue
    for (const { node } of workflowRows(definition.nodes)) {
      if (!['approval', 'executor', 'cc'].includes(node.type)) continue
      const ids = !node.assigneeMode || node.assigneeMode === 'specified'
        ? node.assignees ?? []
        : node.type === 'approval' && node.assigneeMode === 'direct_manager' ? category.supervisorUserIds : []
      for (const id of ids) {
        const flows = memberships.get(id) ?? new Set<string>()
        flows.add(workflow.id)
        memberships.set(id, flows)
      }
    }
  }
  return new Map([...memberships].map(([id, flows]) => [id, flows.size]))
}
