<script setup>
import { computed, reactive, ref, watch } from "vue";
import { Award, LoaderCircle, RotateCcw, Send, X } from "@lucide/vue";
import { PlatformDetailDrawer, PlatformSearchSelect, richTextToPlainText } from "@platform-ui";

import { apiGet, apiUpload } from "@/api";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import RewardEmployeePicker from "@/components/reward/RewardEmployeePicker.vue";
import RewardMaterialAttachmentField from "@/components/reward/RewardMaterialAttachmentField.vue";
import RichTextEditor from "@/components/reward/RichTextEditor.vue";
import { loadRewardEmployeeDirectory } from "@/lib/reward-directory";

const props = defineProps({
  open: { type: Boolean, default: false },
  application: { type: Object, default: null },
});
const emit = defineEmits(["close", "saved"]);

const loading = ref(false);
const saving = ref(false);
const initialized = ref(false);
const initialSnapshot = ref("");
const errorMessage = ref("");
const attachmentError = ref("");
const employees = ref([]);
const categories = ref([]);
const orgRevision = ref("");
const pendingAttachments = ref([]);
const removedAttachmentIds = ref([]);
const discardOpen = ref(false);
const draft = reactive({
  title: "",
  categoryId: "",
  urgency: "normal",
  recipientUserId: "",
  approverUserId: "",
  executorUserId: "",
  rewardContentHtml: "",
  applicationNoteHtml: "",
});
const errors = reactive({});

const resubmitting = computed(() => Boolean(props.application?.id));
const categoryOptions = computed(() => categories.value.map((row) => ({ value: String(row.id), label: row.name })));
const existingAttachments = computed(() => (props.application?.attachments || []).filter((row) => !removedAttachmentIds.value.includes(row.id)));

function initialApprover(item) {
  return item?.approvalTasks?.find((task) => task.source === "initial")?.approver || item?.approvalTasks?.[0]?.approver;
}

function attachmentSnapshot() {
  return pendingAttachments.value.map((file) => `${file.name}:${file.size}:${file.lastModified}`);
}

function formSnapshot() {
  return JSON.stringify({
    ...draft,
    pendingAttachments: attachmentSnapshot(),
    removedAttachmentIds: [...removedAttachmentIds.value].sort(),
  });
}

const dirty = computed(() => initialized.value && formSnapshot() !== initialSnapshot.value);

function resetDraft() {
  const item = props.application;
  draft.title = item?.title || "";
  draft.categoryId = item?.category?.id ? String(item.category.id) : "";
  draft.urgency = item?.urgency || "normal";
  draft.recipientUserId = item?.recipient?.userId || "";
  draft.approverUserId = initialApprover(item)?.userId || "";
  draft.executorUserId = item?.executor?.userId || "";
  draft.rewardContentHtml = item?.rewardContentHtml || "";
  draft.applicationNoteHtml = item?.applicationNoteHtml || "";
  pendingAttachments.value = [];
  removedAttachmentIds.value = [];
  errorMessage.value = "";
  attachmentError.value = "";
  discardOpen.value = false;
  Object.keys(errors).forEach((key) => delete errors[key]);
  initialized.value = true;
  initialSnapshot.value = formSnapshot();
}

async function loadOptions() {
  loading.value = true;
  errorMessage.value = "";
  try {
    const [directory, categoryData] = await Promise.all([
      loadRewardEmployeeDirectory(),
      apiGet("/api/reward/categories"),
    ]);
    employees.value = Array.isArray(directory?.items) ? directory.items : [];
    categories.value = Array.isArray(categoryData?.items) ? categoryData.items : [];
    orgRevision.value = String(directory?.orgRevision || "");
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : "表单选项加载失败";
  } finally {
    loading.value = false;
  }
}

function validate() {
  Object.keys(errors).forEach((key) => delete errors[key]);
  if (!draft.title.trim()) errors.title = "请填写申请标题";
  if (!draft.recipientUserId) errors.recipientUserId = "请选择奖励对象";
  if (!draft.approverUserId) errors.approverUserId = "请选择审批人";
  if (!draft.executorUserId) errors.executorUserId = "请选择执行人";
  if (!richTextToPlainText(draft.rewardContentHtml)) errors.rewardContentHtml = "请填写奖励内容";
  if (!richTextToPlainText(draft.applicationNoteHtml)) errors.applicationNoteHtml = "请填写申请说明";
  return !Object.keys(errors).length;
}

