import { apiFetchRaw } from '../api.js';
import { loginSessionIdentityKey } from '@platform-ui';
import { loadLoginSession, LOGIN_SESSION_CHANGE_EVENT } from '../session.js';

export async function downloadProductionTaskSheet(sheet) {
  const response = await apiFetchRaw(`/api/production-scheduling/workshops/production-sheets/${sheet.id}/export`);
  saveWorkbook(await response.blob(), sheet);
}

function saveWorkbook(blob, sheet) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = `生产任务单-${sheet.workshopName}-${sheet.number}.xlsx`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function downloadAPSTaskSheet(sheet, { isCurrent = () => true } = {}) {
  const identity = loginSessionIdentityKey(loadLoginSession());
  let invalidated = false;
  const current = () => {
    const session = loadLoginSession();
    return !invalidated && isCurrent() && session?.canUseSystemAdmin === true
      && loginSessionIdentityKey(session) === identity;
  };
  const sessionChanged = () => { if (!current()) invalidated = true; };
  addEventListener(LOGIN_SESSION_CHANGE_EVENT, sessionChanged);
  try {
    if (!current()) return false;
    const response = await apiFetchRaw(`/api/production-scheduling/workshops/aps/production-sheets/${sheet.kind}/${sheet.id}/export`);
    if (!current()) return false;
    const blob = await response.blob();
    if (!current()) return false;
    saveWorkbook(blob, sheet);
    return true;
  } catch (reason) {
    if (!current()) return false;
    throw reason;
  } finally {
    removeEventListener(LOGIN_SESSION_CHANGE_EVENT, sessionChanged);
  }
}
