import { onBeforeUnmount, onMounted, ref } from "vue";
import { createPlatformSessionStore } from "./session-store.js";
import { loginSessionIdentityKey } from "./session-keepalive.js";

export function useFeedbackRecentSelections(request) {
  const categories = ref([]);
  const assignees = ref([]);
  const loading = ref(false);
  const error = ref("");
  const sessionStore = createPlatformSessionStore({ apiBaseUrl: window.location.origin });
  const identity = () => loginSessionIdentityKey(sessionStore.loadLoginSession());
  let currentIdentity = identity();
  let sequence = 0;
  let active = false;

  function reset() {
    sequence += 1;
    active = false;
    categories.value = [];
    assignees.value = [];
    loading.value = false;
    error.value = "";
  }

  async function load() {
    reset();
    if (!window.matchMedia("(min-width: 768px)").matches) return;
    active = true;
    const startedIdentity = identity();
    currentIdentity = startedIdentity;
    const startedSequence = sequence;
    loading.value = true;
    try {
      const data = await request("/api/feedback/recent-selections");
      if (startedSequence !== sequence || startedIdentity !== identity()) return;
      categories.value = (data?.categories || []).slice(0, 3).map((item) => ({
        value: String(item.id), label: item.name,
      }));
      assignees.value = (data?.assignees || []).slice(0, 3).map((employee) => ({
        value: String(employee.userId), label: employee.rawName || employee.name, employee,
      }));
    } catch {
      if (startedSequence !== sequence || startedIdentity !== identity()) return;
      error.value = "记录加载失败";
    } finally {
      if (startedSequence === sequence) loading.value = false;
    }
  }

  function handleSessionChange() {
    const nextIdentity = identity();
    if (nextIdentity === currentIdentity) return;
    const reload = active;
    reset();
    currentIdentity = nextIdentity;
    if (reload) load();
  }

  onMounted(() => window.addEventListener("mj-program-login-session-change", handleSessionChange));
  onBeforeUnmount(() => {
    reset();
    window.removeEventListener("mj-program-login-session-change", handleSessionChange);
  });
  return { categories, assignees, loading, error, load, reset };
}