async function save() {
  if (saving.value || loading.value || !validate()) return;
  saving.value = true;
  errorMessage.value = "";
  attachmentError.value = "";
  const submissionAction = resubmitting.value ? "resubmit_materials" : "create";
  const payload = {
    title: draft.title.trim(),
    categoryId: draft.categoryId || null,
    urgency: draft.urgency,
    rewardContentHtml: draft.rewardContentHtml,
    applicationNoteHtml: draft.applicationNoteHtml,
    ...(resubmitting.value ? {
      action: "resubmit_materials",
      expectedWorkflowState: props.application.workflowState,
      expectedUpdatedAt: props.application.updatedAt,
      retainedAttachmentIds: existingAttachments.value.map((row) => row.id),
    } : {
      recipientUserId: draft.recipientUserId,
      approverUserId: draft.approverUserId,
      executorUserId: draft.executorUserId,
      orgRevision: orgRevision.value,
    }),
  };
  const formData = new FormData();
  formData.append("payload", JSON.stringify(payload));
  pendingAttachments.value.forEach((file) => formData.append("attachments", file));
  try {
    const data = await apiUpload(
      resubmitting.value ? `/api/reward/applications/${props.application.id}/actions` : "/api/reward/applications",
      formData,
      { timeoutMs: 15 * 60 * 1000 },
    );
    if (!data?.item?.id) throw new Error("奖励申请保存结果格式错误");
    initialized.value = false;
    emit("saved", {
      item: data.item,
      record: data.record || null,
      action: submissionAction,
    });
  } catch (error) {
    errorMessage.value = Number(error?.status || 0) === 413
      ? "材料附件合计不能超过 500 MiB"
      : error instanceof Error ? error.message : "奖励材料提交失败";
  } finally {
    saving.value = false;
  }
}

function removeExisting(attachment) {
  if (attachment?.id && !removedAttachmentIds.value.includes(attachment.id)) {
    removedAttachmentIds.value = [...removedAttachmentIds.value, attachment.id];
  }
}

function requestClose() {
  if (saving.value) return;
  if (dirty.value) {
    discardOpen.value = true;
    return;
  }
  initialized.value = false;
  emit("close");
}

function confirmDiscard() {
  discardOpen.value = false;
  initialized.value = false;
  emit("close");
}

watch(() => [props.open, props.application?.id, props.application?.updatedAt], ([open]) => {
  if (!open) {
    discardOpen.value = false;
    initialized.value = false;
    return;
  }
  resetDraft();
  loadOptions();
}, { immediate: true });
</script>

