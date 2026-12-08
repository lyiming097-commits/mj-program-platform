<template>
  <div class="opportunity-detail" v-loading="loading">
    <template v-if="opp">
      <div class="page-header">
        <div class="header-left">
          <el-button class="back-btn" text @click="handleBack">
            <el-icon><ArrowLeft /></el-icon>
          </el-button>
          <div class="title-wrap">
            <div class="title-kicker">
              <span>商机详情</span>
              <el-tag :type="stageTag(displayStage)" effect="plain" round>{{ stageLabel(displayStage) }}</el-tag>
              <el-tag v-if="isCrmFailed" type="danger" effect="light" round>失败/放弃</el-tag>
              <el-tag v-if="isEditing && dirty" type="warning" effect="plain" round>未保存</el-tag>
            </div>
            <h1>{{ displayName }}</h1>
            <div v-if="!isCrmSourced" class="header-meta">
              <span><el-icon><OfficeBuilding /></el-icon>{{ opp.customer_name }}</span>
              <span v-if="opp.owner_name"><el-icon><User /></el-icon>{{ opp.owner_name }}</span>
              <span v-if="opp.order_type"><el-icon><Tickets /></el-icon>{{ opp.order_type }}</span>
            </div>
          </div>
        </div>

        <div class="header-actions">
          <template v-if="isEditing">
            <el-button plain @click="cancelEdit">取消</el-button>
            <el-button type="danger" plain @click="discardEdit">放弃修改</el-button>
            <el-button type="primary" :loading="saving" class="primary-action" @click="handleSave">
              <el-icon><Check /></el-icon>
              保存修改
            </el-button>
          </template>
          <template v-else>
            <div v-if="isCrmSourced" class="crm-source-badge">
              <el-icon><Link /></el-icon>
              CRM 同步资料
            </div>
            <div v-else-if="isHistoryContext" class="history-lock-tools">
              <span>{{ historyEditEnabled ? '编辑已开启' : '已锁定' }}</span>
              <el-button size="small" text class="history-edit-toggle" @click="toggleHistoryEdit">
                {{ historyEditEnabled ? '锁定' : '开启编辑' }}
              </el-button>
            </div>
            <el-button v-if="!isCrmSourced && !isHistoryLocked" type="primary" class="primary-action" @click="startEdit">
              <el-icon><Edit /></el-icon>
              编辑商机
            </el-button>
          </template>
        </div>
      </div>

      <div v-if="isCrmSourced" class="crm-source-notice">
        <el-icon><InfoFilled /></el-icon>
        <span>商机资料以 CRM 为准；需要修改时请前往 CRM，商城会在打开项目时同步最新内容。</span>
        <time v-if="opp.crm_synced_at">最近同步 {{ formatDate(opp.crm_synced_at) }}</time>
      </div>

      <div v-if="!isCrmSourced" class="summary-grid">
        <div class="summary-card accent">
          <span>商机总金额</span>
          <strong>{{ formatMoney(opp.expected_amount) }}</strong>
        </div>
        <div class="summary-card">
          <span>我方金额</span>
          <strong>{{ formatMoney(opp.our_amount) }}</strong>
        </div>
        <div class="summary-card">
          <span>成功率</span>
          <strong>{{ opp.success_rate != null ? `${opp.success_rate}%` : '--' }}</strong>
        </div>
        <div class="summary-card">
          <span>方案数</span>
          <strong>{{ opp.solution_count || 0 }}</strong>
        </div>
        <div class="summary-card warn">
          <span>预计成交日</span>
          <strong>{{ formatDateOnly(opp.expected_close_date) }}</strong>
        </div>
      </div>

      <div class="tab-panel info-only-panel">
        <template v-if="isCrmSourced">
          <div class="crm-project-layout">
            <section class="content-card full crm-project-section">
              <div class="section-head">
                <h3>人员与归属</h3>
              </div>
              <div class="crm-read-grid">
                <div v-for="field in crmOwnershipFields" :key="field.label" class="crm-read-field" :class="{ wide: field.wide }">
                  <span>{{ field.label }}</span>
                  <strong>{{ field.value }}</strong>
                </div>
              </div>
            </section>

            <section class="content-card full crm-project-section">
              <div class="section-head">
                <h3>商机信息</h3>
              </div>
              <div class="crm-read-grid">
                <div v-for="field in crmOpportunityFields" :key="field.label" class="crm-read-field" :class="{ wide: field.wide }">
                  <span>{{ field.label }}</span>
                  <strong :class="{ money: field.money }">{{ field.value }}</strong>
                </div>
              </div>
            </section>

            <section v-if="isCrmProjectSale" class="content-card full crm-project-section">
              <div class="section-head">
                <h3>集成信息</h3>
              </div>
              <div class="crm-read-grid">
                <div v-for="field in crmIntegrationFields" :key="field.label" class="crm-read-field" :class="{ wide: field.wide }">
                  <span>{{ field.label }}</span>
                  <strong>{{ field.value }}</strong>
                </div>
              </div>
            </section>

            <section v-if="displayStage === '挂网投标'" class="content-card full crm-project-section">
              <div class="section-head">
                <h3>投标信息</h3>
              </div>
              <div class="crm-read-grid">
                <div v-for="field in crmBidFields" :key="field.label" class="crm-read-field" :class="{ wide: field.wide }">
                  <span>{{ field.label }}</span>
                  <strong>{{ field.value }}</strong>
                </div>
              </div>
            </section>

            <section v-if="displayStage === '中标确认' && !isCrmFailed" class="content-card full crm-project-section">
              <div class="section-head">
                <h3>中标确认</h3>
              </div>
              <div class="crm-rich-record">
                <span>中标记录</span>
                <p v-if="crmWinRecord.text">{{ crmWinRecord.text }}</p>
                <div v-if="crmWinRecord.attachments.length" class="crm-attachment-list">
                  <div v-for="file in crmWinRecord.attachments" :key="file.id || file.name" class="crm-attachment-item">
                    <el-icon><Document /></el-icon>
                    <strong>{{ file.name }}</strong>
                    <small v-if="file.size">{{ formatFileSize(file.size) }}</small>
                  </div>
                </div>
                <strong v-if="!crmWinRecord.text && !crmWinRecord.attachments.length">-</strong>
              </div>
            </section>

            <section v-if="isCrmFailed" class="content-card full crm-project-section">
              <div class="section-head failure">
                <h3>失败/放弃</h3>
              </div>
              <div class="crm-rich-record">
                <span>失败放弃说明</span>
                <p v-if="crmFailureRecord.text">{{ crmFailureRecord.text }}</p>
                <div v-if="crmFailureRecord.attachments.length" class="crm-attachment-list">
                  <div v-for="file in crmFailureRecord.attachments" :key="file.id || file.name" class="crm-attachment-item">
                    <el-icon><Document /></el-icon>
                    <strong>{{ file.name }}</strong>
                    <small v-if="file.size">{{ formatFileSize(file.size) }}</small>
                  </div>
                </div>
                <strong v-if="!crmFailureRecord.text && !crmFailureRecord.attachments.length">-</strong>
              </div>
            </section>

            <section class="content-card full crm-project-section">
              <div class="section-head">
                <h3>项目情况</h3>
              </div>
              <div class="crm-read-grid">
                <div v-for="field in crmProjectFields" :key="field.label" class="crm-read-field">
                  <span>{{ field.label }}</span>
                  <strong>{{ field.value }}</strong>
                </div>
              </div>
            </section>

            <section class="content-card full crm-project-section crm-partner-section">
              <div class="section-head">
                <h3>客户与伙伴</h3>
              </div>
              <div class="crm-read-grid">
                <div v-for="field in crmCustomerFields" :key="field.label" class="crm-read-field">
                  <span>{{ field.label }}</span>
                  <strong>{{ field.value }}</strong>
                </div>
              </div>

              <template v-if="showCrmPartnerLists">
                <div class="crm-table-block">
                  <h4>终端用户关键人</h4>
                  <div class="crm-table-scroll">
                    <table>
                      <thead><tr><th>联系人</th><th>手机</th><th>微信</th><th>职位</th></tr></thead>
                      <tbody>
                        <tr v-for="row in crmContacts" :key="row.id || `${row.name}-${row.phone}`">
                          <td>{{ displayCrmText(row.name) }}</td>
                          <td>{{ displayCrmText(row.phone) }}</td>
                          <td>{{ displayCrmText(row.wechat) }}</td>
                          <td>{{ displayCrmText(row.position) }}</td>
                        </tr>
                        <tr v-if="!crmContacts.length"><td colspan="4" class="empty">暂无联系人</td></tr>
                      </tbody>
                    </table>
                  </div>
                </div>

                <div class="crm-table-block">
                  <h4>经销商</h4>
                  <div class="crm-table-scroll">
                    <table>
                      <thead><tr><th>名称</th><th>渠道能力</th><th>是否认可报价</th><th>是否投我们产品</th></tr></thead>
                      <tbody>
                        <tr v-for="row in crmIntegrators" :key="row.id || row.name">
                          <td>{{ displayCrmText(row.name) }}</td>
                          <td>{{ displayCrmText(row.ability) }}</td>
                          <td>{{ displayCrmText(row.accept) }}</td>
                          <td>{{ displayCrmText(row.vote) }}</td>
                        </tr>
                        <tr v-if="!crmIntegrators.length"><td colspan="4" class="empty">暂无经销商</td></tr>
                      </tbody>
                    </table>
                  </div>
                </div>

                <div class="crm-table-block">
                  <h4>竞品情况</h4>
                  <div class="crm-table-scroll">
                    <table>
                      <thead><tr><th>竞品厂商</th><th>竞品跟进情况及价格</th></tr></thead>
                      <tbody>
                        <tr v-for="row in crmCompetitors" :key="row.id || `${row.vendor}-${row.detail}`">
                          <td>{{ displayCrmText(row.vendor) }}</td>
                          <td>{{ displayCrmText(row.detail) }}</td>
                        </tr>
                        <tr v-if="!crmCompetitors.length"><td colspan="2" class="empty">暂无竞品</td></tr>
                      </tbody>
                    </table>
                  </div>
                </div>
              </template>
            </section>
          </div>
        </template>

        <template v-else-if="!isEditing">
          <div class="info-layout">
            <section class="content-card main-info">
              <div class="section-head">
                <h3>商机信息</h3>
                <span>{{ stageLabel(opp.stage) }}</span>
              </div>
              <div class="field-grid">
                <div class="field-item">
                  <span>终端客户</span>
                  <strong>{{ displayText(opp.customer_name) }}</strong>
                </div>
                <div class="field-item">
                  <span>负责人</span>
                  <strong>{{ displayText(opp.owner_name) }}</strong>
                </div>
                <div class="field-item">
                  <span>订单类型</span>
                  <strong>{{ displayText(opp.order_type) }}</strong>
                </div>
                <div class="field-item">
                  <span>涉及教室数</span>
                  <strong>{{ opp.classroom_count ? `${opp.classroom_count} 间` : '--' }}</strong>
                </div>
                <div class="field-item">
                  <span>关键联系人</span>
                  <strong>{{ displayText(opp.key_contact) }}</strong>
                </div>
                <div class="field-item">
                  <span>商机时间</span>
                  <strong>{{ projectDateRange }}</strong>
                </div>
              </div>
            </section>

            <section class="content-card stage-card">
              <div class="section-head">
                <h3>推进状态</h3>
                <span>{{ stageProgressText }}</span>
              </div>
              <div class="stage-progress">
                <div class="progress-track">
                  <i :style="{ width: stageProgressWidth }"></i>
                </div>
                <div class="stage-points">
                  <span
                    v-for="item in stageMilestones"
                    :key="item.key"
                    :class="{ active: item.active }"
                  >
                    {{ item.label }}
                  </span>
                </div>
              </div>
              <div v-if="opp.current_stage_description" class="stage-note">
                {{ opp.current_stage_description }}
              </div>
            </section>

            <section class="content-card full">
              <div class="section-head">
                <h3>商机资料</h3>
                <span>需求与竞争信息</span>
              </div>
              <div class="text-grid">
                <div v-for="item in projectTextBlocks" :key="item.label" class="text-block">
                  <span>{{ item.label }}</span>
                  <p>{{ displayText(item.value) }}</p>
                </div>
              </div>
            </section>

          </div>
        </template>

        <div v-else class="edit-workbench">
          <aside class="edit-helper">
            <div class="helper-card">
              <div class="helper-title">
                <h3>编辑助手</h3>
                <strong>{{ editCompletion }}%</strong>
              </div>
              <div class="completion-bar">
                <i :style="{ width: `${editCompletion}%` }"></i>
              </div>
              <p class="helper-tip">{{ editAdvice }}</p>
            </div>

            <div class="helper-card">
              <div class="helper-title">
                <h3>快速定位</h3>
              </div>
                <el-input v-model="editKeyword" clearable placeholder="搜索字段" class="edit-search">
                <template #prefix><el-icon><Search /></el-icon></template>
              </el-input>
              <div class="jump-list">
                <button
                  v-for="section in editSections"
                  :key="section.key"
                  :class="{ on: activeEditSection === section.key }"
                  type="button"
                  @click="scrollToEditSection(section.key)"
                >
                  <span>{{ section.label }}</span>
                  <b>{{ sectionFilledCount(section) }}/{{ section.fields.length }}</b>
                </button>
              </div>
              <div v-if="missingFields.length" class="missing-list">
                <span>待完善</span>
                <button v-for="field in missingFields" :key="field.key" type="button" @click="scrollToField(field)">
                  {{ field.label }}
                </button>
              </div>
            </div>
          </aside>

          <el-form ref="editFormRef" :model="editForm" label-position="top" class="edit-form">
            <section v-show="sectionMatches('basic')" id="edit-basic" class="form-section">
              <div class="section-head">
                <h3>基础信息</h3>
                <span>客户与阶段</span>
              </div>
              <el-row :gutter="14">
                <el-col :xs="24" :sm="12">
                  <el-form-item label="商机名称" data-edit-field="name">
                    <el-input v-model="editForm.name" placeholder="例如：某校智慧教室建设" @input="markDirty" />
                  </el-form-item>
                </el-col>
                <el-col :xs="24" :sm="12">
                  <el-form-item label="终端客户" data-edit-field="customer_name">
                    <el-input v-model="editForm.customer_name" placeholder="学校或最终客户名称" @input="markDirty" />
                  </el-form-item>
                </el-col>
                <el-col :xs="24" :sm="12">
                  <el-form-item label="阶段" data-edit-field="stage">
                    <el-select v-model="editForm.stage" placeholder="选择阶段" style="width:100%" @change="markDirty">
                      <el-option v-for="stage in stageOptions" :key="stage.key" :label="stage.label" :value="stage.key" />
                    </el-select>
                  </el-form-item>
                </el-col>
                <el-col :xs="24" :sm="12">
                  <el-form-item label="订单类型" data-edit-field="order_type">
                    <el-input v-model="editForm.order_type" placeholder="可选" @input="markDirty" />
                    <div class="quick-pills">
                      <button v-for="type in orderTypePresets" :key="type" type="button" @click="setOrderType(type)">
                        {{ type }}
                      </button>
                    </div>
                  </el-form-item>
                </el-col>
                <el-col :xs="24" :sm="12">
                  <el-form-item label="涉及教室数" data-edit-field="classroom_count">
                    <el-input-number v-model="editForm.classroom_count" :min="0" controls-position="right" @change="markDirty" />
                  </el-form-item>
                </el-col>
                <el-col :span="24">
                  <el-form-item label="关键联系人" data-edit-field="key_contact">
                    <el-input v-model="editForm.key_contact" placeholder="姓名 / 职务 / 电话" @input="markDirty" />
                  </el-form-item>
                </el-col>
              </el-row>
            </section>

            <section v-show="sectionMatches('forecast')" id="edit-forecast" class="form-section">
              <div class="section-head">
                <h3>金额与时间</h3>
                <span>{{ amountHint }}</span>
              </div>
              <el-row :gutter="14">
                <el-col :xs="24" :sm="8">
                  <el-form-item label="商机总金额" data-edit-field="expected_amount">
                    <el-input-number v-model="editForm.expected_amount" :min="0" :precision="2" controls-position="right" @change="markDirty" />
                  </el-form-item>
                </el-col>
                <el-col :xs="24" :sm="8">
                  <el-form-item label="我方金额" data-edit-field="our_amount">
                    <el-input-number v-model="editForm.our_amount" :min="0" :precision="2" controls-position="right" @change="markDirty" />
                  </el-form-item>
                </el-col>
                <el-col :xs="24" :sm="8">
                  <el-form-item label="成功率" data-edit-field="success_rate">
                    <el-input-number v-model="editForm.success_rate" :min="0" :max="100" controls-position="right" @change="markDirty" />
                  </el-form-item>
                </el-col>
                <el-col :xs="24" :sm="8">
                  <el-form-item label="预计成交日" data-edit-field="expected_close_date">
                    <el-date-picker v-model="editForm.expected_close_date" type="date" style="width:100%" @change="markDirty" />
                  </el-form-item>
                </el-col>
                <el-col :xs="24" :sm="8">
                  <el-form-item label="商机开始" data-edit-field="project_start_date">
                    <el-date-picker v-model="editForm.project_start_date" type="date" style="width:100%" @change="markDirty" />
                  </el-form-item>
                </el-col>
                <el-col :xs="24" :sm="8">
                  <el-form-item label="商机结束" data-edit-field="project_end_date">
                    <el-date-picker v-model="editForm.project_end_date" type="date" style="width:100%" @change="markDirty" />
                  </el-form-item>
                </el-col>
              </el-row>
            </section>

            <section v-show="sectionMatches('project')" id="edit-project" class="form-section">
              <div class="section-head">
                <h3>商机资料</h3>
                <span>需求与竞争</span>
              </div>
              <el-row :gutter="14">
                <el-col :span="24">
                  <el-form-item label="采购需求" data-edit-field="requirement_description">
                    <el-input v-model="editForm.requirement_description" type="textarea" :rows="3" placeholder="采购内容、数量、交付要求、预算范围" @input="markDirty" />
                  </el-form-item>
                </el-col>
                <el-col :span="24">
                  <el-form-item label="商机概况" data-edit-field="project_overview">
                    <el-input v-model="editForm.project_overview" type="textarea" :rows="3" placeholder="商机背景、建设范围、当前进展" @input="markDirty" />
                  </el-form-item>
                </el-col>
                <el-col :span="24">
                  <el-form-item label="可参与产品" data-edit-field="our_products">
                    <el-input v-model="editForm.our_products" type="textarea" :rows="3" placeholder="可推荐的产品、优势型号、替代方案" @input="markDirty" />
                  </el-form-item>
                </el-col>
                <el-col :span="24">
                  <el-form-item label="竞品情况" data-edit-field="competitor_info">
                    <el-input v-model="editForm.competitor_info" type="textarea" :rows="3" placeholder="竞争品牌、价格、关系、方案差异" @input="markDirty" />
                  </el-form-item>
                </el-col>
                <el-col :span="24">
                  <el-form-item label="经销商情况" data-edit-field="dealer_info">
                    <el-input v-model="editForm.dealer_info" type="textarea" :rows="3" placeholder="经销商名称、合作关系、支持方式" @input="markDirty" />
                  </el-form-item>
                </el-col>
              </el-row>
            </section>
          </el-form>
        </div>
      </div>

    </template>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import api from '../api'
