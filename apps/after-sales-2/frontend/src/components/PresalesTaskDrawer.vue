<script setup>
import { loginSessionPrincipalKey } from "@/features/dingTalkSessionRecovery";
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from "vue";
import { ArrowLeft, Check, Clock3, FileText, History, ListChecks, Pencil, RotateCcw, Save, Trash2, X } from "@lucide/vue";
import { PlatformDetailDrawer, loginSessionIdentityKey } from "@platform-ui";
import { PresalesDatePicker as PlatformDatePicker } from "@/presalesSelects";
import { PresalesSearchSelect as PlatformSearchSelect } from "@/presalesSelects";
import { PresalesSelect as PlatformSelect } from "@/presalesSelects";
import { serviceApi } from "@/serviceApi";
import AttachmentPanel from "@/components/AttachmentPanel.vue";
import ModalShell from "@/components/ModalShell.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import PresalesTaskUrgencySuggestion from "@/components/PresalesTaskUrgencySuggestion.vue";
import PresalesDeliverables from "@/components/PresalesDeliverables.vue";
import PresalesTaskCollaboration from "@/components/PresalesTaskCollaboration.vue";
import PresalesTaskPageFrame from "@/components/PresalesTaskPageFrame.vue";
import PresalesProjectTag from "@/components/PresalesProjectTag.vue";
import { taskApi, choices, shanghaiDate, TASK_PRIORITIES, TASK_URGENCY_LEVELS, taskUrgencyLevel, supportsTaskUrgency, allowsTaskSelfReview } from "@/presalesTasksApi";
import "@/presales-tasks.css";

const props = defineProps({ platformView:Boolean, collaboration:Boolean, open: Boolean, suspended: Boolean, summaryView: Boolean, pageView: Boolean, pageAfterCreate: Boolean, backLabel: {type:String,default:"返回任务中心"}, reminderBusy: Boolean, initialTab: { type:String, default:"info" }, taskId: { type: [Number,String], default:null }, defaultNodeId: {type:[Number,String],default:""}, defaultProjectId: { type: [Number,String], default:"" }, options: {type:Object,default:null}, session: {type:Object,default:null} });
const emit = defineEmits(["close","changed","dirty-change","busy-change","remind","open-project","tab-change","created"]);
const pendingFiles = ref([]), createdForPage = ref(null);
const createCategories = [{value:"方案设计",label:"概念方案"},{value:"效果图",label:"效果图方案"},{value:"平面设计",label:"视觉方案"},{value:"施工图",label:"施工图"},{value:"设备方案",label:"强弱电"},{value:"投标支持",label:"投标配合"},{value:"技术支持",label:"实施过程配合"},{value:"维护",label:"验收竣工"}];
function selectFiles(files) {
  for (const file of files) {
    if (!/\.(pdf|dwg|jpg|jpeg|png)$/i.test(file.name) || file.size > 10 * 1024 * 1024) { error.value="请选择 PDF、DWG、JPG、PNG 文件，单个最大 10MB。"; continue; }
    pendingFiles.value.push(file);
  }
}
const collaborationRef=ref(null),collaborationDirty=ref(false),collaborationBusy=ref(false),discussion=ref([]),collaborationEnabled=ref(false);
const row = ref(null), logs = ref([]), reviews = ref([]), localId = ref(null), tab = ref("info");
const timeline = computed(() => {
  const events=[];
  if(row.value?.createdAt)events.push({key:"created",at:row.value.createdAt,author:row.value.createdByName || '',action:"创建任务",title:"任务创建",text:row.value.code || ""});
  for(const review of reviews.value){
    events.push({key:`submit-${review.id}`,at:review.submittedAt,author:review.submittedName,action:`提交第 ${review.attempt} 次审核`,title:`${review.submittedName || '提交人'}提交第 ${review.attempt} 次审核`,text:`提交快照包含 ${review.snapshot?.archiveIds?.length || 0} 份存档、${review.snapshot?.workLogIds?.length || 0} 条工时记录。`,tab:"reviews"});
    if(review.decidedAt){
      const author=review.decidedName || (review.result==='withdrawn' ? review.submittedName : review.reviewerName);
      const action=({approved:'审核通过',rejected:'退回修改',withdrawn:'撤回审核'})[review.result] || '处理审核';
      events.push({key:`review-${review.id}`,at:review.decidedAt,author,action,title:`${author || '处理人'}${action}`,text:review.opinion || "未填写意见",state:review.result,tab:"reviews"});
    }
  }
  for(const log of logs.value)events.push({key:`log-${log.id}`,at:log.createdAt || log.workDate,author:log.contributorName,action:`登记 ${log.hours} 小时`,title:`${log.contributorName || '填报人'}登记 ${log.hours} 小时`,text:`工作日期：${log.workDate}。${log.note || ''}${log.voidedAt ? '（已作废，不计入工时）' : ''}`,tab:"logs"});
  for(const comment of discussion.value)events.push({key:`comment-${comment.id}`,at:comment.createdAt,author:comment.authorName,action:comment.kind==='submission'?'提交成果':'回复',title:`${comment.authorName || '未记录人员'}${comment.kind==='submission'?'提交成果':'回复'}`,text:comment.text});
  return events.filter(event=>event.at).sort((a,b)=>String(b.at).localeCompare(String(a.at)));
});
const loading = ref(false), saving = ref(false), attachmentBusy = ref(false), refreshingFiles = ref(false), previewOpen = ref(false),
  coreBusy = computed(() => saving.value || attachmentBusy.value || refreshingFiles.value), busy = computed(() => coreBusy.value || collaborationBusy.value || deliverableBusy.value), editing = ref(false), error = ref(""), success = ref("");
const needsReload = ref(false), fields = ref({}), employees = ref([]), directoryLoading = ref(false), directoryError = ref("");
const draft = reactive({}), saved = ref("");
const attachmentRevision = ref(0);
const relations = ref(null), relationsError = ref(""), relationsLoading = ref(false);
let relationSequence = 0;
const logDraft = reactive({ workDate: shanghaiDate(), hours: "", note: "" });
const opinion = ref(""), confirmAction = ref(null), discardOpen = ref(false);
let discardAction = null, sequence = 0, disposed = false, retryLog = null;
const identity = computed(() => (props.platformView || props.collaboration) ? loginSessionPrincipalKey(props.session) : loginSessionIdentityKey(props.session));
const userId = computed(() => String(props.session?.userId || ""));
const creating = computed(() => !localId.value);
const createFormOpen = computed(()=>creating.value || Boolean(props.platformView && createdForPage.value));
const logBaseline = ref(JSON.stringify(logDraft));
const dirty = computed(() => props.open && ((editing.value && (JSON.stringify(draft) !== saved.value || pendingFiles.value.length > 0)) || JSON.stringify(logDraft) !== logBaseline.value || Boolean(opinion.value) || collaborationDirty.value || deliverableDirty.value));
const deliverablePane=ref(null),deliverableDirty=ref(false),deliverableBusy=ref(false);
const locked = computed(() => !row.value || row.value.abilities?.canEdit === false || ["pending_review","completed","cancelled"].includes(row.value.status));
const canEdit = computed(() => !locked.value && !busy.value && !loading.value && !needsReload.value);
const canContribute=computed(()=>row.value && (row.value.abilities?.canWorkLog ?? !['pending_review','completed','cancelled'].includes(row.value.status)) && !busy.value && !needsReload.value);
const rejected = computed(() => row.value?.status === 'in_progress' && row.value?.reviewStatus === 'rejected');
const currentReview = computed(() => reviews.value.find(r => r.id === row.value?.currentReviewId));
const assigneeDepartments = computed(() => (employees.value.find(person => String(person.userId) === String(row.value?.assigneeUserId))?.departments || []).map(department => department.name).filter(Boolean).join(" / "));
const canRemind = computed(() => row.value?.assigneeUserId && (row.value.abilities?.canRemind ?? row.value.abilities?.canTransition !== false) && !["completed","cancelled"].includes(row.value.status) && !needsReload.value);
const canReview = computed(() => row.value?.supportedTaskCapabilities?.includes('roleActionsV1') ? row.value.abilities?.canApprove===true : !props.platformView && row.value?.status === "pending_review" && userId.value === row.value?.reviewerUserId && row.value?.abilities?.canTransition !== false);
const canWithdraw = computed(() => row.value?.supportedTaskCapabilities?.includes('roleActionsV1') ? row.value.abilities?.canWithdraw===true : !props.platformView && row.value?.status === "pending_review" && userId.value === currentReview.value?.submittedBy);
const projectOptions = computed(() => (props.options?.projects || []).map(p => ({ value:String(p.id), label:p.name })));
const employeeOptions = computed(() => employees.value.map(p => ({ value:String(p.userId), label:p.name,
  pinyin:p.pinyin, pinyinInitials:p.pinyinInitials,
  description:(p.departments || []).map(d=>d.name).join(" / "), searchText:p.departmentPathText || "" })));
