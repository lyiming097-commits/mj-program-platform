import { reactive } from "vue";
import { normalizeRequirementTreeSettings } from "./requirement-tree-display.js";

const defaults = () => ({ hardware: normalizeRequirementTreeSettings(), software: normalizeRequirementTreeSettings() });

export function createRequirementTreePreferenceStore(api) {
  const state = reactive({ settings: defaults(), revision: "", loaded: false, loading: false, saving: false, error: "" });
  const pending = new Map();
  let epoch = 0;
  let reading = null;
  let writing = null;

  function apply(data) {
    state.revision = data.revision;
    for (const kind of ["hardware", "software"]) {
      if (!pending.has(kind)) state.settings[kind] = normalizeRequirementTreeSettings(data.requirementTreeSettings?.[kind]);
    }
    state.loaded = true;
  }
  function load(force = false) {
    if (reading) return reading;
    if (state.loaded && !force) return Promise.resolve(true);
    const requestedEpoch = epoch;
    state.loading = true;
    const request = Promise.resolve().then(() => api.get()).then((data) => {
      if (requestedEpoch !== epoch) return false;
      apply(data);
      state.error = "";
      return true;
    }).catch(() => {
      if (requestedEpoch === epoch) state.error = "用户设置加载失败，请重试";
      return false;
    }).finally(() => {
      if (requestedEpoch === epoch) state.loading = false;
      if (reading === request) reading = null;
    });
    reading = request;
    return request;
  }
  function save() {
    if (writing) return writing;
    const requestedEpoch = epoch;
    state.saving = true;
    const request = Promise.resolve().then(async () => {
      if (!state.loaded && !await load()) return;
      while (requestedEpoch === epoch && pending.size) {
        const [kind, values] = pending.entries().next().value;
        let data;
        try {
          try {
            data = await api.update({ revision: state.revision, kind, settings: values });
          } catch (error) {
            // Rebase only this user's selected display settings. Other preferences
            // and the other demand page retain the server's latest values.
            if (error?.status !== 409 || requestedEpoch !== epoch || !await load(true)) throw error;
            if (requestedEpoch !== epoch) return;
            data = await api.update({ revision: state.revision, kind, settings: pending.get(kind) || values });
          }
        } catch {
          if (requestedEpoch === epoch) state.error = "用户设置保存失败，当前选择尚未保存，请重试";
          return;
        }
        if (requestedEpoch !== epoch) return;
        if (pending.get(kind) === values) pending.delete(kind);
        apply(data);
        state.error = "";
      }
    }).finally(() => {
      if (requestedEpoch === epoch) state.saving = false;
      if (writing === request) writing = null;
    });
    writing = request;
    return request;
  }
  function update(kind, values) {
    const settings = normalizeRequirementTreeSettings(values);
    state.settings[kind] = settings;
    pending.set(kind, settings);
    state.error = "";
    return save();
  }
  function reset() {
    epoch += 1;
    pending.clear();
    reading = null;
    writing = null;
    Object.assign(state, { settings: defaults(), revision: "", loaded: false, loading: false, saving: false, error: "" });
  }
  return { state, load, update, reset, retry: () => pending.size ? save() : load(true) };
}