import { confirmDiscardChanges } from '../utils/unsavedChanges'
import { CRM_OPPORTUNITY_STATUS_FAILED, isHistoricalOpportunity } from '../utils/opportunity'
import { matchesSearch } from '../utils/search'

const props = defineProps({
  opportunityId: { type: [Number, String], default: null },
  embedded: { type: Boolean, default: false },
})
const emit = defineEmits(['close'])
const route = useRoute()
const router = useRouter()
const resolvedOpportunityId = computed(() => props.opportunityId || route.params.id)
const loading = ref(false)
const saving = ref(false)
const opp = ref(null)
const allStages = ref([])
const editFormRef = ref(null)
const isEditing = ref(false)
const dirty = ref(false)
const historyEditEnabled = ref(false)
const editKeyword = ref('')
const activeEditSection = ref('basic')

const editForm = reactive({
  name: '',
  customer_name: '',
  stage: '',
  expected_amount: null,
  our_amount: null,
  success_rate: null,
  expected_close_date: null,
  project_start_date: null,
  project_end_date: null,
  order_type: '',
  classroom_count: null,
  key_contact: '',
  requirement_description: '',
  project_overview: '',
  our_products: '',
  competitor_info: '',
  dealer_info: '',
})

const stageLabels = {
  new: '线索池',
  following: '在跟线索',
  confirmed: '确认商机',
  solution_design: '方案渗透',
  bidding: '招标攻坚',
  bid_won: '中标确认',
  contract_signed: '合同签订',
  lost: '失败/放弃',
  paused: '暂停',
}