const assigneeOptions = computed(() => employeeOptions.value.filter(p => p.value !== draft.reviewerUserId || allowsTaskSelfReview(props.options, p.value)));
const reviewerOptions = computed(() => employeeOptions.value.filter(p => p.value !== draft.assigneeUserId || allowsTaskSelfReview(props.options, p.value)));
const submitLabel = computed(() => row.value?.requiresReview ? "提交审核" : "完成任务");
const statusActions = computed(() => {
  const actions = [];
  if (row.value?.abilities?.canTransition === false) return actions;
  if (row.value?.status === "not_started") actions.push(["start","开始任务"]);
  if (row.value?.status === "in_progress") actions.push(["pause","暂停"], [row.value.requiresReview ? "submit":"complete",submitLabel.value]);
  if (row.value?.status === "paused") actions.push(["resume","继续任务"]);
  if (["not_started","in_progress","paused"].includes(row.value?.status)) actions.push(["cancel","取消任务"]);
  if (["completed","cancelled"].includes(row.value?.status)) actions.push(["reopen","重新打开"]);
  if (canWithdraw.value) actions.push(["withdraw","撤回审核"]);
  if(row.value?.supportedTaskCapabilities?.includes('roleActionsV1')) {
    const keys={start:'canStart',pause:'canPause',resume:'canResume',submit:'canSubmit',complete:'canComplete',cancel:'canCancel',reopen:'canReopen',withdraw:'canWithdraw'};
    return actions.filter(([key])=>row.value.abilities?.[keys[key]]===true);
  }
  return props.platformView ? [] : actions;
});
const titles = { attachment:"删除附件", delete:"删除任务", void:"作废工时", start:"开始任务", pause:"暂停任务", resume:"继续任务",
  cancel:"取消任务", reopen:"重新打开任务", submit:"提交审核", complete:"完成任务", approve:"审核通过", reject:"退回修改", withdraw:"撤回审核" };
watch(dirty, value => emit("dirty-change", value), { immediate:true });
watch(busy, value => emit("busy-change", value));
function resetLog() {
  Object.assign(logDraft, {workDate:shanghaiDate(),hours:"",note:""});
  logBaseline.value = JSON.stringify(logDraft); retryLog = null;
}
function seed(item) {
  Object.keys(draft).forEach(key => delete draft[key]);
  Object.assign(draft, { projectId:String(item?.projectId || props.defaultProjectId || ""), title:item?.title || "", description:item?.description || "",
    ...(props.platformView ? {urgencyLevel:taskUrgencyLevel(item)} : {}),
    category:item?.category || "其他", priority:item?.priority || "normal", urgency:item?.urgency || "一般",
    assigneeUserId:item?.assigneeUserId || "", reviewerUserId:item?.reviewerUserId || "",
    parentId:String(item?.parentId || ""), nodeId:String(item?.nodeId || (!item ? props.defaultNodeId : "") || ""), roundId:item?.roundId || "",
    requiresReview:item?.requiresReview ?? true, plannedStartDate:item?.plannedStartDate || "", plannedEndDate:item?.plannedEndDate || "" });
  saved.value = JSON.stringify(draft); fields.value = {};
}
function discard() {
  deliverablePane.value?.discard();deliverableDirty.value=false;
  collaborationRef.value?.discard();collaborationDirty.value=false;
  pendingFiles.value = []; editing.value = false; opinion.value = ""; resetLog(); saved.value = JSON.stringify(draft);
  confirmAction.value = null; discardOpen.value = false; discardAction = null;
  emit("dirty-change",false);
}
function guard(action) {
  if (busy.value) return;
  if (dirty.value) { discardAction = action; discardOpen.value = true; }
  else action();
}
function confirmDiscard() {
  const action = discardAction;
  discard(); action?.();
}
function requestClose() { guard(() => { discard(); emit("close"); }); }
async function directory() {
  const seq = sequence;
  directoryLoading.value = true; directoryError.value = "";
  try {
    const result = await taskApi.employees();
    if (seq === sequence && !disposed) employees.value = result.items || [];
  } catch(reason) { if(seq === sequence) directoryError.value = reason.message || "人员目录读取失败"; }
  finally { if(seq === sequence) directoryLoading.value = false; }
}
async function detail() {
  const seq = ++sequence, who = identity.value;
  loading.value = true; error.value = "";
  try {
    const result = await taskApi.detail(localId.value);
    if (seq !== sequence || who !== identity.value || disposed || !props.open) return;
    row.value = result.item; logs.value = result.workLogs || []; reviews.value = result.reviews || []; collaborationEnabled.value=result.collaboration?.enabled===true;
    if(props.pageView){await nextTick();document.getElementById("as-task-drawer-title")?.focus({preventScroll:true});}
    needsReload.value = false; seed(result.item);
  } catch(reason) {
    if(seq === sequence && who === identity.value) {
      if ([403,404].includes(Number(reason.status))) {
        discard(); row.value = null; logs.value = []; reviews.value = []; discussion.value=[]; collaborationEnabled.value=false; relations.value = null; seed(null);
      }
      error.value = reason.message || "任务详情读取失败"; needsReload.value = true;
    }
  } finally { if(seq === sequence) loading.value = false; }
}
function reload() {
  guard(() => { editing.value = false; opinion.value = ""; resetLog(); void detail(); });
}
function beginEdit() { seed(row.value); editing.value = true; success.value = ""; void directory(); }
watch(() => props.open, async open => {
  sequence++; refreshingFiles.value=false; discard(); error.value = success.value = ""; row.value = null; logs.value = []; reviews.value = [];discussion.value=[];collaborationEnabled.value=false;
  needsReload.value = false; tab.value = ["info","logs","reviews","files"].includes(props.initialTab) ? props.initialTab : "info"; relations.value = null; relationsError.value = ""; employees.value = []; directoryError.value = "";
  if (!open) return;
  createdForPage.value = null;
  localId.value = props.taskId || null;
  if (localId.value) await detail();
  else { seed(null); draft.category="方案设计"; draft.plannedStartDate=shanghaiDate(); draft.requiresReview=false; saved.value=JSON.stringify(draft); editing.value = true; loading.value = false; }
  if (props.open) void directory();
}, { immediate:true });
watch(identity, () => { sequence++; discard(); row.value = null; emit("close"); });
watch(tab, value => { if (props.pageView) emit("tab-change",value); });
watch(() => props.initialTab, value => { if (!dirty.value && !busy.value && ["info","logs","reviews","files"].includes(value)) tab.value=value; });
const parentOptions = computed(() => (relations.value?.tasks || []).filter(t => t.id !== localId.value && !["completed","cancelled","pending_review"].includes(t.status)).map(t=>({value:String(t.id),label:t.title})));
const nodeOptions = computed(() => (relations.value?.nodes || []).map(n=>({value:String(n.id),label:n.title})));
const roundOptions = computed(() => (relations.value?.nodes || []).find(n=>String(n.id)===draft.nodeId)?.rounds?.map(r=>({value:r.roundId,label:r.label})) || []);
const selectedProject = computed(() => (props.options?.projects || []).find(p=>String(p.id)===draft.projectId));
async function loadRelations() {
  const seq = ++relationSequence;
  relations.value = null; relationsError.value = "";
  if (!props.open || !draft.projectId) return;
  relationsLoading.value = true;
  try {
    const result = await taskApi.options({projectId:draft.projectId});
    if(seq===relationSequence && props.open && !disposed) relations.value = result;
  } catch(reason) { if(seq===relationSequence) relationsError.value=reason.message || "关联任务读取失败"; }
  finally { if(seq===relationSequence) relationsLoading.value=false; }
}
watch(()=>draft.projectId, (value, previous)=>{
  if(!props.open) return;
  if(creating.value && previous && value!==previous) { draft.parentId="";draft.nodeId="";draft.roundId=""; }
  if(creating.value && selectedProject.value?.projectUrgency) draft.urgency=selectedProject.value.projectUrgency;
  void loadRelations();
},{immediate:true});
watch(()=>draft.nodeId, (value, old)=>{if(old && value!==old) draft.roundId="";});
async function attachmentsChanged() {
  // Only refresh task version, so unfinished opinions or work-log input remain intact.
  const seq=sequence, who=identity.value;
  refreshingFiles.value=true;
  try {
    const result=await taskApi.detail(localId.value);
    if(seq!==sequence || who!==identity.value || disposed || !props.open) return;
    row.value=result.item; reviews.value=result.reviews || []; logs.value=result.workLogs || [];
    emit("changed","附件已更新");
  } catch(reason) { if(seq===sequence && who===identity.value) { writeError(reason); needsReload.value=true; } }
  finally { if(seq===sequence) refreshingFiles.value=false; }
}
function timeLabel(value) { return value ? new Intl.DateTimeFormat("zh-CN",{timeZone:"Asia/Shanghai",dateStyle:"short",timeStyle:"short"}).format(new Date(value)) : "未记录"; }
function summaryDate(value) {
  if (!value) return "";
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return value.replaceAll("-", ".");
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "" : new Intl.DateTimeFormat("sv-SE", {timeZone:"Asia/Shanghai"}).format(date).replaceAll("-", ".");
}
function summaryPeriod(start, end, actual = false) {
  const from = summaryDate(start), to = summaryDate(end);
  if (from && to) return `${from} ~ ${to}`;
  if (from) return `${from} 起`;
  if (to) return `截至 ${to}`;
  return actual ? "未记录" : "未安排时间";
}
async function openSummaryProject() {
  if (!row.value?.projectId || busy.value || props.reminderBusy) return;
  const projectId = row.value.projectId;
  requestClose();
  await nextTick();
  emit("open-project", projectId);
}
function validate() {
  const errors = {};
  if (!draft.title.trim()) errors.title = "请输入任务名称";
  if (!draft.projectId) errors.projectId = "请选择归属项目";
  if (!draft.assigneeUserId) errors.assigneeUserId = "请选择任务负责人";
  if (draft.reviewerUserId && draft.reviewerUserId === draft.assigneeUserId && !allowsTaskSelfReview(props.options, draft.reviewerUserId)) errors.reviewerUserId = "任务负责人和审核人不能是同一个人";
  if (draft.requiresReview && !draft.reviewerUserId) errors.reviewerUserId = "需要审核时请选择审核人";
  if (creating.value && !draft.plannedStartDate) errors.plannedStartDate = "请选择计划开始时间";
  if (creating.value && !draft.plannedEndDate) errors.plannedEndDate = "请选择计划结束时间";
  if (draft.plannedStartDate && draft.plannedEndDate && draft.plannedEndDate < draft.plannedStartDate) errors.plannedEndDate = "计划截止不得早于计划开始";
  fields.value = errors;
  if (Object.keys(errors).length) {
    error.value = "请检查标出的必填项或日期。";
    nextTick(() => document.querySelector('.as-task-create-modal [aria-invalid="true"], .as-task-drawer [aria-invalid="true"]')?.focus());
    return false;
  }
  return true;
}
function writeError(reason) {
  error.value = reason.message || "操作失败，填写内容已保留。";
  if (Number(reason.status) === 409) {
    needsReload.value = true;
    error.value += " 请重新读取并核对，当前填写已保留。";
  }
}
async function saveTask() {
  if (busy.value || needsReload.value || !validate()) return;
  const who = identity.value;
  saving.value = true; error.value = success.value = "";
  let completedSave = false;
  try {
    const original = JSON.parse(saved.value);
    const wasCreating = creating.value;
    const payload = {};
    for (const [key,value] of Object.entries(draft)) {
      if (props.platformView && ["priority","urgency"].includes(key)) continue;
      if (key==="urgencyLevel" && !supportsTaskUrgency(props.options,"write")) continue;
      if (!creating.value && (key === "projectId" || value === original[key])) continue;
      payload[key] = ["projectId","parentId","nodeId"].includes(key) ? value ? Number(value) : null : key.endsWith("Date") ? value || null : value;
    }
    if (wasCreating) payload.requiresReview=Boolean(draft.reviewerUserId);
    const result = creating.value ? await taskApi.create(payload) : await taskApi.update(localId.value, { ...payload, expectedRevision:row.value.revision });
    if (who !== identity.value || disposed || !props.open) return;
    row.value = result.item; localId.value = result.item.id; editing.value = false; seed(result.item);
    if (wasCreating) createdForPage.value = result.item.id;
    if (pendingFiles.value.length) editing.value = true;
    while (pendingFiles.value.length) {
      await serviceApi.uploadAttachment("presales_task", localId.value, pendingFiles.value[0], "general");
      pendingFiles.value.shift();
    }
    editing.value = false;
    success.value = "任务已保存"; completedSave = true; emit("changed","任务已保存");
    // A successful write is never repeated when the follow-up read fails.
    await detail();
  } catch(reason) { if(who === identity.value) writeError(reason); }
  finally { saving.value = false; }
  if (completedSave && props.pageAfterCreate && createdForPage.value && who === identity.value && !disposed) {
    const id=createdForPage.value; createdForPage.value=null; await nextTick(); emit("created",id);
  }
}
function ask(action, log = null) {
  if (busy.value || needsReload.value) return;
  confirmAction.value = { action, log };
}
async function applyAction() {
  if (!confirmAction.value || busy.value || needsReload.value) return;
  const {action,log} = confirmAction.value, who = identity.value;
  let shouldClose = false;
  if (action === "reject" && !opinion.value.trim()) { error.value = "退回修改必须填写审核意见。"; confirmAction.value = null; return; }
  saving.value = true; error.value = success.value = "";
  try {
    if(action === "attachment") {
      await taskApi.removeAttachment(log.id);
      if(who===identity.value) { attachmentRevision.value++; await attachmentsChanged(); }
    }
    else if(action === "delete") await taskApi.remove(localId.value,row.value.revision);
    else if(action === "void") {
      const result = await taskApi.voidLog(localId.value,log.id,row.value.revision);
      if(who === identity.value) row.value.revision = result.taskRevision;
    } else {
      const result = await taskApi.transition(localId.value, {expectedRevision:row.value.revision,action, ...(action === "approve" || action === "reject" ? {opinion:opinion.value}: {})});
      if(who === identity.value) row.value = result.item;
    }
    if (who !== identity.value || disposed || !props.open) return;
    confirmAction.value = null; if(action!=="attachment") opinion.value = "";
    success.value = titles[action] + "成功"; if(action!=="attachment") emit("changed",success.value);
    if (action === "delete") { discard(); shouldClose = true; }
    else if(action!=="attachment") await detail();
  } catch(reason) {
    if(who === identity.value) { if(action!=="attachment" || Number(reason.status)===409) confirmAction.value = null; writeError(reason); }
  } finally { saving.value = false; }
  if (shouldClose && who === identity.value && !disposed) { await nextTick(); emit("close"); }
}
async function saveLog() {
  if(busy.value || !canContribute.value) return;
  if(!logDraft.workDate || !Number.isFinite(Number(logDraft.hours)) || Number(logDraft.hours) <= 0 || Number(logDraft.hours) > 24 || !/^\d+(\.\d{1,2})?$/.test(logDraft.hours)) {
    error.value = "请选择工作日期，工时须大于 0、不超过 24，最多两位小数。"; return;
  }
  const content = JSON.stringify(logDraft);
  if (!retryLog || retryLog.content !== content) retryLog = {content,key:crypto.randomUUID()};
  const who = identity.value;
  saving.value = true; error.value = success.value = "";
  try {
    const result = await taskApi.log(localId.value,{...logDraft,requestKey:retryLog.key,expectedRevision:row.value.revision});
    if(who !== identity.value || disposed || !props.open) return;
    row.value.revision = result.taskRevision || row.value.revision;
    resetLog(); success.value = "工时已登记"; emit("changed",success.value); await detail();
  } catch(reason) { if(who === identity.value) writeError(reason); }
  finally { saving.value = false; }
}
function beforeUnload(event) { if(dirty.value || busy.value) { event.preventDefault(); event.returnValue=""; } }
window.addEventListener("beforeunload",beforeUnload);
onBeforeUnmount(() => { disposed = true; sequence++; relationSequence++; window.removeEventListener("beforeunload",beforeUnload); });
defineExpose({discard,isDirty:()=>dirty.value});
</script>

