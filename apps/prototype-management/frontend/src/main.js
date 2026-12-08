import { createApp } from "vue";
import App from "./App.vue";
import McpOAuthConsent from "./components/McpOAuthConsent.vue";
import { AUTH_FAILURE_CODES } from "@platform-ui";
import { apiErrorMessage } from "./ui/api-errors.js";
import "./styles.css";

const isConsent = /\/prototype-management\/mcp-authorize\/?$/.test(window.location.pathname);
if (isConsent) {
  const consentRequest = new URLSearchParams(window.location.search).get('oauth_request') || 'invalid';
  const base = '/api/prototype-management/workspace/';
  async function consent(method, path, body) {
    const response = await fetch(base + path, {
      method, credentials: 'same-origin', referrerPolicy: 'no-referrer', signal: AbortSignal.timeout(15000),
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const needsLogin = response.status === 401 || response.status === 403 && AUTH_FAILURE_CODES.has(data.code);
      throw Object.assign(new Error(apiErrorMessage(data, '无法读取授权请求，请重新发起。')), {
        status: needsLogin ? 401 : response.status,
      });
    }
    return data;
  }
  const client = { get: path => consent('GET', path), post: (path, data) => consent('POST', path, data) };
  const referrer = document.createElement('meta');
  referrer.name = 'referrer';
  referrer.content = 'no-referrer';
  document.head.append(referrer);
  createApp(McpOAuthConsent, { client, consentRequest, platformLogin: '/auth/' }).mount('#app');
} else {
  createApp(App).mount('#app');
}