const stageOrder = ['new', 'following', 'confirmed', 'solution_design', 'bidding', 'bid_won', 'contract_signed']
const historyStages = new Set(['bid_won', 'contract_signed', 'lost', 'paused'])
const crmBidInfoStages = new Set(['方案渗透', '标前准备', '挂网投标'])
const crmSuccessStages = new Set(['中标确认', '项目待审', '项目签订'])
const crmContractAmountStages = new Set(['项目待审', '项目签订'])
const crmStageAliases = {
  new: '在跟线索',
  following: '在跟线索',
  confirmed: '确认商机',
  solution_design: '方案渗透',
  bidding: '挂网投标',
  bid_won: '中标确认',
  contract_signed: '项目签订',
  lost: '失败/放弃',
}
const crmIntegrationOptions = [
  { type: '工程', label: '工程：施工面积(㎡)', field: 'integrationEngineeringArea' },
  { type: '布线', label: '布线：教室(间)', field: 'integrationWiringClassrooms' },
  { type: '设备', label: '设备：教室(间)', field: 'integrationEquipmentClassrooms' },
  { type: '家具', label: '家具：教室(间)', field: 'integrationFurnitureClassrooms' },
]
const fallbackStages = Object.entries(stageLabels).map(([key, label]) => ({ key, label }))
const orderTypePresets = ['直销', '经销', '招投标', '框架采购']
const editSections = [
  {
    key: 'basic',
    label: '基础信息',
    aliases: ['基础', '客户', '阶段', '联系人', '教室', '订单'],
    fields: [
      { key: 'name', label: '商机名称' },
      { key: 'customer_name', label: '终端客户' },
      { key: 'stage', label: '阶段' },
      { key: 'order_type', label: '订单类型' },
      { key: 'classroom_count', label: '涉及教室数' },
      { key: 'key_contact', label: '关键联系人' },
    ],
  },
  {
    key: 'forecast',
    label: '金额与时间',
    aliases: ['金额', '报价', '成功率', '成交', '日期', '时间'],
    fields: [
      { key: 'expected_amount', label: '商机总金额' },
      { key: 'our_amount', label: '我方金额' },
      { key: 'success_rate', label: '成功率' },
      { key: 'expected_close_date', label: '预计成交日' },
      { key: 'project_start_date', label: '商机开始' },
      { key: 'project_end_date', label: '商机结束' },
    ],
  },
  {
    key: 'project',
    label: '商机资料',
    aliases: ['需求', '商机', '产品', '竞品', '经销商'],
    fields: [
      { key: 'requirement_description', label: '采购需求' },
      { key: 'project_overview', label: '商机概况' },
      { key: 'our_products', label: '可参与产品' },
      { key: 'competitor_info', label: '竞品情况' },
      { key: 'dealer_info', label: '经销商情况' },
    ],
  },
]

