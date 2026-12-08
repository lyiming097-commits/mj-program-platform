<script setup>
import { CalendarClock } from "lucide-vue-next";
import { computed, shallowRef, watch } from "vue";
import AppDrawer from "@/shared/AppDrawer.vue";
import UnsavedChangesDialog from "@/shared/UnsavedChangesDialog.vue";
const props = defineProps({ open: Boolean, busy: Boolean }); const emit = defineEmits(["close", "confirm"]); const expires = shallowRef(""); const initialExpires = shallowRef(""); const discardOpen = shallowRef(false);
function dateString(value) { return `${value.getFullYear()}-${String(value.getMonth()+1).padStart(2,'0')}-${String(value.getDate()).padStart(2,'0')}`; }
const minimum = computed(() => { const value = new Date(); value.setDate(value.getDate()+1); return dateString(value); });
const dirty = computed(() => expires.value !== initialExpires.value);
watch(() => props.open, (open) => { if (open) { const value = new Date(); value.setFullYear(value.getFullYear()+1); initialExpires.value = dateString(value); expires.value = initialExpires.value; discardOpen.value = false; } }, { immediate: true });
function requestClose() { if (props.busy) return; if (dirty.value) discardOpen.value = true; else emit("close"); }
function discardAndClose() { expires.value = initialExpires.value; discardOpen.value = false; emit("close"); }
</script>
<template><AppDrawer :open="open" title="延长时间" mobile @close="requestClose"><div class="expiry-icon"><CalendarClock :size="21" /></div><h3>选择新的有效期</h3><label>新的有效期<input v-model="expires" type="date" :min="minimum" :disabled="busy" /></label><template #footer><button type="button" class="btn" :disabled="busy" @click="requestClose">取消</button><button type="button" class="btn btn-primary" :disabled="busy || !expires || expires < minimum" @click="emit('confirm', expires)">{{ busy ? '处理中...' : '确认延长' }}</button></template></AppDrawer><UnsavedChangesDialog :open="discardOpen" description="新的有效期尚未提交，退出后将不会保留。" mobile @cancel="discardOpen = false" @confirm="discardAndClose" /></template>
<style scoped>
.expiry-icon { display: grid; width: 44px; height: 44px; place-items: center; border-radius: 7px; background: #eff6ff; color: #2563eb; }.expiry-icon + h3 { margin: 14px 0 0; font-size: 14px; }.expiry-icon + h3 + label { display: block; margin-top: 16px; color: #64748b; font-size: 10px; font-weight: 700; }.expiry-icon + h3 + label input { display: block; width: 100%; height: 44px; margin-top: 7px; border: 1px solid #d9e1ea; border-radius: 6px; outline: 0; padding: 0 10px; color: #334155; font-size: 13px; }
</style>