<template>
  <PlatformDetailDrawer :open="open" labelled-by="reward-form-title" :suspended="discardOpen" @close="requestClose">
    <header class="z-10 flex shrink-0 items-start gap-3 border-b border-slate-100 bg-white px-5 py-4 shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)] sm:px-6 sm:py-5">
      <span class="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-blue-50 text-blue-600"><Award class="h-5 w-5" aria-hidden="true" /></span>
      <div class="min-w-0 flex-1">
        <h1 id="reward-form-title" class="line-clamp-1 text-lg font-semibold text-slate-950">{{ resubmitting ? "补充奖励材料" : "填写奖励材料" }}</h1>
        <p class="mt-1 text-sm text-slate-500">{{ resubmitting ? `更新第 ${application.materialVersion + 1} 版材料后重新进入审批` : "指定审批人、执行人和奖励对象" }}</p>
      </div>
      <button type="button" class="icon-button" aria-label="关闭奖励材料表单" title="关闭" :disabled="saving" @click="requestClose"><X class="h-4 w-4" /></button>
    </header>

    <div v-if="loading" class="flex min-h-[300px] flex-1 items-center justify-center gap-2 text-sm text-slate-400" role="status"><LoaderCircle class="h-4 w-4 animate-spin text-blue-600" />正在加载人员和分类...</div>
    <form v-else class="flex min-h-0 flex-1 flex-col overflow-hidden" @submit.prevent="save">
      <div v-if="errorMessage" class="shrink-0 border-b border-red-100 bg-red-50 px-5 py-3 text-sm text-red-700 sm:px-6" role="alert">{{ errorMessage }}<button v-if="!employees.length" type="button" class="ml-3 inline-flex items-center gap-1 font-semibold text-blue-700 underline" @click="loadOptions"><RotateCcw class="h-3.5 w-3.5" />重新加载</button></div>
      <div class="reward-form-drawer-scroll flex-1 space-y-4 overflow-y-auto p-4 sm:p-6">
        <section class="min-w-0 rounded-lg border border-slate-200 bg-white p-4 shadow-sm sm:p-5" aria-labelledby="reward-material-basic-heading" data-ai-section="reward.material.basic">
          <h2 id="reward-material-basic-heading" class="mb-4 text-sm font-bold text-slate-900">基本信息</h2>
          <div class="grid gap-4 md:grid-cols-2 md:items-start">
            <div class="min-w-0 md:col-span-2">
              <label for="reward-title" class="mb-2 block text-sm font-semibold text-slate-800">申请标题 <span class="text-red-500">*</span></label>
              <input id="reward-title" v-model="draft.title" type="text" maxlength="200" class="h-11 w-full rounded-lg border bg-white px-3 text-sm text-slate-900 outline-none placeholder:text-slate-400" :class="errors.title ? 'border-red-400 ring-2 ring-red-100' : 'border-slate-200 focus:border-blue-400 focus:ring-2 focus:ring-blue-100'" placeholder="请输入申请标题" :disabled="saving" :aria-invalid="Boolean(errors.title)" :aria-describedby="errors.title ? 'reward-title-error' : undefined" data-ai-action="reward.application.title" />
              <p v-if="errors.title" id="reward-title-error" class="mt-1.5 text-xs text-red-600">{{ errors.title }}</p>
            </div>
            <div class="min-w-0"><label for="reward-category" class="mb-2 block text-sm font-semibold text-slate-800">奖励分类</label><PlatformSearchSelect v-model="draft.categoryId" input-id="reward-category" :options="categoryOptions" aria-label="奖励分类" placeholder="请选择分类" search-placeholder="搜索分类" empty-text="暂无匹配分类" :disabled="saving" /></div>
            <div class="min-w-0"><label for="reward-urgency" class="mb-2 block text-sm font-semibold text-slate-800">紧迫程度</label><select id="reward-urgency" v-model="draft.urgency" class="h-11 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :disabled="saving"><option value="normal">一般</option><option value="urgent">紧急</option></select></div>
          </div>
        </section>

        <section class="min-w-0 rounded-lg border border-slate-200 bg-white p-4 shadow-sm sm:p-5" aria-labelledby="reward-material-people-heading" data-ai-section="reward.material.people">
          <h2 id="reward-material-people-heading" class="mb-4 text-sm font-bold text-slate-900">相关人员</h2>
          <div class="grid gap-4 md:grid-cols-2 md:items-start">
            <div class="min-w-0"><label for="reward-recipient" class="mb-2 block text-sm font-semibold text-slate-800">奖励对象 <span class="text-red-500">*</span></label><RewardEmployeePicker v-model="draft.recipientUserId" input-id="reward-recipient" :employees="employees" label="奖励对象" placeholder="请选择奖励对象" :invalid="Boolean(errors.recipientUserId)" :described-by="errors.recipientUserId ? 'reward-recipient-error' : ''" :disabled="saving || resubmitting" /><p v-if="errors.recipientUserId" id="reward-recipient-error" class="mt-1.5 text-xs text-red-600" role="alert">{{ errors.recipientUserId }}</p></div>
            <div class="min-w-0"><label for="reward-approver" class="mb-2 block text-sm font-semibold text-slate-800">审批人 <span class="text-red-500">*</span></label><RewardEmployeePicker v-model="draft.approverUserId" input-id="reward-approver" :employees="employees" label="审批人" placeholder="请选择审批人" :invalid="Boolean(errors.approverUserId)" :described-by="errors.approverUserId ? 'reward-approver-error' : ''" :disabled="saving || resubmitting" /><p v-if="errors.approverUserId" id="reward-approver-error" class="mt-1.5 text-xs text-red-600" role="alert">{{ errors.approverUserId }}</p></div>
            <div class="min-w-0 md:col-span-2"><label for="reward-executor" class="mb-2 block text-sm font-semibold text-slate-800">奖励执行人 <span class="text-red-500">*</span></label><RewardEmployeePicker v-model="draft.executorUserId" input-id="reward-executor" :employees="employees" label="奖励执行人" placeholder="请选择执行人" :invalid="Boolean(errors.executorUserId)" :described-by="errors.executorUserId ? 'reward-executor-error' : ''" :disabled="saving || resubmitting" /><p v-if="errors.executorUserId" id="reward-executor-error" class="mt-1.5 text-xs text-red-600" role="alert">{{ errors.executorUserId }}</p></div>
          </div>
        </section>

        <section class="min-w-0 rounded-lg border border-slate-200 bg-white p-4 shadow-sm sm:p-5" aria-labelledby="reward-material-content-heading" data-ai-section="reward.material.content">
          <h2 id="reward-material-content-heading" class="mb-4 text-sm font-bold text-slate-900">奖励内容</h2>
          <label class="mb-2 block text-sm font-semibold text-slate-800" for="reward-content">奖励内容 <span class="text-red-500">*</span></label>
          <RichTextEditor v-model="draft.rewardContentHtml" editor-id="reward-content" aria-label="奖励内容" :aria-describedby="errors.rewardContentHtml ? 'reward-content-error' : ''" :invalid="Boolean(errors.rewardContentHtml)" :disabled="saving" placeholder="填写具体的奖励内容" data-ai-field="reward.material.content" />
          <p v-if="errors.rewardContentHtml" id="reward-content-error" class="mt-1.5 text-xs text-red-600" role="alert">{{ errors.rewardContentHtml }}</p>
        </section>

        <section class="min-w-0 rounded-lg border border-slate-200 bg-white p-4 shadow-sm sm:p-5" aria-labelledby="reward-material-application-note-heading" data-ai-section="reward.material.application-note">
          <h2 id="reward-material-application-note-heading" class="mb-4 text-sm font-bold text-slate-900">申请说明</h2>
          <label class="mb-2 block text-sm font-semibold text-slate-800" for="application-note">申请说明 <span class="text-red-500">*</span></label>
          <RichTextEditor v-model="draft.applicationNoteHtml" editor-id="application-note" aria-label="申请说明" :aria-describedby="errors.applicationNoteHtml ? 'application-note-error' : ''" :invalid="Boolean(errors.applicationNoteHtml)" :disabled="saving" placeholder="填写申请理由、审批依据和相关说明，可粘贴图片" data-ai-field="reward.material.application-note" />
          <p v-if="errors.applicationNoteHtml" id="application-note-error" class="mt-1.5 text-xs text-red-600" role="alert">{{ errors.applicationNoteHtml }}</p>
          <RewardMaterialAttachmentField id="reward-material-attachments" v-model="pendingAttachments" class="mt-5" :existing-attachments="existingAttachments" :disabled="saving" :uploading="saving" :error="attachmentError" @remove-existing="removeExisting" @invalid="attachmentError = $event" @dismiss-error="attachmentError = ''" />
        </section>
      </div>
      <footer class="flex shrink-0 items-center justify-center gap-2 border-t border-slate-100 bg-slate-50 px-5 py-4 sm:px-6">
        <button type="submit" class="primary-button min-w-[128px]" data-ai-action="reward.material.submit" :disabled="saving || loading" :aria-busy="saving"><LoaderCircle v-if="saving" class="h-4 w-4 animate-spin" /><Send v-else class="h-4 w-4" />{{ saving ? "正在提交材料..." : resubmitting ? "重新提交材料" : "提交材料" }}</button>
        <button type="button" class="secondary-button" :disabled="saving" @click="requestClose">取消</button>
      </footer>
    </form>
    <UnsavedChangesDialog :open="discardOpen" title="放弃当前奖励材料？" message="当前填写的内容尚未提交，关闭后本次修改不会保留。" @cancel="discardOpen = false" @confirm="confirmDiscard" />
  </PlatformDetailDrawer>
</template>