const stageOptions = computed(() => allStages.value.length ? allStages.value : fallbackStages)
const isHistoryProject = computed(() => isHistoricalOpportunity(opp.value))
const isHistoryContext = computed(() => isHistoryProject.value || route.query.project_scope === 'history')
const isHistoryLocked = computed(() => isHistoryContext.value && !historyEditEnabled.value)
const isCrmSourced = computed(() => Boolean(opp.value?.source_opportunity_id))
const crmDetail = computed(() => opp.value?.crm_detail || {})
const crmRecord = computed(() => {
  const live = crmDetail.value?.item
  if (live && typeof live === 'object') return live
  const snapshot = opp.value?.crm_raw_snapshot
  return snapshot && typeof snapshot === 'object' ? snapshot : {}
})
const displayName = computed(() => isCrmSourced.value ? (crmRecord.value.name || opp.value?.name || '-') : (opp.value?.name || '--'))
const displayStage = computed(() => {
  const value = isCrmSourced.value ? (crmRecord.value.stage || opp.value?.stage) : opp.value?.stage
  return crmStageAliases[value] || value || ''
})
const isCrmFailed = computed(() => {
  if (!isCrmSourced.value) return opp.value?.crm_status === CRM_OPPORTUNITY_STATUS_FAILED
  const status = String(crmRecord.value.status || opp.value?.crm_status || '').trim()
  return status === CRM_OPPORTUNITY_STATUS_FAILED || displayStage.value === '失败/放弃'
})
const isCrmProjectSale = computed(() => String(crmRecord.value.orderType || '').trim() === '项目销售')
const showCrmPartnerLists = computed(() => !crmSuccessStages.has(displayStage.value))
const crmContacts = computed(() => Array.isArray(crmDetail.value?.contacts) ? crmDetail.value.contacts : [])
const crmIntegrators = computed(() => Array.isArray(crmDetail.value?.integrators) ? crmDetail.value.integrators : [])
const crmCompetitors = computed(() => Array.isArray(crmDetail.value?.competitors) ? crmDetail.value.competitors : [])

const projectDateRange = computed(() => {
  const start = formatDateOnly(opp.value?.project_start_date)
  const end = formatDateOnly(opp.value?.project_end_date)
  if (start === '--' && end === '--') return '--'
  return `${start} ~ ${end}`
})

const stageProgressIndex = computed(() => {
  const idx = stageOrder.indexOf(opp.value?.stage)
  return idx > -1 ? idx : 0
})

const stageProgressWidth = computed(() => {
  if (stageOrder.length <= 1) return '0%'
  return `${Math.round(stageProgressIndex.value / (stageOrder.length - 1) * 100)}%`
})

const stageProgressText = computed(() => `${stageProgressIndex.value + 1}/${stageOrder.length}`)

const stageMilestones = computed(() => {
  return stageOrder.map((key, index) => ({
    key,
    label: stageLabels[key],
    active: index <= stageProgressIndex.value,
  }))
})

const projectTextBlocks = computed(() => [
  { label: '采购需求', value: opp.value?.requirement_description },
  { label: '商机概况', value: opp.value?.project_overview },
  { label: '可参与产品', value: opp.value?.our_products },
  { label: '竞品情况', value: opp.value?.competitor_info },
  { label: '经销商情况', value: opp.value?.dealer_info },
])

const crmOwnershipFields = computed(() => {
  const source = crmRecord.value
  const participants = Array.isArray(source.participants) ? source.participants.join('、') : source.participants
  return [
    { label: '业务员', value: displayCrmText(source.owner || opp.value?.owner_name) },
    { label: '所属部门', value: displayCrmText(source.dept || source.department || opp.value?.department_name) },
    { label: '参与人员', value: displayCrmText(participants), wide: true },
    { label: '负责方案', value: displayCrmText(source.solutionOwnerName), wide: true },
  ]
})

