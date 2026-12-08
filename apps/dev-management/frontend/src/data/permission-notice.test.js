import assert from "node:assert/strict";
import test from "node:test";

import {
  PARTICIPANT_PERMISSION_NOTICE_STORAGE_KEY,
  PARTICIPANT_PERMISSION_NOTICE_VERSION,
  acknowledgeParticipantPermissionNotice,
  getPermissionNoticeStorage,
  loadPermissionNoticeState,
  resolveParticipantPermissionNotice,
} from "./permission-notice.js";

function memoryStorage(initial = {}) {
  const values = new Map(Object.entries(initial));
  return {
    getItem: (key) => values.get(key) || null,
    setItem: (key, value) => values.set(key, value),
    values,
  };
}

const participant = { userId: "participant-1", appPermission: "project_participant" };

test("only project participants need the permission notice", () => {
  const storage = memoryStorage();
  assert.equal(resolveParticipantPermissionNotice(participant, storage).shouldShow, true);
  assert.equal(resolveParticipantPermissionNotice({ userId: "admin-1", appPermission: "admin" }, storage).shouldShow, false);
  assert.equal(resolveParticipantPermissionNotice({ userId: "manager-1", appPermission: "project_admin" }, storage).shouldShow, false);
});

test("acknowledgement persists until the effective role changes", () => {
  const storage = memoryStorage();
  assert.equal(acknowledgeParticipantPermissionNotice(participant, storage), true);
  assert.equal(resolveParticipantPermissionNotice(participant, storage).shouldShow, false);

  resolveParticipantPermissionNotice({ ...participant, appPermission: "project_admin" }, storage);
  assert.equal(resolveParticipantPermissionNotice(participant, storage).shouldShow, true);
});

test("notice version upgrades and invalid storage show the participant explanation again", () => {
  const outdated = memoryStorage({
    [PARTICIPANT_PERMISSION_NOTICE_STORAGE_KEY]: JSON.stringify({
      users: {
        "participant-1": {
          lastRole: "project_participant",
          acknowledgedVersion: PARTICIPANT_PERMISSION_NOTICE_VERSION - 1,
        },
      },
    }),
  });
  assert.equal(resolveParticipantPermissionNotice(participant, outdated).shouldShow, true);

  const corrupted = memoryStorage({ [PARTICIPANT_PERMISSION_NOTICE_STORAGE_KEY]: "{" });
  assert.deepEqual(loadPermissionNoticeState(corrupted), { users: {} });
  assert.equal(resolveParticipantPermissionNotice(participant, corrupted).shouldShow, true);
});

test("unavailable browser storage never blocks the permission notice", () => {
  const blockedBrowser = {};
  Object.defineProperty(blockedBrowser, "localStorage", {
    get: () => { throw new Error("storage blocked"); },
  });
  assert.equal(getPermissionNoticeStorage(blockedBrowser), null);
  assert.equal(resolveParticipantPermissionNotice(participant, null).shouldShow, true);
  assert.equal(acknowledgeParticipantPermissionNotice(participant, null), false);
});
