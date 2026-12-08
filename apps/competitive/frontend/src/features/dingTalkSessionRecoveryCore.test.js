import assert from "node:assert/strict";
import test from "node:test";

import { createDingTalkSessionRecovery } from "./dingTalkSessionRecoveryCore.js";

function authError(code = "MISSING_AUTH_TOKEN") {
  const reason = new Error(code === "MISSING_AUTH_TOKEN" ? "Missing auth token" : "Session revoked");
  reason.status = 401;
  reason.code = code;
  return reason;
}

function harness({ userAgent = "DingTalk Windows", code = "MISSING_AUTH_TOKEN" } = {}) {
  let session = { sessionId: "expired", userId: "user-1", isProxying: false };
  let authCalls = 0;
  let validationCalls = 0;
  const store = {
    loadLoginSession: () => ({ ...session }),
    saveLoginSession: (next) => { session = { ...next }; },
    validateLoginSession: async () => { validationCalls += 1; throw authError(code); },
  };
  const recovery = createDingTalkSessionRecovery({
    apiBaseUrl: "https://platform.example.test",
    corpId: "corp-1",
    sessionStore: store,
    navigatorObject: { userAgent },
    windowObject: {
      dd: { runtime: { permission: { requestAuthCode: ({ onSuccess }) => onSuccess({ code: "ding-code" }) } } },
      setTimeout,
      clearTimeout,
      location: { reload() {} },
    },
    fetchImpl: async () => {
      authCalls += 1;
      return new Response(JSON.stringify({ sessionId: "fresh", userId: "user-1", isProxying: false }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    },
  });
  return { recovery, state: () => ({ authCalls, validationCalls, session }) };
}

test("DingTalk cookie loss is recovered once for concurrent requests", async () => {
  const current = harness();
  const results = await Promise.all([
    current.recovery.validateOrRecoverLoginSession(),
    current.recovery.validateOrRecoverLoginSession(),
  ]);
  assert.equal(results[0].recovered, true);
  assert.equal(current.state().validationCalls, 1);
  assert.equal(current.state().authCalls, 1);
  assert.equal(current.state().session.sessionId, "fresh");
});

test("non-DingTalk and revoked sessions keep the normal login fallback", async () => {
  const browser = harness({ userAgent: "Mozilla/5.0" });
  await assert.rejects(browser.recovery.validateOrRecoverLoginSession(), (reason) => reason.code === "MISSING_AUTH_TOKEN");
  assert.equal(browser.state().authCalls, 0);

  const revoked = harness({ code: "AUTH_SESSION_REVOKED" });
  await assert.rejects(revoked.recovery.validateOrRecoverLoginSession(), (reason) => reason.code === "AUTH_SESSION_REVOKED");
  assert.equal(revoked.state().authCalls, 0);
});
