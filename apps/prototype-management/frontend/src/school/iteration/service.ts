import { apiGet, apiPost, apiPatch, apiPut } from "@/api";
import { saveVersionFolders } from "@/ui/folder-upload.js";
import type { Service, Proposal } from "./contracts";
function convert(value: any): any {
  if (Array.isArray(value)) return value.map(convert);
  if (value && typeof value === "object")
    return Object.fromEntries(
      Object.entries(value).map(([key, item]) => [
        key.replace(/_([a-z])/g, (_, c) => c.toUpperCase()),
        convert(item),
      ]),
    );
  return value;
}
export function iterationService(
  projectId: string,
  recycled = false,
  projectType?: string,
): Service {
  const base = `/api/prototype-management/workspace/`;
  const read = (path: string, signal?: AbortSignal, query?: string) =>
    apiGet(base + path, { project_scope: recycled ? "deleted" : undefined, q: query }, { signal }).then(convert);
  const send = (path: string, body: unknown) =>
    apiPost(base + path, body).then(convert);
  return {
    repository: signal => read(`projects/${projectId}/repository/`, signal),
    saveRepository: (input, signal) => apiPut(base + `projects/${projectId}/repository/`, input, { signal }).then(convert),
    repositoryAction: (action, input, signal) => apiPost(base + `projects/${projectId}/repository/${action}/`, input, { signal }).then(convert),
    operation: (id, signal) => read(`repository-operations/${id}/`, signal),
    cancelOperation: (id, signal) => apiPost(base + `repository-operations/${id}/cancel/`, {}, { signal }).then(convert),
    retryOperation: (id, signal) => apiPost(base + `repository-operations/${id}/retry/`, {}, { signal }).then(convert),
    proposal: (id, signal) => read(`iteration-proposals/${id}/`, signal),
    workspace: (signal) =>
      read(`projects/${projectId}/iteration-workspace/`, signal),
    async save(input, folder, id, signal, copySourceId) {
      return saveVersionFolders(
        { id: projectId, type: projectType },
        folder ? [folder] : [],
        async (refs: any[], options: any) => {
          const body = {
            request_id: input.requestId,
            name: input.name,
            kind: input.kind,
            ...(!id ? { base_version_id: input.baseVersionId } : {}),
            target: input.target,
            scope: input.scope,
            notes: input.notes,
            ...(input.ownerId
              ? input.ownerId.startsWith("platform:")
                ? { owner_platform_user_id: input.ownerId.slice(9) }
                : { owner_id: input.ownerId }
              : {}),
            ...(input.revision ? { revision: input.revision } : {}),
            ...(refs[0]
              ? {
                  folder_staging_id: refs[0].staging_id,
                  entry_path: refs[0].entry_path,
                }
              : {}),
          };
          return (
            id
              ? apiPatch(base + `iteration-proposals/${id}/`, body, {
                  signal: options.signal,
                  timeoutMs: 180000,
                })
              : apiPost(
                  base +
                    (copySourceId
                      ? `iteration-proposals/${copySourceId}/copy/`
                      : `projects/${projectId}/iteration-proposals/`),
                  body,
                  { signal: options.signal, timeoutMs: 180000 },
                )
          ).then(convert);
        },
        {
          signal,
          purpose: "iteration",
          taskContext: { name: "修改方案静态原型" },
        },
      ) as Promise<Proposal>;
    },
    action: (proposal, action, body = {}) =>
      send(`iteration-proposals/${proposal.id}/${action}/`, {
        revision: proposal.revision,
        ...body,
      }),
    members: (signal, query) =>
      read(`projects/${projectId}/collaboration-members/`, signal, query),
    saveMembers: (revision, members, signal) =>
      apiPut(
        base + `projects/${projectId}/collaboration-members/`,
        {
          revision,
          members: members.map((m) =>
            m.userId.startsWith("platform:")
              ? { platform_user_id: m.userId.slice(9) }
              : { user_id: m.userId },
          ),
        },
        { signal },
      ),
  };
}
