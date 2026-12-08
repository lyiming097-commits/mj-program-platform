import { createProjectNavigationMemory } from './project-navigation-memory.js';

// Do not persist session IDs or login tokens with remembered business locations.
export function projectNavigationIdentity(session) {
  return session?.userId ? JSON.stringify([
    session.userId, session.actorUserId, Boolean(session.isProxying), session.authVersion,
    session.status, session.accountStatus, session.appPermission, session.canViewApp,
    session.canEditApp, session.canManageApp, session.canViewInternalPrototypes,
  ]) : '';
}

export const projectNavigation = createProjectNavigationMemory({
  key: 'prototype-management-project-navigation-unified-v2',
  paths: { school: '/prototype-management/', internal: '/prototype-management/' },
  listKeys: ['project_view', 'view', 'q', 'name', 'department', 'school', 'owner', 'remarks', 'status', 'version_count_min', 'version_count_max', 'latest_prototype', 'latest_notes', 'updated_from', 'updated_to', 'updated_by', 'sort', 'page'],
  detailKeys: ['school_sharing', 'project_proposals', 'ownership', 'project', 'tab', 'proposal', 'edit', 'compose', 'version_edit', 'version_scope', 'pq', 'ps', 'pt', 'pp', 'pscope', 'proposal_mode', 'proposal_project', 'proposal_version'],
});
