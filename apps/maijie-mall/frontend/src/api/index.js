import axios from "axios";
import { ElMessage } from "element-plus";
import { API_BASE_URL } from "../config";
import { clearLoginSession, loadLoginSession } from "../session";
import {
  loginSessionPrincipalKey,
  validateOrRecoverLoginSession,
} from "../features/dingTalkSessionRecovery";

const api = axios.create({
  baseURL: `${API_BASE_URL.replace(/\/$/, "")}/api/maijie-mall`,
  timeout: 30000,
  withCredentials: true,
});

api.interceptors.response.use(
  (response) => {
    if (response.data?.success === false) throw Object.assign(new Error(response.data.message || "请求失败"), { response });
    return response.data;
  },
  async (error) => {
    if (axios.isCancel(error)) return Promise.reject(error);
    const status = Number(error.response?.status || 0);
    const config = error.config || {};
    if (status === 401 && !config.__sessionRetried) {
      config.__sessionRetried = true;
      const startedPrincipal = loginSessionPrincipalKey(loadLoginSession());
      try {
        const { session } = await validateOrRecoverLoginSession(loadLoginSession());
        const nextPrincipal = loginSessionPrincipalKey(session);
        if (startedPrincipal && nextPrincipal && startedPrincipal !== nextPrincipal) {
          const changed = new Error("登录身份已切换，请刷新页面后继续操作");
          changed.code = "AUTH_SESSION_CHANGED";
          throw changed;
        }
        return api.request(config);
      } catch (reason) {
        if (reason?.code === "AUTH_SESSION_CHANGED") return Promise.reject(reason);
        if (![401, 403].includes(Number(reason?.status || 0))) return Promise.reject(reason);
        clearLoginSession();
        window.location.assign("/auth/");
        return Promise.reject(error);
      }
    }
    if (status === 401) {
      clearLoginSession();
      window.location.assign("/auth/");
      return Promise.reject(error);
    }
    const detail = error.response?.data?.detail || error.response?.data?.message;
    const message = Array.isArray(detail) ? detail.map((item) => item?.msg || String(item)).join("；") : String(detail || (status ? "请求失败" : "网络连接失败"));
    if (!config.inlineError) ElMessage.error(message);
    return Promise.reject(error);
  },
);
export default api;
