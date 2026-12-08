import { reactive } from 'vue';
export interface GraphSession {
  mode: 'graph' | 'timeline'; kind: string; status: string; expanded: boolean;
  zoom: number; left: number; top: number; initialized: boolean;
  selectedVersionId: string; selectedProposalId: string;
}
const sessions = new Map<string, GraphSession>();
let identity: string | undefined;
const defaults = (): GraphSession => ({ mode: 'graph', kind: 'all', status: 'all', expanded: false, zoom: 1,
  left: 0, top: 0, initialized: false, selectedVersionId: '', selectedProposalId: '' });
export function graphSession(identityKey: string, projectId: string, recycled = false): GraphSession {
  if (identity !== identityKey) { clearGraphSessions(); identity = identityKey; }
  const key = JSON.stringify([identityKey, projectId, recycled]);
  let session = sessions.get(key);
  if (!session) {
    session = reactive<GraphSession>(defaults());
    sessions.set(key, session);
    if (sessions.size > 20) sessions.delete(sessions.keys().next().value!);
  }
  return session;
}
export function clearGraphSessions() {
  // Mounted workspaces may still hold a reactive reference when permission is revoked.
  for (const session of sessions.values()) Object.assign(session, defaults());
  sessions.clear(); identity = undefined;
}
