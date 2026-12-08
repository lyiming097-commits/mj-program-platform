<script setup>
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { Target, X } from "@lucide/vue";
import { PlatformDetailDrawer } from "@platform-ui";
import { apiGet } from "@/api";
import OpportunityRichRecord from "./OpportunityRichRecord.vue";
import OpportunityAttachment from "./OpportunityAttachment.vue";
import OpportunityWorkflowPanel from "./OpportunityWorkflowPanel.vue";
import { boardStage, chinaDate, departmentNames, display, endpoint, metricRows, probabilityText } from "./opportunityDisplay";
const props = defineProps({ item: { type: Object, default: null }, suspended: Boolean });
defineEmits(["close", "changed"]);
const workflowBlocked = ref(false);
const detail = ref(null), loading = ref(false), error = ref("");
const partners = ref([]), competitors = ref([]);
const contacts = ref([]), contactsError = ref(""), contactsLoading = ref(false);
let sequence = 0, contactSequence = 0;
const record = computed(() => detail.value || props.item || {});
const amounts = computed(() => metricRows(record.value));
const groups = computed(() => [
  { title: "基本信息", fields: [["商机名称", record.value.name], ["商机编号", record.value.id], ["当前阶段", boardStage(record.value)], ["商机状态", record.value.status], ["负责人", record.value.owner], ["方案负责人", record.value.solutionOwnerName], ["所属部门", departmentNames(record.value)], ["参与人员", record.value.participants], ["客户名称", record.value.customerName], ["客户地区", [record.value.customerProvince, record.value.customerCity].filter(Boolean).join(" · ")], ["签约客户", record.value.signingCustomerName], ["签约客户地区", [record.value.signingCustomerProvince, record.value.signingCustomerCity].filter(Boolean).join(" · ")], ["经销商", record.value.dealerCustomerName], ["经销商地区", [record.value.dealerCustomerProvince, record.value.dealerCustomerCity].filter(Boolean).join(" · ")], ["项目情况", record.value.projectSituation], ["订单类型", record.value.orderType], ["线索来源", record.value.leadSource], ["成功率", probabilityText(record.value.probability)], ["项目时间", record.value.projectTime], ["预计成交日期", record.value.expectedCloseDate], ["最近跟进", record.value.lastFollowTime], ["更新时间", chinaDate(record.value.updatedAt)]] },
  { title: "金额信息", fields: amounts.value.map(row => [row.label, row.value]) },
  { title: "项目与投标", fields: [["阶段描述", record.value.stageDesc], ["项目概况", record.value.overview], ["采购需求", record.value.purchaseNeed], ["教室数量", record.value.classroomCount], ["我方可以参与产品", record.value.canParticipate], ["不能参与产品及原因", record.value.cannotParticipate], ["关键人物", record.value.keyPerson], ["预计完工开始", record.value.expectedCompletionStartDate], ["预计完工结束", record.value.expectedCompletionEndDate], ["必须按期完工", record.value.deadlineMustFinish], ["开标时间", record.value.bidTime], ["控标程度", record.value.bidControlLevel], ["评分标准", record.value.bidScoreLevel], [record.value.projectSituation === "被动项目" ? "投标策略" : "控标策略", record.value.bidStrategy], ["投标备注", record.value.bidRemark]] },
  { title: "项目销售内容", fields: [["集成工作", record.value.integrationWorkTypes], ["工程：施工面积(㎡)", record.value.integrationEngineeringArea], ["布线：教室(间)", record.value.integrationWiringClassrooms], ["设备：教室(间)", record.value.integrationEquipmentClassrooms], ["家具：教室(间)", record.value.integrationFurnitureClassrooms]] },
  { title: "合同信息", fields: [["合同编号", record.value.contractNo], ["合同类型", record.value.contractType], ["签约公司", record.value.signingCompany], ["签订日期", record.value.contractSigningDate], ["下单时间", record.value.orderTime]] },
]);
const richRecords = computed(() => [['winRecord', '中标记录'], ['failureReason', '失败放弃说明'], ['contractInfo', '合同说明']].filter(([key]) => record.value[key]));
const attachments = computed(() => Array.isArray(record.value.contractAttachment) ? record.value.contractAttachment : []);
async function loadContacts() {
  const id = record.value.customerId;
  const current = ++contactSequence;
  contacts.value = []; contactsError.value = ''; contactsLoading.value = false;
  if (!id) return;
  contactsLoading.value = true;
  try {
    const result = await apiGet(`/api/production-order-new/crm-parity/customers/${encodeURIComponent(id)}`);
    if (current === contactSequence) contacts.value = result.item?.contacts || [];
  } catch (reason) { if (current === contactSequence) contactsError.value = reason.message || '客户联系人读取失败'; }
  finally { if (current === contactSequence) contactsLoading.value = false; }
}
async function loadDetail() {
  if (!props.item) return;
  const current = ++sequence, id = props.item.id;
  loading.value = true; error.value = ""; detail.value = null; partners.value = []; competitors.value = [];
  try {
    const result = await apiGet(`${endpoint}/${encodeURIComponent(id)}`);
    if (current !== sequence) return;
    detail.value = result.item; partners.value = result.integrators || []; competitors.value = result.competitors || []; loadContacts();
  } catch (reason) { if (current === sequence) error.value = reason.message || "商机详情读取失败"; }
  finally { if (current === sequence) loading.value = false; }
}
watch(() => props.item, item => {
  ++sequence; ++contactSequence;
  detail.value = null; contacts.value = []; contactsError.value = ""; contactsLoading.value = false; error.value = "";
  if (item) loadDetail();
}, { immediate: true });
onBeforeUnmount(() => { ++sequence; ++contactSequence; });
</script>

