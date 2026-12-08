<script setup>
import { computed, nextTick, ref, useId } from 'vue';

const props = defineProps({
  active: Boolean, disabled: Boolean,
  session: { type: Object, required: true }, actions: { type: Object, required: true },
});
const emit = defineEmits(['session-change']);
const { sourceOptions, currentSourceKey, sourceNotice, sourceSelectionLocked } = props.session;
const ready = computed(() => !props.disabled && props.actions.ready.value);
const canChange = computed(() => !props.disabled && props.actions.canChange.value);
const id = useId(), source = ref(null);
const groups = computed(() => ['修改方案', '正式版本', '空白原型'].map(label => ({
  label, options: sourceOptions.value.filter(option => option.group === label),
})).filter(group => group.options.length));

async function changeSource(event) {
  const key = event.currentTarget.value;
  event.currentTarget.value = currentSourceKey.value;
  if (!canChange.value) return;
  try {
    if (await props.actions.act(() => props.session.selectSource(key), { stash: true })) emit('session-change');
  } catch (error) {
    props.session.reportError(error);
  }
  await nextTick();
  source.value?.focus({ preventScroll: true });
}
</script>

<template>
  <div v-show="active" class="project-edit-sources" :inert="!active || undefined">
    <div class="project-build-toolbar" data-edit-session-controls>
      <label :for="`${id}-source`">编辑来源</label>
      <select :id="`${id}-source`" ref="source" :value="currentSourceKey"
        :disabled="!canChange || sourceSelectionLocked || !sourceOptions.length"
        :aria-describedby="sourceNotice ? `${id}-source-notice` : undefined" @change="changeSource">
        <option v-if="!sourceOptions.some(item => item.key === currentSourceKey)" :value="currentSourceKey" disabled>选择方案或版本</option>
        <optgroup v-for="group in groups" :key="group.label" :label="group.label">
          <option v-for="option in group.options" :key="option.key" :value="option.key">{{ option.name }}</option>
        </optgroup>
      </select>
    </div>
    <p v-if="sourceNotice" :id="`${id}-source-notice`" class="build-source-notice" role="status">
      {{ sourceNotice }}
      <button type="button" class="text-button" :disabled="!ready"
        @click="actions.act(() => session.refreshSources({ restore: true }), { stash: true })">重新读取编辑来源</button>
    </p>
  </div>
</template>

<style scoped>
.project-edit-sources { position:relative; flex:none; background:var(--mj-surface); color:var(--mj-text); }
.project-build-toolbar { display:grid; grid-template-columns:auto minmax(0,1fr); align-items:center; gap:8px; padding:8px 12px; border-bottom:1px solid var(--mj-border); }
.project-build-toolbar label { font-size:12px; white-space:nowrap; color:var(--mj-muted); }
.project-build-toolbar select { min-width:0; width:100%; height:30px; padding:0 7px; font-size:13px; border:1px solid var(--mj-border); border-radius:var(--mj-control-radius,6px); background:var(--mj-surface); color:var(--mj-text); }
.build-source-notice { padding:6px 12px; color:var(--mj-muted); font-size:12px; }
</style>
