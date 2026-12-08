<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, ref, toRef, watch } from "vue";
import {
  Building2,
  Calendar,
  ArrowRight,
  DollarSign,
  FileText,
  Loader2,
  MapPin,
  Phone,
  TrendingUp,
  UserRound,
  Users,
  X,
} from "@lucide/vue";

import { useDialogFocus } from "@/composables/useDialogFocus";

const props = defineProps({
  open: { type: Boolean, default: false },
  loading: { type: Boolean, default: false },
  error: { type: String, default: "" },
  detail: { type: Object, default: null },
});

const emit = defineEmits(["close", "open-opportunity"]);
const customerTabs = ["basic", "visits", "opportunities", "deals"];
const activeTab = ref("basic");
const dialogRef = ref(null);

const record = computed(() => props.detail?.item || null);
const contacts = computed(() => (Array.isArray(props.detail?.contacts) ? props.detail.contacts : []));
const visits = computed(() => (Array.isArray(props.detail?.visits) ? props.detail.visits : []));
const opportunities = computed(() => (Array.isArray(props.detail?.opportunities) ? props.detail.opportunities : []));
const wonOpportunities = computed(() => (
  Array.isArray(props.detail?.wonOpportunities)
    ? props.detail.wonOpportunities
    : opportunities.value.filter((item) => String(item?.stage || "").trim() === "项目签订")
));
const wonAmount = computed(() => wonOpportunities.value.reduce((sum, item) => sum + Number(item?.ourAmount ?? item?.amount ?? 0), 0));

watch(() => props.open, (value) => {
  if (value) activeTab.value = "basic";
});

function text(value) {
  return String(value ?? "").trim() || "-";
}

