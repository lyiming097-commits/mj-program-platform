import { computed, onScopeDispose, ref, toValue, watch } from "vue";
import { matchesDirectorySearchKeyword } from "@platform-ui/directory-search.js";
import { taskApi } from "@/taskApi";

export function matchesDirectoryOption(option, keyword) {
  // Auth does not interpret mixed Chinese/pinyin as a transliteration query.
  const pinyinQuery = /^[a-z0-9\s'-]+$/i.test(String(keyword).trim());
  return matchesDirectorySearchKeyword(keyword, {
    names: [option.label, option.choiceLabel, option.suffixLabel, option.searchText],
    ids: [option.directoryId || option.value],
    pinyin: pinyinQuery ? [option.pinyin] : [],
    pinyinInitials: pinyinQuery ? [option.pinyinInitials] : [],
  });
}

export function directoryOptionFields(item, type = "employee") {
  return {
    directoryType: type,
    directoryId: String(type === "department"
      ? (item.authDepartmentId || item.deptId || item.id || "")
      : (item.userId || item.id || "")),
    pinyin: item.pinyin || "",
    pinyinInitials: item.pinyinInitials || "",
  };
}

// Keep each picker's allowed candidates, order and permission snapshot intact.
// The live search supplies matching IDs; it cannot add out-of-scope candidates
// or replace orgRevision on an in-progress permission draft.
export function useTaskDirectorySearch({ options, query, enabled = true }) {
  const loading = ref(false);
  const error = ref("");
  const matchingIds = ref(new Set());
  const resolvedQuery = ref(null);
  const retrySequence = ref(0);
  const keyword = computed(() => String(toValue(query) || "").trim());
  const hasEmployees = computed(() => toValue(options).some((option) => (
    (option.directoryType || option.type) === "employee"
  )));
  let sequence = 0;

  watch([keyword, () => Boolean(toValue(enabled)), hasEmployees, retrySequence],
    ([search, active, people], _old, onCleanup) => {
      const requestSequence = ++sequence;
      error.value = "";
      resolvedQuery.value = null;
      matchingIds.value = new Set();
      loading.value = Boolean(active && people && search);
      if (!loading.value) return;
      let cancelled = false;
      const timer = setTimeout(async () => {
        try {
          const payload = await taskApi.searchEmployees(search);
          if (requestSequence !== sequence || cancelled) return;
          matchingIds.value = new Set((payload.items || []).map((item) => String(item.userId || item.id || "")));
          resolvedQuery.value = search;
        } catch {
          if (requestSequence !== sequence || cancelled) return;
          error.value = "人员搜索失败，请重试";
        } finally {
          if (requestSequence === sequence && !cancelled) loading.value = false;
        }
      }, 180);
      onCleanup(() => { clearTimeout(timer); cancelled = true; });
    }, { immediate: true, flush: "sync" });

  onScopeDispose(() => { sequence += 1; });
  const filteredOptions = computed(() => {
    const candidates = toValue(options);
    if (!keyword.value) return candidates;
    // No stale first option may be accepted while a new keyword is pending.
    if (hasEmployees.value && (loading.value || error.value || resolvedQuery.value !== keyword.value)) return [];
    return candidates.filter((option) => {
      if ((option.directoryType || option.type) !== "employee") return matchesDirectoryOption(option, keyword.value);
      const personId = option.directoryId || String(option.value || "").replace(/^employee:/, "");
      return matchingIds.value.has(personId);
    });
  });
  return { filteredOptions, loading, error, retry: () => { retrySequence.value += 1; } };
}
