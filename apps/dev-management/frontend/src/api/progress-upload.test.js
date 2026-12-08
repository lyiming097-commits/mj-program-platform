import assert from "node:assert/strict";
import test from "node:test";

import { createProgressUploadClient } from "./progress-upload.js";

class FakeRequest {
  constructor() {
    this.upload = {};
    this.headers = new Map();
    this.status = 0;
    this.responseText = "";
    this.aborted = false;
  }

  open(method, url, async) {
    Object.assign(this, { method, url, async });
  }

  send(body) {
    this.body = body;
  }

  abort() {
    this.aborted = true;
    this.onabort?.();
  }

  getResponseHeader(name) {
    return this.headers.get(name) || "";
  }

  respond(status, data = {}, headers = {}) {
    this.status = status;
    this.responseText = JSON.stringify(data);
    Object.entries(headers).forEach(([key, value]) => this.headers.set(key, value));
    this.onload?.();
  }
}

function testClient({
  session = { sessionId: "session-1", userId: "user-1" },
  validate = null,
} = {}) {
  const requests = [];
  const savedSessions = [];
  const refreshedResponses = [];
  let currentSession = session;
  const sessionStore = {
    loadLoginSession: () => currentSession,
    saveLoginSession: (value) => {
      currentSession = value;
      savedSessions.push(value);
    },
    validateLoginSession: async () => validate ? validate(currentSession) : currentSession,
    applyAuthTokenRefreshFromResponse: (response) => refreshedResponses.push(response),
  };
  const client = createProgressUploadClient({
    apiBaseUrl: "https://example.test",
    sessionStore,
    identityKey: (value) => `${value.sessionId}:${value.userId}`,
    authFailureCodes: new Set(["AUTH_SESSION_REVOKED"]),
    createRequest: () => {
      const request = new FakeRequest();
      requests.push(request);
      return request;
    },
  });
  return { client, requests, savedSessions, refreshedResponses };
}

function formDataFor(file = { name: "manual.pdf", size: 100 }) {
  return { get: (name) => name === "file" ? file : null };
}

test("progress upload reports transfer and processing while preserving request settings", async () => {
  const { client, requests, refreshedResponses } = testClient();
  const progress = [];
  const resultPromise = client.upload("/api/dev-management/attachments", formDataFor(), {
    timeoutMs: 1234,
    onProgress: (value) => progress.push(value),
  });
  const request = requests[0];
  assert.equal(request.method, "POST");
  assert.equal(request.url, "https://example.test/api/dev-management/attachments");
  assert.equal(request.async, true);
  assert.equal(request.withCredentials, true);
  assert.equal(request.timeout, 1234);

  request.upload.onprogress({ lengthComputable: true, loaded: 40, total: 100 });
  request.upload.onload();
  request.respond(201, { id: 9 }, { "X-Auth-Token-Expires-In": "600" });

  assert.deepEqual(await resultPromise, { id: 9 });
  assert.deepEqual(progress, [
    { loaded: 40, total: 100, phase: "uploading" },
    { loaded: 100, total: 100, phase: "processing" },
  ]);
  assert.equal(refreshedResponses.length, 1);
});

test("progress upload can be cancelled with an abort signal", async () => {
  const { client, requests } = testClient();
  const controller = new AbortController();
  const resultPromise = client.upload("/upload", formDataFor(), { signal: controller.signal });
  controller.abort();

  await assert.rejects(resultPromise, (error) => (
    error.name === "AbortError" && error.code === "UPLOAD_CANCELLED"
  ));
  assert.equal(requests[0].aborted, true);
});

test("authentication failure revalidates once and retries with the same body", async () => {
  const context = testClient();
  const body = formDataFor();
  const resultPromise = context.client.upload("/upload", body, {});
  context.requests[0].respond(401, { code: "AUTH_SESSION_REVOKED", error: "登录已失效" });
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(context.requests.length, 2);
  assert.equal(context.requests[1].body, body);
  context.requests[1].respond(200, { id: 12 });

  assert.deepEqual(await resultPromise, { id: 12 });
  assert.equal(context.savedSessions.length, 1);
});

test("authentication retry stops when the effective identity changes", async () => {
  const context = testClient({
    validate: async () => ({ sessionId: "session-2", userId: "user-2" }),
  });
  const resultPromise = context.client.upload("/upload", formDataFor(), {});
  context.requests[0].respond(401, { code: "AUTH_SESSION_REVOKED", error: "登录已失效" });

  await assert.rejects(resultPromise, (error) => error.code === "AUTH_SESSION_CHANGED");
  assert.equal(context.requests.length, 1);
});

test("timeout and server errors expose readable errors and request metadata", async () => {
  const context = testClient();
  const timeoutPromise = context.client.upload("/upload", formDataFor(), {});
  context.requests[0].ontimeout();
  await assert.rejects(timeoutPromise, /上传超时/);

  const rejectedPromise = context.client.upload("/upload", formDataFor(), {});
  context.requests[1].respond(413, {
    code: "ATTACHMENT_TOO_LARGE",
    error: "附件不能超过500MB",
  }, { "X-Request-Id": "request-9" });
  await assert.rejects(rejectedPromise, (error) => (
    error.status === 413
    && error.code === "ATTACHMENT_TOO_LARGE"
    && error.requestId === "request-9"
  ));
});
