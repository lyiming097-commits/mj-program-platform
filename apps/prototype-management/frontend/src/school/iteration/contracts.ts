export type Kind = "feature" | "design" | "experiment";
export type Status =
  | "editing"
  | "review"
  | "changes"
  | "merge"
  | "accepted"
  | "archived";
export interface Attachment {
  id: string;
  name: string;
  kind: string;
  type: string;
  storageType: string;
  ownerType: string;
  ownerId: string;
  size: number;
}
export interface Version {
  sourceType?: 'upload' | 'gitea'; remoteCommit?: string;
  id: string;
  number: number;
  label: string;
  semver: string;
  revision: number;
  notes: string;
  publishedAt: string;
  attachments: Attachment[];
  sourceProposalId?: string;
}
export interface Deployment {
  id: string;
  status: "queued" | "building" | "ready" | "failed" | "cancelled";
  snapshotCommit: string;
  attachment?: Attachment;
  error: string;
}
export interface Review {
  id: string;
  reviewerName: string;
  result: string;
  comment: string;
  createdAt: string;
  snapshotCommit: string;
  targetVersionLabel: string;
}
export interface ProposalSnapshotSummary {
  preview: Deployment;
  available: boolean;
  basis: "source" | "preview" | "";
  changes: { path: string; change: "added" | "modified" | "deleted"; diff?: string; truncated?: boolean }[];
  changeCount: number;
  annotations: { id: string; description?: string; status: string; reason: string; anchor?: Record<string, unknown> }[];
}
export interface Proposal {
  sourceType?: 'upload' | 'gitea'; remoteCommit?: string; remoteBaseCommit?: string; reviewRemoteCommit?: string; reviewMainCommit?: string; pullRequest?: number; remoteUrl?: string; repositoryOperations?: RepositoryOperation[];
  id: string;
  name: string;
  kind: Kind;
  target: string;
  scope: string;
  notes: string;
  baseVersionId: string | null;
  baseVersionLabel: string;
  ownerId: string;
  ownerName: string;
  createdById: string;
  createdByName?: string;
  status: Status;
  revision: number;
  branch: string;
  currentCommit: string;
  entryPath: string;
  createdAt?: string;
  updatedAt: string;
  latestPreview?: Deployment;
  snapshotSummary?: ProposalSnapshotSummary | null;
  reviews: Review[];
  annotationReview?: { previewId: string; snapshotCommit: string; items: { id: string; description?: string; reason: string }[] } | null;
  allowedActions: string[]; // Includes direct-merge and review-and-merge; supplied by the server.
  mergedVersionId?: string;
}
export interface Member {
  userId: string;
  name: string;
  active: boolean;
}
export interface Person {
  id: string;
  name: string;
  active: boolean;
}
export interface ProposalSlot {
  currentProposalId: string | null;
  creationPending: boolean;
}
export interface Workspace {
  proposalSlot?: ProposalSlot;
  collaborationBaseVersionId?: string | null;
  gitVersionNumberingSemver?: string | null;
  versionNumberingSemver?: string | null;
  repository?: RepositoryConfig;
  project: {
    id: string;
    name: string;
    projectType: string;
    recycled: boolean;
    revision: number;
  };
  versions: Version[];
  proposals: Proposal[];
  members: Member[];
  stats: {
    currentVersion: string;
    activeProposals: number;
    reviewProposals: number;
    historyVersions: number;
  };
  capabilities: {
    create: boolean;
    review: boolean;
    merge: boolean;
    manageMembers: boolean;
  };
}
export interface Input {
  requestId?: string;
  name: string;
  kind: Kind;
  baseVersionId: string | null;
  target: string;
  scope: string;
  notes: string;
  ownerId?: string;
  revision?: number;
}
export interface Folder {
  sourceType?: "file" | "folder";
  name: string;
  size: number;
  files: { path: string; file: File }[];
  candidates: string[];
  entryPath: string;
  confirmed: boolean;
  stagingId?: string | null;
}
export interface Service {
  repository(signal?: AbortSignal): Promise<RepositoryConfig>;
  saveRepository(input: RepositoryInput, signal?: AbortSignal): Promise<RepositoryConfig>;
  repositoryAction(action: 'check' | 'import', input: { revision: number; enable?: boolean; bump?: string }, signal?: AbortSignal): Promise<RepositoryOperation>;
  operation(id: string, signal?: AbortSignal): Promise<RepositoryOperation>;
  cancelOperation(id: string, signal?: AbortSignal): Promise<RepositoryOperation>;
  retryOperation(id: string, signal?: AbortSignal): Promise<RepositoryOperation>;
  workspace(signal?: AbortSignal): Promise<Workspace>;
  proposal(id: string, signal?: AbortSignal): Promise<Proposal>;
  save(
    input: Input,
    folder: Folder | null,
    id?: string,
    signal?: AbortSignal,
    copySourceId?: string,
  ): Promise<Proposal>;
  action(
    proposal: Proposal,
    action: string,
    body?: Record<string, unknown>,
  ): Promise<unknown>;
  members(
    signal?: AbortSignal,
    query?: string,
  ): Promise<{ revision: number; members: Member[]; candidates?: Person[] }>;
  saveMembers(revision: number, members: Member[], signal?: AbortSignal): Promise<unknown>;
}
export const kinds: Record<Kind, string> = {
  feature: "功能迭代",
  design: "设计优化",
  experiment: "实验性方案",
};
export const statuses: Record<Status, string> = {
  editing: "修改中",
  review: "待审核",
  changes: "需修改",
  merge: "待采纳",
  accepted: "已采纳",
  archived: "已归档",
};
export const time = (value: string) =>
  value
    ? new Date(value).toLocaleString("zh-CN", {
        timeZone: "Asia/Shanghai",
        hour12: false,
      })
    : "—";