<template>
  <ModalShell :open="open && createFormOpen" title="创建新任务" wide manage-focus :busy="busy" :suspended="suspended || discardOpen" :mask-class="platformView ? 'as-task-create-modal as-platform-task-create' : 'as-task-create-modal'" @close="requestClose">
<p v-if="platformView && !supportsTaskUrgency(options,'write')" class="as-task-note" role="status">三档紧急程度维护未接入，当前沿用原任务值。</p>
<form id="as-task-create-form" class="as-task-form as-task-create-form" @submit.prevent="saveTask">
              <div class="as-task-field as-task-field-wide"><label for="as-task-title">任务标题 <span aria-hidden="true">*</span></label><input id="as-task-title" v-model="draft.title" aria-required="true" maxlength="255" placeholder="例如：输出最终版平面布局图" :disabled="busy" :aria-invalid="Boolean(fields.title)" aria-describedby="as-task-title-error"><small v-if="fields.title" id="as-task-title-error">{{ fields.title }}</small></div>
              <div class="as-task-field as-task-field-wide"><label for="as-task-description">需求描述 / 备注</label><textarea id="as-task-description" v-model="draft.description" rows="4" placeholder="详细说明任务要求、参考标准等…" :disabled="busy"></textarea></div>
              <div class="as-task-field"><label>负责人 <span aria-hidden="true">*</span></label><PlatformSearchSelect v-model="draft.assigneeUserId" :options="assigneeOptions" :selected-label="row?.assigneeUserId === draft.assigneeUserId ? row?.assigneeName : ''" aria-label="任务负责人" required size="form" :menu-z-index="3250" :disabled="busy || directoryLoading" :loading="directoryLoading" :invalid="Boolean(fields.assigneeUserId)" :aria-describedby="fields.assigneeUserId ? 'as-task-assignee-error' : ''" /><small v-if="fields.assigneeUserId" id="as-task-assignee-error">{{ fields.assigneeUserId }}</small></div>
              <div class="as-task-field"><label>审核人</label><PlatformSearchSelect v-model="draft.reviewerUserId" :options="reviewerOptions" :selected-label="row?.reviewerUserId === draft.reviewerUserId ? row?.reviewerName : ''" aria-label="任务审核人" size="form" :menu-z-index="3250" :disabled="busy || directoryLoading" :invalid="Boolean(fields.reviewerUserId)" :aria-describedby="fields.reviewerUserId ? 'as-task-reviewer-error' : ''" /><small v-if="fields.reviewerUserId" id="as-task-reviewer-error">{{ fields.reviewerUserId }}</small></div>
              <div v-if="!platformView" class="as-task-field as-task-field-wide"><label>职能分类</label><PlatformSelect v-model="draft.category" :options="createCategories" aria-label="职能分类" size="form" :menu-z-index="3250" :disabled="busy" /></div>
