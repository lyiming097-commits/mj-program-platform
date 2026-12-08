export const PARTICIPANT_PERMISSION_NOTICE_STORAGE_KEY = "mj-dev-management.participant-permission-notice.v1";
export const PARTICIPANT_PERMISSION_NOTICE_VERSION = 1;
export const PROJECT_PARTICIPANT_ROLE = "project_participant";

function text(value) {
  return String(value ?? "").trim();
}

function emptyState() {
  return { users: {} };
}

export function getPermissionNoticeStorage(browser = globalThis) {
  try {
    return browser?.localStorage || null;
  } catch {
    return null;
  }
}

export function loadPermissionNoticeState(storage) {
  if (!storage) return emptyState();
  try {
    const saved = JSON.parse(storage.getItem(PARTICIPANT_PERMISSION_NOTICE_STORAGE_KEY) || "null");
    if (!saved || typeof saved !== "object" || Array.isArray(saved)) return emptyState();
    const users = saved.users;
    if (!users || typeof users !== "object" || Array.isArray(users)) return emptyState();
    return {
      users: Object.fromEntries(Object.entries(users).flatMap(([userId, record]) => {
        if (!text(userId) || !record || typeof record !== "object" || Array.isArray(record)) return [];
        return [[text(userId), {
          lastRole: text(record.lastRole),
          acknowledgedVersion: Math.max(Number(record.acknowledgedVersion) || 0, 0),
        }]];
      })),
    };
  } catch {
    return emptyState();
  }
}

function savePermissionNoticeState(storage, state) {
  if (!storage) return false;
  try {
    storage.setItem(PARTICIPANT_PERMISSION_NOTICE_STORAGE_KEY, JSON.stringify(state));
    return true;
  } catch {
    return false;
  }
}

function sessionIdentity(session) {
  return {
    userId: text(session?.userId),
    role: text(session?.appPermission),
  };
}

export function resolveParticipantPermissionNotice(session, storage) {
  const { userId, role } = sessionIdentity(session);
  const shouldExplainRole = role === PROJECT_PARTICIPANT_ROLE;
  if (!userId) {
    return { userId, role, shouldShow: shouldExplainRole };
  }

  const state = loadPermissionNoticeState(storage);
  const savedRecord = state.users[userId] || { lastRole: "", acknowledgedVersion: 0 };
  const roleChanged = savedRecord.lastRole !== role;
  const record = roleChanged
    ? { lastRole: role, acknowledgedVersion: 0 }
    : savedRecord;
  if (roleChanged) {
    savePermissionNoticeState(storage, {
      users: { ...state.users, [userId]: record },
    });
  }

  return {
    userId,
    role,
    shouldShow: shouldExplainRole
      && record.acknowledgedVersion !== PARTICIPANT_PERMISSION_NOTICE_VERSION,
  };
}

export function acknowledgeParticipantPermissionNotice(session, storage) {
  const { userId, role } = sessionIdentity(session);
  if (!userId || role !== PROJECT_PARTICIPANT_ROLE) return false;
  const state = loadPermissionNoticeState(storage);
  return savePermissionNoticeState(storage, {
    users: {
      ...state.users,
      [userId]: {
        lastRole: role,
        acknowledgedVersion: PARTICIPANT_PERMISSION_NOTICE_VERSION,
      },
    },
  });
}
