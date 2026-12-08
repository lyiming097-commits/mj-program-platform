import { computed, ref } from "vue";
import { defineStore } from "pinia";
import api from "../api";
import { clearLoginSession, loadLoginSession, logoutLoginSession } from "../session";

export const useAuthStore = defineStore("auth", () => {
  const user = ref(null);
  const loading = ref(false);
  const session = ref(loadLoginSession());
  const isLoggedIn = computed(() => Boolean(user.value));
  const permissions = computed(() => user.value?.permissions || []);
  const roles = computed(() => user.value?.roles || []);
  const fieldPermissions = computed(() => user.value?.field_permissions || []);
  async function fetchUserInfo() {
    loading.value = true;
    try {
      const response = await api.get("/auth/me");
      user.value = response.data;
      return user.value;
    } finally { loading.value = false; }
  }
  async function logout() {
    await logoutLoginSession();
    user.value = null;
    session.value = null;
    clearLoginSession();
  }
  function hasPermission(code) { return permissions.value.includes("*") || permissions.value.includes(code); }
  return { user, session, loading, isLoggedIn, permissions, roles, fieldPermissions, fetchUserInfo, logout, hasPermission };
});