function money(value) {
  const amount = Number(String(value ?? "").replace(/,/g, ""));
  return Number.isFinite(amount)
    ? `¥${amount.toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
    : "-";
}

function stageClass(stage) {
  if (String(stage || "").trim() === "项目签订") return "is-success";
  if (["项目失败", "已失败", "已作废"].includes(String(stage || "").trim())) return "is-muted";
  return "is-info";
}

function close() {
  emit("close");
}

const { handleKeydown } = useDialogFocus(dialogRef, {
  open: toRef(props, "open"),
  initialSelector: "[data-dialog-close]",
  onEscape: close,
  lockScroll: true,
});

function opportunityId(value) {
  return String(value?.opportunityId || value?.id || value?.opportunity?.id || "").trim();
}

function openOpportunityOrders(value) {
  const id = opportunityId(value);
  if (!id) return;
  emit("open-opportunity", { ...value, opportunityId: id });
}

function handleCustomerTabKeydown(event, currentTab) {
  const currentIndex = customerTabs.indexOf(currentTab);
  if (currentIndex < 0) return;
  let nextIndex = currentIndex;
  if (event.key === "ArrowRight") nextIndex = (currentIndex + 1) % customerTabs.length;
  else if (event.key === "ArrowLeft") nextIndex = (currentIndex - 1 + customerTabs.length) % customerTabs.length;
  else if (event.key === "Home") nextIndex = 0;
  else if (event.key === "End") nextIndex = customerTabs.length - 1;
  else return;
  event.preventDefault();
  activeTab.value = customerTabs[nextIndex];
  const tabs = event.currentTarget.closest('[role="tablist"]')?.querySelectorAll('[role="tab"]');
  tabs?.[nextIndex]?.focus();
}

</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="crm-customer-detail-layer"
      role="dialog"
      aria-modal="true"
      aria-label="CRM客户详情"
      :aria-busy="loading || undefined"
      tabindex="-1"
      ref="dialogRef"
      @keydown="handleKeydown"
    >
      <button type="button" class="crm-customer-detail-backdrop" tabindex="-1" aria-label="关闭客户详情" v-backdrop-dismiss="close" />
      <aside class="crm-customer-detail-drawer" @click.stop>
        <header class="crm-customer-detail-header">
          <div class="crm-customer-detail-heading">
            <span class="crm-customer-detail-icon"><Building2 class="h-4 w-4" /></span>
            <div class="min-w-0">
              <h2 :title="record?.name || ''">{{ text(record?.shortName || record?.name) }}</h2>
              <div class="crm-customer-detail-subtitle">
                <span>{{ text(record?.name) }}</span>
                <span v-if="record?.level" class="crm-board-status is-info">{{ record.level }}</span>
              </div>
            </div>
          </div>
          <button type="button" class="crm-board-close" data-dialog-close title="关闭" aria-label="关闭客户详情" @click="close"><X class="h-5 w-5" /></button>
        </header>

        <nav class="crm-customer-detail-tabs" role="tablist" aria-label="客户详情页签">
          <button id="crm-customer-tab-basic" type="button" role="tab" aria-controls="crm-customer-panel-basic" :aria-selected="activeTab === 'basic'" :tabindex="activeTab === 'basic' ? 0 : -1" :class="{ active: activeTab === 'basic' }" @click="activeTab = 'basic'" @keydown="handleCustomerTabKeydown($event, 'basic')"><FileText class="h-3.5 w-3.5" />基础信息</button>
          <button id="crm-customer-tab-visits" type="button" role="tab" aria-controls="crm-customer-panel-visits" :aria-selected="activeTab === 'visits'" :tabindex="activeTab === 'visits' ? 0 : -1" :class="{ active: activeTab === 'visits' }" @click="activeTab = 'visits'" @keydown="handleCustomerTabKeydown($event, 'visits')"><Calendar class="h-3.5 w-3.5" />拜访记录<span>{{ visits.length }}</span></button>
          <button id="crm-customer-tab-opportunities" type="button" role="tab" aria-controls="crm-customer-panel-opportunities" :aria-selected="activeTab === 'opportunities'" :tabindex="activeTab === 'opportunities' ? 0 : -1" :class="{ active: activeTab === 'opportunities' }" @click="activeTab = 'opportunities'" @keydown="handleCustomerTabKeydown($event, 'opportunities')"><TrendingUp class="h-3.5 w-3.5" />商机详情<span>{{ opportunities.length }}</span></button>
          <button id="crm-customer-tab-deals" type="button" role="tab" aria-controls="crm-customer-panel-deals" :aria-selected="activeTab === 'deals'" :tabindex="activeTab === 'deals' ? 0 : -1" :class="{ active: activeTab === 'deals' }" @click="activeTab = 'deals'" @keydown="handleCustomerTabKeydown($event, 'deals')"><DollarSign class="h-3.5 w-3.5" />历史成交<span>{{ wonOpportunities.length }}</span></button>
        </nav>

        <main class="crm-customer-detail-body">
          <div v-if="loading" class="crm-board-detail-loading" role="status"><Loader2 class="h-5 w-5 animate-spin" />正在加载客户详情...</div>
          <p v-else-if="error" class="crm-board-error" role="alert">{{ error }}</p>
          <template v-else-if="record">
            <section id="crm-customer-panel-basic" v-show="activeTab === 'basic'" class="crm-customer-detail-section" role="tabpanel" aria-labelledby="crm-customer-tab-basic">
              <div class="crm-customer-detail-section-title"><Building2 class="h-4 w-4" />基础信息</div>
              <dl class="crm-customer-detail-grid">
                <div><dt>客户全称</dt><dd>{{ text(record.fullName || record.name) }}</dd></div>
                <div><dt>客户简称</dt><dd>{{ text(record.shortName) }}</dd></div>
                <div><dt>客户等级</dt><dd>{{ text(record.level) }}</dd></div>
                <div><dt>行业</dt><dd>{{ text(record.industry) }}</dd></div>
                <div><dt>业务员</dt><dd><span class="crm-board-person"><UserRound class="h-3.5 w-3.5" />{{ text(record.owner) }}</span></dd></div>
                <div><dt>部门</dt><dd>{{ text(record.department) }}</dd></div>
                <div><dt>一级分类</dt><dd>{{ text(record.categoryLevel1) }}</dd></div>
                <div><dt>二级分类</dt><dd>{{ text(record.categoryLevel2) }}</dd></div>
                <div><dt>税号</dt><dd>{{ text(record.taxNumber) }}</dd></div>
                <div><dt>联系电话</dt><dd><span class="crm-board-person"><Phone class="h-3.5 w-3.5" />{{ text(record.phone || record.businessPhone) }}</span></dd></div>
                <div class="wide"><dt>地址</dt><dd><span class="crm-board-person"><MapPin class="h-3.5 w-3.5" />{{ [record.province, record.city, record.address || record.businessAddress].filter(Boolean).join(" / ") || "-" }}</span></dd></div>
                <div><dt>开户行</dt><dd>{{ text(record.bankName) }}</dd></div>
                <div><dt>银行账号</dt><dd>{{ text(record.bankAccount) }}</dd></div>
                <div><dt>历史收入</dt><dd>{{ money(record.historicalRevenue) }}</dd></div>
                <div><dt>本年收入</dt><dd>{{ money(record.thisYearRevenue) }}</dd></div>
                <div class="wide"><dt>备注</dt><dd class="crm-customer-detail-pre">{{ text(record.remark) }}</dd></div>
              </dl>

              <div class="crm-customer-detail-subsection">
                <div class="crm-customer-detail-section-title"><Users class="h-4 w-4" />联系人</div>
                <div class="crm-customer-detail-table-wrap">
                  <table class="crm-customer-detail-table">
                    <thead><tr><th>姓名</th><th>职务</th><th>电话</th><th>微信</th></tr></thead>
                    <tbody>
                      <tr v-for="contact in contacts" :key="contact.id"><td>{{ text(contact.name) }}</td><td>{{ text(contact.position) }}</td><td>{{ text(contact.phone) }}</td><td>{{ text(contact.wechat) }}</td></tr>
                      <tr v-if="!contacts.length"><td colspan="4" class="is-empty">暂无联系人</td></tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </section>

            <section id="crm-customer-panel-visits" v-show="activeTab === 'visits'" class="crm-customer-detail-section" role="tabpanel" aria-labelledby="crm-customer-tab-visits">
              <div class="crm-customer-detail-section-heading"><div class="crm-customer-detail-section-title"><Calendar class="h-4 w-4" />拜访记录</div><strong>{{ visits.length }} 条</strong></div>
              <div class="crm-customer-detail-table-wrap">
                <table class="crm-customer-detail-table crm-customer-detail-table-wide">
                  <thead><tr><th>拜访时间</th><th>拜访人</th><th>拜访目的</th><th>地址</th><th>拜访结果</th></tr></thead>
                  <tbody>
                    <tr v-for="visit in visits" :key="visit.id"><td>{{ text(visit.startTime) }}</td><td>{{ text(visit.visitor) }}</td><td>{{ text(visit.purpose) }}</td><td>{{ text(visit.address || [visit.province, visit.city].filter(Boolean).join(" / ")) }}</td><td class="crm-customer-detail-pre">{{ text(visit.result || visit.summary) }}</td></tr>
                    <tr v-if="!visits.length"><td colspan="5" class="is-empty">暂无拜访记录</td></tr>
                  </tbody>
                </table>
              </div>
            </section>

            <section id="crm-customer-panel-opportunities" v-show="activeTab === 'opportunities'" class="crm-customer-detail-section" role="tabpanel" aria-labelledby="crm-customer-tab-opportunities">
              <div class="crm-customer-detail-section-heading"><div class="crm-customer-detail-section-title"><TrendingUp class="h-4 w-4" />商机详情</div><strong>{{ opportunities.length }} 条</strong></div>
              <div class="crm-customer-detail-table-wrap">
                <table class="crm-customer-detail-table crm-customer-detail-table-wide">
                  <thead><tr><th>商机名称</th><th>阶段</th><th>我方合同金额</th><th>项目总金额</th><th>业务员</th><th>预计成交日期</th><th>操作</th></tr></thead>
                  <tbody>
                    <tr v-for="opportunity in opportunities" :key="opportunity.id || opportunity.opportunityId" :tabindex="opportunityId(opportunity) ? 0 : undefined" :aria-label="opportunityId(opportunity) ? `打开 ${text(opportunity.name)} 的项目订单` : undefined" @keydown.enter.self.prevent="openOpportunityOrders(opportunity)" @keydown.space.self.prevent="openOpportunityOrders(opportunity)"><td class="is-primary">{{ text(opportunity.name) }}</td><td><span class="crm-board-status" :class="stageClass(opportunity.stage)">{{ text(opportunity.stage) }}</span></td><td>{{ money(opportunity.ourAmount ?? opportunity.amount) }}</td><td>{{ money(opportunity.totalAmount) }}</td><td>{{ text(opportunity.owner) }}</td><td>{{ text(opportunity.expectedCloseDate) }}</td><td><button v-if="opportunityId(opportunity)" type="button" class="crm-customer-detail-action" :aria-label="`查看 ${text(opportunity.name)} 的项目订单`" @click.stop="openOpportunityOrders(opportunity)"><ArrowRight class="h-3.5 w-3.5" />查看项目订单</button><span v-else class="crm-customer-detail-muted">未关联项目</span></td></tr>
                    <tr v-if="!opportunities.length"><td colspan="7" class="is-empty">暂无商机</td></tr>
                  </tbody>
                </table>
              </div>
            </section>

            <section id="crm-customer-panel-deals" v-show="activeTab === 'deals'" class="crm-customer-detail-section" role="tabpanel" aria-labelledby="crm-customer-tab-deals">
              <div class="crm-customer-deal-summary"><div><span>成交笔数</span><strong>{{ wonOpportunities.length }}</strong></div><div><span>我方合同金额</span><strong>{{ money(wonAmount) }}</strong></div></div>
              <div class="crm-customer-detail-table-wrap">
                <table class="crm-customer-detail-table crm-customer-detail-table-wide">
                  <thead><tr><th>商机名称</th><th>我方合同金额</th><th>成交日期</th><th>业务员</th><th>操作</th></tr></thead>
                  <tbody>
                    <tr v-for="opportunity in wonOpportunities" :key="opportunity.id || opportunity.opportunityId" :tabindex="opportunityId(opportunity) ? 0 : undefined" :aria-label="opportunityId(opportunity) ? `打开 ${text(opportunity.name)} 的项目订单` : undefined" @keydown.enter.self.prevent="openOpportunityOrders(opportunity)" @keydown.space.self.prevent="openOpportunityOrders(opportunity)"><td class="is-primary">{{ text(opportunity.name) }}</td><td>{{ money(opportunity.ourAmount ?? opportunity.amount) }}</td><td>{{ text(opportunity.expectedCloseDate || opportunity.contractSigningDate) }}</td><td>{{ text(opportunity.owner) }}</td><td><button v-if="opportunityId(opportunity)" type="button" class="crm-customer-detail-action" :aria-label="`查看 ${text(opportunity.name)} 的项目订单`" @click.stop="openOpportunityOrders(opportunity)"><ArrowRight class="h-3.5 w-3.5" />查看项目订单</button><span v-else class="crm-customer-detail-muted">未关联项目</span></td></tr>
                    <tr v-if="!wonOpportunities.length"><td colspan="5" class="is-empty">暂无历史成交</td></tr>
                  </tbody>
                </table>
              </div>
            </section>
          </template>
        </main>

        <footer class="crm-customer-detail-footer"><button type="button" class="crm-board-button" @click="close">关闭</button></footer>
      </aside>
    </div>
  </Teleport>
</template>

<style scoped>
.crm-customer-detail-layer { position: fixed; inset: 0; z-index: 1250; display: flex; justify-content: flex-end; background: rgb(15 23 42 / 28%); }
.crm-customer-detail-backdrop { position: absolute; inset: 0; border: 0; background: transparent; }
.crm-customer-detail-drawer { position: relative; display: flex; width: min(75vw, 980px); max-width: 100%; height: 100%; flex-direction: column; background: #f6f7f9; box-shadow: -20px 0 50px rgb(15 23 42 / 20%); animation: crm-customer-detail-in 160ms ease-out both; }
.crm-customer-detail-header { display: flex; min-height: 82px; align-items: center; justify-content: space-between; gap: 16px; border-bottom: 1px solid #e5e7eb; background: #fff; padding: 16px 22px; }
.crm-customer-detail-heading { display: flex; min-width: 0; align-items: center; gap: 12px; }
.crm-customer-detail-icon { display: inline-flex; height: 36px; width: 36px; align-items: center; justify-content: center; border: 1px solid #e5e7eb; border-radius: 6px; background: #f8fafc; color: #475569; }
.crm-customer-detail-header h2 { margin: 0; overflow: hidden; color: #111827; font-size: 16px; font-weight: 700; text-overflow: ellipsis; white-space: nowrap; }
.crm-customer-detail-subtitle { display: flex; align-items: center; gap: 8px; margin-top: 5px; color: #94a3b8; font-size: 12px; }
.crm-customer-detail-tabs { display: flex; min-height: 48px; align-items: center; gap: 4px; border-bottom: 1px solid #e5e7eb; background: #fff; padding: 0 22px; }
.crm-customer-detail-tabs button { display: inline-flex; height: 34px; min-width: 108px; align-items: center; justify-content: center; gap: 6px; border: 1px solid transparent; border-radius: 6px; color: #64748b; font-size: 12px; font-weight: 600; }
.crm-customer-detail-tabs button:hover { background: #f8fafc; color: #334155; }
.crm-customer-detail-tabs button.active { border-color: #bfdbfe; background: #eff6ff; color: #2563eb; }
.crm-customer-detail-tabs button span { min-width: 16px; color: #94a3b8; font-size: 11px; }
.crm-customer-detail-body { min-height: 0; flex: 1; overflow-y: auto; padding: 16px 22px; }
.crm-customer-detail-section { border: 1px solid #e5e7eb; border-radius: 8px; background: #fff; padding: 18px; box-shadow: 0 1px 2px rgb(15 23 42 / 4%); }
.crm-customer-detail-section-title { display: flex; align-items: center; gap: 7px; color: #111827; font-size: 14px; font-weight: 700; }
.crm-customer-detail-section-title svg { color: #2563eb; }
.crm-customer-detail-section-heading { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 16px; }
.crm-customer-detail-section-heading > strong { color: #94a3b8; font-size: 12px; font-weight: 600; }
.crm-customer-detail-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px 24px; margin-top: 18px; }
.crm-customer-detail-grid div.wide { grid-column: 1 / -1; }
.crm-customer-detail-grid dt { color: #94a3b8; font-size: 12px; }
.crm-customer-detail-grid dd { margin: 4px 0 0; color: #334155; font-size: 14px; font-weight: 600; word-break: break-word; }
.crm-customer-detail-pre { white-space: pre-wrap; }
.crm-customer-detail-subsection { margin-top: 22px; border-top: 1px solid #f1f5f9; padding-top: 18px; }
.crm-customer-detail-subsection .crm-customer-detail-section-title { margin-bottom: 12px; }
.crm-customer-detail-table-wrap { overflow-x: auto; border: 1px solid #e5e7eb; border-radius: 6px; }
.crm-customer-detail-table { width: 100%; min-width: 620px; border-collapse: collapse; font-size: 13px; }
.crm-customer-detail-table-wide { min-width: 760px; }
.crm-customer-detail-table th, .crm-customer-detail-table td { border-bottom: 1px solid #f1f5f9; padding: 10px 12px; text-align: left; vertical-align: middle; white-space: nowrap; }
.crm-customer-detail-table th { background: #f8fafc; color: #64748b; font-size: 12px; font-weight: 700; }
.crm-customer-detail-table td { color: #475569; }
.crm-customer-detail-table tbody tr:last-child td { border-bottom: 0; }
.crm-customer-detail-table tbody tr:hover td { background: #eff6ff80; }
.crm-customer-detail-table tbody tr[tabindex="0"] { cursor: pointer; }
.crm-customer-detail-table tbody tr[tabindex="0"]:focus-visible td { background: #eff6ff; box-shadow: inset 0 0 0 2px #2563eb; outline: none; }
.crm-customer-detail-table td.is-primary { color: #1e3a8a; font-weight: 700; }
.crm-customer-detail-action { display: inline-flex; min-height: 30px; align-items: center; gap: 5px; border: 1px solid #bfdbfe; border-radius: 6px; background: #eff6ff; padding: 0 9px; color: #1d4ed8; font-size: 12px; font-weight: 700; white-space: nowrap; }
.crm-customer-detail-action:hover { border-color: #60a5fa; background: #dbeafe; }
.crm-customer-detail-muted { color: #94a3b8; font-size: 12px; }
.crm-customer-detail-table td.is-empty { padding: 34px 12px; color: #94a3b8; text-align: center; }
.crm-customer-detail-table .crm-board-status { font-size: 11px; }
.crm-customer-deal-summary { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; margin-bottom: 18px; }
.crm-customer-deal-summary div { border: 1px solid #e5e7eb; border-radius: 6px; background: #f8fafc; padding: 12px 14px; }
.crm-customer-deal-summary span { display: block; color: #94a3b8; font-size: 12px; }
.crm-customer-deal-summary strong { display: block; margin-top: 5px; color: #1e3a8a; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 17px; }
.crm-customer-detail-footer { display: flex; flex-shrink: 0; justify-content: center; border-top: 1px solid #e5e7eb; background: #fff; padding: 12px 22px; }
@keyframes crm-customer-detail-in { from { transform: translateX(100%); } to { transform: translateX(0); } }
@media (max-width: 800px) { .crm-customer-detail-drawer { width: 100%; }.crm-customer-detail-tabs { overflow-x: auto; }.crm-customer-detail-grid { grid-template-columns: 1fr; }.crm-customer-detail-grid div.wide { grid-column: auto; } }
</style>
