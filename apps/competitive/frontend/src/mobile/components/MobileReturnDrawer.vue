<script setup>
import { MessageSquareMore } from "lucide-vue-next";
import { computed, shallowRef, watch } from "vue";
import AppDrawer from "@/shared/AppDrawer.vue";
import UnsavedChangesDialog from "@/shared/UnsavedChangesDialog.vue";
const props = defineProps({ open: Boolean, initialValue: { type: String, default: "" }, busy: Boolean }); const emit = defineEmits(["close", "confirm"]); const value = shallowRef(""); const error = shallowRef(""); const discardOpen = shallowRef(false); const dirty = computed(() => value.value !== props.initialValue);
watch(() => props.open, (open) => { if (open) { value.value = props.initialValue; error.value = ""; } }, { immediate: true });
function submit() { const comment = value.value.trim(); if (!comment) { error.value = "请填写补充原因或审核意见"; return; } emit("confirm", comment); }
function requestClose() { if (props.busy) return; if (dirty.value) discardOpen.value = true; else emit("close"); }
function discardAndClose() { value.value = props.initialValue; error.value = ""; discardOpen.value = false; emit("close"); }
</script>
<template><AppDrawer :open="open" title="退回补充" mobile @close="requestClose"><div class="return-intro"><MessageSquareMore :size="18" /><div><b>补充原因 / 审核意见</b><p>说明需要业务员补充、核实或修改的内容</p></div></div><label class="field-label">审核意见<span>*</span></label><textarea v-model="value" :disabled="busy" maxlength="2000" rows="8" placeholder="例如：请补充现场照片、产品报价依据，并核实适用地区。" @input="error = ''" /><div class="meta"><span>{{ error }}</span><small>{{ value.length }}/2000</small></div><template #footer><button type="button" class="btn" :disabled="busy" @click="requestClose">取消</button><button type="button" class="btn return-button" :disabled="busy" @click="submit">{{ busy ? '正在退回...' : '确认退回' }}</button></template></AppDrawer><UnsavedChangesDialog :open="discardOpen" mobile @cancel="discardOpen = false" @confirm="discardAndClose" /></template>
<style scoped>
.return-intro { display: flex; align-items: center; gap: 9px; border: 1px solid #fde68a; border-radius: 7px; background: #fffbeb; padding: 10px; color: #d97706; }.return-intro b { color: #334155; font-size: 11px; }.return-intro p { margin: 3px 0 0; color: #64748b; font-size: 9px; }.field-label { display: block; margin-top: 14px; color: #475569; font-size: 10px; font-weight: 700; }.field-label span { margin-left: 3px; color: #e11d48; }.return-intro + .field-label + textarea { width: 100%; min-height: 180px; margin-top: 7px; resize: vertical; border: 1px solid #d9e1ea; border-radius: 7px; outline: 0; background: #fffbf5; padding: 10px; font-size: 13px; line-height: 1.55; }.meta { display: flex; justify-content: space-between; margin-top: 5px; }.meta span { color: #e11d48; font-size: 9px; }.meta small { color: #94a3b8; font-size: 9px; }.return-button { border-color: #dc2626; background: #dc2626; color: #fff; }
</style>
