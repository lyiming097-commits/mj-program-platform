import { readFileSync } from 'node:fs';

// This list grants frontend preview access only. Auth and business roles are unchanged.
export function loadPreviewAllowedUserIds(configPath) {
  let source;
  try { source = readFileSync(configPath, 'utf8'); }
  catch (error) { if (error.code === 'ENOENT') return new Set(); throw error; }
  const values = JSON.parse(source).allowedUserIds ?? [];
  if (!Array.isArray(values) || values.some(value => typeof value !== 'string'
    || !value.trim() || value !== value.trim() || value.length > 160)
    || new Set(values).size !== values.length) {
    throw new Error('Preview allowedUserIds must contain unique, nonempty Auth user IDs');
  }
  return new Set(values);
}

export function canUseFrontendPreview(session, allowedUserIds) {
  // Call only after Auth successfully validates the current session.
  // actorUserId and client-provided IDs cannot grant access to a proxy target.
  return session?.canUseSystemAdmin === true
    || (typeof session?.userId === 'string' && allowedUserIds.has(session.userId));
}
