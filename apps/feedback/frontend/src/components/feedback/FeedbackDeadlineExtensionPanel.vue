<script setup>
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { apiGet, apiPost } from "@/api";
import FeedbackProcessActionDialog from "./FeedbackProcessActionDialog.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import { normalizeFeedbackItem, richTextToPlainText } from "@/lib/feedback";

const props = defineProps({ item: Object, disabled: Boolean, suspended: Boolean });
const emit = defineEmits(["dirty-change", "saving-change", "open-change", "item-updated"]);
const state = ref(null), loading = ref(false), loadError = ref("");
const mode = ref(""), date = ref(""), reason = ref(""), error = ref(""), saving = ref(false), discard = ref(false);
const dirty = computed(() => Boolean(mode.value && (date.value || richTextToPlainText(reason.value))));
const pending = computed(() => state.value?.pending);
const canRequest = computed(() => state.value?.canRequest || (state.value?.supported === false && props.item?.availableProcessActions?.includes("completed")));
let generation = 0, disposed = false, attempt = null;
watch(dirty, value => emit("dirty-change", value), { immediate: true });
watch(mode, value => emit("open-change", Boolean(value)));
watch([date, reason], () => { error.value = ""; });
async function load() {
  const sequence = ++generation;
  loading.value = true; loadError.value = "";
  try {
    const result = await apiGet(`/api/feedback/items/${props.item.id}/deadline-extension`);
    if (!disposed && sequence === generation) state.value = result?.supported ? result : { supported: false };
  } catch (failure) {
    if (disposed || sequence !== generation) return;
    if (failure?.status === 404) state.value = { supported: false };
    else loadError.value = failure?.message || "延期处理读取失败";
  } finally { if (!disposed && sequence === generation) loading.value = false; }
}
watch(() => [props.item?.id, props.item?.updatedAt], load, { immediate: true });
function open(action) {
  if (saving.value || props.disabled || props.suspended) return;
  mode.value = action; date.value = ""; reason.value = ""; error.value = ""; attempt = null;
}
function close(force = false) {
  if (saving.value) return;
  if (dirty.value && !force) { discard.value = true; return; }
  mode.value = ""; date.value = ""; reason.value = ""; discard.value = false;
}
async function submit(action = mode.value) {
  if (saving.value || props.disabled || props.suspended) return;
  if (!state.value?.supported) { error.value = "延期日期认可功能尚未发布，当前仅可预览填写。"; return; }
  if (action === "request" && !/^\d{4}-\d{2}-\d{2}$/.test(date.value)) { error.value = "请填写有效的预计完成时间"; return; }
  if (action === "reject" && !richTextToPlainText(reason.value)) { error.value = "请填写暂不认可的原因"; return; }
  const payload = { action, date: date.value, reason: richTextToPlainText(reason.value),
    extensionId: pending.value?.id, revision: pending.value?.revision, expectedUpdatedAt: props.item.updatedAt };
  const fingerprint = JSON.stringify(payload);
  if (!attempt || attempt.fingerprint !== fingerprint) attempt = { fingerprint, requestId: crypto.randomUUID() };
  saving.value = true; emit("saving-change", true); error.value = "";
  const itemId = props.item.id;
  try {
    const result = await apiPost(`/api/feedback/items/${itemId}/deadline-extension`, { ...payload, requestId: attempt.requestId });
    if (disposed || props.item.id !== itemId) return;
    if (!result?.item?.id || !result?.extension?.supported) throw new Error("延期处理结果格式错误，请重新读取任务");
    state.value = result.extension;
    mode.value = ""; date.value = ""; reason.value = ""; attempt = null;
    emit("item-updated", normalizeFeedbackItem(result.item));
  } catch (failure) { if (!disposed && props.item.id === itemId) error.value = failure?.message || "延期处理失败，请重试"; }
  finally { if (!disposed) { saving.value = false; emit("saving-change", false); } }
}
onBeforeUnmount(() => { disposed = true; generation++; emit("dirty-change", false); emit("saving-change", false); emit("open-change", false); });
</script>

<template>
  <section v-if="canRequest || pending || loadError || loading" class="rounded-lg border border-slate-200 bg-white p-4" aria-label="延期处理">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h3 class="text-sm font-semibold text-slate-800">{{ pending ? '需要处理：延期日期待认可' : '延期处理' }}</h3>
        <p v-if="pending" class="mt-2 text-sm text-slate-700">申请预计完成日期：<strong>{{ pending.date }}</strong></p>
        <p class="mt-1 text-xs text-slate-500">延期需经认可后生效；等待认可期间仍可提交办结。</p>
        <p v-if="pending?.rejectionReason" class="mt-2 text-sm text-amber-700">暂不认可原因：{{ pending.rejectionReason }}</p>
      </div>
      <div class="flex flex-wrap gap-2">
        <button v-if="canRequest" type="button" class="rounded-md border border-blue-200 bg-white px-3 py-2 text-sm font-medium text-blue-700 disabled:opacity-50" :disabled="disabled || saving || loading" @click="open('request')">申请延期</button>
        <button v-if="state?.canApprove" type="button" class="rounded-md bg-blue-600 px-3 py-2 text-sm font-semibold text-white disabled:opacity-50" :disabled="disabled || saving || loading" @click="submit('approve')">认可延期日期</button>
        <button v-if="state?.canReject" type="button" class="rounded-md border border-slate-200 px-3 py-2 text-sm text-slate-600 disabled:opacity-50" :disabled="disabled || saving || loading" @click="open('reject')">暂不认可</button>
      </div>
    </div>
    <p v-if="loading" class="mt-2 text-xs text-slate-500" role="status">正在读取延期处理…</p>
    <div v-if="loadError" class="mt-2 text-sm text-red-600" role="alert">{{ loadError }} <button type="button" class="underline" @click="load">重新读取</button></div>
    <p v-if="error && !mode" class="mt-2 text-sm text-red-600" role="alert">{{ error }}</p>
  </section>
  <FeedbackProcessActionDialog :open="Boolean(mode)" :accepting="mode === 'request'" :estimated-date="date"
    :expected-date="item.expectedCompletionDate" :title="mode === 'request' ? '申请延期' : '暂不认可延期'"
    date-submit-label="提交延期申请" date-busy-label="提交中..." date-introduction="填写新的预计完成日期，提交发起人认可"
    field-label="暂不认可的原因" submit-label="提交意见" :model-value="reason"
    :busy="saving" :suspended="suspended || discard" :error="error"
    @update:estimated-date="date = $event" @update:model-value="reason = $event" @cancel="close()" @submit="submit()" />
  <UnsavedChangesDialog :open="discard" :layer="320" @cancel="discard = false" @confirm="close(true)" />
</template>