const crmOpportunityFields = computed(() => {
  const source = crmRecord.value
  const fields = [{ label: '项目名称', value: displayCrmText(source.name), wide: true }]
  if (crmBidInfoStages.has(displayStage.value)) {
    fields.push(
      { label: '成功率', value: source.probability === '' || source.probability == null ? '-' : `${source.probability}%` },
      { label: '项目主被动情况', value: displayCrmText(source.projectSituation) },
      { label: '控标参数', value: displayCrmText(source.bidControlLevel) },
      { label: '评分标准', value: displayCrmText(source.bidScoreLevel) },
      { label: crmBidStrategyLabel(source.projectSituation), value: displayCrmText(source.bidStrategy), wide: true },
    )
  }
  fields.push(
    {
      label: crmContractAmountStages.has(displayStage.value) ? '我方合同金额' : '我方金额',
      value: formatCrmMoney(source.ourAmount),
      money: true,
    },
    { label: '项目总金额', value: formatCrmMoney(source.totalAmount), money: true },
    { label: '项目时间', value: formatCrmProjectTime(source.projectTime) },
    { label: '订单类型', value: displayCrmText(source.orderType) },
  )
  return fields
})

const crmIntegrationFields = computed(() => {
  const source = crmRecord.value
  const selected = normalizeCrmWorkTypes(source.integrationWorkTypes)
  const fields = [{ label: '项目销售内容', value: selected.length ? selected.join('+') : '-', wide: true }]
  crmIntegrationOptions.forEach(option => {
    if (selected.includes(option.type)) {
      fields.push({ label: option.label, value: displayCrmText(source[option.field]) })
    }
  })
  fields.push(
    { label: '预计完成时间', value: formatCrmDateRange(source.expectedCompletionStartDate, source.expectedCompletionEndDate) },
    { label: '是否期限内必须完成', value: source.deadlineMustFinish ? '必须完成' : '否' },
  )
  return fields
})

const crmBidFields = computed(() => [
  { label: '投标时间', value: displayCrmText(crmRecord.value.bidTime) },
  { label: '投标备注', value: displayCrmText(crmRecord.value.bidRemark), wide: true },
])

const crmProjectFields = computed(() => [
  { label: '项目采购需求内容', value: displayCrmText(crmRecord.value.purchaseNeed) },
  { label: '涉及教室间数', value: displayCrmText(crmRecord.value.classroomCount) },
  { label: '我方可以参与产品', value: displayCrmText(crmRecord.value.canParticipate) },
  { label: '不能参与产品及原因', value: displayCrmText(crmRecord.value.cannotParticipate) },
])

const crmCustomerFields = computed(() => {
  const source = crmRecord.value
  const fields = [
    { label: '终端用户', value: displayCrmText(source.customerName) },
    { label: '终端用户省市区域', value: formatCrmRegion(source.customerProvince, source.customerCity) },
  ]
  if (crmSuccessStages.has(displayStage.value)) {
    fields.push(
      { label: '经销商用户', value: displayCrmText(source.dealerCustomerName) },
      { label: '经销商省市区域', value: formatCrmRegion(source.dealerCustomerProvince, source.dealerCustomerCity) },
    )
  }
  return fields
})

const crmWinRecord = computed(() => parseCrmRichText(crmRecord.value.winRecord))
const crmFailureRecord = computed(() => parseCrmRichText(crmRecord.value.failureReason))

const allEditFields = computed(() => editSections.flatMap(section => section.fields))

const missingFields = computed(() => {
  return allEditFields.value
    .filter(field => !isFieldFilled(field.key))
    .slice(0, 6)
})

const editCompletion = computed(() => {
  const fields = allEditFields.value
  if (!fields.length) return 0
  const filled = fields.filter(field => isFieldFilled(field.key)).length
  return Math.round(filled / fields.length * 100)
})

const editAdvice = computed(() => {
  if (!missingFields.value.length) return '关键资料已较完整'
  return `建议补充：${missingFields.value.map(field => field.label).slice(0, 3).join('、')}`
})

const amountHint = computed(() => {
  const expected = Number(editForm.expected_amount) || 0
  const ours = Number(editForm.our_amount) || 0
  if (expected > 0 && ours > expected) return '我方金额高于商机总金额'
  if (expected > 0 && ours > 0) return `我方占比 ${Math.round(ours / expected * 100)}%`
  return '成交预测'
})

function stageLabel(key) {
  return stageLabels[key] || key || '--'
}

function stageTag(key) {
  const map = {
    new: 'info',
    following: '',
    confirmed: 'success',
    solution_design: 'primary',
    bidding: 'warning',
    bid_won: 'success',
    contract_signed: 'success',
    lost: 'danger',
    paused: 'info',
    在跟线索: 'info',
    确认商机: 'success',
    方案渗透: 'primary',
    标前准备: 'warning',
    挂网投标: 'warning',
    中标确认: 'success',
    项目待审: 'success',
    项目签订: 'success',
    '失败/放弃': 'danger',
  }
  return map[key] || 'info'
}

function displayText(value) {
  return value === null || value === undefined || value === '' ? '--' : value
}

function displayCrmText(value) {
  if (value === null || value === undefined || value === '') return '-'
  return String(value)
}

function formatCrmMoney(value) {
  if (value === null || value === undefined || value === '') return '-'
  const amount = Number(value)
  if (!Number.isFinite(amount)) return '-'
  return `¥${amount.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

function formatCrmProjectTime(value) {
  const source = String(value || '').trim()
  if (!source) return '-'
  const match = source.match(/^(\d{4})-(\d{1,2})$/)
  return match ? `${match[1]}年${String(match[2]).padStart(2, '0')}月` : source
}

function formatCrmDateRange(start, end) {
  const startText = start ? String(start).substring(0, 10) : '-'
  const endText = end ? String(end).substring(0, 10) : '-'
  if (startText === '-' && endText === '-') return '-'
  return `${startText} ~ ${endText}`
}

function formatCrmRegion(province, city) {
  return [province, city].map(value => String(value || '').trim()).filter(Boolean).join('-') || '-'
}

function normalizeCrmWorkTypes(value) {
  const values = Array.isArray(value) ? value : String(value || '').split(/[,，、\s]+/)
  const selected = new Set(values.map(item => String(item || '').trim()).filter(Boolean))
  return crmIntegrationOptions.map(option => option.type).filter(type => selected.has(type))
}

function crmBidStrategyLabel(projectSituation) {
  const value = String(projectSituation || '').trim()
  if (value === '主动项目') return '防守逻辑'
  if (value === '被动项目') return '进攻逻辑'
  return '攻防逻辑'
}

function parseCrmRichText(value) {
  const source = String(value || '').trim()
  if (!source) return { text: '', attachments: [] }
  if (typeof DOMParser === 'undefined') return { text: source.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim(), attachments: [] }
  const doc = new DOMParser().parseFromString(source, 'text/html')
  const attachments = []
  const seen = new Set()
  doc.querySelectorAll('[data-contract-file-id], [data-contract-file-name]').forEach(node => {
    const file = {
      id: node.getAttribute('data-contract-file-id') || '',
      name: node.getAttribute('data-contract-file-name') || '',
      size: Number(node.getAttribute('data-contract-file-size') || 0),
    }
    const key = file.id || file.name
    if (key && !seen.has(key)) {
      seen.add(key)
      attachments.push(file)
    }
    node.remove()
  })
  return {
    text: String(doc.body.textContent || '').replace(/\s+/g, ' ').trim(),
    attachments,
  }
}

function formatFileSize(bytes) {
  const value = Number(bytes) || 0
  if (!value) return ''
  if (value < 1024) return `${value} B`
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`
  return `${(value / 1024 / 1024).toFixed(1)} MB`
}