<fieldset class="as-task-create-priority" :class="{'as-task-field-wide':!platformView}"><legend>{{ platformView ? '紧急程度' : '优先级' }}</legend><label v-for="[value,label] in (platformView ? TASK_URGENCY_LEVELS : TASK_PRIORITIES)" :key="value"><input :checked="(platformView ? draft.urgencyLevel : draft.priority)===value" @change="platformView ? draft.urgencyLevel=value : draft.priority=value" type="radio" name="create-priority" :value="value" :disabled="busy || (platformView && !supportsTaskUrgency(options,'write'))">{{ label }}</label></fieldset>
              <PresalesTaskUrgencySuggestion v-if="platformView" :end-date="draft.plannedEndDate" :supported="options?.urgencySuggestionRuleVersion==='shanghai-remaining-days-v1'" :disabled="busy" @adopt="draft.urgencyLevel=$event" />
              <div v-if="platformView" class="as-task-field"><label>关联流程节点</label><PlatformSearchSelect v-model="draft.nodeId" :options="nodeOptions" aria-label="任务关联流程节点" placeholder="不关联流程节点" size="form" :menu-z-index="3250" :disabled="busy || relationsLoading || !draft.projectId" /><small v-if="relationsError" role="alert">{{ relationsError }} <button type="button" @click="loadRelations">重试</button></small></div>
              <div class="as-task-field"><label>计划开始时间 <span>*</span></label><PlatformDatePicker v-model="draft.plannedStartDate" aria-label="任务计划开始" :menu-z-index="3250" :disabled="busy" :max="draft.plannedEndDate" /><button v-if="draft.plannedStartDate" type="button" class="as-task-text-button" :disabled="busy" @click="draft.plannedStartDate=''">清除计划开始</button><small v-if="fields.plannedStartDate">{{ fields.plannedStartDate }}</small></div>
              <div class="as-task-field"><label>计划结束时间 <span>*</span></label><PlatformDatePicker v-model="draft.plannedEndDate" aria-label="任务计划截止" :menu-z-index="3250" :disabled="busy" :min="draft.plannedStartDate" /><small v-if="fields.plannedEndDate">{{ fields.plannedEndDate }}</small><button v-if="draft.plannedEndDate" type="button" class="as-task-text-button" :disabled="busy" @click="draft.plannedEndDate=''">清除计划截止</button></div>
              <div class="as-task-field as-task-field-wide"><label>所属项目 <span aria-hidden="true">*</span></label><PlatformSearchSelect v-model="draft.projectId" :options="projectOptions" :selected-label="row?.projectName || ''" aria-label="任务归属项目" required size="form" :menu-z-index="3250" :disabled="busy || !creating" :invalid="Boolean(fields.projectId)" :aria-describedby="fields.projectId ? 'as-task-project-error' : ''" /><small v-if="fields.projectId" id="as-task-project-error">{{ fields.projectId }}</small></div>
<details v-if="platformView" class="as-task-create-more"><summary>更多设置</summary><div>
  <div class="as-task-field"><label>职能分类</label><PlatformSelect v-model="draft.category" :options="createCategories" aria-label="职能分类" size="form" :menu-z-index="3250" :disabled="busy" /></div>
  <div v-if="!platformView" class="as-task-field"><label>紧急程度</label><PlatformSelect v-model="draft.urgency" :options="choices(options?.urgencies)" aria-label="任务紧急程度" size="form" :menu-z-index="3250" :disabled="busy" /></div>
  <div class="as-task-field"><label>父任务</label><PlatformSearchSelect v-model="draft.parentId" :options="parentOptions" aria-label="任务父记录" size="form" :menu-z-index="3250" :disabled="busy || relationsLoading" /></div>
  <div class="as-task-field"><label>关联节点轮次</label><PlatformSearchSelect v-model="draft.roundId" :options="roundOptions" aria-label="任务关联轮次" size="form" :menu-z-index="3250" :disabled="busy || !draft.nodeId || relationsLoading" /></div>
