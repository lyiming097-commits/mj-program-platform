import assert from "node:assert/strict";
import test from "node:test";

import {
  createDingTalkSessionRecovery,
  loginSessionPrincipalKey,
} from "./dingTalkSessionRecoveryCore.js";

function missingTokenError() {
  const error = new Error("Missing auth token");
  error.status = 401;
  error.code = "MISSING_AUTH_TOKEN";
  return error;
}

function jsonResponse(status, data) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function createHarness({
  initialSession = { sessionId: "expired", userId: "user-1", isProxying: false },
  userAgent = "DingTalk Windows",
  validate = async () => { throw missingTokenError(); },
  recoveredSession = { sessionId: "fresh", userId: "user-1", isProxying: false },
} = {}) {
  let session = initialSession ? { ...initialSession } : null;
  let validateCalls = 0;
  let authCodeCalls = 0;
  let reloadCalls = 0;
  const sessionStore = {
    loadLoginSession: () => (session ? { ...session } : null),
    saveLoginSession: (next) => { session = next ? { ...next } : null; },
    validateLoginSession: async (current) => {
      validateCalls += 1;
      return validate(current);
    },
  };
  const windowObject = {
    dd: {
      runtime: {
        permission: {
          requestAuthCode: ({ onSuccess }) => onSuccess({ code: "ding-code" }),
        },
      },
    },
    setTimeout,
    clearTimeout,
    location: { reload: () => { reloadCalls += 1; } },
  };
  const recovery = createDingTalkSessionRecovery({
    apiBaseUrl: "https://platform.example.test",
    corpId: "corp-1",
    sessionStore,
    windowObject,
    documentObject: {},
    navigatorObject: { userAgent },
    fetchImpl: async (_url, options) => {
      authCodeCalls += 1;
      assert.deepEqual(JSON.parse(options.body), {
        authCode: "ding-code",
        loginType: "workbench",
      });
      return jsonResponse(200, recoveredSession);
    },
  });
  return {
    recovery,
    state: () => ({ session, validateCalls, authCodeCalls, reloadCalls }),
  };
}

test("principal identity ignores a refreshed session id", () => {
  assert.equal(
    loginSessionPrincipalKey({ sessionId: "new", userId: "user-1", isProxying: false }),
    "user-1::direct",
  );
});

test("a valid cookie is only revalidated", async () => {
  const harness = createHarness({
    validate: async () => ({ sessionId: "same", userId: "user-1", name: "当前用户" }),
  });
  const result = await harness.recovery.validateOrRecoverLoginSession();
  assert.equal(result.recovered, false);
  assert.equal(result.session.name, "当前用户");
  assert.deepEqual(harness.state(), {
    session: { sessionId: "same", userId: "user-1", isProxying: false, name: "当前用户" },
    validateCalls: 1,
    authCodeCalls: 0,
    reloadCalls: 0,
  });
});

test("missing cookie in DingTalk silently logs in once for concurrent callers", async () => {
  const harness = createHarness();
  const [first, second] = await Promise.all([
    harness.recovery.validateOrRecoverLoginSession(),
    harness.recovery.validateOrRecoverLoginSession(),
  ]);
  assert.equal(first.recovered, true);
  assert.equal(second.recovered, true);
  assert.equal(first.session.sessionId, "fresh");
  assert.equal(harness.state().validateCalls, 1);
  assert.equal(harness.state().authCodeCalls, 1);
  assert.equal(harness.state().reloadCalls, 0);
});

test("missing cookie outside DingTalk keeps the normal login fallback", async () => {
  const harness = createHarness({ userAgent: "Mozilla/5.0" });
  await assert.rejects(
    harness.recovery.validateOrRecoverLoginSession(),
    (error) => error.code === "MISSING_AUTH_TOKEN",
  );
  assert.equal(harness.state().authCodeCalls, 0);
});

test("a revoked session is not silently restored", async () => {
  const harness = createHarness({
    validate: async () => {
      const error = new Error("Session revoked");
      error.status = 401;
      error.code = "AUTH_SESSION_REVOKED";
      throw error;
    },
  });
  await assert.rejects(
    harness.recovery.validateOrRecoverLoginSession(),
    (error) => error.code === "AUTH_SESSION_REVOKED",
  );
  assert.equal(harness.state().authCodeCalls, 0);
});

test("a failed silent login is marked as an auth failure for the normal login fallback", async () => {
  const harness = createHarness({ recoveredSession: null });
  harness.recovery = createDingTalkSessionRecovery({
    apiBaseUrl: "https://platform.example.test",
    corpId: "",
    sessionStore: {
      loadLoginSession: () => ({ sessionId: "expired", userId: "user-1" }),
      saveLoginSession() {},
      validateLoginSession: async () => { throw missingTokenError(); },
    },
    windowObject: {
      dd: { runtime: { permission: { requestAuthCode() {} } } },
      setTimeout,
      clearTimeout,
      location: { reload() {} },
    },
    documentObject: {},
    navigatorObject: { userAgent: "DingTalk Windows" },
  });
  await assert.rejects(
    harness.recovery.validateOrRecoverLoginSession(),
    (error) => error.status === 401 && error.code === "DINGTALK_SESSION_RECOVERY_FAILED",
  );
});

test("silent login reloads instead of reusing data when the principal changed", async () => {
  const harness = createHarness({
    recoveredSession: { sessionId: "fresh", userId: "user-2", isProxying: false },
  });
  await assert.rejects(
    harness.recovery.validateOrRecoverLoginSession(),
    (error) => error.code === "AUTH_SESSION_CHANGED",
  );
  assert.equal(harness.state().reloadCalls, 1);
  assert.equal(harness.state().session.userId, "user-2");
});