<template>
  <PlatformDetailDrawer :open="Boolean(item)" :suspended="suspended || workflowBlocked" labelled-by="opportunity-detail-title" @close="$emit('close')">
    <div class="opportunity-detail-shell flex h-full min-h-0 flex-col overflow-hidden bg-slate-50">
      <header class="flex shrink-0 items-start justify-between gap-4 border-b border-slate-200 bg-white px-6 py-5">
        <div class="flex min-w-0 items-center gap-3"><span class="rounded-full border border-blue-100 bg-blue-50 p-2.5 text-blue-600"><Target class="h-5 w-5" /></span><div class="min-w-0"><h2 id="opportunity-detail-title" class="truncate text-base font-bold text-slate-900" :title="record.name">{{ record.name || '商机详情' }}</h2><p class="mt-1 text-xs text-slate-500">{{ boardStage(record) }} · CRM 商机 · 只读</p></div></div>
        <button type="button" class="rounded-full p-2 text-slate-400 hover:bg-slate-100" aria-label="关闭商机详情" :disabled="workflowBlocked" @click="$emit('close')"><X class="h-5 w-5" /></button>
      </header>
      <div class="min-h-0 flex-1 overflow-auto p-6">
        <OpportunityWorkflowPanel v-if="item" :key="item.id" :item="item" :suspended="suspended" class="mb-5" @blocked="workflowBlocked = $event" @changed="$emit('changed', $event)" />
        <section id="opportunity-info" aria-label="项目信息" class="space-y-5" :aria-busy="loading">
          <p v-if="loading" role="status" class="py-16 text-center text-sm text-slate-500">正在读取商机详情…</p>
          <div v-else-if="error" role="alert" class="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700">{{ error }}<button type="button" class="ml-3 underline" @click="loadDetail">重试详情</button></div>
          <template v-else>
            <section v-for="group in groups" :key="group.title" class="rounded-lg border border-slate-200 bg-white p-5 shadow-sm" :aria-label="group.title">
              <h3 class="mb-5 flex items-center gap-2 text-[13px] font-semibold text-slate-900"><span class="h-3.5 w-1 rounded-sm bg-blue-600" />{{ group.title }}</h3>
              <dl class="grid grid-cols-2 gap-x-8 gap-y-5"><div v-for="[label, value] in group.fields" :key="label" class="min-w-0"><dt class="mb-1.5 text-xs text-slate-500">{{ label }}</dt><dd class="whitespace-pre-wrap break-words text-sm text-slate-800">{{ display(value) }}</dd></div></dl>
            </section>
            <section v-for="[key,label] in richRecords" :key="key" class="rounded-lg border border-slate-200 bg-white p-5 shadow-sm" :aria-label="label"><h3 class="mb-4 text-[13px] font-semibold">{{ label }}</h3><OpportunityRichRecord :value="record[key]" :opportunity-id="record.id" /></section>
            <section v-if="attachments.length" class="rounded-lg border border-slate-200 bg-white p-5 shadow-sm" aria-label="合同附件"><h3 class="mb-4 text-[13px] font-semibold">合同附件</h3><ul class="space-y-3"><li v-for="file in attachments" :key="file.id || file.path"><OpportunityAttachment :file="typeof file === 'object' ? file : { name: file }" :opportunity-id="record.id" /></li></ul></section>
            <section class="rounded-lg border border-slate-200 bg-white p-5 shadow-sm" aria-label="终端用户关键人"><h3 class="mb-4 text-[13px] font-semibold">终端用户关键人</h3>
              <p v-if="contactsLoading" role="status">正在读取联系人…</p><p v-else-if="contactsError" role="alert">{{ contactsError }}<button type="button" class="ml-3 text-blue-600 underline" @click="loadContacts">重试联系人</button></p>
              <table v-else class="opportunity-detail-table" aria-label="终端用户联系人"><thead><tr><th v-for="label in ['联系人', '手机', '微信', '职位']" :key="label" scope="col">{{ label }}</th></tr></thead><tbody><tr v-for="(contact,index) in contacts" :key="contact.id || index"><td>{{ display(contact.name) }}</td><td>{{ display(contact.phone) }}</td><td>{{ display(contact.wechat) }}</td><td>{{ display(contact.position) }}</td></tr><tr v-if="!contacts.length"><td colspan="4">暂无联系人</td></tr></tbody></table>
            </section>
            <section class="rounded-lg border border-slate-200 bg-white p-5 shadow-sm" aria-label="合作与竞争"><h3 class="mb-5 text-[13px] font-semibold text-slate-900">合作与竞争</h3>
              <table class="opportunity-detail-table" aria-label="经销商情况"><thead><tr><th v-for="label in ['经销商', '能力', '接受情况', '认投情况']" :key="label" scope="col">{{ label }}</th></tr></thead><tbody><tr v-for="(partner,index) in partners" :key="partner.id || index"><td>{{ display(partner.name) }}</td><td>{{ display(partner.ability) }}</td><td>{{ display(partner.accept) }}</td><td>{{ display(partner.vote) }}</td></tr><tr v-if="!partners.length"><td colspan="4">暂无经销商记录</td></tr></tbody></table>
              <table class="opportunity-detail-table mt-5" aria-label="竞争对手情况"><thead><tr><th scope="col">竞争厂商</th><th scope="col">竞争详情</th></tr></thead><tbody><tr v-for="(competitor,index) in competitors" :key="competitor.id || index"><td>{{ display(competitor.vendor || competitor.name) }}</td><td>{{ display(competitor.detail) }}</td></tr><tr v-if="!competitors.length"><td colspan="2">暂无竞争对手记录</td></tr></tbody></table>
            </section>
          </template>
        </section>
      </div>
      <footer class="flex shrink-0 justify-end gap-3 border-t border-slate-200 bg-white px-6 py-3"><button type="button" class="rounded-md border border-slate-200 px-4 py-2 text-sm text-slate-600 hover:bg-slate-50" :disabled="workflowBlocked" @click="$emit('close')">关闭</button></footer>
    </div>
  </PlatformDetailDrawer>
</template>

<style scoped>
:global(.platform-detail-drawer-panel:has(> .opportunity-detail-shell)) { width: min(100vw, 1180px); }
.opportunity-detail-table { width: 100%; border-collapse: collapse; font-size: 13px; text-align: left; }
.opportunity-detail-table th { background: #f8fafc; color: #64748b; font-weight: 500; }
.opportunity-detail-table th,.opportunity-detail-table td { border: 1px solid #e2e8f0; padding: 10px; white-space: pre-wrap; overflow-wrap: anywhere; }
</style>
