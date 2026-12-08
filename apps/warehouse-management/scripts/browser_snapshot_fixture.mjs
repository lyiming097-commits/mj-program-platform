import { test as base, expect } from '@playwright/test';

// Only static frontend requests use the frozen Vite server. Auth and every
// business request retain their original local Gateway URL and real cookies.
export const test = base.extend({
  context: async ({ context }, use) => {
    const origin = process.env.WAREHOUSE_E2E_SNAPSHOT_ORIGIN;
    if (origin) {
      await context.route('**/warehouse-management/**', async route => {
        const request = new URL(route.request().url());
        if (!request.pathname.startsWith('/warehouse-management/')) return route.fallback();
        const page = route.request().frame().page();
        try {
          const response = await route.fetch({
            url: new URL(request.pathname + request.search, origin).href,
            headers: { host: new URL(origin).host },
            timeout: 30000,
            // Recover stale static-file keep-alive sockets only. Playwright
            // retries ECONNRESET, never HTTP errors or business API writes.
            maxRetries: route.request().method() === 'GET' ? 2 : 0,
          });
          await route.fulfill({ response });
        } catch (error) {
          // A page can close with lazy module requests still in flight. Keep
          // failures on live pages visible; only discard the abandoned work.
          if (!page.isClosed()) throw new Error(`Frontend snapshot request failed (${request.pathname}): ${error.message.split('Call log:')[0].trim()}`);
        }
      });
    }
    try {
      await use(context);
    } finally {
      if (origin) await context.unrouteAll({ behavior: 'wait' });
    }
  },
});

export { expect };