</div></details>
<div class="as-task-field as-task-field-wide"><label for="as-task-create-files">附件上传</label><label class="as-task-create-upload" @dragover.prevent @drop.prevent="!busy && selectFiles($event.dataTransfer.files)"><input id="as-task-create-files" type="file" multiple accept=".pdf,.dwg,.jpg,.jpeg,.png" :disabled="busy" @change="selectFiles($event.target.files);$event.target.value=''"><span>拖拽文件到此处或点击浏览</span><span>支持 PDF、DWG、JPG、PNG（最大 10MB）</span></label><ul v-if="pendingFiles.length"><li v-for="(file,index) in pendingFiles" :key="index">{{ file.name }} <button type="button" :disabled="busy" @click="pendingFiles.splice(index,1)">移除</button></li></ul></div>
<p v-if="directoryError" role="alert">{{ directoryError }}<button type="button" @click="directory">重新读取人员</button></p></form>
<p v-if="error" role="alert" class="as-task-danger-text">{{ error }}</p><template #footer><button type="button" class="as-button as-button--secondary" :disabled="busy" @click="requestClose">取消</button><button type="submit" form="as-task-create-form" class="as-button as-button--primary" :disabled="busy">{{ busy ? '正在保存…' : '保存任务' }}</button></template></ModalShell>
  <ModalShell :open="open && !creating && summaryView" :title="row?.title || '任务详情'" mask-class="as-task-summary-modal" manage-focus :busy="busy || reminderBusy" :suspended="suspended || previewOpen" @close="requestClose">
    <div class="as-task-summary" :aria-busy="loading">
      <p v-if="loading" role="status">正在读取任务详情…</p>
      <template v-else-if="row">
        <div class="as-task-summary-tags" aria-label="任务标签">
          <span class="as-task-badge" :data-state="row.status">{{ row.statusLabel }}</span>
          <span class="as-task-card-tag">{{ row.category }}</span>
          <PresalesProjectTag v-if="platformView" kind="urgency" :value="taskUrgencyLevel(row)" :label="taskUrgencyLevel(row)" /><span v-else class="as-task-card-tag as-task-card-tag--priority" :data-priority="row.priority">优先级 {{ row.priorityLabel }}</span>
        </div>
        <p class="as-task-summary-description">{{ row.description || '暂无任务说明' }}</p>
        <dl class="as-task-summary-grid">
          <div><dt>所属项目</dt><dd><button class="as-task-summary-project" type="button" :disabled="busy || reminderBusy" @click="openSummaryProject">{{ row.projectName }}</button></dd></div>
          <div><dt>负责人</dt><dd>{{ row.assigneeName || '未分派' }}<template v-if="assigneeDepartments">（{{ assigneeDepartments }}）</template></dd></div>
          <div><dt>审核人</dt><dd>{{ row.requiresReview ? row.reviewerName || '未指定' : '无需审核' }}</dd></div>
          <div><dt>工时</dt><dd>{{ row.actualHours }} h</dd></div>
          <div><dt>计划起止</dt><dd>{{ summaryPeriod(row.plannedStartDate, row.plannedEndDate) }}</dd></div>
          <div><dt>实际起止</dt><dd>{{ summaryPeriod(row.actualStartAt, row.actualEndAt, true) }}</dd></div>
        </dl>
        <section class="as-task-summary-files" aria-label="交付附件">
          <h3>交付附件</h3>
          <AttachmentPanel :key="'summary-files-'+attachmentRevision" target-type="presales_task" :target-id="localId" title="交付附件" :editable="false" compact manage-preview-focus @preview-change="previewOpen=$event" @error="error=$event" />
        </section>
        <section class="as-task-summary-records" aria-label="协作记录">
          <h3>协作记录</h3>
          <ul v-if="logs.length">
            <li v-for="log in logs" :key="log.id"><span>{{ log.contributorName }} · {{ summaryDate(log.workDate) }} · {{ log.hours }} h<template v-if="log.voidedAt"> · 已作废</template></span><p v-if="log.note">{{ log.note }}</p></li>
          </ul>
          <p v-else class="as-task-summary-empty">暂无记录</p>
        </section>
      </template>
      <div v-if="error" class="as-task-summary-error" role="alert">{{ error }} <button class="as-task-text-button" type="button" :disabled="busy || reminderBusy" @click="reload">重新读取任务</button></div>
    </div>
    <template #footer>
      <button type="button" class="as-button as-button--secondary" :disabled="busy || reminderBusy" @click="requestClose">关闭</button>
      <button v-if="!loading && canRemind" type="button" class="as-button as-button--secondary" :disabled="busy || reminderBusy" @click="emit('remind',row)">{{ reminderBusy ? '正在催办…' : '催办' }}</button>
    </template>
  </ModalShell>
  <component :is="pageView ? PresalesTaskPageFrame : PlatformDetailDrawer" :open="open && !createFormOpen && !summaryView" labelled-by="as-task-drawer-title" :suspended="suspended || discardOpen || Boolean(confirmAction) || previewOpen" :close-on-backdrop="!busy" :close-on-escape="!busy" @close="requestClose">
    <header v-if="pageView" class="as-task-page-back"><button type="button" class="as-button as-button--secondary" :disabled="busy" @click="requestClose"><ArrowLeft />{{ backLabel }}</button><button type="button" class="as-button as-button--secondary" :disabled="busy || loading || dirty" aria-label="刷新任务详情" @click="reload"><RotateCcw />刷新</button></header>
    <div class="as-task-drawer" :class="{'as-presales-theme':platformView,'as-task-drawer--page':pageView,'as-platform-task-detail':pageView && collaboration}">
      <header class="as-task-drawer-head"><span class="as-task-drawer-icon"><ListChecks /></span><div><div v-if="pageView && collaboration && row" class="as-platform-task-eyebrow"><PresalesProjectTag :kind="platformView ? 'urgency' : 'priority'" :value="platformView ? taskUrgencyLevel(row) : row.priority" :label="platformView ? taskUrgencyLevel(row) : row.priorityLabel" /><PresalesProjectTag kind="status" :value="rejected?'rejected':row.status" :label="rejected?'已打回':row.statusLabel" /></div><component :is="pageView ? 'h1' : 'h2'" id="as-task-drawer-title" tabindex="-1">{{ creating ? '新建任务' : row?.title || '任务详情' }}</component><p>{{ row?.code || '正在读取任务' }}<span v-if="row && !(pageView && collaboration)" class="as-task-badge" :data-state="row.status">{{ row.reviewStatus==='rejected' ? '已打回' : row.statusLabel }}</span></p></div><button v-if="!pageView" class="as-icon-button" type="button" aria-label="关闭任务详情" :disabled="busy" @click="requestClose"><X /></button></header>
      <nav v-if="!creating" class="as-task-drawer-tabs" aria-label="任务详情分区"><button v-for="item in [['info','任务信息'],['logs','工时记录'],['reviews','审核历史'],['files','文件存档']]" :key="item[0]" type="button" :aria-pressed="tab===item[0]" :class="{active:tab===item[0]}"  :disabled="busy" @click="tab=item[0]">{{ item[1] }}</button></nav>
      <div class="as-task-drawer-body" :aria-busy="loading">
        <p v-if="loading" role="status">正在读取任务详情…</p>
        <p v-if="success" class="as-task-success" role="status">{{ success }}</p>
        <template v-if="!loading && (creating || row)">
          <section v-show="tab==='info'" class="as-task-detail-section" aria-label="任务基本信息"><h3><FileText />任务信息</h3>
            <p v-if="platformView && editing && !supportsTaskUrgency(options,'write')" class="as-task-note" role="status">三档紧急程度维护未接入，其他字段可正常保存。</p>
            <form v-if="editing" id="as-task-form" class="as-task-form" @submit.prevent="saveTask">
              <div class="as-task-field as-task-field-wide"><label for="as-task-title">任务名称 <span aria-hidden="true">*</span></label><input id="as-task-title" v-model="draft.title" aria-required="true" maxlength="255" :disabled="busy" :aria-invalid="Boolean(fields.title)" aria-describedby="as-task-title-error"><small v-if="fields.title" id="as-task-title-error">{{ fields.title }}</small></div>
              <div class="as-task-field as-task-field-wide"><label>归属项目 <span aria-hidden="true">*</span></label><PlatformSearchSelect v-model="draft.projectId" :options="projectOptions" :selected-label="row?.projectName || ''" aria-label="任务归属项目" required size="form" :menu-z-index="90" :disabled="busy || !creating" :invalid="Boolean(fields.projectId)" :aria-describedby="fields.projectId ? 'as-task-project-error' : ''" /><small v-if="fields.projectId" id="as-task-project-error">{{ fields.projectId }}</small></div>
              <div class="as-task-field as-task-field-wide as-task-project-meta"><span>业务员：{{ selectedProject?.salesName || row?.salesName || '未分派' }}</span><span>方案负责人：{{ (selectedProject?.solutionOwners || row?.solutionOwners || []).map(p=>p.name).join(' / ') || '未分派' }}</span><span>{{ platformView ? '项目类型' : '项目性质' }}：{{ (selectedProject?.projectNatures || row?.projectNatures || []).join(' / ') || '未填写' }}</span></div>
              <div class="as-task-field"><label>任务分类</label><PlatformSelect v-model="draft.category" :options="choices(options?.categories)" aria-label="任务分类" size="form" :menu-z-index="90" :disabled="busy" /></div>
              <div v-if="platformView" class="as-task-field"><label>紧急程度</label><PlatformSelect v-model="draft.urgencyLevel" :options="choices(TASK_URGENCY_LEVELS)" aria-label="任务紧急程度" size="form" :disabled="busy || !supportsTaskUrgency(options,'write')" /></div>
              <div v-if="!platformView" class="as-task-field"><label>优先级</label><PlatformSelect v-model="draft.priority" :options="choices(TASK_PRIORITIES)" aria-label="任务优先级" size="form" :menu-z-index="90" :disabled="busy" /></div>
              <PresalesTaskUrgencySuggestion v-if="platformView" :end-date="draft.plannedEndDate" :supported="options?.urgencySuggestionRuleVersion==='shanghai-remaining-days-v1'" :disabled="busy" @adopt="draft.urgencyLevel=$event" />
              <div v-if="!platformView" class="as-task-field"><label>紧急程度</label><PlatformSelect v-model="draft.urgency" :options="choices(options?.urgencies)" aria-label="任务紧急程度" size="form" :menu-z-index="90" :disabled="busy" /></div>
              <div class="as-task-field"><label>任务负责人 <span aria-hidden="true">*</span></label><PlatformSearchSelect v-model="draft.assigneeUserId" :options="assigneeOptions" :selected-label="row?.assigneeUserId === draft.assigneeUserId ? row?.assigneeName : ''" aria-label="任务负责人" required size="form" :menu-z-index="90" :disabled="busy || directoryLoading" :loading="directoryLoading" :invalid="Boolean(fields.assigneeUserId)" :aria-describedby="fields.assigneeUserId ? 'as-task-assignee-error' : ''" /><small v-if="fields.assigneeUserId" id="as-task-assignee-error">{{ fields.assigneeUserId }}</small></div>
              <div class="as-task-field"><label>计划开始</label><PlatformDatePicker v-model="draft.plannedStartDate" aria-label="任务计划开始" :menu-z-index="90" :disabled="busy" :max="draft.plannedEndDate" /><button v-if="draft.plannedStartDate" type="button" class="as-task-text-button" :disabled="busy" @click="draft.plannedStartDate=''">清除计划开始</button></div>
              <div class="as-task-field"><label>计划截止</label><PlatformDatePicker v-model="draft.plannedEndDate" aria-label="任务计划截止" :menu-z-index="90" :disabled="busy" :min="draft.plannedStartDate" /><small v-if="fields.plannedEndDate">{{ fields.plannedEndDate }}</small><button v-if="draft.plannedEndDate" type="button" class="as-task-text-button" :disabled="busy" @click="draft.plannedEndDate=''">清除计划截止</button></div>
              <label class="as-task-check as-task-field-wide"><input v-model="draft.requiresReview" type="checkbox" :disabled="busy">完成后需要审核</label>
              <div v-if="draft.requiresReview" class="as-task-field as-task-field-wide"><label>审核人 <span aria-hidden="true">*</span></label><PlatformSearchSelect v-model="draft.reviewerUserId" :options="reviewerOptions" :selected-label="row?.reviewerUserId === draft.reviewerUserId ? row?.reviewerName : ''" aria-label="任务审核人" required size="form" :menu-z-index="90" :disabled="busy || directoryLoading" :invalid="Boolean(fields.reviewerUserId)" :aria-describedby="fields.reviewerUserId ? 'as-task-reviewer-error' : ''" /><small v-if="fields.reviewerUserId" id="as-task-reviewer-error">{{ fields.reviewerUserId }}</small></div>
              <div class="as-task-field as-task-field-wide"><label>父任务</label><PlatformSearchSelect v-model="draft.parentId" :options="parentOptions" :selected-label="row?.parentTitle || ''" aria-label="任务父记录" size="form" :menu-z-index="90" :disabled="busy || relationsLoading" /><small v-if="relationsError">{{ relationsError }} <button type="button" @click="loadRelations">重试</button></small></div>
              <div class="as-task-field"><label>关联流程节点（选填）</label><PlatformSearchSelect v-model="draft.nodeId" :options="nodeOptions" aria-label="任务关联流程节点" size="form" :menu-z-index="90" :disabled="busy || relationsLoading" @update:model-value="draft.roundId=''" /></div>
              <div class="as-task-field"><label>关联节点轮次（选填）</label><PlatformSearchSelect v-model="draft.roundId" :options="roundOptions" aria-label="任务关联轮次" size="form" :menu-z-index="90" :disabled="busy || !draft.nodeId || relationsLoading" /></div>
              <div class="as-task-field as-task-field-wide"><label for="as-task-description">任务说明</label><textarea id="as-task-description" v-model="draft.description" rows="4" :disabled="busy"></textarea></div>
            </form>
            <template v-else-if="pageView && collaboration">
              <dl class="as-platform-task-overview as-platform-task-description">
                <div class="as-task-field-wide"><dt>所属项目 · 关联节点</dt><dd><button type="button" class="as-task-text-button" :disabled="busy" @click="guard(()=>emit('open-project',row.projectId))">{{ row.projectName }}</button> · {{ (relations?.nodes || []).find(n=>String(n.id)===String(row.nodeId))?.title || (row.nodeId?'已关联节点':'未关联') }}</dd></div>
                <div class="as-task-field-wide"><dt>需求描述</dt><dd>{{ row.description || '未填写' }}</dd></div>
              </dl>
              <div v-if="tab==='info'" class="as-platform-task-attachments"><AttachmentPanel :key="'inline-archives-'+attachmentRevision" :request-remove="item=>ask('attachment',item)" :can-remove="item=>item.canDelete" target-type="presales_task" :target-id="localId" title="任务附件" :editable="canContribute" :manage-preview-focus="true" @changed="attachmentsChanged" @busy-change="attachmentBusy=$event" @preview-change="previewOpen=$event" @error="error=$event" /></div>
              <dl class="as-platform-task-overview as-platform-task-schedule">
                <div><dt>负责人</dt><dd>{{ row.assigneeName || '未分派' }}</dd></div><div><dt>审核人</dt><dd>{{ row.requiresReview ? row.reviewerName || '未指定' : '无需审核' }}</dd></div>
                <div><dt>计划开始</dt><dd>{{ summaryDate(row.plannedStartDate) || '未安排' }}</dd></div><div><dt>计划结束</dt><dd>{{ summaryDate(row.plannedEndDate) || '未安排' }}</dd></div>
                <div><dt>实际开始</dt><dd>{{ timeLabel(row.actualStartAt) || '未记录' }}</dd></div><div><dt>实际结束</dt><dd>{{ timeLabel(row.actualEndAt) || '未记录' }}</dd></div>
                <div><dt>实际工时</dt><dd>{{ row.actualHours }} 小时</dd></div><div><dt>时间管理</dt><dd>{{ row.deadlineLabel || '未设截止' }}</dd></div>
                <div><dt>任务分类</dt><dd>{{ row.category || '未填写' }}</dd></div>
              </dl>
            </template>
            <dl v-else class="as-task-info-grid">
              <div class="as-task-field-wide"><dt>任务名称</dt><dd>{{ row.title }}</dd></div><div class="as-task-field-wide"><dt>归属项目</dt><dd><button v-if="pageView" type="button" class="as-task-text-button" :disabled="busy" @click="guard(()=>emit('open-project',row.projectId))">{{ row.projectName }}</button><template v-else>{{ row.projectName }}</template></dd></div>
              <div><dt>业务员</dt><dd>{{ row.salesName || '未分派' }}</dd></div><div><dt>方案负责人</dt><dd>{{ (row.solutionOwners || []).map(p=>p.name).join(' / ') || '未分派' }}</dd></div><div class="as-task-field-wide"><dt>{{ platformView ? '项目类型' : '项目性质' }}</dt><dd>{{ (row.projectNatures || []).join(' / ') || '未填写' }}</dd></div>
              <div><dt>任务分类</dt><dd>{{ row.category }}</dd></div><div v-if="!platformView"><dt>优先级</dt><dd>{{ row.priorityLabel }}</dd></div><div><dt>紧急程度</dt><dd><PresalesProjectTag v-if="platformView" kind="urgency" :value="taskUrgencyLevel(row)" :label="taskUrgencyLevel(row)" /><template v-else>{{ row.urgency }}</template></dd></div><div><dt>任务负责人</dt><dd>{{ row.assigneeName }}</dd></div>
              <div><dt>计划开始</dt><dd>{{ row.plannedStartDate || '未设置' }}</dd></div><div><dt>计划截止</dt><dd>{{ row.plannedEndDate || '未设置' }}</dd></div>
              <div><dt>归属周</dt><dd>{{ row.weekLabel }}</dd></div><div><dt>实际工时</dt><dd>{{ row.actualHours }} h</dd></div>
              <div><dt>审核人</dt><dd>{{ row.requiresReview ? row.reviewerName || '未指定' : '不需要审核' }}</dd></div><div><dt>审核结果</dt><dd>{{ row.reviewStatusLabel }}</dd></div>
              <div><dt>实际开始</dt><dd>{{ timeLabel(row.actualStartAt) }}</dd></div><div><dt>实际完成</dt><dd>{{ timeLabel(row.actualEndAt) }}</dd></div><div><dt>最终完成</dt><dd>{{ timeLabel(row.completedAt) }}</dd></div><div><dt>时间管理</dt><dd>{{ row.deadlineLabel || '未设截止' }}</dd></div><div><dt>父任务</dt><dd>{{ row.parentTitle || '无' }}</dd></div><div><dt>关联流程节点 / 轮次</dt><dd>{{ (relations?.nodes || []).find(n=>n.id===row.nodeId)?.title || (row.nodeId ? '已关联节点' : '未关联') }}{{ row.roundId ? ' / ' + (roundOptions.find(r=>r.value===row.roundId)?.label || '已关联轮次') : '' }}</dd></div>
              <div class="as-task-field-wide"><dt>任务说明</dt><dd class="as-task-whitespace">{{ row.description || '未填写' }}</dd></div>
            </dl>
            <PresalesDeliverables ref="deliverablePane" v-if="platformView && row && !editing" :project-id="row.projectId" :task="row" :active="open" :editable="row.abilities?.canSaveDraft===true" :blocked="coreBusy || suspended || Boolean(confirmAction) || needsReload" @dirty-change="deliverableDirty=$event" @busy-change="deliverableBusy=$event" />
            <PresalesTaskCollaboration v-if="collaboration && pageView && !editing" ref="collaborationRef" :task="row" :session="session" :enabled="collaborationEnabled" :blocked="coreBusy || suspended || Boolean(confirmAction) || needsReload" @dirty-change="collaborationDirty=$event" @busy-change="collaborationBusy=$event" @items-change="discussion=$event" @changed="async (submitted)=>{emit('changed',submitted?'成果已提交':'回复已发表');if(submitted)await detail()}" />
            <div v-if="directoryError && editing" class="as-task-directory-error" role="alert">{{ directoryError }}<button class="as-task-text-button" type="button" @click="directory">重新读取人员</button></div>
          </section>
          <section v-show="tab==='logs'" v-if="!creating" class="as-task-detail-section" aria-label="任务工时"><h3><Clock3 />工时记录 <span>{{ row.actualHours }} h</span></h3>
            <form v-if="canContribute && !editing" class="as-task-log-form" @submit.prevent="saveLog">
              <div class="as-task-field"><label>工作日期</label><PlatformDatePicker v-model="logDraft.workDate" aria-label="工时工作日期" :disabled="busy" :menu-z-index="90" /></div>
              <div class="as-task-field"><label for="as-task-hours">工时（小时）</label><input id="as-task-hours" v-model="logDraft.hours" :disabled="busy" type="number" min="0.01" max="24" step="0.01" required></div>
              <div class="as-task-field as-task-field-wide"><label for="as-task-log-note">工作说明</label><textarea id="as-task-log-note" v-model="logDraft.note" :disabled="busy" rows="2" maxlength="10000"></textarea></div>
              <button type="submit" class="as-button as-button--primary" :disabled="busy">登记工时</button>
            </form>
            <p v-else class="as-task-note">{{ editing ? '请先保存或取消任务信息的修改。' : '当前任务状态不可增减工时。' }}</p>
            <ul class="as-task-history"><li v-for="log in logs" :key="log.id"><div><strong>{{ log.workDate }} · {{ log.hours }} h</strong><span>{{ log.contributorName }} <span v-if="log.voidedAt">· 已作废</span></span><p>{{ log.note || '未填写工作说明' }}</p></div><button v-if="!log.voidedAt && canContribute && !editing && log.contributorUserId===userId" type="button" class="as-task-text-button as-task-danger-text" :aria-label="'作废工时：'+log.workDate+' '+log.hours+'小时'" @click="ask('void',log)">作废</button></li></ul>
            <p v-if="!logs.length" class="as-task-empty-copy">暂无工时记录</p>
          </section>
          <section v-show="tab==='files'" v-if="!creating && (!(pageView && collaboration) || tab==='files')" class="as-task-detail-section"><h3><FileText />文件存档</h3><p class="as-task-note">提交过的存档文件保留在对应审核快照中。</p><AttachmentPanel :key="'archives-'+attachmentRevision" :request-remove="item=>ask('attachment',item)" :can-remove="item=>item.canDelete" target-type="presales_task" :target-id="localId" title="任务存档文件" :editable="canContribute && !editing" :manage-preview-focus="true" @changed="attachmentsChanged" @busy-change="attachmentBusy=$event" @preview-change="previewOpen=$event" @error="error=$event" /></section>
          <section v-show="tab==='reviews'" v-if="!creating" class="as-task-detail-section" aria-label="任务审核历史"><h3><History />审核历史</h3>
            <div v-if="canReview" class="as-task-review-form"><label for="as-task-opinion">审核意见（退回时必填）</label><textarea id="as-task-opinion" v-model="opinion" rows="3" maxlength="10000" :disabled="busy"></textarea><div><button type="button" class="as-button as-button--primary" :disabled="busy || needsReload" @click="ask('approve')"><Check />通过</button><button type="button" class="as-button as-button--danger" :disabled="busy || needsReload" @click="ask('reject')">退回修改</button></div></div>
            <p v-else-if="row.status==='pending_review'" class="as-task-note">等待 {{ row.reviewerName }} 审核。</p>
            <ol class="as-task-history"><li v-for="review in reviews" :key="review.id"><div><strong>第 {{ review.attempt }} 次审核 · {{ ({pending:'待审核',approved:'通过',rejected:'退回',withdrawn:'已撤回'})[review.result] || review.result }}</strong><span>提交人：{{ review.submittedName || '未记录姓名' }} · 审核人：{{ review.reviewerName }}</span><p class="as-task-whitespace">{{ review.opinion || '暂无审核意见' }}</p><p>提交时间：{{ timeLabel(review.submittedAt) }}<template v-if="review.decidedAt"> · 处理时间：{{ timeLabel(review.decidedAt) }}</template></p><details><summary>查看提交快照</summary><p>{{ review.snapshot.title }} · {{ review.snapshot.assigneeName }} · {{ review.snapshot.actualHours }} h</p><AttachmentPanel target-type="presales_task" :target-id="localId" :item-ids="review.snapshot.archiveIds || []" title="本次提交的存档" :editable="false" :manage-preview-focus="true" @preview-change="previewOpen=$event" @busy-change="attachmentBusy=$event" @error="error=$event" /></details><AttachmentPanel :key="review.id+'-'+attachmentRevision" :request-remove="item=>ask('attachment',item)" :can-remove="item=>item.canDelete" target-type="presales_review" :target-id="review.id" title="修改意见文件" :editable="review.result==='pending' && canReview && !busy && !needsReload" :manage-preview-focus="true" @changed="attachmentsChanged" @busy-change="attachmentBusy=$event" @preview-change="previewOpen=$event" @error="error=$event" /></div></li></ol>
            <p v-if="!reviews.length" class="as-task-empty-copy">暂无审核记录</p>
          </section>
        </template>
      </div>
      <div v-if="error" class="as-task-error-band" role="alert">{{ error }}<button v-if="needsReload" type="button" class="as-task-text-button" :disabled="busy" @click="reload">重新读取任务</button></div>
      <footer class="as-task-drawer-foot">
        <template v-if="editing"><button type="button" class="as-button as-button--secondary" :disabled="busy" @click="creating ? requestClose() : guard(()=>{seed(row);editing=false})">取消编辑</button><button type="submit" form="as-task-form" class="as-button as-button--primary" :disabled="busy || loading || needsReload"><Save />{{ busy ? '正在保存…' : '保存任务' }}</button></template>
        <template v-else-if="row && !loading"><button v-if="canEdit" type="button" class="as-button as-button--secondary" :disabled="dirty" @click="beginEdit"><Pencil />编辑</button><button v-for="[action,label] in statusActions" :key="action" type="button" class="as-button as-button--secondary" :disabled="busy || needsReload || dirty" @click="ask(action)">{{ label }}</button><button v-if="canEdit" type="button" class="as-button as-button--danger" :disabled="dirty" @click="ask('delete')"><Trash2 />删除</button></template>
        <button v-else type="button" class="as-button as-button--secondary" @click="requestClose">关闭</button>
      </footer>
      <aside v-if="pageView" class="as-task-page-timeline" aria-labelledby="as-task-collaboration-title">
        <h2 id="as-task-collaboration-title">任务协作动态</h2>
        <div v-if="collaboration" class="as-platform-task-current-state" :data-state="rejected?'rejected':row?.status">
          <span>当前状态</span><strong>{{ rejected ? '已打回' : row?.statusLabel || '正在读取任务…' }}</strong>
          <p v-if="rejected">等待修改后重新提交。</p>
        </div>
        <p v-else class="as-task-note">{{ row?.reviewStatus==='rejected' ? '已打回，等待修改后重新提交。' : row?.statusLabel || '正在读取任务…' }}</p>
        <ol><li v-for="event in timeline" :key="event.key" :data-state="event.state">
          <template v-if="collaboration">
            <span class="as-platform-timeline-avatar" aria-hidden="true">{{ event.author ? Array.from(event.author)[0] : '?' }}</span>
            <div class="as-platform-timeline-record">
              <header><strong>{{ event.author || '未记录人员' }}</strong><time :datetime="event.at">{{ timeLabel(event.at) }}</time></header>
              <span class="as-platform-timeline-action">{{ event.action }}</span><p>{{ event.text }}</p>
              <button v-if="event.tab" type="button" class="as-task-text-button" @click="tab=event.tab">{{ event.tab==='reviews' ? '查看审核与附件' : '查看工时记录' }}</button>
            </div>
          </template>
          <template v-else><strong>{{ event.title }}</strong><time :datetime="event.at">{{ timeLabel(event.at) }}</time><p>{{ event.text }}</p><button v-if="event.tab" type="button" class="as-task-text-button" @click="tab=event.tab">{{ event.tab==='reviews' ? '查看审核与附件' : '查看工时记录' }}</button></template>
        </li></ol>
        <p v-if="!timeline.length && !loading" role="status" class="as-task-note">暂无已记录的协作动态。</p>
      </aside>
    </div>
  </component>
  <ModalShell :open="Boolean(confirmAction)" :title="titles[confirmAction?.action] || '确认操作'" :description="confirmAction?.action === 'delete' ? '删除后任务将从台账中隐藏，原工时和审核历史保留。' : confirmAction?.action === 'attachment' ? '删除后文件将无法查看，已提交快照中的存档文件禁止删除。' : confirmAction?.action === 'void' ? '作废后该记录不再计入实际工时，原记录保留。' : '确认对当前任务执行此操作。'" :busy="busy" manage-focus @close="confirmAction=null">
    <p>{{ confirmAction?.action==='attachment' ? confirmAction.log?.originalName : row?.title }}</p><p v-if="error" role="alert" class="as-task-danger-text">{{ error }}</p><template #footer><button class="as-button as-button--secondary" type="button" :disabled="busy" @click="confirmAction=null">取消</button><button class="as-button" :class="['delete','void','reject','cancel','attachment'].includes(confirmAction?.action) ? 'as-button--danger' : 'as-button--primary'" type="button" :disabled="busy" @click="applyAction">{{ busy ? '正在处理…' : '确认' }}</button></template>
  </ModalShell>
  <UnsavedChangesDialog :open="discardOpen" :layer="3300" @cancel="discardOpen=false;discardAction=null" @confirm="confirmDiscard" />