export interface RepositoryOperation {
  id: string; kind: string; status: 'queued' | 'running' | 'reconcile' | 'succeeded' | 'failed' | 'cancelled';
  error: string; result: { message?: string; versionLabel?: string; remoteCommit?: string; canEnable?: boolean; fileCount?: number; size?: number; resolvedConfig?: RepositoryResolvedConfig; codeCommit?: string; previousCommit?: string; syncOperationId?: string; syncError?: string; importOperationId?: string; importStatus?: string; importError?: string; initializationStatus?: string };
  proposalId?: string; createdAt: string;
}
export interface RepositoryConfig {
  revision: number; configured: boolean; enabled: boolean; available: boolean; canConfigure: boolean;
  remoteUrl: string; remoteFullName: string; defaultBranch: string; artifactDirectory: string; entryPath: string; remoteHead: string;
  operations: RepositoryOperation[];
}
export interface RepositoryResolvedConfig {
  artifactDirectory: string;
  entryPath: string;
  artifactDirectorySource: 'repository' | 'project' | 'auto';
  entryPathSource: 'repository' | 'project' | 'auto';
}
export interface RepositoryInput { revision: number; remote_url: string; default_branch: string; artifact_directory: string; entry_path?: string }
export const operationLabels: Record<string, string> = { initialize: '初始化提交', commit: '提交代码', check: '连接检查', import: '主分支导入', branch: '创建分支', sync: '同步静态产物', submit: '创建并送审 PR', merge: '快进采纳' };
export const operationStates: Record<string, string> = { queued: '排队中', running: '处理中', reconcile: '结果待核对', succeeded: '已完成', failed: '失败', cancelled: '已取消' };

export function repositoryOperationState(op: RepositoryOperation): string {
  if (op.result.initializationStatus === 'superseded') return '已被后续导入取代';
  if (op.kind !== 'initialize') return operationStates[op.status];
  if (op.result.initializationStatus === 'completed') return '初始化完成';
  if (['failed', 'cancelled'].includes(op.result.importStatus || '')) return '代码已提交 · 导入失败';
  if (op.result.importStatus === 'reconcile') return '代码已提交 · 导入待核对';
  if (op.status === 'succeeded' && op.result.importError) return '代码已提交 · 导入受阻';
  if (['queued', 'running'].includes(op.result.importStatus || '')) return '代码已提交 · 自动导入中';
  return op.status === 'succeeded' ? '代码已提交 · 等待导入' : operationStates[op.status];
}
export function canRetryRepositoryOperation(op: RepositoryOperation): boolean {
  if (op.result.initializationStatus === 'superseded') return false;
  if (['failed', 'reconcile'].includes(op.status)) return true;
  return op.kind === 'initialize' && (['failed', 'cancelled', 'reconcile'].includes(op.result.importStatus || '') ||
    (op.status === 'succeeded' && !op.result.importStatus));
}