function isFieldFilled(key) {
  const value = editForm[key]
  return value !== null && value !== undefined && value !== ''
}

function sectionFilledCount(section) {
  return section.fields.filter(field => isFieldFilled(field.key)).length
}

function sectionMatches(sectionKey) {
  const section = editSections.find(item => item.key === sectionKey)
  if (!section) return true
  return matchesSearch(editKeyword.value, [
    section.label,
    ...(section.aliases || []),
    ...section.fields.map(field => field.label),
  ])
}

function scrollToEditSection(sectionKey) {
  activeEditSection.value = sectionKey
  editKeyword.value = ''
  requestAnimationFrame(() => {
    document.getElementById(`edit-${sectionKey}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  })
}

function scrollToField(field) {
  const section = editSections.find(item => item.fields.some(f => f.key === field.key))
  if (!section) return
  activeEditSection.value = section.key
  editKeyword.value = ''
  requestAnimationFrame(() => {
    const el = document.querySelector(`[data-edit-field="${field.key}"]`)
    el?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  })
}

function setOrderType(type) {
  if (!ensureHistoryEditable()) return
  editForm.order_type = type
  markDirty()
}

function formatPrice(value) {
  if (value == null || value === '') return '--'
  return Number(value).toLocaleString('zh-CN', { minimumFractionDigits: 2 })
}

function formatMoney(value) {
  return value == null || value === '' ? '--' : `¥${formatPrice(value)}`
}

function formatDate(value) {
  if (!value) return '--'
  return value?.substring?.(0, 16) || value
}

function formatDateOnly(value) {
  if (!value) return '--'
  return value?.substring?.(0, 10) || value
}

function handleBack() {
  if (dirty.value) {
    ElMessage.warning('有未保存的修改，请先保存或放弃')
    return
  }
  if (props.embedded) emit('close')
  else router.back()
}

function toggleHistoryEdit() {
  historyEditEnabled.value = !historyEditEnabled.value
  ElMessage.info(historyEditEnabled.value ? '历史项目编辑已开启' : '历史项目已锁定')
}

function ensureHistoryEditable() {
  if (!isHistoryLocked.value) return true
  ElMessage.info('历史项目已锁定，请先点击「开启编辑」')
  return false
}

function syncProjectScopeQuery() {
  const expectedScope = isHistoricalOpportunity(opp.value) ? 'history' : 'presales'
  if (route.query.project_scope !== expectedScope) {
    router.replace({
      query: {
        ...route.query,
        project_scope: expectedScope,
      },
    })
  }
}

async function loadOpp() {
  loading.value = true
  try {
    const res = await api.get(`/opportunities/${resolvedOpportunityId.value}`)
    opp.value = res.data
    historyEditEnabled.value = false
    syncProjectScopeQuery()
  } finally {
    loading.value = false
  }
}

async function loadStages() {
  const res = await api.get('/opportunities/stages')
  allStages.value = res.data || []
}

function markDirty() {
  if (isHistoryLocked.value) return
  dirty.value = true
}

function startEdit() {
  if (isCrmSourced.value) {
    ElMessage.info('CRM 来源商机请在 CRM 中修改')
    return
  }
  if (!ensureHistoryEditable()) return
  const o = opp.value
  editForm.name = o.name || ''
  editForm.customer_name = o.customer_name || ''
  editForm.stage = o.stage || 'new'
  editForm.expected_amount = o.expected_amount
  editForm.our_amount = o.our_amount
  editForm.success_rate = o.success_rate
  editForm.order_type = o.order_type || ''
  editForm.expected_close_date = o.expected_close_date ? new Date(o.expected_close_date) : null
  editForm.project_start_date = o.project_start_date ? new Date(o.project_start_date) : null
  editForm.project_end_date = o.project_end_date ? new Date(o.project_end_date) : null
  editForm.classroom_count = o.classroom_count
  editForm.key_contact = o.key_contact || ''
  editForm.requirement_description = o.requirement_description || ''
  editForm.project_overview = o.project_overview || ''
  editForm.our_products = o.our_products || ''
  editForm.competitor_info = o.competitor_info || ''
  editForm.dealer_info = o.dealer_info || ''
  isEditing.value = true
  dirty.value = false
}

function cancelEdit() {
  if (dirty.value) {
    ElMessage.warning('有未保存的修改，请保存或放弃')
    return
  }
  isEditing.value = false
}

async function discardEdit() {
  if (dirty.value && !(await confirmDiscardChanges())) return
  isEditing.value = false
  dirty.value = false
}

function cleanForm(data) {
  const cleaned = {}
  for (const [key, value] of Object.entries(data)) {
    if (value === '' || value === undefined) {
      cleaned[key] = null
    } else if (value instanceof Date) {
      cleaned[key] = value.toISOString().substring(0, 10)
    } else {
      cleaned[key] = value
    }
  }
  return cleaned
}

async function handleSave() {
  if (!ensureHistoryEditable()) return
  if (!dirty.value) {
    ElMessage.info('没有需要保存的更改')
    return
  }
  saving.value = true
  try {
    await api.put(`/opportunities/${opp.value.id}`, cleanForm(editForm))
    ElMessage.success('商机已更新')
    isEditing.value = false
    dirty.value = false
    loadOpp()
  } finally {
    saving.value = false
  }
}

onMounted(() => {
  loadOpp()
  loadStages()
})

onBeforeRouteLeave(async (_to, _from, next) => {
  if (!dirty.value) {
    next()
    return
  }
  next(await confirmDiscardChanges())
})
</script>

<style scoped>
.opportunity-detail {
  width: 100%;
  min-height: 100%;
  --accent: #2563eb;
  --accent-dark: #1d4ed8;
  --accent-soft: #f8fafc;
  --accent-border: #e2e8f0;
  --text-main: #111827;
  --text-sub: #64748b;
  --danger: #e11d48;
  --shadow: 0 10px 28px rgba(15, 23, 42, 0.05);
}

.page-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  padding: 18px;
  margin-bottom: 14px;
  background: #fff;
  border: 1px solid var(--accent-border);
  border-radius: 8px;
  box-shadow: var(--shadow);
}

.header-left {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  min-width: 0;
}

.back-btn {
  color: var(--text-sub);
  background: #f8fafc;
  border: 1px solid #eef2f7;
  border-radius: 7px;
}

.back-btn:hover {
  color: var(--accent);
  background: var(--accent-soft);
  border-color: var(--accent-border);
}

.title-wrap {
  min-width: 0;
}

.title-kicker {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 8px;
}

.title-kicker > span {
  color: var(--accent);
  font-size: 12px;
  font-weight: 900;
}

.title-wrap h1 {
  margin: 0;
  color: var(--text-main);
  font-size: 24px;
  font-weight: 900;
  line-height: 1.28;
  word-break: break-word;
}

.header-meta {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 10px;
}

.header-meta span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  max-width: 260px;
  padding: 5px 10px;
  border-radius: 999px;
  color: var(--text-sub);
  background: #f8fafc;
  border: 1px solid #eef2f7;
  font-size: 12px;
  font-weight: 800;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.header-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  flex-wrap: wrap;
}

.history-lock-tools {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 5px 4px 10px;
  border: 1px solid #e2e8f0;
  border-radius: 999px;
  color: var(--text-sub);
  background: #f8fafc;
  font-size: 12px;
  font-weight: 800;
  white-space: nowrap;
}

.crm-source-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 10px;
  border: 1px solid #bfdbfe;
  border-radius: 999px;
  color: #1d4ed8;
  background: #eff6ff;
  font-size: 12px;
  font-weight: 900;
  white-space: nowrap;
}

.crm-source-notice {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: -2px 0 14px;
  padding: 10px 12px;
  border: 1px solid #dbeafe;
  border-radius: 8px;
  color: #334155;
  background: #f8fbff;
  font-size: 13px;
}

.crm-source-notice time {
  margin-left: auto;
  color: var(--text-sub);
  font-size: 12px;
  white-space: nowrap;
}

.history-edit-toggle {
  min-height: 24px;
  padding: 0 8px;
  border-radius: 999px;
  color: var(--accent);
  font-weight: 900;
}

.history-edit-toggle:hover {
  background: var(--accent-soft);
}

.primary-action {
  border-radius: 7px;
  font-weight: 800;
  background: var(--accent);
  border-color: var(--accent);
}

.primary-action:hover {
  background: var(--accent-dark);
  border-color: var(--accent-dark);
}

.summary-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 14px;
}

.summary-card {
  padding: 14px 16px;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  box-shadow: var(--shadow);
}

.summary-card.accent {
  border-color: var(--accent-border);
  background: #f8fafc;
}

.summary-card.warn {
  border-color: var(--accent-border);
  background: #f8fafc;
}

.summary-card span {
  color: var(--text-sub);
  font-size: 13px;
  font-weight: 800;
}

.summary-card strong {
  display: block;
  margin-top: 8px;
  color: var(--text-main);
  font-size: 22px;
  font-weight: 900;
  font-family: 'SF Mono', 'Cascadia Code', 'Consolas', sans-serif;
}

.tab-panel {
  min-width: 0;
}

.info-layout {
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(300px, 0.65fr);
  gap: 14px;
}

.content-card,
.form-section,
.logs-card {
  padding: 18px;
  background: #fff;
  border: 1px solid var(--accent-border);
  border-radius: 8px;
  box-shadow: var(--shadow);
}

.content-card.full {
  grid-column: 1 / -1;
}

.crm-project-layout {
  display: grid;
  gap: 14px;
}

.crm-project-section {
  padding: 16px 18px;
}

.crm-project-section .section-head {
  align-items: center;
  margin-bottom: 0;
  padding-bottom: 11px;
}

.crm-project-section .section-head h3 {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 15px;
}

.crm-project-section .section-head h3::before {
  width: 4px;
  height: 15px;
  border-radius: 2px;
  background: var(--accent);
  content: '';
}

.crm-project-section .section-head.failure h3::before {
  background: #e11d48;
}

.crm-read-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  column-gap: 28px;
}

.crm-read-field {
  min-width: 0;
  padding: 11px 2px;
  border-bottom: 1px solid #f1f5f9;
}

.crm-read-field.wide {
  grid-column: 1 / -1;
}

.crm-read-field span,
.crm-rich-record > span {
  display: block;
  margin-bottom: 5px;
  color: #94a3b8;
  font-size: 12px;
  font-weight: 600;
}

.crm-read-field strong,
.crm-rich-record > strong {
  display: block;
  color: #334155;
  font-size: 14px;
  font-weight: 650;
  line-height: 1.65;
  white-space: pre-wrap;
  word-break: break-word;
}

.crm-read-field strong.money {
  color: #2563eb;
  font-family: 'SF Mono', 'Cascadia Code', 'Consolas', monospace;
}

.crm-rich-record {
  padding: 11px 2px 4px;
}

.crm-rich-record p {
  margin: 0;
  color: #334155;
  font-size: 14px;
  font-weight: 500;
  line-height: 1.7;
  white-space: pre-wrap;
  word-break: break-word;
}

.crm-table-block {
  margin-top: 16px;
}

.crm-table-block h4 {
  margin: 0 0 8px;
  color: #334155;
  font-size: 13px;
  font-weight: 700;
}

.crm-table-scroll {
  overflow-x: auto;
  border: 1px solid #e2e8f0;
  border-radius: 7px;
}

.crm-table-scroll table {
  width: 100%;
  min-width: 640px;
  border-collapse: collapse;
  color: #475569;
  font-size: 13px;
}

.crm-table-scroll th,
.crm-table-scroll td {
  padding: 9px 12px;
  border-bottom: 1px solid #eef2f7;
  text-align: left;
  word-break: break-word;
}

.crm-table-scroll th {
  color: #64748b;
  background: #f8fafc;
  font-size: 12px;
  font-weight: 650;
}

.crm-table-scroll tbody tr:last-child td {
  border-bottom: 0;
}

.crm-table-scroll td.empty {
  padding: 18px 12px;
  color: #94a3b8;
  text-align: center;
}

.section-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 12px;
  margin-bottom: 16px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--accent-border);
}

.section-head h3 {
  margin: 0;
  color: var(--text-main);
  font-size: 16px;
  font-weight: 900;
}

.section-head span {
  color: var(--text-sub);
  font-size: 12px;
  font-weight: 800;
}

.field-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.field-item {
  padding: 12px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #f8fafc;
}

.field-item span,
.text-block span {
  display: block;
  color: var(--text-sub);
  font-size: 12px;
  font-weight: 800;
  margin-bottom: 7px;
}

.field-item strong {
  color: var(--text-main);
  font-size: 14px;
  font-weight: 900;
  line-height: 1.5;
}

.crm-field-grid {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}

.crm-info-section .field-item strong {
  display: block;
  white-space: pre-wrap;
  word-break: break-word;
}

.crm-rich-value p {
  margin: 0;
  color: var(--text-main);
  font-size: 14px;
  font-weight: 700;
  line-height: 1.65;
  white-space: pre-wrap;
}

.crm-attachment-list {
  display: grid;
  gap: 7px;
  margin-top: 8px;
}

.crm-attachment-item {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 7px;
  padding: 8px 9px;
  border: 1px solid #dbe4f0;
  border-radius: 7px;
  background: #fff;
  color: #2563eb;
}

.crm-attachment-item strong {
  overflow: hidden;
  color: #334155;
  font-size: 13px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-attachment-item small {
  color: #64748b;
  font-size: 11px;
}

.stage-progress {
  padding: 8px 0 2px;
}

.progress-track {
  height: 8px;
  border-radius: 999px;
  background: #e2e8f0;
  overflow: hidden;
}

.progress-track i {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: #f8fafc;
}

.stage-points {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  gap: 4px;
  margin-top: 12px;
}

.stage-points span {
  color: #94a3b8;
  font-size: 11px;
  font-weight: 800;
  text-align: center;
}

.stage-points span.active {
  color: var(--accent-dark);
}

.stage-note {
  margin-top: 14px;
  padding: 12px;
  border: 1px solid var(--accent-border);
  border-radius: 8px;
  color: #334155;
  background: var(--accent-soft);
  font-size: 13px;
  line-height: 1.6;
}

.text-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.text-block {
  min-height: 120px;
  padding: 13px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #f8fafc;
}

.text-block p {
  margin: 0;
  color: #334155;
  font-size: 14px;
  line-height: 1.75;
  white-space: pre-wrap;
}

.edit-workbench {
  display: grid;
  grid-template-columns: 270px minmax(0, 1fr);
  gap: 14px;
  align-items: start;
}

.edit-helper {
  position: sticky;
  top: 0;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.helper-card {
  padding: 14px;
  background: #fff;
  border: 1px solid var(--accent-border);
  border-radius: 8px;
  box-shadow: var(--shadow);
}

.helper-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 10px;
}

.helper-title h3 {
  margin: 0;
  color: var(--text-main);
  font-size: 15px;
  font-weight: 900;
}

.helper-title strong {
  color: var(--accent);
  font-size: 18px;
  font-weight: 900;
  font-family: 'SF Mono', 'Cascadia Code', 'Consolas', monospace;
}

.completion-bar {
  height: 8px;
  overflow: hidden;
  border-radius: 999px;
  background: #e2e8f0;
}

.completion-bar i {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: #f8fafc;
}

.helper-tip {
  margin: 10px 0 0;
  color: var(--text-sub);
  font-size: 12px;
  font-weight: 800;
  line-height: 1.6;
}

.edit-search {
  margin-bottom: 10px;
}

.edit-search :deep(.el-input__wrapper) {
  border-radius: 8px;
  box-shadow: 0 0 0 1px var(--accent-border) inset;
}

.jump-list,
.missing-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.jump-list button,
.missing-list button {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  width: 100%;
  padding: 9px 10px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  color: #334155;
  background: #f8fafc;
  font-size: 13px;
  font-weight: 900;
  cursor: pointer;
  transition: border-color 0.2s, background 0.2s, color 0.2s;
}

.jump-list button.on,
.jump-list button:hover,
.missing-list button:hover {
  color: var(--accent-dark);
  border-color: var(--accent-border);
  background: var(--accent-soft);
}

.jump-list b {
  color: var(--accent);
  font-size: 12px;
  font-family: 'SF Mono', 'Cascadia Code', 'Consolas', monospace;
}

.missing-list {
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px dashed var(--accent-border);
}

.missing-list > span {
  color: var(--text-sub);
  font-size: 12px;
  font-weight: 900;
}

.missing-list button {
  justify-content: flex-start;
  padding: 7px 9px;
  color: var(--accent-dark);
  background: var(--accent-soft);
  border-color: var(--accent-border);
}

.edit-form {
  display: grid;
  gap: 14px;
}

.edit-form :deep(.el-form-item__label) {
  color: #334155;
  font-weight: 800;
}

.edit-form :deep(.el-input__wrapper),
.edit-form :deep(.el-textarea__inner),
.edit-form :deep(.el-select__wrapper),
.edit-form :deep(.el-input-number .el-input__wrapper) {
  border-radius: 8px;
  box-shadow: 0 0 0 1px #e2e8f0 inset;
}

.edit-form :deep(.el-input-number) {
  width: 100%;
}

.quick-pills button {
  border: 1px solid var(--accent-border);
  border-radius: 8px;
  color: var(--accent-dark);
  background: var(--accent-soft);
  font-size: 13px;
  font-weight: 900;
  cursor: pointer;
  transition: border-color 0.2s, background 0.2s, color 0.2s;
}

.quick-pills button:hover {
  color: #fff;
  border-color: var(--accent);
  background: var(--accent);
}

.quick-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}

.quick-pills button {
  padding: 5px 9px;
  font-size: 12px;
}

.solution-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  padding: 14px 16px;
  margin-bottom: 14px;
  background: #fff;
  border: 1px solid var(--accent-border);
  border-radius: 8px;
  box-shadow: var(--shadow);
}

.solution-toolbar h3 {
  margin: 0 0 4px;
  color: var(--text-main);
  font-size: 16px;
  font-weight: 900;
}

.solution-toolbar span {
  color: var(--text-sub);
  font-size: 12px;
  font-weight: 800;
}

.solution-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 14px;
}

.solution-card {
  padding: 15px;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  box-shadow: var(--shadow);
  cursor: pointer;
  transition: transform 0.2s, border-color 0.2s, box-shadow 0.2s;
}

.solution-card:hover {
  transform: translateY(-2px);
  border-color: var(--accent-border);
  box-shadow: 0 14px 32px rgba(19, 84, 122, 0.1);
}

.solution-card-head {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  align-items: flex-start;
}

.solution-card-head strong {
  color: var(--text-main);
  font-size: 15px;
  font-weight: 900;
  line-height: 1.45;
}

.solution-price {
  margin-top: 14px;
  color: var(--danger);
  font-size: 22px;
  font-weight: 900;
  font-family: 'SF Mono', 'Cascadia Code', 'Consolas', monospace;
}

.solution-meta {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  margin: 12px 0;
  padding-top: 10px;
  border-top: 1px dashed #e2e8f0;
  color: var(--text-sub);
  font-size: 12px;
  font-weight: 700;
}

.modern-dialog :deep(.el-dialog) {
  border-radius: 8px;
  overflow: hidden;
}

.modern-dialog :deep(.el-dialog__header),
.modern-dialog :deep(.el-dialog__footer) {
  border-color: var(--accent-border);
}

.modern-dialog :deep(.el-input__wrapper) {
  border-radius: 8px;
  box-shadow: 0 0 0 1px var(--accent-border) inset;
}

@media (max-width: 1080px) {
  .summary-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .info-layout {
    grid-template-columns: 1fr;
  }


  .crm-field-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .edit-workbench {
    grid-template-columns: 1fr;
  }

  .edit-helper {
    position: static;
  }
}

@media (max-width: 700px) {
  .page-header,
  .solution-toolbar {
    align-items: stretch;
    flex-direction: column;
  }

  .header-actions {
    justify-content: flex-start;
  }

  .summary-grid,
  .field-grid,
  .text-grid,
  .crm-read-grid {
    grid-template-columns: 1fr;
  }

  .crm-read-field.wide {
    grid-column: auto;
  }


  .crm-source-notice {
    align-items: flex-start;
    flex-wrap: wrap;
  }

  .crm-source-notice time {
    width: 100%;
    margin-left: 24px;
  }

  .stage-points {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>