</template>

<style scoped>
.as-task-page-back { display:flex; align-items:center; justify-content:space-between; gap:12px; margin-bottom:16px; }
.as-task-drawer.as-task-drawer--page { display:grid; width:100%; min-width:0; height:auto; grid-template-columns:minmax(0,1.2fr) minmax(300px,.85fr); gap:0 20px; align-items:start; }
.as-task-drawer--page .as-task-drawer-head { grid-column:1/-1; border:1px solid var(--as-border); border-radius:8px; margin-bottom:16px; }
.as-task-drawer--page .as-task-drawer-head h1 { outline:none; margin:0; font-size:22px; overflow-wrap:anywhere; }
.as-task-drawer--page .as-task-drawer-tabs { grid-column:1; flex-wrap:wrap; border:1px solid var(--as-border); border-radius:8px 8px 0 0; padding:4px 10px; }
.as-task-drawer--page .as-task-drawer-body { grid-column:1; overflow:visible; background:transparent; padding:0; }
.as-task-drawer--page .as-task-drawer-foot { grid-column:1; flex-wrap:wrap; border:1px solid var(--as-border); border-radius:0 0 8px 8px; }
.as-task-drawer--page .as-task-error-band { grid-column:1; }
.as-task-page-timeline { grid-column:2; grid-row:2/6; border:1px solid var(--as-border); border-radius:8px; background:var(--as-panel); padding:20px; min-width:0; }
.as-task-page-timeline h2 { margin:0 0 16px; padding-left:10px; border-left:3px solid var(--as-primary); font-size:16px; }
.as-task-page-timeline ol { list-style:none; padding:0; margin:20px 0 0 8px; }
.as-task-page-timeline li { position:relative; margin:0; border-left:2px solid var(--as-border); padding:0 0 24px 20px; overflow-wrap:anywhere; }
.as-task-page-timeline li::before { content:''; position:absolute; left:-5px; top:4px; width:8px; height:8px; border-radius:50%; background:var(--as-primary); }
.as-task-page-timeline li[data-state="rejected"]::before { background:var(--as-danger); }
.as-task-page-timeline time { display:block; margin-top:5px; color:var(--as-muted); font-size:12px; }
.as-task-page-timeline p { white-space:pre-wrap; line-height:1.6; }
@media (min-width:841px) and (max-width:1180px) { .as-task-drawer.as-task-drawer--page { grid-template-columns:minmax(0,1fr); gap:16px; }.as-task-page-timeline { grid-column:1;grid-row:auto; }.as-task-drawer--page .as-task-drawer-head { margin:0; } }
.as-task-summary { display:grid; gap:var(--as-task-summary-section-gap); color:var(--as-text); font-size:13px; line-height:1.5; }
.as-task-summary-tags { display:flex; flex-wrap:wrap; align-items:center; gap:var(--as-task-summary-gap); }
.as-task-summary-description { margin:0; color:var(--as-muted); white-space:pre-wrap; overflow-wrap:anywhere; }
.as-task-summary-grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:var(--as-task-summary-gap); margin:0; }
.as-task-summary-grid > div { min-width:0; border:1px solid var(--as-border); border-radius:8px; padding:10px; background:var(--as-soft); }
.as-task-summary-grid dd { margin:2px 0 0; overflow-wrap:anywhere; }
.as-task-summary-project { border:0; padding:0; background:transparent; color:var(--as-primary); font:inherit; text-align:left; overflow-wrap:anywhere; }
.as-task-summary-project:hover { text-decoration:underline; }
.as-task-summary h3 { margin:0 0 var(--as-task-summary-gap); font-size:13px; font-weight:500; }
.as-task-summary-files :deep(.as-attachment-panel) { overflow:hidden; border:1px solid var(--as-border); border-radius:8px; }
.as-task-summary-files :deep(.as-attachment-list) { border:0; }
.as-task-summary-files :deep(.as-attachment-list > div) { min-height:40px; grid-template-columns:28px minmax(0,1fr) auto; background:var(--as-soft); }
.as-task-summary-files :deep(.as-attachment-list small) { display:none; }
.as-task-summary-files :deep(.as-attachment-preview) { width:28px; height:28px; }
.as-task-summary-records ul { display:grid; gap:var(--as-task-summary-gap); list-style:none; margin:0; padding:0; }
.as-task-summary-records li, .as-task-summary-empty { margin:0; border-left:2px solid var(--as-border); padding-left:12px; color:var(--as-muted); font-size:12px; overflow-wrap:anywhere; }
.as-task-summary-records li p { margin:4px 0 0; white-space:pre-wrap; }
.as-task-summary-error { color:var(--as-danger); }
.as-task-drawer { height:100%; min-height:0; display:flex; flex-direction:column; color:var(--as-text); font-size:13px; }
.as-task-drawer-head { display:flex; align-items:center; gap:12px; padding:16px; border-bottom:1px solid var(--as-border); background:var(--as-panel); }
.as-task-drawer-head > div { min-width:0; flex:1; }
.as-task-drawer-head h2 { margin:0; font-size:18px; overflow-wrap:anywhere; }
.as-task-drawer-head p { margin:5px 0 0; display:flex; flex-wrap:wrap; align-items:center; gap:8px; color:var(--as-muted); font-size:11px; }
.as-task-drawer-icon { width:40px; height:40px; border-radius:50%; display:grid; place-items:center; color:var(--as-primary); background:#eff6ff; flex-shrink:0; }
.as-task-drawer-tabs { display:flex; gap:4px; padding:8px 16px 0; border-bottom:1px solid var(--as-border); background:var(--as-panel); }
.as-task-drawer-tabs button { border:0; border-bottom:2px solid transparent; background:transparent; color:var(--as-muted); padding:10px; }
.as-task-drawer-tabs button.active { color:var(--as-primary); border-bottom-color:var(--as-primary); }
.as-task-drawer-body { min-height:0; flex:1; overflow:auto; padding:16px; background:var(--as-soft); }
.as-task-detail-section { background:var(--as-panel); border:1px solid var(--as-border); border-radius:8px; padding:16px; box-shadow:0 1px 2px rgb(16 24 40 / 4%); }
.as-task-detail-section h3 { display:flex; align-items:center; gap:7px; margin:0 0 16px; font-size:14px; border-left:3px solid var(--as-primary); padding-left:9px; }
.as-task-detail-section h3 > svg { width:16px; height:16px; color:var(--as-muted); }
.as-task-detail-section h3 > span { margin-left:auto; color:var(--as-primary); }
.as-task-form, .as-task-info-grid, .as-task-log-form { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:16px; margin:0; }
.as-task-field { min-width:0; display:flex; flex-direction:column; gap:6px; }
.as-task-field-wide { grid-column:1/-1; }
.as-task-field > label, .as-task-info-grid dt, .as-task-review-form > label { color:var(--as-muted); font-size:12px; }
.as-task-field small { color:var(--as-danger); }
.as-task-field label > span { color:var(--as-danger); }
.as-task-field :is(input,textarea), .as-task-review-form > textarea { width:100%; min-width:0; border:1px solid var(--as-border); border-radius:6px; padding:9px 10px; background:var(--as-panel); color:var(--as-text); }
.as-task-field input[aria-invalid="true"] { border-color:var(--as-danger); }
.as-task-check { display:flex; align-items:center; gap:8px; }
.as-task-info-grid dd { margin:6px 0 0; font-size:14px; line-height:1.6; overflow-wrap:anywhere; }
.as-task-whitespace { white-space:pre-wrap; overflow-wrap:anywhere; }
.as-task-history { list-style:none; margin:16px 0 0; padding:0; }
.as-task-history li { display:flex; justify-content:space-between; align-items:flex-start; gap:12px; border-top:1px solid var(--as-border); padding:14px 0; }
.as-task-history li > div { min-width:0; flex:1; }
.as-task-project-meta { gap:6px; color:var(--as-muted); font-size:12px; }
.as-task-history strong, .as-task-history span { display:block; }
.as-task-history span, .as-task-history p, .as-task-note, .as-task-empty-copy { margin:6px 0; color:var(--as-muted); font-size:12px; }
.as-task-history details { margin-top:8px; }
.as-task-review-form { display:grid; gap:8px; }
.as-task-review-form > div { display:flex; gap:8px; }
.as-task-drawer-foot { display:flex; flex-shrink:0; justify-content:center; flex-wrap:wrap; gap:8px; background:var(--as-panel); border-top:1px solid var(--as-border); padding:12px 16px; }
.as-task-error-band { padding:12px 16px; background:#fff3f4; color:var(--as-danger); border-top:1px solid #efc8cd; }
.as-task-directory-error { margin-top:12px; color:var(--as-danger); }
.as-task-text-button { border:0; background:transparent; padding:3px 0; color:var(--as-primary); text-align:left; font-size:12px; }
.as-task-danger-text { color:var(--as-danger); }
.as-task-success { color:var(--as-success); }
</style>

<style>
.as-task-summary-modal {
  --as-task-summary-width:640px;
  --as-task-summary-inset:20px;
  --as-task-summary-gap:8px;
  --as-task-summary-section-gap:16px;
  z-index:var(--mj-layer-dialog,170);
}
.as-task-summary-modal .as-modal { width:min(var(--as-task-summary-width),100%); border-radius:12px; }
.as-task-summary-modal .as-modal__head { min-height:64px; padding:16px var(--as-task-summary-inset); }
.as-task-summary-modal .as-modal__body { padding:var(--as-task-summary-inset); }
.as-task-summary-modal .as-modal__foot { padding:14px var(--as-task-summary-inset); }
@media (min-width: 769px) {
.as-task-create-modal .as-modal { width:min(800px,100%); border-radius:16px; }
.as-task-create-modal .as-modal__head { padding:24px; min-height:78px; }
.as-task-create-modal .as-modal__head h2 { font-size:20px; }
.as-task-create-modal .as-modal__body { padding:24px; }
.as-task-create-modal .as-modal__foot { padding:18px 24px; gap:10px; }
.as-task-create-form { gap:22px 16px; }
.as-task-create-form .as-task-field { gap:10px; }
.as-task-create-form .as-task-field > label { font-size:14px; }
.as-task-create-form .as-task-field :is(input:not([type=file]),textarea) { border-radius:10px; padding:12px; font-size:15px; }
.as-task-create-form textarea { min-height:94px; }
}
.as-task-create-priority { border:0; padding:0; margin:0; display:flex; gap:22px; }
.as-task-create-priority legend { color:var(--as-muted); font-size:14px; margin-bottom:20px; }
.as-task-create-priority label { display:flex; align-items:center; gap:7px; }
.as-task-create-priority input { accent-color:var(--as-primary); }
.as-task-create-upload { position:relative; display:flex; flex-direction:column; align-items:center; justify-content:center; gap:8px; min-height:98px; border:2px dashed var(--as-border); border-radius:12px; background:var(--as-soft); color:var(--as-muted); cursor:pointer; }
.as-task-create-upload input { position:absolute; inset:0; width:100%; height:100%; opacity:0; cursor:pointer; }
.as-task-create-upload:focus-within { outline:2px solid var(--as-primary); outline-offset:2px; }
</style>
