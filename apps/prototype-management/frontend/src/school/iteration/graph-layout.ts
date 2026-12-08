import type { Proposal, Version } from './contracts';

export const graphMetrics = { width: 224, height: 118, step: 272, lane: 148, inset: 28, top: 30 };
export interface GraphOptions {
  mode: 'graph' | 'timeline'; kind: string; status: string; expanded: boolean;
  selectedVersionId?: string; selectedProposalId?: string;
}
export interface GraphNode {
  key: string; x: number; y: number; version?: Version; proposal?: Proposal;
  unavailable?: string; date?: string;
}
export interface GraphEdge { key: string; from: string; to: string; kind: string; missing?: boolean; hidden?: number }
export interface GraphLayout {
  nodes: GraphNode[]; edges: GraphEdge[]; width: number; height: number;
  hiddenVersions: number; hiddenProposals: number; matchingProposals: number; latestId?: string;
}
export function proposalOrder(a: Proposal, b: Proposal) {
  return (a.createdAt || '').localeCompare(b.createdAt || '') || a.id.localeCompare(b.id);
}
export function previewState(p: Proposal) {
  const deployment = p.latestPreview;
  if (!deployment) return '未生成预览';
  if (deployment.snapshotCommit !== p.currentCommit) return '预览已失效';
  if (deployment.status === 'ready') return deployment.attachment ? '预览就绪' : '预览附件不可用';
  return { queued: '预览排队中', building: '预览生成中', failed: '预览失败', cancelled: '预览已取消' }[deployment.status];
}
export function canPreviewProposal(p: Proposal) { return previewState(p) === '预览就绪'; }

export function layoutGraph(versions: Version[], proposals: Proposal[], options: GraphOptions): GraphLayout {
  const ordered = [...versions].sort((a, b) => a.number - b.number || a.id.localeCompare(b.id));
  const versionOrder = new Map(ordered.map((v, index) => [v.id, index]));
  const recent = new Set(ordered.slice(-5).map(v => v.id));
  const matches = proposals.filter(p => (options.kind === 'all' || p.kind === options.kind) &&
    (options.status === 'all' ? p.status !== 'archived' : p.status === options.status)).sort(proposalOrder);
  const explicit = options.kind !== 'all' || options.status !== 'all';
  const visibleProposals = matches.filter(p => options.expanded || explicit ||
    !['accepted', 'archived'].includes(p.status) || recent.has(p.mergedVersionId || '') || p.id === options.selectedProposalId);
  const included = new Set(options.expanded ? versionOrder.keys() : recent);
  if (options.selectedVersionId) included.add(options.selectedVersionId);
  for (const p of visibleProposals) {
    if (p.baseVersionId) included.add(p.baseVersionId);
    if (p.mergedVersionId) included.add(p.mergedVersionId);
  }
  const visibleVersions = ordered.filter(v => included.has(v.id));
  let column = 0;
  const nodes: GraphNode[] = visibleVersions.map((version, i) => {
    if (i > 0) column += versionOrder.get(version.id)! - versionOrder.get(visibleVersions[i - 1]!.id)! > 1 ? 2 : 1;
    return { key: `v:${version.id}`, x: graphMetrics.inset + column * graphMetrics.step,
      y: graphMetrics.top, version, date: version.publishedAt };
  });
  const edges: GraphEdge[] = [];
  const byId = new Map(nodes.map(n => [n.key, n]));
  for (let i = 1; i < visibleVersions.length; i++) {
    const a = visibleVersions[i - 1]!, b = visibleVersions[i]!;
    edges.push({ key: `main:${a.id}:${b.id}`, from: `v:${a.id}`, to: `v:${b.id}`, kind: 'stable',
      hidden: versionOrder.get(b.id)! - versionOrder.get(a.id)! - 1 });
  }
  let missingCount = 0;
  const missingStart = (nodes.at(-1)?.x || graphMetrics.inset) + graphMetrics.step * 2;
  function unavailable(id: string, side: string) {
    const key = `missing:${id}`;
    if (!byId.has(key)) {
      const node: GraphNode = { key, x: missingStart + missingCount++ * graphMetrics.step,
        y: graphMetrics.top, unavailable: `${side}版本不可用` };
      nodes.push(node); byId.set(key, node);
    }
    return byId.get(key)!;
  }
  visibleProposals.forEach((proposal, index) => {
    const base = proposal.baseVersionId
      ? byId.get(`v:${proposal.baseVersionId}`) || unavailable(proposal.baseVersionId, '基准')
      : null;
    const node: GraphNode = { key: `p:${proposal.id}`, x: base ? base.x + graphMetrics.step : graphMetrics.inset,
      y: graphMetrics.top + (index + 1) * graphMetrics.lane, proposal, date: proposal.createdAt };
    nodes.push(node); byId.set(node.key, node);
    if (base) edges.push({ key: `base:${proposal.id}`, from: base.key, to: node.key, kind: proposal.kind, missing: !!base.unavailable });
    if (proposal.mergedVersionId) {
      const target = byId.get(`v:${proposal.mergedVersionId}`) || unavailable(proposal.mergedVersionId, '合并');
      edges.push({ key: `merge:${proposal.id}`, from: node.key, to: target.key, kind: 'merged', missing: !!target.unavailable });
    }
  });
  if (options.mode === 'timeline') {
    const events = nodes.filter(n => !n.unavailable).sort((a, b) =>
      (a.date || '').localeCompare(b.date || '') || a.key.localeCompare(b.key));
    events.forEach((node, i) => { node.x = graphMetrics.inset + i * graphMetrics.step; });
    nodes.filter(n => n.unavailable).forEach((node, i) => { node.x = graphMetrics.inset + (events.length + i) * graphMetrics.step; });
  }
  return { nodes, edges, width: Math.max(640, ...nodes.map(n => n.x + graphMetrics.width + graphMetrics.inset)),
    height: Math.max(230, ...nodes.map(n => n.y + graphMetrics.height + graphMetrics.inset)),
    hiddenVersions: ordered.length - visibleVersions.length, hiddenProposals: matches.length - visibleProposals.length, matchingProposals: matches.length, latestId: ordered.at(-1)?.id };
}

export function spatialNeighbor(nodes: GraphNode[], key: string, direction: string): GraphNode | undefined {
  const available = nodes.filter(n => !n.unavailable);
  if (direction === 'Home') return available[0];
  if (direction === 'End') return available.at(-1);
  const origin = nodes.find(n => n.key === key);
  if (!origin) return;
  const horizontal = ['ArrowLeft', 'ArrowRight'].includes(direction);
  const sign = ['ArrowRight', 'ArrowDown'].includes(direction) ? 1 : -1;
  return available.filter(n => n.key !== key && (horizontal ? n.x - origin.x : n.y - origin.y) * sign > 0)
    .sort((a, b) => {
      const distance = (n: GraphNode) => {
        const along = Math.abs(horizontal ? n.x - origin.x : n.y - origin.y);
        const across = Math.abs(horizontal ? n.y - origin.y : n.x - origin.x);
        return along + across * 2;
      };
      return distance(a) - distance(b) || a.key.localeCompare(b.key);
    })[0];
}
