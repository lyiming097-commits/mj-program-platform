<script setup>
import { computed, nextTick, ref, useId, watch } from 'vue';
const props = defineProps({ account: { type: Object, required: true }, field: { type: String, required: true }, label: String, editor: { type: Object, required: true }, editable: Boolean, disabled: Boolean });
const input = ref(null), trigger = ref(null), controlId = useId();
const active = computed(() => props.editor.editing?.accountId === props.account.id && props.editor.editing?.field === props.field);
const display = computed(() => props.account[props.field] || '未填写');
watch(active, async (value, previous) => { await nextTick(); if (value) { input.value?.focus({ preventScroll: true }); input.value?.select?.(); } else if (previous && !props.editor.editing) { requestAnimationFrame(() => { if (!props.editor.editing && trigger.value?.isConnected) trigger.value.focus({ preventScroll: true }); }); } });
</script>
<template>
  <form v-if="active" data-account-field-editor class="account-field-editor" :aria-label="`编辑${label}`" :aria-busy="editor.busy" @submit.prevent="editor.submit()" @keydown.esc.stop.prevent="editor.cancel()">
    <label class="sr-only" :for="controlId">{{ label }}</label>
    <input :id="controlId" ref="input" v-model="editor.editing.value" :maxlength="field === 'name' ? 200 : 100" :required="field === 'name'" :disabled="disabled || editor.busy" :aria-invalid="!!editor.error" :aria-describedby="editor.error ? `${controlId}-error` : undefined" autocomplete="off" @keydown.enter="$event.isComposing && $event.preventDefault()"/>
    <div class="account-field-actions"><button type="submit" :disabled="disabled || editor.busy">{{ editor.busy ? '保存中…' : '保存' }}</button><button type="button" :disabled="disabled || editor.busy" @click="editor.cancel()">取消</button></div>
    <p v-if="editor.error" :id="`${controlId}-error`" class="account-field-error" role="alert">{{ editor.error }}</p>
  </form>
  <button v-else-if="editable" ref="trigger" type="button" class="account-field-trigger" :title="display" :disabled="disabled || editor.busy" :aria-label="`编辑 ${account.username} 的${label}`" @click="editor.request(account, field)">{{ display }}</button>
  <span v-else class="account-field-value" :title="display">{{ display }}</span>
</template>
<style scoped>
.account-field-editor{--account-edit-gap:6px;display:flex;flex-direction:column;gap:var(--account-edit-gap);min-width:0}
.account-field-editor input{width:100%;min-width:0;box-sizing:border-box;border:1px solid var(--mj-border);border-radius:var(--mj-control-radius,6px);background:var(--mj-surface,#fff);color:var(--mj-text);padding:var(--account-edit-gap);font:inherit}
.account-field-actions{display:flex;flex-wrap:wrap;gap:var(--account-edit-gap)}
.account-field-actions button,.account-field-trigger{border:0;background:transparent;padding:0;font:inherit;cursor:pointer;color:var(--mj-primary,#2563eb);text-align:left}
.account-field-trigger,.account-field-value{display:block;max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.account-field-trigger{color:var(--mj-text)}
.account-field-trigger:hover{color:var(--mj-primary,#2563eb)}
.account-field-editor :focus-visible,.account-field-trigger:focus-visible{outline:2px solid var(--mj-primary,#2563eb);outline-offset:2px}
.account-field-error{color:var(--mj-danger,#dc2626);font-size:var(--mj-caption-size,12px);white-space:normal}
button:disabled{opacity:.55;cursor:default}
</style>
