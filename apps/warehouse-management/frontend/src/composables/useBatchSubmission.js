import { computed, ref } from "vue";

// Freeze a command until its outcome is known. Retrying an ambiguous network
// failure must use the original quantities, versions and idempotency tokens.
export function useBatchSubmission() {
  const busy = ref(false), committed = ref(false), uncertain = ref(false), error = ref("");
  const leaveBlocked = computed(() => busy.value || uncertain.value);
  let payload;
  async function submit(build, run) {
    if (busy.value || committed.value) return null;
    error.value = "";
    try { payload ||= JSON.parse(JSON.stringify(build())); }
    catch (reason) { error.value = reason.message; return null; }
    busy.value = true;
    let result;
    try { result = await run(payload); }
    catch (reason) { result = { ok: false, message: reason.message }; }
    finally { busy.value = false; }
    if (!result.ok) {
      error.value = result.message;
      uncertain.value = !result.code;
      if (!uncertain.value) payload = undefined;
      return result;
    }
    committed.value = true;
    uncertain.value = false;
    error.value = result.refreshRequired ? result.message : "";
    return result;
  }
  function reset() { if (!busy.value) { payload = undefined; committed.value = false; uncertain.value = false; error.value = ""; } }
  return { busy, committed, uncertain, leaveBlocked, error, submit, reset };
}
