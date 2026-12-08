export const TEST_PLATFORM_SESSION = Object.freeze({
  ok: true,
  sessionId: "production-order-browser-smoke",
  tokenType: "Bearer",
  userId: "browser-smoke-user",
  name: "自动化验收用户",
  nick: "验收用户",
  knownEmployee: true,
  status: "active",
  accountStatus: "active",
  canUseSystemAdmin: false,
  canManageApp: true,
  appPermission: "admin",
  businessRoles: ["manager"],
  canProxy: false,
  isProxying: false,
  actorUserId: "browser-smoke-user",
  actorName: "自动化验收用户",
});

const LOGIN_SESSION_KEY = "mj_program_login_session";

export async function installPlatformApiMocks(page) {
  const calls = {
    validate: 0,
    appSession: 0,
    logout: 0,
    stopProxy: 0,
  };

  await page.addInitScript(({ key, session }) => {
    try {
      window.sessionStorage.setItem(key, JSON.stringify(session));
    } catch {
      // The script also runs for opaque initial documents where storage is unavailable.
    }
  }, { key: LOGIN_SESSION_KEY, session: TEST_PLATFORM_SESSION });

  await page.route(/\/api\/auth\/session\/validate\/?(?:\?.*)?$/, async route => {
    calls.validate += 1;
    await fulfillJson(route, TEST_PLATFORM_SESSION);
  });

  await page.route(/\/api\/production-order-new\/session\/?(?:\?.*)?$/, async route => {
    calls.appSession += 1;
    await fulfillJson(route, TEST_PLATFORM_SESSION);
  });

  await page.route(/\/api\/auth\/logout\/?(?:\?.*)?$/, async route => {
    calls.logout += 1;
    await fulfillJson(route, { ok: true });
  });

  await page.route(/\/api\/auth\/proxy\/stop\/?(?:\?.*)?$/, async route => {
    calls.stopProxy += 1;
    await fulfillJson(route, TEST_PLATFORM_SESSION);
  });

  await page.route(/\/api\/feedback\/task-summary\/?(?:\?.*)?$/, async route => {
    await fulfillJson(route, {
      ok: true,
      awaitingConfirmationCount: 0,
      inProgressCount: 0,
    });
  });

  return calls;
}

export function orderStageTab(scope, label) {
  return scope
    .getByRole("tablist", { name: "订单阶段", exact: true })
    .getByRole("tab", { name: label, exact: true });
}

export async function selectOrderStage(scope, label) {
  const tab = orderStageTab(scope, label);
  await tab.waitFor();
  await tab.click();
  return tab;
}

async function fulfillJson(route, body, status = 200) {
  await route.fulfill({
    status,
    contentType: "application/json",
    body: JSON.stringify(body),
  });
}
