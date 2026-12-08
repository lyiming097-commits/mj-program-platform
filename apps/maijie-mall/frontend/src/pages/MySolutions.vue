<template>
  <div class="my-solutions">
    <ProjectWorkspaceTabs />
    <ProjectStatistics v-if="isStatisticsView" />
    <template v-else>
    <header class="project-page-header">
      <div class="project-page-header-copy">
        <span>商机项目库</span>
        <h1>{{ projectScopeTitle }}</h1>
        <p>{{ projectScopeDescription }}</p>
      </div>
      <div class="project-page-header-actions">
        <el-button
          v-if="canCreateOpportunity"
          type="primary"
          class="create-project-button"
          data-ai-action="create-project"
          aria-label="新增项目"
          @click="openCreateOpp"
        >
          <Plus :size="16" aria-hidden="true" />
          <span>新增项目</span>
        </el-button>
      </div>
    </header>

    <OpportunityProjectTable
      v-model:keyword="opportunitySearchKeyword"
      :opportunities="opportunities"
      :loading="oppLoading"
      :stage-labels="stageLabels"
      :current-user-id="currentUserId"
      :can-manage="canManageOpportunities"
      :show-actions="projectScope === 'mine'"
      @pointerenter="prefetchSolutionDetail"
      @focusin="prefetchSolutionDetail"
      @select="selectOpp"
      @edit="openEditOpp"
      @delete="delOpp"
    />

    <OpportunityWorkbenchDrawer
      v-model="opportunityDrawerVisible"
      :opportunity="selectedOpp"
      :solutions="solutions"
      :progress="presalesProgress"
      :progress-nodes="progressNodes"
      :active-progress-key="selectedProgressNodeKey"
      :progress-loading="progressLoading"
      :solution-loading="solLoading"
      :history-locked="isHistoryLocked"
      :history-edit-enabled="historyEditEnabled"
      :stage-labels="stageLabels"
      @closed="handleOpportunityDrawerClosed"
      @select-progress-node="selectProgressNode"
      @create-solution="openCreateSol"
      @open-solution="goSolution"
      @view-opportunity="viewOpp"
      @toggle-history-edit="toggleHistoryEdit"
    />

    <!-- ========== Create/Edit Opportunity Dialog ========== -->
    <el-dialog
      v-model="oppDialogVisible"
      :title="oppForm.oppId ? '编辑项目' : '新增项目'"
      width="980px"
      class="modern-dialog opp-dialog"
      :close-on-click-modal="false"
      :before-close="beforeCloseOppDialog"
    >
      <div class="opp-dialog-body" v-loading="oppDetailLoading">
        <aside class="opp-helper">
          <div class="opp-helper-card">
            <div class="opp-helper-title">
              <h3>创建助手</h3>
              <strong>{{ oppCompletion }}%</strong>
            </div>
            <div class="opp-completion-bar">
              <i :style="{ width: `${oppCompletion}%` }"></i>
            </div>
            <p>{{ oppAdvice }}</p>
          </div>

          <div class="opp-helper-card">
            <div class="opp-helper-title">
              <h3>快速定位</h3>
            </div>
            <el-input v-model="oppEditKeyword" clearable placeholder="搜索字段" class="opp-search">
              <template #prefix><el-icon><Search /></el-icon></template>
            </el-input>
            <div class="opp-jump-list">
              <button
                v-for="section in oppSections"
                :key="section.key"
                :class="{ on: activeOppSection === section.key }"
                type="button"
                @click="scrollToOppSection(section.key)"
              >
                <span>{{ section.label }}</span>
                <b>{{ oppSectionFilledCount(section) }}/{{ section.fields.length }}</b>
              </button>
            </div>
            <div v-if="oppMissingFields.length" class="opp-missing-list">
              <span>待完善</span>
              <button v-for="field in oppMissingFields" :key="field.key" type="button" @click="scrollToOppField(field)">
                {{ field.label }}
              </button>
            </div>
          </div>
        </aside>

        <el-form ref="oppFormRef" :model="oppForm" :rules="oppRules" label-position="top" class="opp-smart-form">
          <section v-show="oppSectionMatches('basic')" id="opp-basic" class="opp-form-section">
            <div class="opp-section-head">
              <h3>基础信息</h3>
              <span>客户与阶段</span>
            </div>
            <el-row :gutter="14">
              <el-col :xs="24" :sm="12">
                <el-form-item label="商机名称" prop="name" data-opp-field="name">
                  <el-input v-model="oppForm.name" placeholder="例如：某校智慧教室建设" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12">
                <el-form-item label="客户名称" prop="customer_name" data-opp-field="customer_name">
                  <el-input v-model="oppForm.customer_name" placeholder="学校或最终客户名称" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12">
                <el-form-item label="阶段" data-opp-field="stage">
                  <el-select v-model="oppForm.stage" placeholder="选择阶段" style="width:100%">
                    <el-option v-for="stage in stageList" :key="stage.key" :label="stage.label" :value="stage.key" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12">
                <el-form-item label="订单类型" prop="order_type" data-opp-field="order_type">
                  <el-radio-group v-model="oppForm.order_type" class="order-type-selector">
                    <el-radio-button value="产品销售">产品销售</el-radio-button>
                    <el-radio-button value="项目销售">项目销售</el-radio-button>
                  </el-radio-group>
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12">
                <el-form-item label="负责人" prop="owner_user_id" data-opp-field="owner_user_id">
                  <el-select
                    v-model="oppForm.owner_user_id"
                    filterable
                    :loading="ownerDirectoryLoading"
                    placeholder="请选择负责人"
                    style="width:100%"
                  >
                    <el-option
                      v-for="owner in ownerOptions"
                      :key="owner.user_id"
                      :label="owner.name"
                      :value="owner.user_id"
                    >
                      <span class="owner-option-name">{{ owner.name }}</span>
                      <small>{{ ownerDepartmentText(owner) || owner.user_id }}</small>
                    </el-option>
                  </el-select>
                  <small v-if="ownerDirectoryError" class="owner-directory-error">{{ ownerDirectoryError }}</small>
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12">
                <el-form-item label="关键联系人" data-opp-field="key_contact">
                  <el-input v-model="oppForm.key_contact" placeholder="姓名 / 职务 / 电话" />
                </el-form-item>
              </el-col>
            </el-row>
          </section>

          <section v-show="oppSectionMatches('forecast')" id="opp-forecast" class="opp-form-section">
            <div class="opp-section-head">
              <h3>金额与时间</h3>
              <span>{{ oppAmountHint }}</span>
            </div>
            <el-row :gutter="14">
              <el-col :xs="24" :sm="8">
                <el-form-item label="商机总金额" data-opp-field="expected_amount">
                  <el-input-number v-model="oppForm.expected_amount" :min="0" :precision="2" controls-position="right" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="8">
                <el-form-item label="我方金额" data-opp-field="our_amount">
                  <el-input-number v-model="oppForm.our_amount" :min="0" :precision="2" controls-position="right" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="8">
                <el-form-item label="成功率" data-opp-field="success_rate">
                  <el-input-number v-model="oppForm.success_rate" :min="0" :max="100" controls-position="right" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="8">
                <el-form-item label="预计成交日" data-opp-field="expected_close_date">
                  <el-date-picker v-model="oppForm.expected_close_date" type="date" value-format="YYYY-MM-DD" style="width:100%" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="8">
                <el-form-item label="商机开始" data-opp-field="project_start_date">
                  <el-date-picker v-model="oppForm.project_start_date" type="date" value-format="YYYY-MM-DD" style="width:100%" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="8">
                <el-form-item label="商机结束" data-opp-field="project_end_date">
                  <el-date-picker v-model="oppForm.project_end_date" type="date" value-format="YYYY-MM-DD" style="width:100%" />
                </el-form-item>
              </el-col>
            </el-row>
          </section>

          <section v-show="oppSectionMatches('project')" id="opp-project" class="opp-form-section">
            <div class="opp-section-head">
              <h3>商机资料</h3>
              <span>需求与竞争</span>
            </div>
            <el-row :gutter="14">
              <el-col :span="24">
                <el-form-item label="采购需求" data-opp-field="requirement_description">
                  <el-input v-model="oppForm.requirement_description" type="textarea" :rows="3" placeholder="采购内容、数量、交付要求、预算范围" />
                </el-form-item>
              </el-col>
              <el-col :span="24">
                <el-form-item label="商机概况" data-opp-field="project_overview">
                  <el-input v-model="oppForm.project_overview" type="textarea" :rows="3" placeholder="商机背景、建设范围、当前进展" />
                </el-form-item>
              </el-col>
              <el-col :span="24">
                <el-form-item label="可参与产品" data-opp-field="our_products">
                  <el-input v-model="oppForm.our_products" type="textarea" :rows="3" placeholder="可推荐的产品、优势型号、替代方案" />
                </el-form-item>
              </el-col>
              <el-col :span="24">
                <el-form-item label="竞品情况" data-opp-field="competitor_info">
                  <el-input v-model="oppForm.competitor_info" type="textarea" :rows="3" placeholder="竞争品牌、价格、关系、方案差异" />
                </el-form-item>
              </el-col>
              <el-col :span="24">
                <el-form-item label="经销商情况" data-opp-field="dealer_info">
                  <el-input v-model="oppForm.dealer_info" type="textarea" :rows="3" placeholder="经销商名称、合作关系、支持方式" />
                </el-form-item>
              </el-col>
            </el-row>
          </section>
        </el-form>
      </div>
      <template #footer>
        <el-button size="large" @click="requestCloseOppDialog">取消</el-button>
        <el-button size="large" type="primary" :loading="oppCreating" @click="doCreateOpp">{{ oppForm.oppId ? '保存' : '创建' }}</el-button>
      </template>
    </el-dialog>

    <!-- ========== Create Solution Dialog ========== -->
    <el-dialog v-model="solDialogVisible" title="新建方案" width="560px" class="modern-dialog solution-create-dialog" :close-on-click-modal="false" :before-close="beforeCloseSolDialog">
      <template #header>
        <div class="solution-create-dialog-header">
          <span class="solution-create-dialog-icon" aria-hidden="true"><Plus :size="17" /></span>
          <span class="solution-create-dialog-title">
            <strong>新建方案</strong>
            <small>选择一种方式开始，稍后仍可继续编辑</small>
          </span>
        </div>
      </template>
      <div class="solution-create-dialog-shell">
      <el-form ref="solFormRef" :model="solForm" :rules="solRules" label-position="top" class="solution-create-form" @submit.prevent>
        <el-form-item label="创建方式">
          <el-radio-group v-model="solForm.mode" class="solution-create-mode" @change="handleSolutionCreateModeChange">
            <el-radio-button value="blank">空白方案</el-radio-button>
            <el-radio-button value="template">从方案模板导入</el-radio-button>
            <el-radio-button value="excel">从 Excel 导入</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item v-if="solForm.mode === 'template'" label="方案模板" prop="template_id">
          <SolutionTemplateSelect
            v-model="solForm.template_id"
            :templates="solutionTemplates"
            :business-type="selectedOpportunityBusinessType"
            :loading="solutionTemplatesLoading"
          />
          <div class="solution-template-hint">导入后会生成一份独立方案，可继续调整产品、教室和报价。</div>
        </el-form-item>
        <SolutionExcelImportPanel
          v-if="solForm.mode === 'excel'"
          v-model="solutionImportFile"
          :business-type="selectedOpportunityBusinessType"
          :import-mode="solutionImportMode"
          :allow-direct-import="canUseDirectSolutionImport"
          :disabled="solCreating"
          @update:import-mode="handleSolutionImportModeChange"
          @download-template="downloadSolutionImportTemplate"
        />
        <el-form-item label="设计名称" prop="name">
          <el-input v-model="solForm.name" placeholder="请输入方案名称" size="large" @keyup.enter="doCreateSol" />
        </el-form-item>
      </el-form>
      </div>
      <template #footer>
        <div class="solution-create-footer">
          <el-button @click="requestCloseSolDialog">取消</el-button>
          <el-button type="primary" :loading="solCreating" @click="doCreateSol" size="large">{{ solForm.mode === 'excel' ? '创建并导入' : '创建' }}</el-button>
        </div>
      </template>
    </el-dialog>

    <el-dialog
      v-model="nodeWorkbenchVisible"
      :title="nodeWorkbenchTitle"
      width="980px"
      class="modern-dialog node-workbench-dialog"
      :close-on-click-modal="false"
      :before-close="beforeCloseNodeWorkbench"
    >
      <div v-if="activeProgressNode" class="node-workbench">
        <aside class="node-workbench-side">
          <div class="node-side-card">
            <span class="node-side-kicker">当前节点</span>
            <h3>{{ activeProgressNode.label }}</h3>
            <p>{{ activeProgressNode.owner }} · {{ progressStatusText(activeProgressNode.status) }}</p>
            <el-progress :percentage="nodeProgressPercent(activeProgressNode)" :stroke-width="8" :show-text="false" color="#2563eb" />
          </div>
          <div class="node-tab-list">
            <button type="button" :class="{ active: nodeWorkbenchTab === 'chat' }" @click="nodeWorkbenchTab = 'chat'">
              <el-icon><ChatLineRound /></el-icon>
              <span>节点沟通</span>
              <b>{{ activeProgressNode.messages?.length || 0 }}</b>
            </button>
            <button type="button" :class="{ active: nodeWorkbenchTab === 'attachments' }" @click="nodeWorkbenchTab = 'attachments'">
              <el-icon><Upload /></el-icon>
              <span>附件记录</span>
              <b>{{ activeProgressNode.attachments?.length || 0 }}</b>
            </button>
            <button type="button" :class="{ active: nodeWorkbenchTab === 'reminders' }" @click="nodeWorkbenchTab = 'reminders'">
              <el-icon><Bell /></el-icon>
              <span>催办</span>
              <b>{{ activeProgressNode.reminders?.length || 0 }}</b>
            </button>
          </div>
          <div class="node-side-card compact">
            <span>任务状态</span>
            <div class="node-side-stats">
              <strong>未处理 {{ activeProgressNode.counts?.pending || 0 }}</strong>
              <strong>执行中 {{ activeProgressNode.counts?.doing || 0 }}</strong>
              <strong>已完成 {{ activeProgressNode.counts?.done || 0 }}</strong>
            </div>
          </div>
        </aside>

        <main class="node-workbench-main">
          <section v-show="nodeWorkbenchTab === 'chat'" class="node-pane">
            <div class="pane-head">
              <div>
                <h3>节点沟通</h3>
                <p>记录完成情况、异常、预计到货、验收结论、物流单号等。</p>
              </div>
              <el-button size="small" plain @click="openNodeWorkbench('attachments')">
                <el-icon><Upload /></el-icon>附件
              </el-button>
            </div>
            <div class="workbench-timeline">
              <div v-for="message in activeProgressNode.messages" :key="message.id" class="timeline-item chat">
                <div class="timeline-dot"><el-icon><ChatLineRound /></el-icon></div>
                <div class="timeline-card">
                  <p>{{ message.content }}</p>
                  <span>{{ formatDateTime(message.created_at) }}</span>
                </div>
              </div>
              <el-empty v-if="!activeProgressNode.messages?.length" description="暂无沟通记录" :image-size="54" />
            </div>
            <div v-if="!isHistoryLocked" class="chat-compose-panel">
              <el-input v-model="nodeMessage" type="textarea" :rows="3" maxlength="500" show-word-limit placeholder="填写本节点聊天内容" />
              <div class="compose-actions">
                <FileDropZone :disabled="attachmentUploading" class="task-upload-zone" @files="onNodeAttachmentPicked">
                  <el-icon><Upload /></el-icon>
                  <span>上传附件（可拖拽或粘贴）</span>
                </FileDropZone>
                <el-button type="primary" @click="sendNodeMessage">
                  <el-icon><ChatLineRound /></el-icon>发送记录
                </el-button>
              </div>
            </div>
          </section>

          <section v-show="nodeWorkbenchTab === 'attachments'" class="node-pane">
            <div class="pane-head">
              <div>
                <h3>附件记录</h3>
                <p>每个节点独立保存附件，便于后续复盘和采购交接。</p>
              </div>
              <FileDropZone v-if="!isHistoryLocked" :disabled="attachmentUploading" class="task-upload-zone compact" @files="onNodeAttachmentPicked">
                <el-icon><Upload /></el-icon>
                <span>上传附件</span>
              </FileDropZone>
            </div>
            <div class="attachment-grid">
              <a
                v-for="attachment in activeProgressNode.attachments"
                :key="attachment.id"
                class="attachment-card"
                :href="attachment.attachment?.url || '#'"
                target="_blank"
                rel="noreferrer"
                @click="isImageAttachment(attachment.attachment) && $event.preventDefault()"
              >
                <el-image
                  v-if="isImageAttachment(attachment.attachment)"
                  class="attachment-card-image"
                  :src="attachmentUrl(attachment.attachment)"
                  :preview-src-list="[attachmentUrl(attachment.attachment)]"
                  :alt="attachmentName(attachment.attachment, attachment.title)"
                  fit="cover"
                  preview-teleported
                  hide-on-click-modal
                  title="点击查看大图"
                />
                <span v-else class="attachment-icon"><el-icon><Document /></el-icon></span>
                <span>
                  <strong>{{ attachment.attachment?.filename || attachment.title }}</strong>
                  <small>{{ formatFileSize(attachment.attachment?.size) }} · {{ formatDateTime(attachment.created_at) }}</small>
                </span>
              </a>
              <el-empty v-if="!activeProgressNode.attachments?.length" description="暂无附件" :image-size="54" />
            </div>
          </section>

          <section v-show="nodeWorkbenchTab === 'reminders'" class="node-pane">
            <div class="pane-head">
              <div>
                <h3>催办</h3>
                <p>可以发起新的催办，也能查看当前节点的历史催办。</p>
              </div>
            </div>
            <div class="reminder-workbench">
              <div v-if="!isHistoryLocked" class="reminder-form-card">
                <h4>发起催办</h4>
                <p>选择催办对象、填写要求，并可上传相关附件。</p>
                <el-button type="warning" :disabled="isHistoryLocked" @click="openReminderCreateDialog">
                  <el-icon><Bell /></el-icon>发出催办
                </el-button>
              </div>
              <div class="reminder-history-card">
                <div class="reminder-tabs">
                  <span>当前催办 {{ activePendingReminders.length }}</span>
                  <span>历史催办 {{ activeProgressNode.reminders?.length || 0 }}</span>
                </div>
                <div class="reminder-list spacious">
                  <div v-for="reminder in activeProgressNode.reminders" :key="reminder.id" class="reminder-item">
                    <div>
                      <div class="reminder-title-row">
                        <strong>{{ reminder.title }}</strong>
                        <el-tag size="small" :type="reminder.status === 'done' ? 'success' : 'warning'" effect="plain">
                          {{ reminder.status === 'done' ? '已办结' : '待办结' }}
                        </el-tag>
                      </div>
                      <p v-if="reminder.content">{{ reminder.content }}</p>
                      <small>{{ formatDateTime(reminder.created_at) }}</small>
                      <div v-if="reminderCompletionRecord(reminder)" class="reminder-completion">
                        <span v-if="reminderCompletionRecord(reminder).completion_text">
                          办结说明：{{ reminderCompletionRecord(reminder).completion_text }}
                        </span>
                        <a
                          v-if="reminderCompletionRecord(reminder).completion_material"
                          :href="reminderCompletionRecord(reminder).completion_material.url"
                          :class="{ 'is-image': isImageAttachment(reminderCompletionRecord(reminder).completion_material) }"
                          target="_blank"
                          rel="noreferrer"
                          @click="isImageAttachment(reminderCompletionRecord(reminder).completion_material) && $event.preventDefault()"
                        >
                          <el-image
                            v-if="isImageAttachment(reminderCompletionRecord(reminder).completion_material)"
                            class="reminder-material-image"
                            :src="reminderCompletionRecord(reminder).completion_material.url"
                            :preview-src-list="[reminderCompletionRecord(reminder).completion_material.url]"
                            :alt="reminderCompletionRecord(reminder).completion_material.filename || '办结材料图片'"
                            fit="cover"
                            preview-teleported
                            hide-on-click-modal
                            title="点击查看大图"
                          />
                          {{ reminderCompletionRecord(reminder).completion_material.filename || '查看办结材料' }}
                        </a>
                      </div>
                    </div>
                    <div class="reminder-side">
                      <span>{{ reminder.due_date ? formatDate(reminder.due_date) : '未设截止' }}</span>
                      <el-button
                        v-if="!isHistoryLocked && reminder.status !== 'done'"
                        size="small"
                        plain
                        type="success"
                        @click="openReminderCompleteDialog(reminder)"
                      >
                        办结
                      </el-button>
                    </div>
                  </div>
                  <el-empty v-if="!activeProgressNode.reminders?.length" description="暂无催办" :image-size="54" />
                </div>
              </div>
            </div>
          </section>
        </main>
      </div>
    </el-dialog>

    <el-dialog
      v-model="taskAttachmentDialogVisible"
      title="附件记录"
      width="760px"
      class="modern-dialog task-attachment-dialog"
    >
      <div class="task-attachment-dialog-body">
        <a
          v-for="attachment in activeTaskAttachments"
          :key="attachment.id"
          class="attachment-dialog-card"
          :href="attachmentUrl(attachment.attachment)"
          target="_blank"
          rel="noreferrer"
          @click="isImageAttachment(attachment.attachment) && $event.preventDefault()"
        >
          <el-image
            v-if="isImageAttachment(attachment.attachment)"
            class="attachment-dialog-image"
            :src="attachmentUrl(attachment.attachment)"
            :preview-src-list="[attachmentUrl(attachment.attachment)]"
            :alt="attachmentName(attachment.attachment, attachment.title)"
            fit="cover"
            preview-teleported
            hide-on-click-modal
            title="点击查看大图"
          />
          <span v-else class="attachment-dialog-icon"><el-icon><Document /></el-icon></span>
          <span>
            <strong>{{ attachmentName(attachment.attachment, attachment.title) }}</strong>
            <small>{{ formatFileSize(attachment.attachment?.size) }} · {{ formatDateTime(attachment.created_at) }}</small>
          </span>
        </a>
        <el-empty v-if="!activeTaskAttachments.length" description="暂无附件" :image-size="54" />
      </div>
    </el-dialog>

    <el-dialog
      v-model="reminderCreateVisible"
      title="发起催办"
      width="620px"
      class="modern-dialog reminder-create-dialog"
      :close-on-click-modal="false"
      :before-close="beforeCloseReminderCreate"
      @closed="resetReminderCreateDialog"
    >
      <div class="reminder-create-panel">
        <div v-if="activeWorkflowTask" class="task-action-target">
          <span>{{ activeProgressNode?.label || '当前节点' }}</span>
          <strong>{{ activeWorkflowTask.title }}</strong>
        </div>
        <el-form label-position="top" @submit.prevent>
          <el-form-item label="催办对象">
            <el-select
              v-model="newReminderAssignedTo"
              filterable
              placeholder="选择需要催办的人"
              style="width:100%"
              :loading="reminderAssigneeLoading"
            >
              <el-option
                v-for="person in reminderAssignees"
                :key="person.id"
                :label="person.label || person.name || person.username"
                :value="person.id"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="催办标题">
            <el-input v-model="newReminderTitle" maxlength="200" placeholder="请输入催办标题" />
          </el-form-item>
          <el-form-item label="催办内容">
            <el-input
              v-model="newReminderContent"
              type="textarea"
              :rows="4"
              maxlength="500"
              show-word-limit
              placeholder="填写背景、要求、注意点或希望对方提交的材料"
            />
          </el-form-item>
          <el-form-item label="要求办结时间">
            <el-date-picker v-model="newReminderDueDate" type="date" placeholder="选择日期" value-format="YYYY-MM-DD" style="width:100%" />
          </el-form-item>
          <el-form-item label="催办附件">
            <FileDropZone class="task-upload-zone" @files="onReminderAttachmentPicked">
              <el-icon><Upload /></el-icon>
              <span>{{ newReminderFile?.name || '选择附件（可拖拽或粘贴）' }}</span>
            </FileDropZone>
            <el-image
              v-if="reminderAttachmentPreviewUrl"
              class="local-upload-preview"
              :src="reminderAttachmentPreviewUrl"
              :preview-src-list="[reminderAttachmentPreviewUrl]"
              :alt="newReminderFile?.name || '催办附件图片预览'"
              fit="cover"
              preview-teleported
              hide-on-click-modal
              title="点击查看大图"
            />
          </el-form-item>
        </el-form>
      </div>
      <template #footer>
        <el-button @click="requestCloseReminderCreate">取消</el-button>
        <el-button type="warning" :loading="reminderCreateSubmitting" @click="createNodeReminder">
          发起催办
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="taskActionDialogVisible"
      :title="taskActionDialogTitle"
      width="560px"
      class="modern-dialog task-action-dialog"
      :close-on-click-modal="false"
      :before-close="beforeCloseTaskAction"
      @closed="resetTaskActionDialog"
    >
      <div v-if="activeActionTask" class="task-action-panel">
        <div class="task-action-target">
          <span>{{ activeProgressNode?.label || '当前节点' }}</span>
          <strong>{{ activeActionTask.title }}</strong>
        </div>
        <template v-if="taskActionMode === 'complete'">
          <el-alert title="完成任务需要提交完成证据，文字或图片至少填写一项。" type="info" :closable="false" show-icon />
          <el-form label-position="top">
            <el-form-item label="完成证据文字">
              <el-input
                v-model="taskActionForm.evidenceText"
                type="textarea"
                :rows="4"
                maxlength="800"
                show-word-limit
                placeholder="填写已完成的内容、交付物、结论或验收说明"
              />
            </el-form-item>
            <el-form-item label="完成证据图片">
              <FileDropZone accept="image/*" class="task-upload-zone" @files="onTaskEvidencePicked">
                <el-icon><Upload /></el-icon>
                <span>{{ taskActionForm.evidenceFile?.name || '选择图片（可拖拽或粘贴）' }}</span>
              </FileDropZone>
              <el-image
                v-if="taskEvidencePreviewUrl"
                class="local-upload-preview"
                :src="taskEvidencePreviewUrl"
                :preview-src-list="[taskEvidencePreviewUrl]"
                :alt="taskActionForm.evidenceFile?.name || '完成证据图片预览'"
                fit="cover"
                preview-teleported
                hide-on-click-modal
                title="点击查看大图"
              />
            </el-form-item>
          </el-form>
        </template>
        <template v-else>
          <el-alert title="驳回后任务会回到未处理，并记录本次回退与重做要求。" type="warning" :closable="false" show-icon />
          <el-form label-position="top">
            <el-form-item label="回退意见">
              <el-input
                v-model="taskActionForm.returnNote"
                type="textarea"
                :rows="3"
                maxlength="500"
                show-word-limit
                placeholder="说明为什么退回，例如资料不完整、证据不足、方案需要调整"
              />
            </el-form-item>
            <el-form-item label="修改意见">
              <el-input
                v-model="taskActionForm.changeNote"
                type="textarea"
                :rows="3"
                maxlength="500"
                show-word-limit
                placeholder="说明需要重新处理的内容和完成标准"
              />
            </el-form-item>
          </el-form>
        </template>
      </div>
      <template #footer>
        <el-button @click="requestCloseTaskAction">取消</el-button>
        <el-button
          :type="taskActionMode === 'complete' ? 'success' : 'danger'"
          :loading="taskActionSubmitting"
          @click="submitTaskActionDialog"
        >
          {{ taskActionMode === 'complete' ? '提交完成' : '确认驳回重做' }}
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="reminderCompleteVisible"
      title="催办办结"
      width="560px"
      class="modern-dialog reminder-complete-dialog"
      :close-on-click-modal="false"
      :before-close="beforeCloseReminderComplete"
      @closed="resetReminderCompleteDialog"
    >
      <div v-if="activeReminder" class="reminder-complete-panel">
        <div class="task-action-target">
          <span>{{ activeProgressNode?.label || '当前节点' }}</span>
          <strong>{{ activeReminder.title }}</strong>
        </div>
        <el-alert title="办结催办需要填写办结说明或上传材料，二选一即可。" type="info" :closable="false" show-icon />
        <el-form label-position="top">
          <el-form-item label="办结说明">
            <el-input
              v-model="reminderCompleteForm.text"
              type="textarea"
              :rows="4"
              maxlength="800"
              show-word-limit
              placeholder="填写处理结果、交付材料、确认人或下一步结论"
            />
          </el-form-item>
          <el-form-item label="办结材料">
            <FileDropZone class="task-upload-zone" @files="onReminderMaterialPicked">
              <el-icon><Upload /></el-icon>
              <span>{{ reminderCompleteForm.file?.name || '选择材料（可拖拽或粘贴）' }}</span>
            </FileDropZone>
            <el-image
              v-if="reminderMaterialPreviewUrl"
              class="local-upload-preview"
              :src="reminderMaterialPreviewUrl"
              :preview-src-list="[reminderMaterialPreviewUrl]"
              :alt="reminderCompleteForm.file?.name || '办结材料图片预览'"
              fit="cover"
              preview-teleported
              hide-on-click-modal
              title="点击查看大图"
            />
          </el-form-item>
        </el-form>
      </div>
      <template #footer>
        <el-button @click="requestCloseReminderComplete">取消</el-button>
        <el-button type="success" :loading="reminderCompleteSubmitting" @click="submitReminderComplete">
          确认办结
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="taskRecordVisible"
      title="任务记录"
      width="680px"
      class="modern-dialog task-record-dialog"
    >
      <div v-if="recordTask" class="task-record-panel">
        <div class="task-record-head">
          <span>{{ activeProgressNode?.label || '当前节点' }}</span>
          <strong>{{ recordTask.title }}</strong>
          <em>{{ progressStatusText(recordTask.status) }}</em>
        </div>
        <div class="task-record-timeline">
          <div v-for="(record, index) in taskRecordTimeline" :key="`${recordTask.id}-${historyRecordTime(record)}-${record.action}-${index}`" class="task-record-item">
            <div class="task-record-dot">{{ index + 1 }}</div>
            <div class="task-record-card">
              <div class="task-record-card-head">
                <strong>{{ actionLabel(record.action) }}</strong>
                <span>{{ formatDateTime(historyRecordTime(record)) }}</span>
              </div>
              <p v-if="record.note">{{ record.note }}</p>
              <dl>
                <template v-if="record.return_note">
                  <dt>回退意见</dt>
                  <dd>{{ record.return_note }}</dd>
                </template>
                <template v-if="record.change_note">
                  <dt>修改意见</dt>
                  <dd>{{ record.change_note }}</dd>
                </template>
                <template v-if="record.evidence_text">
                  <dt>完成证据</dt>
                  <dd>{{ record.evidence_text }}</dd>
                </template>
                <template v-if="record.evidence_attachment">
                  <dt>证据图片</dt>
                  <dd class="task-record-evidence">
                    <el-image
                      v-if="isImageAttachment(record.evidence_attachment)"
                      class="task-record-evidence-image"
                      :src="record.evidence_attachment.url"
                      :preview-src-list="[record.evidence_attachment.url]"
                      :alt="record.evidence_attachment.filename || '完成证据图片'"
                      fit="cover"
                      preview-teleported
                      hide-on-click-modal
                      title="点击查看大图"
                    />
                    <a v-else :href="record.evidence_attachment.url" target="_blank" rel="noreferrer">
                      {{ record.evidence_attachment.filename || '查看附件' }}
                    </a>
                    <span v-if="isImageAttachment(record.evidence_attachment)">
                      {{ record.evidence_attachment.filename || '完成证据图片' }}
                    </span>
                    <small>{{ formatFileSize(record.evidence_attachment.size) }}</small>
                  </dd>
                </template>
              </dl>
              <small>{{ record.operator || '系统' }} · {{ record.status ? progressStatusText(record.status) : actionLabel(record.action) }}</small>
            </div>
          </div>
          <el-empty v-if="!taskRecordTimeline.length" description="暂无任务记录" :image-size="54" />
        </div>
      </div>
    </el-dialog>
    </template>
  </div>
</template>

<script setup>
import { ref, reactive, onBeforeUnmount, onMounted, computed, defineAsyncComponent, watch } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, Upload } from 'lucide-vue-next'
import api, { apiFetchRaw } from '../api'
import { useAuthStore } from '../stores/auth'
import ProjectWorkspaceTabs from '../components/ProjectWorkspaceTabs.vue'
import OpportunityProjectTable from '../components/project/OpportunityProjectTable.vue'
import OpportunityWorkbenchDrawer from '../components/project/OpportunityWorkbenchDrawer.vue'
import SolutionExcelImportPanel from '../components/solution/SolutionExcelImportPanel.vue'
import { solutionImportSummary } from '../utils/solutionImportSummary'
import SolutionTemplateSelect from '../components/solution/SolutionTemplateSelect.vue'
import { isHistoricalOpportunity } from '../utils/opportunity'
import { isProductOrderType } from '../utils/orderType'
import { readListCache, writeListCache } from '../utils/listCache'
import { matchesSearch } from '../utils/search'
import { confirmDiscardChanges, stableSnapshot } from '../utils/unsavedChanges'
import FileDropZone from '../components/FileDropZone.vue'

const router = useRouter()
const route = useRoute()
const authStore = useAuthStore()
const ProjectStatistics = defineAsyncComponent(() => import('../components/project/ProjectStatistics.vue'))

const oppLoading = ref(false)
const solLoading = ref(false)
const progressLoading = ref(false)
const opportunityDrawerVisible = ref(false)

// Tree state
const selectedOppId = ref(null)
const selectedSolId = ref(null)
const historyOppsExpanded = ref(false)
const opportunitySearchKeyword = ref('')

// Data
const opportunities = ref([])
const solutions = ref([])
const presalesProgress = ref(null)
const selectedProgressNodeKey = ref('presales_apply')
const selectedWorkflowTaskId = ref(null)
const nodeMessage = ref('')
const newReminderTitle = ref('')
const newReminderContent = ref('')
const newReminderDueDate = ref('')
const newReminderAssignedTo = ref(null)
const newReminderFile = ref(null)
const reminderAssignees = ref([])
const reminderAssigneeLoading = ref(false)
const reminderCreateVisible = ref(false)
const reminderCreateSubmitting = ref(false)
const reminderCreateInitialSnapshot = ref('')
const taskActivityKeyword = ref('')
const taskActivityPage = ref(1)
const taskAttachmentDialogVisible = ref(false)
const activeReminderTab = ref('create')
const nodeWorkbenchVisible = ref(false)
const nodeWorkbenchTab = ref('chat')
const nodeWorkbenchInitialSnapshot = ref('')
const attachmentUploading = ref(false)
const taskActionDialogVisible = ref(false)
const taskActionMode = ref('complete')
const taskActionSubmitting = ref(false)
const activeActionTask = ref(null)
const taskActionInitialSnapshot = ref('')
const taskActionForm = reactive({
  evidenceText: '',
  evidenceFile: null,
  returnNote: '',
  changeNote: '',
})
const taskRecordVisible = ref(false)
const recordTask = ref(null)
const reminderCompleteVisible = ref(false)
const reminderCompleteSubmitting = ref(false)
const activeReminder = ref(null)
const reminderCompleteInitialSnapshot = ref('')
const reminderCompleteForm = reactive({
  text: '',
  file: null,
})
const reminderAttachmentPreviewUrl = ref('')
const taskEvidencePreviewUrl = ref('')
const reminderMaterialPreviewUrl = ref('')
const TASK_ACTIVITY_PAGE_SIZE = 5
const PROJECT_CACHE_MAX_AGE = 30 * 60 * 1000
const PROJECT_SYNC_POLL_DELAYS = [900, 1800, 3200, 5000]
let projectSyncTimer = null

// Create opportunity
const oppDialogVisible = ref(false)
const oppCreating = ref(false)
const oppDetailLoading = ref(false)
const oppFormRef = ref(null)
const oppEditKeyword = ref('')
const activeOppSection = ref('basic')
const ownerDirectoryLoading = ref(false)
const ownerDirectoryLoaded = ref(false)
const ownerDirectoryError = ref('')
const ownerOptions = ref([])
const oppForm = reactive({
  name: '', customer_name: '', stage: 'following', oppId: null,
  owner_user_id: '',
  order_type: '', expected_amount: null, our_amount: null, success_rate: null,
  expected_close_date: null, project_start_date: null, project_end_date: null,
  key_contact: '',
  requirement_description: '', project_overview: '', our_products: '',
  competitor_info: '', dealer_info: '',
})
const oppInitialSnapshot = ref('')
const oppRules = {
  name: [{ required: true, message: '请输入商机名称' }],
  customer_name: [{ required: true, message: '请输入客户名称' }],
  owner_user_id: [{ required: true, message: '请选择负责人', trigger: 'change' }],
  order_type: [{ required: true, message: '请选择订单类型', trigger: 'change' }],
}

const selectedOpp = computed(() => opportunities.value.find(opp => opp.id === selectedOppId.value) || null)
const selectedOppName = computed(() => selectedOpp.value?.name || '')
const selectedCustomerName = computed(() => selectedOpp.value?.customer_name || '')
const selectedOppIsHistory = computed(() => isHistoricalOpportunity(selectedOpp.value))
const currentUserId = computed(() => Number(authStore.user?.id || 0))
const currentAuthUserId = computed(() => String(
  authStore.user?.user_id
  || authStore.user?.auth_user_id
  || authStore.session?.user_id
  || authStore.session?.auth_user_id
  || '',
))
const currentUserName = computed(() => authStore.user?.name || authStore.user?.username || '我')
const canCreateOpportunity = computed(() => authStore.hasPermission('opportunity.edit'))
const isMallAdmin = computed(() => authStore.roles.includes('admin'))
const canManageOpportunities = computed(() => Boolean(
  authStore.user?.can_use_system_admin || isMallAdmin.value,
))
const projectView = computed(() => {
  const requestedScope = ['all', 'statistics'].includes(route.query.scope) ? route.query.scope : 'mine'
  return requestedScope === 'statistics' && !isMallAdmin.value ? 'mine' : requestedScope
})
const isStatisticsView = computed(() => projectView.value === 'statistics')
const projectScope = computed(() => projectView.value === 'all' ? 'all' : 'mine')
const projectScopeTitle = computed(() => projectScope.value === 'all' ? '全部项目' : '我的项目')
const projectScopeDescription = computed(() => projectScope.value === 'all'
  ? '查看 CRM 权限范围内的全部商机项目'
  : '查看由自己负责的项目')
const projectCacheKey = computed(() => {
  const user = authStore.user || {}
  const viewerId = user.id || user.auth_user_id || authStore.session?.user_id || authStore.session?.auth_user_id || 'current'
  const access = user.canUseSystemAdmin ? 'admin' : 'user'
  return `projects:${viewerId}:${access}:${projectScope.value}`
})
const historyEditEnabled = ref(false)
const isHistoryLocked = computed(() => selectedOppIsHistory.value && !historyEditEnabled.value)
const workbenchTitle = computed(() => '我的项目')
const progressColumnTitle = computed(() => selectedOppIsHistory.value ? '进度记录' : '售前进度管控')
const progressColumnSubtitle = computed(() => {
  if (!selectedOppName.value) return '先选择商机'
  return selectedOppIsHistory.value ? `${selectedOppName.value} · 售前记录` : selectedOppName.value
})
const solutionWorkbenchSubtitle = computed(() => {
  if (!selectedOppName.value) return '从商机开始，查看客户和方案'
  if (!selectedCustomerName.value) return `${selectedOppName.value} · 未填写客户`
  return `${selectedOppName.value} · ${selectedCustomerName.value}`
})
const emptyProjectText = computed(() => opportunitySearchKeyword.value.trim() ? '未找到匹配商机' : '暂无商机')
const progressNodes = computed(() => presalesProgress.value?.nodes || [])
const activeProgressNode = computed(() => {
  return progressNodes.value.find(node => node.key === selectedProgressNodeKey.value) || progressNodes.value[0] || null
})
const activeWorkflowTask = computed(() => {
  const tasks = activeProgressNode.value?.tasks || []
  return tasks.find(task => Number(task.id) === Number(selectedWorkflowTaskId.value)) || null
})
const nodeWorkbenchTitle = computed(() => {
  return activeProgressNode.value ? `${activeProgressNode.value.label}协作` : '节点协作'
})
const activePendingReminders = computed(() => {
  return activeTaskReminders.value.filter(reminder => reminder.status !== 'done')
})
const activeTaskMessages = computed(() => recordsForTask(activeProgressNode.value?.messages || [], activeWorkflowTask.value))
const activeTaskAttachments = computed(() => recordsForTask(activeProgressNode.value?.attachments || [], activeWorkflowTask.value))
const activeTaskReminders = computed(() => recordsForTask(activeProgressNode.value?.reminders || [], activeWorkflowTask.value))
const taskActivityRecords = computed(() => {
  const records = [
    ...activeTaskMessages.value.map(item => ({
      id: `message-${item.id}`,
      type: 'message',
      label: '沟通',
      title: item.content || '任务沟通',
      content: item.content || '',
      time: item.created_at,
      created_by: item.created_by,
      created_by_name: item.created_by_name,
    })),
    ...activeTaskAttachments.value.map(item => ({
      id: `attachment-${item.id}`,
      type: 'attachment',
      label: '附件',
      title: item.attachment?.filename || item.title || '任务附件',
      content: item.attachment?.filename || item.title || '',
      time: item.created_at,
      created_by: item.created_by,
      created_by_name: item.created_by_name,
      attachment: item.attachment,
    })),
  ].sort((a, b) => String(a.time || '').localeCompare(String(b.time || '')))
  const keyword = taskActivityKeyword.value.trim().toLowerCase()
  if (!keyword) return records
  return records.filter(item => [item.label, item.title, item.content]
    .filter(Boolean)
    .join(' ')
    .toLowerCase()
    .includes(keyword))
})
const groupedTaskActivityRecords = computed(() => groupTaskActivities(taskActivityRecords.value))
const taskActivityTotalPages = computed(() => Math.max(1, Math.ceil(groupedTaskActivityRecords.value.length / TASK_ACTIVITY_PAGE_SIZE)))
const pagedTaskActivityGroups = computed(() => {
  const page = Math.min(taskActivityPage.value, taskActivityTotalPages.value)
  const start = (page - 1) * TASK_ACTIVITY_PAGE_SIZE
  return groupedTaskActivityRecords.value.slice(start, start + TASK_ACTIVITY_PAGE_SIZE)
})
const myTaskReminders = computed(() => activeTaskReminders.value.filter(reminder => isCurrentUser(reminder.created_by)))
const remindersToMe = computed(() => activeTaskReminders.value.filter(reminder => (
  isCurrentUser(reminder.assigned_to) && !isCurrentUser(reminder.created_by)
)))
const reminderColumns = computed(() => [
  { key: 'mine', title: '我的催办', items: myTaskReminders.value, emptyText: '暂无我发起的催办' },
  { key: 'toMe', title: '别人催我的', items: remindersToMe.value, emptyText: '暂无别人催我的事项' },
])
const activeReminderList = computed(() => {
  if (activeReminderTab.value === 'mine') return myTaskReminders.value
  if (activeReminderTab.value === 'toMe') return remindersToMe.value
  return []
})
const taskActionDialogTitle = computed(() => {
  return taskActionMode.value === 'complete' ? '提交完成证据' : '驳回重做'
})
const taskRecordTimeline = computed(() => recordTask.value?.history || [])

function isCurrentUser(userId) {
  return Number(userId || 0) > 0 && Number(userId) === currentUserId.value
}

function taskActivitySender(activity) {
  if (activity.created_by_name) return activity.created_by_name
  return isCurrentUser(activity.created_by) ? currentUserName.value : `协作人${activity.created_by || ''}`
}

function groupTaskActivities(records) {
  const groups = []
  for (const record of records || []) {
    const senderKey = String(record.created_by || 'unknown')
    const last = groups[groups.length - 1]
    if (last && last.senderKey === senderKey) {
      last.items.push(record)
      last.time = record.time || last.time
      continue
    }
    groups.push({
      id: `${senderKey}-${record.id}`,
      senderKey,
      sender: taskActivitySender(record),
      isMine: isCurrentUser(record.created_by),
      time: record.time,
      items: [record],
    })
  }
  return groups
}

function attachmentUrl(attachment) {
  return attachment?.url || '#'
}

function attachmentName(attachment, fallback = '附件') {
  return attachment?.filename || fallback || '附件'
}

function isImageAttachment(attachment) {
  const contentType = String(attachment?.content_type || attachment?.type || '').toLowerCase()
  const filename = String(attachment?.filename || attachment?.stored_name || attachment?.name || attachment?.url || '')
    .toLowerCase()
    .split(/[?#]/)[0]
  return contentType.startsWith('image/') || /\.(png|jpe?g|gif|webp|bmp|svg|avif|heic|heif)$/.test(filename)
}

function replaceLocalImagePreview(previewRef, file) {
  if (previewRef.value) URL.revokeObjectURL(previewRef.value)
  previewRef.value = file && isImageAttachment(file) ? URL.createObjectURL(file) : ''
}

function openTaskAttachmentDialog() {
  taskAttachmentDialogVisible.value = true
}

function firstTaskIdForNode(nodeKey) {
  const node = progressNodes.value.find(item => item.key === nodeKey)
  return node?.tasks?.[0]?.id || null
}

function recordsForTask(records, task) {
  if (!task) return []
  return (records || []).filter(record => {
    const referenceId = Number(record.reference_id || 0)
    if (referenceId) return referenceId === Number(task.id)
    return Number(firstTaskIdForNode(record.workflow_node)) === Number(task.id)
  })
}

function taskMessageCount(task) {
  return recordsForTask(activeProgressNode.value?.messages || [], task).length
}

function taskAttachmentCount(task) {
  return recordsForTask(activeProgressNode.value?.attachments || [], task).length
}

function taskReminderCount(task) {
  return recordsForTask(activeProgressNode.value?.reminders || [], task).length
}

function preferredWorkflowTask(tasks) {
  return tasks.find(task => task.status === 'doing')
    || tasks.find(task => task.status === 'pending')
    || tasks[0]
    || null
}

function resetTaskCollabInputs() {
  nodeMessage.value = ''
  newReminderTitle.value = ''
  newReminderContent.value = ''
  newReminderDueDate.value = ''
  newReminderAssignedTo.value = null
  newReminderFile.value = null
  taskActivityKeyword.value = ''
  taskActivityPage.value = 1
  activeReminderTab.value = 'create'
}

function ensureActiveWorkflowTask() {
  const tasks = activeProgressNode.value?.tasks || []
  if (!tasks.length) {
    selectedWorkflowTaskId.value = null
    resetTaskCollabInputs()
    return
  }
  const current = tasks.find(task => Number(task.id) === Number(selectedWorkflowTaskId.value))
  if (current) return
  selectedWorkflowTaskId.value = preferredWorkflowTask(tasks)?.id || null
  resetTaskCollabInputs()
}

function selectWorkflowTask(task) {
  selectedWorkflowTaskId.value = task.id
  resetTaskCollabInputs()
}

function changeTaskActivityPage(delta) {
  taskActivityPage.value = Math.min(
    taskActivityTotalPages.value,
    Math.max(1, taskActivityPage.value + delta),
  )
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

// Create solution
const solDialogVisible = ref(false)
const solCreating = ref(false)
const solFormRef = ref(null)
const solForm = reactive({ name: '', mode: 'blank', template_id: null })
const solutionImportFile = ref(null)
const solutionImportMode = ref('match')
const solInitialSnapshot = ref('')
const solutionTemplates = ref([])
const solutionTemplatesLoading = ref(false)
const selectedOpportunityBusinessType = computed(() => (
  isProductOrderType(selectedOpp.value?.order_type) ? 'product' : 'project'
))
const canUseDirectSolutionImport = computed(() => authStore.hasPermission('solution.direct_import'))
const solRules = {
  name: [{ required: true, message: '请输入方案名称' }],
  template_id: [{
    validator: (_rule, value, callback) => {
      if (solForm.mode === 'template' && !value) callback(new Error('请选择方案模板'))
      else callback()
    },
    trigger: 'change',
  }],
}

const stageLabels = {
  new: '线索池', following: '在跟线索', confirmed: '确认商机',
  solution_design: '方案渗透', bidding: '挂网投标', bid_won: '中标确认',
  contract_signed: '合同签订', lost: '失败/放弃', paused: '暂停',
}
const stageList = Object.entries(stageLabels).map(([key, label]) => ({ key, label }))
const oppSections = [
  {
    key: 'basic',
    label: '基础信息',
    aliases: ['基础', '客户', '阶段', '联系人', '教室', '订单'],
    fields: [
      { key: 'name', label: '商机名称' },
      { key: 'customer_name', label: '客户名称' },
      { key: 'stage', label: '阶段' },
      { key: 'order_type', label: '订单类型' },
      { key: 'owner_user_id', label: '负责人' },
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

const allOppFields = computed(() => oppSections.flatMap(section => section.fields))
const oppMissingFields = computed(() => {
  return allOppFields.value.filter(field => !isOppFieldFilled(field.key)).slice(0, 6)
})
const oppCompletion = computed(() => {
  const fields = allOppFields.value
  if (!fields.length) return 0
  const filled = fields.filter(field => isOppFieldFilled(field.key)).length
  return Math.round(filled / fields.length * 100)
})
const oppAdvice = computed(() => {
  if (!oppMissingFields.value.length) return '关键资料已较完整'
  return `建议补充：${oppMissingFields.value.map(field => field.label).slice(0, 3).join('、')}`
})
const oppAmountHint = computed(() => {
  const expected = Number(oppForm.expected_amount) || 0
  const ours = Number(oppForm.our_amount) || 0
  if (expected > 0 && ours > expected) return '我方金额高于商机总金额'
  if (expected > 0 && ours > 0) return `我方占比 ${Math.round(ours / expected * 100)}%`
  return '成交预测'
})

function isOppFieldFilled(key) {
  const value = oppForm[key]
  return value !== null && value !== undefined && value !== ''
}

function oppSectionFilledCount(section) {
  return section.fields.filter(field => isOppFieldFilled(field.key)).length
}

function oppSectionMatches(sectionKey) {
  const section = oppSections.find(item => item.key === sectionKey)
  if (!section) return true
  return matchesSearch(oppEditKeyword.value, [
    section.label,
    ...(section.aliases || []),
    ...section.fields.map(field => field.label),
  ])
}

function scrollToOppSection(sectionKey) {
  activeOppSection.value = sectionKey
  oppEditKeyword.value = ''
  requestAnimationFrame(() => {
    document.getElementById(`opp-${sectionKey}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  })
}

function scrollToOppField(field) {
  const section = oppSections.find(item => item.fields.some(f => f.key === field.key))
  if (!section) return
  activeOppSection.value = section.key
  oppEditKeyword.value = ''
  requestAnimationFrame(() => {
    document.querySelector(`[data-opp-field="${field.key}"]`)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  })
}

function formatPrice(v) {
  if (v == null) return '0.00'
  return Number(v).toLocaleString('zh-CN', { minimumFractionDigits: 2 })
}
function formatDate(d) {
  if (!d) return ''
  return d?.substring?.(0, 10) || ''
}
function formatDateTime(d) {
  if (!d) return ''
  return d?.replace?.('T', ' ').substring(0, 16) || d
}
function formatFileSize(size) {
  const value = Number(size) || 0
  if (!value) return '未知大小'
  if (value < 1024) return `${value} B`
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`
  return `${(value / 1024 / 1024).toFixed(1)} MB`
}
function statusLabel(status) {
  const map = { draft: '草稿', current: '当前', submitted: '已提交', archived: '已归档' }
  return map[status] || status || '草稿'
}
function progressStatusText(status) {
  const map = { pending: '未处理', doing: '执行中', done: '已完成' }
  return map[status] || '未处理'
}
function actionLabel(action) {
  const map = {
    create: '创建',
    start: '开始执行',
    complete: '完成',
    complete_reminder: '办结催办',
    reject: '驳回',
    redo: '重做',
    message: '沟通',
    remind: '催办',
    attachment: '附件',
    update: '更新',
    done: '已完成',
    doing: '执行中',
    pending: '未处理',
  }
  return map[action] || action || '记录'
}
function historyRecordTime(record) {
  return record?.time || record?.at || ''
}
function nodeProgressPercent(node) {
  const counts = node?.counts || {}
  const total = Number(counts.pending || 0) + Number(counts.doing || 0) + Number(counts.done || 0)
  if (!total) return 0
  return Math.round(Number(counts.done || 0) / total * 100)
}

function reminderCompletionRecord(reminder) {
  return [...(reminder?.history || [])].reverse().find(record => record.action === 'complete_reminder') || null
}

function reminderCreateRecord(reminder) {
  return [...(reminder?.history || [])].reverse().find(record => record.action === 'remind') || null
}

function reminderCreateMaterial(reminder) {
  return reminderCreateRecord(reminder)?.reminder_material || null
}

function reminderPersonName(reminder, type) {
  if (type === 'created') {
    if (reminder.created_by_name) return reminder.created_by_name
    return isCurrentUser(reminder.created_by) ? currentUserName.value : `用户${reminder.created_by || ''}`
  }
  if (reminder.assigned_to_name) return reminder.assigned_to_name
  return isCurrentUser(reminder.assigned_to) ? currentUserName.value : `用户${reminder.assigned_to || ''}`
}

function findOpportunity(oppOrId = selectedOppId.value) {
  if (oppOrId && typeof oppOrId === 'object') return oppOrId
  const id = Number(oppOrId)
  return opportunities.value.find(opp => Number(opp.id) === id) || null
}

function isOpportunityHistory(oppOrId = selectedOppId.value) {
  return isHistoricalOpportunity(findOpportunity(oppOrId))
}

function opportunityScope(oppOrId = selectedOppId.value) {
  return isOpportunityHistory(oppOrId) ? 'history' : 'presales'
}

function syncOpportunityHistoryState(oppId, completed) {
  const opp = findOpportunity(oppId)
  if (opp) opp.presales_completed = Boolean(completed)
}

async function loadAllOpportunities() {
  // The project board filters locally, so fetch the current CRM-visible snapshot in one request.
  const pageSize = 1000
  const items = []
  let page = 1
  let total = 0
  let syncing = false
  do {
    const res = await api.get('/opportunities', {
      params: { page, page_size: pageSize, scope: projectScope.value, view: 'summary' },
    })
    const pageItems = res.data.items || []
    items.push(...pageItems)
    total = Number(res.data.total) || items.length
    syncing = syncing || Boolean(res.data.syncing)
    page += 1
    if (!pageItems.length) break
  } while (items.length < total)
  return { items, syncing }
}

// A CRM opportunity already carries its single customer, so it is the only project index needed here.
async function loadData({ syncAttempt = 0, force = false } = {}) {
  if (projectSyncTimer) {
    window.clearTimeout(projectSyncTimer)
    projectSyncTimer = null
  }
  const cacheKey = projectCacheKey.value
  const cachedItems = force ? null : readListCache(cacheKey, PROJECT_CACHE_MAX_AGE)
  if (Array.isArray(cachedItems)) {
    opportunities.value = cachedItems
    oppLoading.value = false
  } else {
    oppLoading.value = true
  }
  try {
    const { items: opportunityItems, syncing } = await loadAllOpportunities()
    const sortedItems = opportunityItems.sort((a, b) => {
      if (a.is_pinned && !b.is_pinned) return -1
      if (!a.is_pinned && b.is_pinned) return 1
      return (b.updated_at || '').localeCompare(a.updated_at || '')
    })
    opportunities.value = sortedItems
    writeListCache(cacheKey, sortedItems)
    if (syncing && syncAttempt < PROJECT_SYNC_POLL_DELAYS.length) {
      const delay = PROJECT_SYNC_POLL_DELAYS[syncAttempt]
      projectSyncTimer = window.setTimeout(() => {
        projectSyncTimer = null
        if (projectCacheKey.value === cacheKey) loadData({ syncAttempt: syncAttempt + 1 })
      }, delay)
    }
  } finally {
    oppLoading.value = false
  }
}

async function selectOpp(opp) {
  selectedOppId.value = opp.id
  opportunityDrawerVisible.value = false
  selectedSolId.value = null
  presalesProgress.value = null
  selectedProgressNodeKey.value = 'presales_apply'
  selectedWorkflowTaskId.value = null
  resetTaskCollabInputs()
  historyEditEnabled.value = false
  if (isHistoricalOpportunity(opp)) historyOppsExpanded.value = true

  const summarySolutionId = Number(opp.solution_id || opp.personal_draft_solution_id)
  if (Number.isInteger(summarySolutionId) && summarySolutionId > 0) {
    goSolution({ id: summarySolutionId, opportunity_id: opp.id })
    return
  }

  if (Number(opp.solution_count || 0) <= 0) {
    router.push({
      path: `/opportunity/${opp.id}/solution`,
      query: {
        scope: projectScope.value,
        project_scope: opportunityScope(opp),
      },
    })
    return
  }

  // Older cached summaries may not contain solution_id. Fetch the list once
  // for compatibility, but do not delay navigation for progress or versions.
  solLoading.value = true
  try {
    const solutionRes = await api.get('/solutions', { params: { opportunity_id: opp.id } })
    const solutionRows = (solutionRes.data || []).sort((a, b) => (
      (b.created_at || '').localeCompare(a.created_at || '')
    ))
    solutions.value = solutionRows
    if (solutions.value.length) {
      goSolution(solutions.value[0])
    } else {
      router.push({
        path: `/opportunity/${opp.id}/solution`,
        query: {
          scope: projectScope.value,
          project_scope: opportunityScope(opp),
        },
      })
    }
  } finally { solLoading.value = false }
}

async function handleOpportunityDrawerClosed() {
  opportunityDrawerVisible.value = false
  if (route.path === '/projects' && route.query.oppId) {
    router.replace({
      path: '/projects',
      query: { scope: projectScope.value },
    })
  }
  await loadData({ force: true })
}

function clearNodeInputs() {
  resetTaskCollabInputs()
}

function selectProgressNode(key) {
  selectedProgressNodeKey.value = key
  selectedWorkflowTaskId.value = null
  clearNodeInputs()
  ensureActiveWorkflowTask()
}

function openNodeWorkbench(tab = 'chat') {
  if (!activeProgressNode.value) return
  nodeWorkbenchTab.value = tab
  nodeWorkbenchInitialSnapshot.value = stableSnapshot({ message: nodeMessage.value })
  nodeWorkbenchVisible.value = true
}

function hasUnsavedNodeWorkbench() {
  return stableSnapshot({ message: nodeMessage.value }) !== nodeWorkbenchInitialSnapshot.value
}

async function beforeCloseNodeWorkbench(done) {
  if (hasUnsavedNodeWorkbench() && !(await confirmDiscardChanges({
    message: '当前沟通内容尚未发送，退出后将不会保留。',
  }))) return
  done()
}

async function onNodeAttachmentPicked(files) {
  if (!ensureHistoryEditable()) return
  const file = files?.[0]
  if (!file || !activeProgressNode.value || !activeWorkflowTask.value || !selectedOppId.value) return
  const formData = new FormData()
  formData.append('node_key', activeProgressNode.value.key)
  formData.append('task_id', String(activeWorkflowTask.value.id))
  formData.append('file', file)
  attachmentUploading.value = true
  try {
    await api.post(`/opportunities/${selectedOppId.value}/presales-attachments`, formData)
    ElMessage.success('附件已上传')
    await loadPresalesProgress()
    taskActivityPage.value = 1
    nodeWorkbenchTab.value = 'attachments'
  } finally {
    attachmentUploading.value = false
  }
}

async function loadPresalesProgress(oppId = selectedOppId.value) {
  if (!oppId) {
    presalesProgress.value = null
    progressLoading.value = false
    return
  }
  progressLoading.value = true
  try {
    const res = await api.get(`/opportunities/${oppId}/presales-progress`, {
      params: isOpportunityHistory(oppId) ? { readonly: true } : undefined,
    })
    presalesProgress.value = res.data
    syncOpportunityHistoryState(oppId, res.data?.presales_completed)
    const currentNode = progressNodes.value.find(node => node.key === selectedProgressNodeKey.value)
    const firstIncompleteNode = progressNodes.value.find(node => node.status !== 'done')
    if (!currentNode || (currentNode.status === 'done' && firstIncompleteNode)) {
      selectedProgressNodeKey.value = firstIncompleteNode?.key || progressNodes.value.at(-1)?.key || 'presales_apply'
    } else if (!firstIncompleteNode && progressNodes.value.length) {
      selectedProgressNodeKey.value = progressNodes.value.at(-1).key
    }
    ensureActiveWorkflowTask()
  } finally {
    progressLoading.value = false
  }
}

async function refreshAfterProgressChange() {
  const oppId = selectedOppId.value
  const wasPresales = !isOpportunityHistory(oppId)
  await loadPresalesProgress()
  if (wasPresales && presalesProgress.value?.presales_completed) {
    ElMessage.success('售前流程已完成，商机已归入历史商机')
    historyOppsExpanded.value = true
    await loadData()
    const movedOpp = opportunities.value.find(opp => Number(opp.id) === Number(oppId))
    if (movedOpp) await selectOpp(movedOpp)
  }
}

async function taskAction(task, action) {
  if (!ensureHistoryEditable()) return
  await api.post(`/opportunities/${selectedOppId.value}/presales-tasks/${task.id}/${action}`, { note: '开始执行' })
  await refreshAfterProgressChange()
}

function resetTaskActionDialog() {
  replaceLocalImagePreview(taskEvidencePreviewUrl, null)
  activeActionTask.value = null
  taskActionSubmitting.value = false
  taskActionForm.evidenceText = ''
  taskActionForm.evidenceFile = null
  taskActionForm.returnNote = ''
  taskActionForm.changeNote = ''
  taskActionInitialSnapshot.value = ''
}

function openTaskActionDialog(task, mode) {
  if (!ensureHistoryEditable()) return
  activeActionTask.value = task
  taskActionMode.value = mode
  taskActionInitialSnapshot.value = stableSnapshot(taskActionForm)
  taskActionDialogVisible.value = true
}

function hasUnsavedTaskAction() {
  return stableSnapshot(taskActionForm) !== taskActionInitialSnapshot.value
}

async function requestCloseTaskAction() {
  if (taskActionSubmitting.value) return
  if (hasUnsavedTaskAction() && !(await confirmDiscardChanges())) return
  taskActionDialogVisible.value = false
}

async function beforeCloseTaskAction(done) {
  if (taskActionSubmitting.value) return
  if (hasUnsavedTaskAction() && !(await confirmDiscardChanges())) return
  done()
}

function onTaskEvidencePicked(files) {
  const file = files?.[0] || null
  if (file && !file.type?.startsWith('image/')) {
    ElMessage.info('完成证据图片仅支持图片文件')
    taskActionForm.evidenceFile = null
    replaceLocalImagePreview(taskEvidencePreviewUrl, null)
    return
  }
  taskActionForm.evidenceFile = file
  replaceLocalImagePreview(taskEvidencePreviewUrl, file)
}

async function submitTaskActionDialog() {
  if (!ensureHistoryEditable()) return
  const task = activeActionTask.value
  if (!task) return
  if (taskActionMode.value === 'complete') {
    const evidenceText = taskActionForm.evidenceText.trim()
    if (!evidenceText && !taskActionForm.evidenceFile) {
      ElMessage.info('请填写完成证据文字或上传图片')
      return
    }
  } else {
    if (!taskActionForm.returnNote.trim() || !taskActionForm.changeNote.trim()) {
      ElMessage.info('请填写回退意见和修改意见')
      return
    }
  }

  taskActionSubmitting.value = true
  try {
    if (taskActionMode.value === 'complete' && taskActionForm.evidenceFile) {
      const formData = new FormData()
      formData.append('evidence_text', taskActionForm.evidenceText.trim())
      formData.append('evidence_file', taskActionForm.evidenceFile)
      await api.post(`/opportunities/${selectedOppId.value}/presales-tasks/${task.id}/complete/form`, formData)
    } else {
      const action = taskActionMode.value === 'complete' ? 'complete' : 'reject'
      await api.post(`/opportunities/${selectedOppId.value}/presales-tasks/${task.id}/${action}`, {
        note: taskActionMode.value === 'complete' ? '提交完成证据' : '驳回重做',
        evidence_text: taskActionForm.evidenceText.trim() || null,
        return_note: taskActionForm.returnNote.trim() || null,
        change_note: taskActionForm.changeNote.trim() || null,
      })
    }
    ElMessage.success(taskActionMode.value === 'complete' ? '任务已完成' : '任务已驳回重做')
    taskActionDialogVisible.value = false
    await refreshAfterProgressChange()
  } finally {
    taskActionSubmitting.value = false
  }
}

function openTaskRecord(task) {
  recordTask.value = task
  taskRecordVisible.value = true
}

async function sendNodeMessage() {
  if (!ensureHistoryEditable()) return
  const content = nodeMessage.value.trim()
  if (!activeWorkflowTask.value) {
    ElMessage.info('请先选择一个任务')
    return
  }
  if (!content || !activeProgressNode.value) {
    ElMessage.info('请输入沟通内容')
    return
  }
  await api.post(`/opportunities/${selectedOppId.value}/presales-messages`, {
    node_key: activeProgressNode.value.key,
    task_id: activeWorkflowTask.value.id,
    content,
  })
  nodeMessage.value = ''
  nodeWorkbenchInitialSnapshot.value = stableSnapshot({ message: nodeMessage.value })
  ElMessage.success('沟通已记录')
  taskActivityPage.value = 1
  nodeWorkbenchTab.value = 'chat'
  await loadPresalesProgress()
}

async function loadReminderAssignees() {
  if (!selectedOppId.value) return
  reminderAssigneeLoading.value = true
  try {
    const res = await api.get(`/opportunities/${selectedOppId.value}/presales-assignees`)
    reminderAssignees.value = res.data || []
  } catch {
    reminderAssignees.value = [{
      id: currentUserId.value,
      username: authStore.user?.username,
      name: currentUserName.value,
      label: currentUserName.value,
    }].filter(item => item.id)
  } finally {
    reminderAssigneeLoading.value = false
  }
}

async function openReminderCreateDialog() {
  if (!ensureHistoryEditable()) return
  if (!activeWorkflowTask.value) {
    ElMessage.info('请先选择一个任务')
    return
  }
  await loadReminderAssignees()
  const preferredAssignee = activeWorkflowTask.value.assigned_to || currentUserId.value
  const hasPreferred = reminderAssignees.value.some(item => Number(item.id) === Number(preferredAssignee))
  newReminderAssignedTo.value = hasPreferred ? Number(preferredAssignee) : (reminderAssignees.value[0]?.id || currentUserId.value || null)
  reminderCreateInitialSnapshot.value = reminderCreateSnapshot()
  reminderCreateVisible.value = true
}

function resetReminderCreateDialog() {
  replaceLocalImagePreview(reminderAttachmentPreviewUrl, null)
  reminderCreateSubmitting.value = false
  newReminderTitle.value = ''
  newReminderContent.value = ''
  newReminderDueDate.value = ''
  newReminderAssignedTo.value = null
  newReminderFile.value = null
  reminderCreateInitialSnapshot.value = ''
}

function fileSnapshot(file) {
  if (!file) return null
  return {
    name: file.name || '',
    size: Number(file.size) || 0,
    lastModified: Number(file.lastModified) || 0,
  }
}

function reminderCreateSnapshot() {
  return stableSnapshot({
    assignedTo: newReminderAssignedTo.value,
    title: newReminderTitle.value,
    content: newReminderContent.value,
    dueDate: newReminderDueDate.value,
    file: fileSnapshot(newReminderFile.value),
  })
}

function hasUnsavedReminderCreate() {
  return reminderCreateSnapshot() !== reminderCreateInitialSnapshot.value
}

async function requestCloseReminderCreate() {
  if (reminderCreateSubmitting.value) return
  if (hasUnsavedReminderCreate() && !(await confirmDiscardChanges())) return
  reminderCreateVisible.value = false
}

async function beforeCloseReminderCreate(done) {
  if (reminderCreateSubmitting.value) return
  if (hasUnsavedReminderCreate() && !(await confirmDiscardChanges())) return
  done()
}

function onReminderAttachmentPicked(files) {
  newReminderFile.value = files?.[0] || null
  replaceLocalImagePreview(reminderAttachmentPreviewUrl, newReminderFile.value)
}

async function createNodeReminder() {
  if (!ensureHistoryEditable()) return
  const title = newReminderTitle.value.trim()
  if (!activeWorkflowTask.value) {
    ElMessage.info('请先选择一个任务')
    return
  }
  if (!title || !activeProgressNode.value) {
    ElMessage.info('请输入催办事项')
    return
  }
  if (!newReminderAssignedTo.value) {
    ElMessage.info('请选择催办对象')
    return
  }
  const formData = new FormData()
  formData.append('node_key', activeProgressNode.value.key)
  formData.append('task_id', String(activeWorkflowTask.value.id))
  formData.append('title', title)
  formData.append('content', newReminderContent.value.trim())
  if (newReminderDueDate.value) formData.append('due_date', newReminderDueDate.value)
  formData.append('assigned_to', String(newReminderAssignedTo.value))
  if (newReminderFile.value) formData.append('reminder_file', newReminderFile.value)

  reminderCreateSubmitting.value = true
  try {
    await api.post(`/opportunities/${selectedOppId.value}/presales-reminders/form`, formData)
    ElMessage.success('催办已创建')
    reminderCreateVisible.value = false
    nodeWorkbenchTab.value = 'reminders'
    await loadPresalesProgress()
  } finally {
    reminderCreateSubmitting.value = false
  }
}

function resetReminderCompleteDialog() {
  replaceLocalImagePreview(reminderMaterialPreviewUrl, null)
  activeReminder.value = null
  reminderCompleteSubmitting.value = false
  reminderCompleteForm.text = ''
  reminderCompleteForm.file = null
  reminderCompleteInitialSnapshot.value = ''
}

function openReminderCompleteDialog(reminder) {
  if (!ensureHistoryEditable()) return
  activeReminder.value = reminder
  reminderCompleteInitialSnapshot.value = reminderCompleteSnapshot()
  reminderCompleteVisible.value = true
}

function reminderCompleteSnapshot() {
  return stableSnapshot({
    text: reminderCompleteForm.text,
    file: fileSnapshot(reminderCompleteForm.file),
  })
}

function hasUnsavedReminderComplete() {
  return reminderCompleteSnapshot() !== reminderCompleteInitialSnapshot.value
}

async function requestCloseReminderComplete() {
  if (reminderCompleteSubmitting.value) return
  if (hasUnsavedReminderComplete() && !(await confirmDiscardChanges())) return
  reminderCompleteVisible.value = false
}

async function beforeCloseReminderComplete(done) {
  if (reminderCompleteSubmitting.value) return
  if (hasUnsavedReminderComplete() && !(await confirmDiscardChanges())) return
  done()
}

function onReminderMaterialPicked(files) {
  reminderCompleteForm.file = files?.[0] || null
  replaceLocalImagePreview(reminderMaterialPreviewUrl, reminderCompleteForm.file)
}

async function submitReminderComplete() {
  if (!ensureHistoryEditable()) return
  const reminder = activeReminder.value
  if (!reminder) return
  const text = reminderCompleteForm.text.trim()
  if (!text && !reminderCompleteForm.file) {
    ElMessage.info('请填写办结说明或上传办结材料')
    return
  }

  const formData = new FormData()
  formData.append('completion_text', text)
  if (reminderCompleteForm.file) {
    formData.append('completion_file', reminderCompleteForm.file)
  }
  reminderCompleteSubmitting.value = true
  try {
    await api.post(`/opportunities/${selectedOppId.value}/presales-reminders/${reminder.id}/complete`, formData)
    ElMessage.success('催办已办结')
    reminderCompleteVisible.value = false
    nodeWorkbenchTab.value = 'reminders'
    await loadPresalesProgress()
  } finally {
    reminderCompleteSubmitting.value = false
  }
}

function goSolution(sol) {
  const opp = findOpportunity(sol.opportunity_id)
  router.push({
    path: `/opportunity/${sol.opportunity_id}/solution/${sol.id}`,
    query: {
      scope: projectScope.value,
      project_scope: opportunityScope(opp || sol.opportunity_id),
    },
  })
}

// Create opportunity
function ownerDepartmentText(owner) {
  return (owner?.departments || [])
    .map(department => String(department?.departmentPathText || department?.name || '').trim())
    .filter(Boolean)
    .join('、')
}

async function loadOpportunityOwners() {
  if (ownerDirectoryLoaded.value || ownerDirectoryLoading.value) return
  ownerDirectoryLoading.value = true
  ownerDirectoryError.value = ''
  try {
    const response = await api.get('/opportunities/owner-directory')
    ownerOptions.value = (response.data?.items || []).filter(owner => owner?.user_id)
    ownerDirectoryLoaded.value = true
  } catch {
    ownerDirectoryError.value = '负责人列表加载失败，请重试'
  } finally {
    ownerDirectoryLoading.value = false
  }
}

function assignOppForm(values = {}) {
  Object.assign(oppForm, {
    name: '', customer_name: '', stage: 'following', oppId: null,
    owner_user_id: currentAuthUserId.value,
    order_type: '', expected_amount: null, our_amount: null, success_rate: null,
    expected_close_date: null, project_start_date: null, project_end_date: null,
    key_contact: '',
    requirement_description: '', project_overview: '', our_products: '',
    competitor_info: '', dealer_info: '',
    ...values,
  })
}

function openCreateOpp() {
  assignOppForm()
  oppEditKeyword.value = ''
  activeOppSection.value = 'basic'
  oppInitialSnapshot.value = stableSnapshot(oppForm)
  oppDialogVisible.value = true
  loadOpportunityOwners()
}

async function openEditOpp(opportunity) {
  if (!opportunity?.id || opportunity.is_local !== true) return
  assignOppForm({
    name: opportunity.name || '',
    customer_name: opportunity.customer_name || '',
    stage: opportunity.stage || 'following',
    order_type: opportunity.order_type || '',
    oppId: opportunity.id,
  })
  oppEditKeyword.value = ''
  activeOppSection.value = 'basic'
  oppInitialSnapshot.value = stableSnapshot(oppForm)
  oppDialogVisible.value = true
  oppDetailLoading.value = true
  loadOpportunityOwners()
  try {
    const response = await api.get(`/opportunities/${opportunity.id}`)
    const detail = response.data || {}
    assignOppForm({
      name: detail.name || '',
      customer_name: detail.customer_name || '',
      stage: detail.stage || 'following',
      order_type: detail.order_type || '',
      owner_user_id: detail.owner_user_id || '',
      expected_amount: detail.expected_amount ?? null,
      our_amount: detail.our_amount ?? null,
      success_rate: detail.success_rate ?? null,
      expected_close_date: detail.expected_close_date || null,
      project_start_date: detail.project_start_date || null,
      project_end_date: detail.project_end_date || null,
      key_contact: detail.key_contact || '',
      requirement_description: detail.requirement_description || '',
      project_overview: detail.project_overview || '',
      our_products: detail.our_products || '',
      competitor_info: detail.competitor_info || '',
      dealer_info: detail.dealer_info || '',
      oppId: opportunity.id,
    })
    oppInitialSnapshot.value = stableSnapshot(oppForm)
  } catch {
    oppDialogVisible.value = false
  } finally {
    oppDetailLoading.value = false
  }
}

function hasUnsavedOpp() {
  return stableSnapshot(oppForm) !== oppInitialSnapshot.value
}

async function requestCloseOppDialog() {
  if (oppCreating.value) return
  if (hasUnsavedOpp() && !(await confirmDiscardChanges())) return
  oppDialogVisible.value = false
}

async function beforeCloseOppDialog(done) {
  if (oppCreating.value) return
  if (hasUnsavedOpp() && !(await confirmDiscardChanges())) return
  done()
}

// ===== Opportunity pin =====
async function toggleOppPin(opp) {
  if (!ensureHistoryEditable()) return
  // 乐观更新：先本地切换状态和排序
  opp.is_pinned = !opp.is_pinned
  opportunities.value = [...opportunities.value].sort((a, b) => {
    if (a.is_pinned && !b.is_pinned) return -1
    if (!a.is_pinned && b.is_pinned) return 1
    return (b.updated_at || '').localeCompare(a.updated_at || '')
  })
  try {
    await api.put(`/opportunities/${opp.id}`, { is_pinned: opp.is_pinned })
  } catch {
    // 失败时回滚
    opp.is_pinned = !opp.is_pinned
    opportunities.value = [...opportunities.value].sort((a, b) => {
      if (a.is_pinned && !b.is_pinned) return -1
      if (!a.is_pinned && b.is_pinned) return 1
      return (b.updated_at || '').localeCompare(a.updated_at || '')
    })
  }
}

function viewOpp(opp) {
  router.push({
    path: `/opportunity/${opp.id}`,
    query: {
      scope: projectScope.value,
      project_scope: opportunityScope(opp),
      oppId: opp.id,
    },
  })
}

function cleanOppForm(data) {
  const c = {}
  for (const [k, v] of Object.entries(data)) {
    if (k === 'oppId' || k === 'stageList') continue
    if (v === '' || v === undefined) c[k] = null
    else if (v instanceof Date) c[k] = v.toISOString().substring(0, 10)
    else c[k] = v
  }
  return c
}

async function doCreateOpp() {
  const valid = await oppFormRef.value?.validate().catch(() => false)
  if (!valid) return
  oppCreating.value = true
  try {
    const payload = cleanOppForm(oppForm)
    let savedOpportunityId = oppForm.oppId
    let crmSyncWarning = ''
    if (oppForm.oppId) {
      const response = await api.put(`/opportunities/${oppForm.oppId}`, payload)
      crmSyncWarning = response.data?.crm_sync_warning || ''
    } else {
      const res = await api.post('/opportunities', payload)
      savedOpportunityId = res.data?.id
      crmSyncWarning = res.data?.crm_sync_warning || ''
    }
    if (crmSyncWarning) ElMessage.warning(`项目已保存，但 ${crmSyncWarning}`)
    else ElMessage.success(oppForm.oppId ? '商机已更新' : '商机已创建')
    oppDialogVisible.value = false
    await loadData()
    const savedOpportunity = opportunities.value.find(item => Number(item.id) === Number(savedOpportunityId))
    if (savedOpportunity) await selectOpp(savedOpportunity)
  } finally { oppCreating.value = false }
}

async function delOpp(opp) {
  if (!opp?.id) return
  try {
    await ElMessageBox.confirm(
      `确定删除项目“${opp.name || '未命名项目'}”吗？删除后项目及其方案将不再显示。`,
      '删除项目',
      { confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning' },
    )
  } catch {
    return
  }
  try {
    await api.delete(`/opportunities/${opp.id}`)
    ElMessage.success('商机已删除')
    // 从本地列表移除
    opportunities.value = opportunities.value.filter(o => Number(o.id) !== Number(opp.id))
    writeListCache(projectCacheKey.value, opportunities.value)
    if (Number(selectedOppId.value) === Number(opp.id)) {
      selectedOppId.value = null
      selectedSolId.value = null
      solutions.value = []
      presalesProgress.value = null
      if (route.path === '/projects') {
        router.replace({ query: { scope: projectScope.value } })
      }
    }
  } catch {}
}

// Create solution
async function loadSolutionTemplates() {
  solutionTemplatesLoading.value = true
  try {
    const [company, personal] = await Promise.all([
      api.get('/solution-templates', { params: { scope: 'company', business_type: selectedOpportunityBusinessType.value } }),
      api.get('/solution-templates', { params: { scope: 'personal', business_type: selectedOpportunityBusinessType.value } }),
    ])
    solutionTemplates.value = [
      ...(company.data || []),
      ...(personal.data || []),
    ]
  } finally {
    solutionTemplatesLoading.value = false
  }
}

function handleSolutionCreateModeChange(mode) {
  solForm.template_id = null
  if (mode !== 'excel') solutionImportFile.value = null
  solFormRef.value?.clearValidate('template_id')
  if (mode === 'template' && !solutionTemplates.value.length) loadSolutionTemplates()
}

function handleSolutionImportModeChange(mode) {
  solutionImportMode.value = mode === 'direct' && canUseDirectSolutionImport.value ? 'direct' : 'match'
}

async function openCreateSol() {
  if (!ensureHistoryEditable()) {
    return
  }
  Object.assign(solForm, { name: '', mode: 'blank', template_id: null })
  solutionImportFile.value = null
  solutionImportMode.value = 'match'
  solutionTemplates.value = []
  solInitialSnapshot.value = solutionCreateSnapshot()
  solDialogVisible.value = true
  await loadSolutionTemplates()
}

function solutionCreateSnapshot() {
  return stableSnapshot({
    ...solForm,
    importMode: solutionImportMode.value,
    importFile: fileSnapshot(solutionImportFile.value),
  })
}

function hasUnsavedSol() {
  return solutionCreateSnapshot() !== solInitialSnapshot.value
}

async function requestCloseSolDialog() {
  if (solCreating.value) return
  if (hasUnsavedSol() && !(await confirmDiscardChanges())) return
  solDialogVisible.value = false
}

async function beforeCloseSolDialog(done) {
  if (solCreating.value) return
  if (hasUnsavedSol() && !(await confirmDiscardChanges())) return
  done()
}

async function doCreateSol() {
  if (solCreating.value) return
  solCreating.value = true
  try {
    if (!ensureHistoryEditable()) {
      return
    }
    const valid = await solFormRef.value?.validate().catch(() => false)
    if (!valid) return
    if (solForm.mode === 'excel' && !solutionImportFile.value) {
      ElMessage.warning('请选择要导入的 Excel 文件')
      return
    }
    let res
    let importSummary = ''
    if (solForm.mode === 'template') {
      res = await api.post(`/solution-templates/${solForm.template_id}/instantiate`, {
        opportunity_id: selectedOppId.value,
        name: solForm.name,
      })
    } else {
      res = await api.post('/solutions', { opportunity_id: selectedOppId.value, name: solForm.name })
      if (solForm.mode === 'excel') {
        const formData = new FormData()
        formData.append('file', solutionImportFile.value)
        formData.append('import_mode', solutionImportMode.value)
        const imported = await api.post(`/solutions/${encodeURIComponent(res.data.id)}/import`, formData)
        if (window.matchMedia('(min-width: 768px)').matches) importSummary = solutionImportSummary(imported.data)
      }
    }
    ElMessage.success(solForm.mode === 'template' ? '已从方案模板创建方案' : solForm.mode === 'excel' ? `方案已创建并导入 Excel${importSummary ? `，${importSummary}` : ''}` : '方案已创建')
    solDialogVisible.value = false
    goSolution(res.data)
  } finally { solCreating.value = false }
}

function importTemplateFilename(response, fallback) {
  const disposition = response.headers.get('Content-Disposition') || ''
  const encoded = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1]
  if (encoded) {
    try { return decodeURIComponent(encoded) } catch { /* use fallback */ }
  }
  return disposition.match(/filename="?([^";]+)"?/i)?.[1] || fallback
}

async function downloadSolutionImportTemplate() {
  try {
    const response = await apiFetchRaw(
      `/api/maijie-mall/solutions/import-template?business_type=${encodeURIComponent(selectedOpportunityBusinessType.value)}&import_mode=${encodeURIComponent(solutionImportMode.value)}`,
      { method: 'GET' },
      null,
      { timeoutMs: 60000 },
    )
    const blob = await response.blob()
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = importTemplateFilename(response, `迈杰商城-${selectedOpportunityBusinessType.value === 'product' ? '产品销售' : '项目销售'}方案模板.xlsx`)
    document.body.appendChild(link)
    link.click()
    link.remove()
    URL.revokeObjectURL(url)
    ElMessage.success('Excel 模板已下载')
  } catch (error) {
    ElMessage.error(error?.message || '模板下载失败')
  }
}

async function resetAndLoadFromRoute() {
  if (projectSyncTimer) {
    window.clearTimeout(projectSyncTimer)
    projectSyncTimer = null
  }
  selectedOppId.value = null
  selectedSolId.value = null
  opportunities.value = []
  solutions.value = []
  presalesProgress.value = null
  nodeWorkbenchVisible.value = false
  selectedProgressNodeKey.value = 'presales_apply'
  selectedWorkflowTaskId.value = null
  resetTaskCollabInputs()
  if (isStatisticsView.value) return
  await loadData()
  const q = route.query
  if (q.oppId) {
    const opp = opportunities.value.find(o => Number(o.id) === Number(q.oppId))
    if (opp) {
      await selectOpp(opp)
    }
  } else if (q.customer) {
    const legacyOpportunity = opportunities.value.find(opp => opp.customer_name === String(q.customer))
    if (legacyOpportunity) await selectOpp(legacyOpportunity)
  }
}

onMounted(resetAndLoadFromRoute)

let solutionDetailPrefetched = false

function prefetchSolutionDetail() {
  if (solutionDetailPrefetched) return
  solutionDetailPrefetched = true
  import('./SolutionDetail.vue').catch(() => {
    solutionDetailPrefetched = false
  })
}

onBeforeUnmount(() => {
  if (projectSyncTimer) window.clearTimeout(projectSyncTimer)
  replaceLocalImagePreview(reminderAttachmentPreviewUrl, null)
  replaceLocalImagePreview(taskEvidencePreviewUrl, null)
  replaceLocalImagePreview(reminderMaterialPreviewUrl, null)
})

watch(projectView, (scope, previousScope) => {
  if (scope !== previousScope) resetAndLoadFromRoute()
})

watch(taskActivityKeyword, () => {
  taskActivityPage.value = 1
})

watch(taskActivityTotalPages, (pages) => {
  if (taskActivityPage.value > pages) taskActivityPage.value = pages
})
</script>

<style scoped>
/* ========== Design Tokens ========== */
.my-solutions {
  width: 100%;
  min-height: calc(100vh - 40px);
  display: flex;
  flex-direction: column;
  gap: 12px;
  --accent: #2563eb;
  --accent-dark: #1d4ed8;
  --accent-soft: #f8fafc;
  --accent-border: #475569;
  --border-color: #e2e8f0;
  --text-main: #111827;
  --text-sub: #64748b;
  --danger: #e11d48;
  --shadow: 0 14px 34px rgba(19, 84, 122, 0.07);
  --shadow-hover: 0 18px 42px rgba(19, 84, 122, 0.11);
  --transition: 0.2s cubic-bezier(0.4, 0, 0.2, 1);
}

.workbench-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding: 16px 18px;
  border: 1px solid var(--accent-border);
  border-radius: 8px;
  background:
    #f8fafc;
  box-shadow: var(--shadow);
}

.workbench-title {
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 12px;
}

.workbench-icon {
  width: 42px;
  height: 42px;
  border-radius: 8px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--accent);
  background: var(--accent-soft);
  border: 1px solid var(--accent-border);
  flex-shrink: 0;
}

.workbench-title h1 {
  margin: 0;
  color: var(--text-main);
  font-size: 24px;
  font-weight: 900;
  line-height: 1.18;
}

.workbench-title p {
  margin: 5px 0 0;
  color: var(--text-sub);
  font-size: 13px;
  max-width: 420px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.workbench-metrics {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.metric {
  min-width: 76px;
  padding: 8px 12px;
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.78);
  border: 1px solid var(--accent-border);
}

.metric span {
  display: block;
  color: var(--text-sub);
  font-size: 12px;
  font-weight: 700;
}

.metric strong {
  display: block;
  margin-top: 2px;
  color: var(--accent);
  font-size: 18px;
  font-weight: 900;
  line-height: 1.1;
}

.history-lock-tools {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 5px 4px 10px;
  border: 1px solid #e2e8f0;
  border-radius: 999px;
  color: var(--text-sub);
  background: rgba(255, 255, 255, 0.78);
  font-size: 12px;
  font-weight: 800;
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

/* ========== Tree Panel ========== */
.tree-panel {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: minmax(220px, 0.75fr) minmax(260px, 0.9fr) minmax(380px, 1.7fr);
  gap: 12px;
}

.tree-panel-scroll {
  flex: 1;
  min-width: 0;
  min-height: 0;
  overflow-x: hidden;
  overflow-y: hidden;
}

.opportunity-col {
  grid-column: 1;
  grid-row: 1;
}

.solution-col {
  grid-column: 2;
  grid-row: 1;
}

.progress-col {
  grid-column: 3;
  grid-row: 1;
}

.tree-col {
  min-width: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid var(--accent-border);
  border-radius: 8px;
  background: #fff;
  box-shadow: var(--shadow);
}
.tree-col:last-child {
  border-right: 1px solid var(--accent-border);
}

/* ========== Column Header ========== */
.col-header {
  min-height: 66px;
  padding: 12px 13px;
  border-bottom: 1px solid var(--accent-border);
  display: flex;
  justify-content: space-between;
  align-items: center;
  background: #f8fafc;
  flex-shrink: 0;
}
.col-header-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 900;
  font-size: 15px;
  color: var(--text-main);
  min-width: 0;
}

.col-header-title > div {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.col-header-title small {
  max-width: 180px;
  overflow: hidden;
  color: var(--text-sub);
  font-size: 12px;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.col-header-title .el-icon {
  color: var(--accent);
}
.col-add-btn {
  border-radius: 7px;
  font-weight: 800;
  padding: 6px 12px;
  background: var(--accent);
  border-color: var(--accent);
  transition: all var(--transition);
}
.col-add-btn:hover {
  transform: translateY(-1px);
  background: var(--accent-dark);
  border-color: var(--accent-dark);
  box-shadow: 0 8px 18px rgba(19, 84, 122, 0.18);
}

/* ========== Column List ========== */
.col-list {
  flex: 1;
  overflow-y: auto;
  padding: 10px;
  background: #f8fafc;
  -ms-overflow-style: none;
  scrollbar-width: none;
}

/* ========== List Items ========== */
.list-item {
  min-height: 72px;
  padding: 12px 11px;
  border-radius: 8px;
  cursor: pointer;
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 8px;
  transition: all var(--transition);
  border: 1px solid #eef2f7;
  position: relative;
  background: #fff;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.02);
}
.list-item:hover {
  border-color: #dbeafe;
  box-shadow: var(--shadow-hover);
  transform: translateY(-1px);
}
.list-item.active {
  background: #f8fafc;
  border-color: #dbeafe;
  box-shadow: 0 10px 22px rgba(19, 84, 122, 0.12);
}
.list-item.pinned {
  border-color: rgba(128, 208, 199, 0.64);
  background:
    #f8fafc;
  box-shadow: 0 10px 22px rgba(19, 84, 122, 0.07);
}

.list-item.pinned::after {
  content: '';
  position: absolute;
  top: 10px;
  right: 10px;
  width: 8px;
  height: 8px;
  border: 2px solid #fff;
  border-radius: 999px;
  background: #dbeafe;
  box-shadow: 0 0 0 3px rgba(128, 208, 199, 0.2);
  pointer-events: none;
}
.list-item.active.pinned {
  border-color: #dbeafe;
  background:
    #f8fafc;
  box-shadow: 0 13px 30px rgba(19, 84, 122, 0.12);
}

.history-opp-group {
  margin-top: 10px;
  padding-top: 8px;
  border-top: 1px dashed #dbe7ef;
}

.history-opp-toggle {
  width: 100%;
  min-height: 38px;
  padding: 0 10px;
  border: 1px solid #dbe7ef;
  border-radius: 8px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  color: #334155;
  background: #f8fafc;
  cursor: pointer;
  transition: all var(--transition);
}

.history-opp-toggle:hover {
  border-color: #dbeafe;
  background: #f8fafc;
}

.history-opp-toggle span {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-size: 13px;
  font-weight: 900;
}

.history-opp-toggle b {
  min-width: 24px;
  height: 22px;
  padding: 0 7px;
  border-radius: 999px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--accent);
  background: #fff;
  font-size: 12px;
  font-weight: 900;
}

.history-opp-arrow {
  transition: transform var(--transition);
}

.history-opp-toggle.expanded .history-opp-arrow {
  transform: rotate(90deg);
}

.history-opp-list {
  display: grid;
  gap: 8px;
  padding-top: 8px;
}

.history-opp-item {
  margin-bottom: 0;
  border-color: #dbe7ef;
  background:
    #f8fafc;
}

.history-opp-item.active {
  border-color: #dbeafe;
  background: #f8fafc;
}

.history-opp-tag {
  flex-shrink: 0;
  padding: 2px 6px;
  border-radius: 999px;
  color: #64748b;
  background: #eef2f7;
  font-size: 11px;
  font-weight: 900;
}

.item-main {
  flex: 1;
  min-width: 0;
}
.item-name-row {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 5px;
  min-width: 0;
}
.item-name {
  font-size: 14px;
  font-weight: 800;
  color: var(--text-main);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.opportunity-customer {
  display: flex;
  align-items: flex-start;
  gap: 5px;
  margin: -1px 0 7px;
  color: #64748b;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.45;
}
.opportunity-customer b {
  flex: 0 0 auto;
  padding: 0 4px;
  border-radius: 4px;
  color: #0e7490;
  background: #ecfeff;
  font-size: 11px;
  font-weight: 700;
}
.opportunity-customer span {
  min-width: 0;
  overflow-wrap: anywhere;
}
.item-count {
  font-size: 12px;
  color: var(--text-sub);
  margin-top: 2px;
}
.item-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  font-size: 12px;
  color: var(--text-sub);
}
.item-time {
  color: #94a3b8;
}
.item-price {
  color: var(--danger);
  font-weight: 800;
  font-family: 'SF Mono', 'Cascadia Code', 'Consolas', monospace;
}

.stage-pill {
  max-width: 92px;
  padding: 2px 7px;
  overflow: hidden;
  border-radius: 999px;
  color: var(--accent);
  background: var(--accent-soft);
  border: 1px solid var(--accent-border);
  font-size: 12px;
  font-weight: 800;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* Actions */
.item-actions {
  display: flex;
  gap: 2px;
  flex-shrink: 0;
  opacity: 0;
  transform: translateX(4px);
  transition: all var(--transition);
}

.item-actions :deep(.el-button) {
  border-radius: 7px;
}

.item-actions :deep(.pin-action) {
  width: 30px;
  height: 30px;
  padding: 0;
  border: 1px solid transparent;
  color: #94a3b8;
  background: transparent;
  transition: all var(--transition);
}

.item-actions :deep(.pin-action:hover) {
  color: var(--accent);
  border-color: #dbeafe;
  background: rgba(237, 248, 247, 0.86);
}

.item-actions :deep(.pin-action.pinned) {
  color: var(--accent);
  border-color: transparent;
  background: rgba(237, 248, 247, 0.76);
  box-shadow: none;
}

.list-item:hover .item-actions {
  opacity: 1;
  transform: translateX(0);
}

.list-item.pinned .item-actions {
  opacity: 1;
  transform: translateX(0);
}

/* ========== Solution Card (Column 3) ========== */
.sol-card-inner {
  display: flex;
  align-items: center;
  gap: 12px;
  flex: 1;
  min-width: 0;
}

.solution-col .list-item {
  min-height: 84px;
  padding: 13px;
}

.solution-col .item-name {
  font-size: 15px;
  font-weight: 900;
}

.opportunity-col .list-item.active,
.solution-col .list-item.active {
  border-left: 3px solid var(--accent);
}

/* ========== Presales Progress ========== */
.progress-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-height: 0;
}

.progress-strip {
  position: relative;
  display: flex;
  gap: 8px;
  flex: 0 0 auto;
  min-height: 86px;
  padding: 8px 4px 14px;
  overflow-x: auto;
  overflow-y: hidden;
}

.progress-strip::before {
  content: '';
  position: absolute;
  left: 28px;
  right: 28px;
  top: 24px;
  height: 2px;
  background: #475569;
}

.progress-step {
  position: relative;
  z-index: 1;
  width: 116px;
  min-height: 64px;
  flex: 0 0 116px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 7px;
  padding: 0;
  border: 0;
  color: #64748b;
  background: transparent;
  cursor: pointer;
}

.step-dot {
  width: 34px;
  height: 34px;
  flex: 0 0 34px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 2px solid #475569;
  border-radius: 999px;
  color: var(--accent);
  background: #fff;
  font-size: 13px;
  font-weight: 900;
  transition: all var(--transition);
}

.progress-step.done .step-dot {
  border-color: #22c55e;
  color: #fff;
  background: #22c55e;
}

.progress-step.doing .step-dot,
.progress-step.active .step-dot {
  border-color: var(--accent);
  box-shadow: 0 0 0 4px rgba(19, 84, 122, 0.12);
}

.step-copy {
  display: grid;
  gap: 3px;
  width: 100%;
  min-height: 31px;
  text-align: center;
}

.step-copy strong,
.node-summary span,
.node-section-head span,
.lane-head span {
  color: var(--text-main);
  font-size: 13px;
  font-weight: 900;
}

.step-copy em {
  overflow: hidden;
  color: var(--text-sub);
  font-size: 11px;
  font-style: normal;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.node-workspace {
  display: grid;
  align-content: start;
  gap: 10px;
  flex: 1 0 auto;
  min-width: 0;
}

.node-summary,
.node-section {
  padding: 12px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
}

.node-summary {
  display: grid;
  gap: 10px;
}

.node-summary > div,
.node-section-head,
.lane-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.node-summary strong {
  color: var(--accent);
  font-size: 12px;
  font-weight: 900;
}

.node-section {
  display: grid;
  gap: 10px;
}

.node-collab-section {
  background: #f8fafc;
}

.collab-metric-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.collab-metric {
  min-width: 0;
  min-height: 74px;
  padding: 10px;
  display: flex;
  align-items: center;
  gap: 9px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  color: var(--text-main);
  text-align: left;
  background: #fff;
  cursor: pointer;
  transition: all var(--transition);
}

.collab-metric:hover {
  border-color: #dbeafe;
  box-shadow: 0 8px 20px rgba(19, 84, 122, 0.1);
  transform: translateY(-1px);
}

.collab-metric-icon {
  width: 34px;
  height: 34px;
  flex: 0 0 34px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 8px;
  color: var(--accent);
  background: var(--accent-soft);
}

.collab-metric.warning .collab-metric-icon {
  color: #b45309;
  background: #fff7ed;
}

.collab-metric span:last-child {
  min-width: 0;
  display: grid;
  gap: 4px;
}

.collab-metric strong {
  overflow: hidden;
  font-size: 13px;
  font-weight: 900;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.collab-metric small {
  color: var(--text-sub);
  font-size: 11px;
  font-weight: 800;
}

.node-recent {
  display: grid;
  gap: 7px;
  padding: 9px;
  border: 1px dashed #dbe7ef;
  border-radius: 8px;
  background: rgba(248, 250, 252, 0.8);
}

.node-recent-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.node-recent-head span {
  color: var(--text-main);
  font-size: 12px;
  font-weight: 900;
}

.node-activity {
  min-width: 0;
  display: grid;
  grid-template-columns: 38px minmax(0, 1fr) auto;
  gap: 8px;
  align-items: center;
  padding: 7px 8px;
  border-radius: 7px;
  background: #fff;
  cursor: pointer;
}

.node-activity b {
  color: var(--accent);
  font-size: 11px;
  font-weight: 900;
}

.node-activity span {
  overflow: hidden;
  color: #334155;
  font-size: 12px;
  font-weight: 800;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.node-activity em {
  color: #94a3b8;
  font-size: 11px;
  font-style: normal;
  font-weight: 800;
}

.node-section-head small,
.lane-head b {
  color: var(--text-sub);
  font-size: 12px;
  font-weight: 900;
}

.message-list,
.reminder-list {
  display: grid;
  gap: 8px;
  max-height: 150px;
  overflow-y: auto;
}

.message-item,
.reminder-item,
.workflow-task {
  padding: 9px;
  border: 1px solid #eef2f7;
  border-radius: 8px;
  background: #f8fafc;
}

.message-item p,
.reminder-item p,
.workflow-task p {
  margin: 0;
  color: #334155;
  font-size: 12px;
  font-weight: 700;
  line-height: 1.55;
}

.message-item span,
.reminder-item span,
.workflow-task-main span,
.task-history span {
  color: #94a3b8;
  font-size: 11px;
  font-weight: 700;
}

.reminder-item {
  display: flex;
  justify-content: space-between;
  gap: 10px;
}

.reminder-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
}

.reminder-title-row strong {
  min-width: 0;
  margin-bottom: 0;
}

.reminder-side {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 8px;
  flex-shrink: 0;
}

.reminder-side :deep(.el-button) {
  margin-left: 0;
  border-radius: 7px;
  font-weight: 900;
}

.reminder-completion {
  display: grid;
  gap: 4px;
  margin-top: 8px;
  padding: 8px;
  border: 1px dashed var(--accent-border);
  border-radius: 8px;
  background: #f8fafc;
}

.reminder-completion span,
.reminder-completion a {
  color: #475569;
  font-size: 12px;
  font-weight: 800;
  line-height: 1.45;
}

.reminder-completion a {
  color: var(--accent);
  text-decoration: none;
}

.reminder-completion a.is-image {
  display: flex;
  align-items: center;
  gap: 8px;
}

.reminder-material-image {
  width: 64px;
  height: 46px;
  flex: 0 0 64px;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  cursor: zoom-in;
}

.reminder-item strong,
.workflow-task strong {
  display: block;
  margin-bottom: 4px;
  color: var(--text-main);
  font-size: 13px;
  font-weight: 900;
  line-height: 1.35;
}

.message-compose,
.task-compose {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 8px;
  align-items: stretch;
}

.reminder-compose {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 132px auto;
  gap: 8px;
}

.message-compose :deep(.el-button),
.task-compose :deep(.el-button),
.reminder-compose :deep(.el-button) {
  border-radius: 8px;
  font-weight: 900;
}

.task-board {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.task-list-section {
  background: #f8fafc;
}

.task-list-section .node-section-head {
  align-items: center;
}

.task-list-section .node-section-head :deep(.el-button) {
  margin-left: auto;
  border-radius: 7px;
  font-weight: 800;
}

.task-status-summary {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  align-self: start;
  gap: 8px;
}

.task-status-entry {
  min-width: 0;
  height: 48px;
  min-height: 48px;
  padding: 8px 10px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  color: #334155;
  background: #fff;
  cursor: pointer;
  font: inherit;
  transition: border-color var(--transition), background-color var(--transition), transform var(--transition);
}

.task-status-entry:hover {
  border-color: #bfdbfe;
  background: #f8fbff;
  transform: translateY(-1px);
}

.task-status-entry:active {
  transform: translateY(0);
}

.task-status-entry:focus-visible {
  outline: 2px solid #2563eb;
  outline-offset: 2px;
}

.task-status-entry span {
  overflow: hidden;
  font-size: 13px;
  font-weight: 800;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.task-status-entry b {
  min-width: 24px;
  height: 24px;
  padding: 0 7px;
  border-radius: 999px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: #475569;
  background: #eef2f7;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.task-status-entry.is-doing b {
  color: #1d4ed8;
  background: #dbeafe;
}

.task-status-entry.is-done b {
  color: #4d7c0f;
  background: #ecfccb;
}

.task-lane {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 8px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fbfdff;
}

.workflow-task {
  display: grid;
  gap: 8px;
  background: #fff;
  cursor: pointer;
  transition: border-color var(--transition), box-shadow var(--transition), transform var(--transition);
}

.workflow-task:hover {
  border-color: #dbeafe;
  box-shadow: 0 8px 18px rgba(19, 84, 122, 0.08);
  transform: translateY(-1px);
}

.workflow-task.active {
  border-color: #dbeafe;
  background: #f8fafc;
  box-shadow: 0 10px 22px rgba(19, 84, 122, 0.12);
}

.workflow-task-stats {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 7px;
}

.workflow-task-stats span {
  min-height: 22px;
  padding: 0 7px;
  border-radius: 999px;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: #64748b;
  background: #f1f5f9;
  font-size: 11px;
  font-weight: 900;
}

.workflow-task-stats .el-icon {
  color: var(--accent);
}

.task-collab-section,
.task-reminder-section {
  background: #fff;
}

.task-collab-summary {
  width: 100%;
  min-height: 72px;
  display: grid;
  grid-template-columns: 38px minmax(0, 1fr) auto 18px;
  align-items: center;
  gap: 11px;
  padding: 11px 12px;
  color: var(--text-main);
  text-align: left;
  border: 1px solid #dbe3ee;
  border-radius: 8px;
  background: #f8fafc;
  cursor: pointer;
  transition: border-color .2s ease, box-shadow .2s ease, transform .2s ease;
}

.task-collab-summary:hover {
  border-color: #93b4e8;
  box-shadow: 0 8px 20px rgba(37, 99, 235, .08);
  transform: translateY(-1px);
}

.task-collab-summary:focus-visible {
  outline: 2px solid #2563eb;
  outline-offset: 2px;
}

.task-collab-summary-icon {
  width: 38px;
  height: 38px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: #2563eb;
  border-radius: 7px;
  background: #eff6ff;
}

.task-collab-summary.reminder .task-collab-summary-icon {
  color: #a16207;
  background: #fefce8;
}

.task-collab-summary-copy {
  min-width: 0;
  display: grid;
  gap: 4px;
}

.task-collab-summary-copy strong,
.task-collab-summary-copy small {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.task-collab-summary-copy strong {
  font-size: 13px;
  font-weight: 900;
}

.task-collab-summary-copy small {
  color: var(--text-sub);
  font-size: 11px;
  font-weight: 700;
}

.task-collab-summary-counts {
  display: grid;
  grid-template-columns: auto auto auto auto;
  align-items: baseline;
  gap: 5px;
  color: var(--text-sub);
  white-space: nowrap;
}

.task-collab-summary-counts b {
  color: #172033;
  font-size: 16px;
  font-variant-numeric: tabular-nums;
}

.task-collab-summary-counts small {
  font-size: 10px;
  font-weight: 800;
}

.task-collab-summary-arrow {
  color: #94a3b8;
  transition: transform .2s ease;
}

.task-collab-summary:hover .task-collab-summary-arrow {
  transform: translateX(2px);
}

.task-collab-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 10px;
  align-items: stretch;
}

.task-chat-card,
.task-attachment-panel {
  min-width: 0;
  display: grid;
  gap: 10px;
  padding: 10px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #f8fafc;
}

.task-collab-toolbar {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto auto;
  gap: 8px;
  align-items: center;
}

.task-page-tools {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  white-space: nowrap;
}

.task-page-tools span {
  color: var(--text-sub);
  font-size: 12px;
  font-weight: 900;
}

.task-page-tools :deep(.el-button) {
  margin-left: 0;
  border-radius: 7px;
  font-weight: 900;
}

.task-activity-feed {
  display: grid;
  gap: 8px;
  min-height: 120px;
  max-height: 240px;
  overflow-y: auto;
  padding-right: 2px;
}

.task-activity-item {
  display: grid;
  grid-template-columns: 32px minmax(0, 1fr);
  gap: 9px;
  padding: 9px;
  border: 1px solid #eef2f7;
  border-radius: 8px;
  background: #fff;
}

.task-activity-icon {
  width: 32px;
  height: 32px;
  border-radius: 8px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--accent);
  background: var(--accent-soft);
}

.task-activity-item.attachment .task-activity-icon {
  color: #b45309;
  background: #fff7ed;
}

.task-activity-item strong {
  display: block;
  color: var(--text-main);
  font-size: 12px;
  font-weight: 900;
}

.task-activity-item p {
  margin: 4px 0;
  color: #334155;
  font-size: 12px;
  font-weight: 700;
  line-height: 1.55;
  word-break: break-word;
}

.task-activity-item a {
  color: var(--accent);
  font-weight: 900;
  text-decoration: none;
}

.task-activity-item small {
  color: #94a3b8;
  font-size: 11px;
  font-weight: 800;
}

.task-chat-feed {
  display: grid;
  gap: 12px;
  min-height: 160px;
  max-height: 300px;
  overflow-y: auto;
  padding: 6px 4px;
  background: #f8fafc;
  border-radius: 8px;
}

.task-chat-group {
  display: grid;
  grid-template-columns: 32px minmax(0, 1fr);
  gap: 8px;
  align-items: flex-start;
}

.chat-avatar {
  width: 32px;
  height: 32px;
  border-radius: 8px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: #fff;
  background: #94a3b8;
  font-size: 13px;
  font-weight: 900;
}

.chat-stack {
  min-width: 0;
  width: 100%;
  display: grid;
  gap: 6px;
  justify-items: flex-start;
}

.chat-meta {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  max-width: 100%;
}

.chat-meta strong {
  color: var(--text-main);
  font-size: 12px;
  font-weight: 900;
}

.chat-meta time {
  color: #94a3b8;
  font-size: 11px;
  font-weight: 800;
  white-space: nowrap;
}

.chat-entry {
  width: 100%;
  display: grid;
  grid-template-columns: minmax(0, 1fr) max-content;
  gap: 12px;
  align-items: start;
}

.chat-entry-time {
  padding-top: 7px;
  color: #94a3b8;
  font-size: 11px;
  font-weight: 800;
  white-space: nowrap;
}

.chat-bubble {
  max-width: min(560px, 100%);
  padding: 8px 10px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  color: #334155;
  background: #fff;
  font-size: 13px;
  font-weight: 700;
  line-height: 1.55;
  word-break: break-word;
}

.chat-bubble.attachment {
  padding: 7px;
}

.chat-image-link {
  display: block;
  overflow: hidden;
  border-radius: 7px;
}

.chat-image-link img {
  display: block;
  max-width: 180px;
  max-height: 120px;
  object-fit: cover;
}

.chat-file-link {
  min-width: 180px;
  max-width: 280px;
  display: grid;
  grid-template-columns: 24px minmax(0, 1fr);
  gap: 8px;
  align-items: center;
  color: var(--accent);
  text-decoration: none;
  font-weight: 900;
}

.chat-file-link span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.inline-compose {
  padding: 0;
  border: 0;
  background: transparent;
}

.task-side-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.task-side-head span {
  color: var(--text-main);
  font-size: 12px;
  font-weight: 900;
}

.task-side-head b {
  min-width: 24px;
  height: 22px;
  padding: 0 7px;
  border-radius: 999px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--accent);
  background: #fff;
  font-size: 12px;
  font-weight: 900;
}

.task-side-list {
  display: grid;
  gap: 8px;
  align-content: start;
  max-height: 320px;
  overflow-y: auto;
}

.attachment-card.compact {
  grid-template-columns: 30px minmax(0, 1fr);
  padding: 8px;
}

.inline-reminder {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 10px;
}

.task-reminder-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #f8fafc;
}

.task-reminder-head div {
  min-width: 0;
  display: grid;
  gap: 3px;
}

.task-reminder-head strong {
  overflow: hidden;
  color: var(--text-main);
  font-size: 13px;
  font-weight: 900;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.task-reminder-head small {
  color: var(--text-sub);
  font-size: 11px;
  font-weight: 800;
}

.task-reminder-columns {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-top: 10px;
}

.reminder-column-card {
  min-width: 0;
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  gap: 8px;
  padding: 10px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
}

.reminder-column-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.reminder-column-head span {
  color: var(--text-main);
  font-size: 13px;
  font-weight: 900;
}

.reminder-column-head b {
  min-width: 22px;
  height: 22px;
  padding: 0 7px;
  border-radius: 999px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: #b42318;
  background: #fee4e2;
  font-size: 12px;
  font-weight: 900;
}

.reminder-main {
  min-width: 0;
}

.reminder-column-card .reminder-item {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: start;
  background: #f8fafc;
}

.reminder-column-card .reminder-title-row {
  align-items: flex-start;
  justify-content: space-between;
}

.reminder-column-card .reminder-title-row strong {
  overflow: hidden;
  text-overflow: ellipsis;
}

.reminder-main p {
  margin-top: 7px;
}

.reminder-create-panel {
  display: grid;
  gap: 14px;
}

.workflow-task-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.workflow-task-actions :deep(.el-button) {
  margin-left: 0;
  border-radius: 7px;
  font-weight: 900;
}

.task-history {
  display: grid;
  gap: 4px;
  padding-top: 7px;
  border-top: 1px dashed #e2e8f0;
}

.task-action-panel {
  display: grid;
  gap: 14px;
}

.task-action-target,
.task-record-head {
  display: grid;
  gap: 4px;
  padding: 12px;
  border: 1px solid var(--accent-border);
  border-radius: 8px;
  background: #f8fafc;
}

.task-action-target span,
.task-record-head span {
  color: var(--text-sub);
  font-size: 12px;
  font-weight: 800;
}

.task-action-target strong,
.task-record-head strong {
  color: var(--text-main);
  font-size: 16px;
  font-weight: 900;
  line-height: 1.35;
}

.task-evidence-picker {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.task-evidence-picker span {
  min-width: 0;
  overflow: hidden;
  color: var(--text-sub);
  font-size: 12px;
  font-weight: 800;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.task-upload-zone {
  width: 100%;
  min-height: 40px;
  justify-content: flex-start;
  padding: 0 12px;
  border-style: solid;
  background: #fff;
}

.task-upload-zone.compact {
  width: 132px;
  min-height: 32px;
  padding: 0 9px;
}

.task-upload-zone :deep(span) {
  min-width: 0;
  overflow: hidden;
  color: var(--text-sub);
  font-size: 12px;
  font-weight: 800;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.local-upload-preview {
  width: 104px;
  height: 72px;
  margin-top: 8px;
  border: 1px solid #e2e8f0;
  border-radius: 7px;
  cursor: zoom-in;
}

.task-record-panel {
  display: grid;
  gap: 14px;
}

.task-record-head {
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
}

.task-record-head span {
  grid-column: 1 / -1;
}

.task-record-head em {
  padding: 3px 8px;
  border-radius: 999px;
  color: var(--accent);
  background: var(--accent-soft);
  border: 1px solid var(--accent-border);
  font-size: 12px;
  font-style: normal;
  font-weight: 900;
}

.task-record-timeline {
  display: grid;
  gap: 12px;
  max-height: 58vh;
  overflow-y: auto;
  padding-right: 4px;
}

.task-record-item {
  display: grid;
  grid-template-columns: 28px minmax(0, 1fr);
  gap: 10px;
}

.task-record-dot {
  width: 28px;
  height: 28px;
  border-radius: 999px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #fff;
  background: var(--accent);
  font-size: 12px;
  font-weight: 900;
}

.task-record-card {
  display: grid;
  gap: 8px;
  padding: 11px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
}

.task-record-card-head {
  display: flex;
  justify-content: space-between;
  gap: 12px;
}

.task-record-card-head strong {
  color: var(--text-main);
  font-size: 14px;
  font-weight: 900;
}

.task-record-card-head span,
.task-record-card small {
  color: #94a3b8;
  font-size: 12px;
  font-weight: 800;
}

.task-record-card p,
.task-record-card dd {
  margin: 0;
  color: #334155;
  font-size: 13px;
  font-weight: 700;
  line-height: 1.55;
}

.task-record-card dl {
  display: grid;
  gap: 6px;
  margin: 0;
}

.task-record-card dt {
  color: var(--text-sub);
  font-size: 12px;
  font-weight: 900;
}

.task-record-card a {
  color: var(--accent);
  font-weight: 900;
  text-decoration: none;
}

.task-record-evidence {
  display: grid;
  grid-template-columns: 72px minmax(0, 1fr) auto;
  align-items: center;
  gap: 8px;
}

.task-record-evidence-image {
  width: 72px;
  height: 52px;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  cursor: zoom-in;
}

.progress-strip::-webkit-scrollbar,
.message-list::-webkit-scrollbar,
.reminder-list::-webkit-scrollbar {
  height: 4px;
  width: 4px;
}

.progress-strip::-webkit-scrollbar-thumb,
.message-list::-webkit-scrollbar-thumb,
.reminder-list::-webkit-scrollbar-thumb {
  background: #64748b;
  border-radius: 10px;
}

.modern-dialog.node-workbench-dialog :deep(.el-dialog__body) {
  padding: 0;
}

.node-workbench-dialog :deep(.el-dialog) {
  max-width: calc(100vw - 32px);
}

.node-workbench {
  min-height: 560px;
  max-height: calc(100vh - 180px);
  display: grid;
  grid-template-columns: 230px minmax(0, 1fr);
  overflow: hidden;
  background: #f8fafc;
}

.node-workbench-side {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 14px;
  border-right: 1px solid #e2e8f0;
  background: #fff;
}

.node-side-card {
  display: grid;
  gap: 8px;
  padding: 12px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #f8fafc;
}

.node-side-card.compact span,
.node-side-kicker {
  color: var(--text-sub);
  font-size: 12px;
  font-weight: 900;
}

.node-side-card h3 {
  margin: 0;
  color: var(--text-main);
  font-size: 17px;
  font-weight: 900;
}

.node-side-card p {
  margin: 0;
  color: var(--text-sub);
  font-size: 12px;
  font-weight: 800;
}

.node-side-stats {
  display: grid;
  gap: 6px;
}

.node-side-stats strong {
  padding: 7px 8px;
  border-radius: 7px;
  color: #334155;
  background: #f1f5f9;
  font-size: 12px;
  font-weight: 900;
}

.node-tab-list {
  display: grid;
  gap: 7px;
}

.node-tab-list button {
  width: 100%;
  min-height: 42px;
  display: grid;
  grid-template-columns: 22px minmax(0, 1fr) auto;
  align-items: center;
  gap: 8px;
  padding: 9px 10px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  color: #475569;
  text-align: left;
  background: #fff;
  cursor: pointer;
  transition: all var(--transition);
}

.node-tab-list button.active,
.node-tab-list button:hover {
  color: var(--accent);
  border-color: #dbeafe;
  background: var(--accent-soft);
}

.node-tab-list span {
  overflow: hidden;
  font-size: 13px;
  font-weight: 900;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.node-tab-list b {
  min-width: 22px;
  padding: 2px 6px;
  border-radius: 999px;
  color: var(--accent);
  background: #fff;
  font-size: 11px;
  font-weight: 900;
  text-align: center;
}

.node-workbench-main {
  min-width: 0;
  min-height: 0;
  padding: 16px;
  overflow: hidden;
}

.node-pane {
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.pane-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
  padding: 14px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
}

.pane-head h3 {
  margin: 0 0 4px;
  color: var(--text-main);
  font-size: 17px;
  font-weight: 900;
}

.pane-head p {
  margin: 0;
  color: var(--text-sub);
  font-size: 12px;
  font-weight: 800;
  line-height: 1.5;
}

.workbench-timeline {
  flex: 1;
  min-height: 0;
  display: grid;
  align-content: start;
  gap: 10px;
  padding: 14px;
  overflow-y: auto;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
}

.timeline-item {
  display: grid;
  grid-template-columns: 34px minmax(0, 1fr);
  gap: 10px;
}

.timeline-dot {
  width: 30px;
  height: 30px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 999px;
  color: var(--accent);
  background: var(--accent-soft);
}

.timeline-card {
  min-width: 0;
  padding: 10px 12px;
  border: 1px solid #eef2f7;
  border-radius: 8px;
  background: #f8fafc;
}

.timeline-card p {
  margin: 0 0 6px;
  color: #334155;
  font-size: 13px;
  font-weight: 800;
  line-height: 1.6;
}

.timeline-card span {
  color: #94a3b8;
  font-size: 11px;
  font-weight: 800;
}

.chat-compose-panel {
  display: grid;
  gap: 10px;
  padding: 14px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
}

.compose-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

.hidden-file-input {
  display: none;
}

.attachment-grid {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  align-content: start;
  gap: 10px;
  padding: 14px;
  overflow-y: auto;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
}

.attachment-card {
  min-width: 0;
  min-height: 76px;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  color: inherit;
  text-decoration: none;
  background: #f8fafc;
  transition: all var(--transition);
}

.attachment-card:hover {
  border-color: #dbeafe;
  background: #fff;
  box-shadow: 0 8px 20px rgba(19, 84, 122, 0.08);
}

.attachment-icon {
  width: 36px;
  height: 36px;
  flex: 0 0 36px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 8px;
  color: var(--accent);
  background: var(--accent-soft);
}

.attachment-card-image {
  width: 52px;
  height: 52px;
  flex: 0 0 52px;
  border: 1px solid #e2e8f0;
  border-radius: 7px;
  cursor: zoom-in;
}

.attachment-card span:last-child {
  min-width: 0;
  display: grid;
  gap: 5px;
}

.attachment-card strong {
  overflow: hidden;
  color: var(--text-main);
  font-size: 13px;
  font-weight: 900;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.attachment-card small {
  color: var(--text-sub);
  font-size: 11px;
  font-weight: 800;
}

.reminder-workbench {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: 300px minmax(0, 1fr);
  gap: 12px;
}

.reminder-form-card,
.reminder-history-card {
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 14px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
}

.reminder-form-card.single,
.reminder-history-card.full {
  width: 100%;
}

.reminder-form-card h4 {
  margin: 0;
  color: var(--text-main);
  font-size: 14px;
  font-weight: 900;
}

.reminder-form-card :deep(.el-button) {
  width: 100%;
  margin-top: auto;
  border-radius: 8px;
  font-weight: 900;
}

.reminder-tabs {
  display: flex;
  gap: 8px;
}

.task-reminder-tabs {
  padding: 4px;
  border: 1px solid #eef2f7;
  border-radius: 8px;
  background: #f8fafc;
}

.task-reminder-tabs button {
  min-height: 32px;
  padding: 0 12px;
  border: 0;
  border-radius: 7px;
  display: inline-flex;
  align-items: center;
  gap: 7px;
  color: #475569;
  background: transparent;
  font-size: 12px;
  font-weight: 900;
  cursor: pointer;
}

.task-reminder-tabs button.active {
  color: #b42318;
  background: #fee4e2;
}

.task-reminder-tabs b {
  min-width: 16px;
  height: 16px;
  padding: 0 5px;
  border-radius: 999px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: #fff;
  background: #d92d20;
  font-size: 10px;
  font-weight: 900;
}

.reminder-tabs span {
  padding: 6px 10px;
  border: 1px solid #e2e8f0;
  border-radius: 999px;
  color: #475569;
  background: #f8fafc;
  font-size: 12px;
  font-weight: 900;
}

.task-attachment-dialog-body {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
  gap: 10px;
  max-height: 60vh;
  overflow-y: auto;
}

.attachment-dialog-card {
  min-width: 0;
  display: grid;
  grid-template-columns: 52px minmax(0, 1fr);
  gap: 10px;
  align-items: center;
  padding: 10px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  color: inherit;
  background: #fff;
  text-decoration: none;
  transition: border-color var(--transition), box-shadow var(--transition), transform var(--transition);
}

.attachment-dialog-card:hover {
  border-color: #dbeafe;
  box-shadow: 0 8px 18px rgba(19, 84, 122, 0.08);
  transform: translateY(-1px);
}

.attachment-dialog-image,
.attachment-dialog-icon {
  width: 52px;
  height: 52px;
  border-radius: 8px;
}

.attachment-dialog-image {
  cursor: zoom-in;
}

.attachment-dialog-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--accent);
  background: var(--accent-soft);
  font-size: 22px;
}

.attachment-dialog-card strong {
  display: block;
  overflow: hidden;
  color: var(--text-main);
  font-size: 13px;
  font-weight: 900;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.attachment-dialog-card small {
  display: block;
  margin-top: 4px;
  color: var(--text-sub);
  font-size: 11px;
  font-weight: 800;
}

.reminder-list.spacious {
  flex: 1;
  max-height: none;
  min-height: 0;
}

.reminder-list.spacious .reminder-item {
  background: #fff;
}

.reminder-item small {
  display: block;
  margin-top: 4px;
  color: #94a3b8;
  font-size: 11px;
  font-weight: 800;
}

.workbench-timeline::-webkit-scrollbar,
.attachment-grid::-webkit-scrollbar {
  width: 4px;
}

.workbench-timeline::-webkit-scrollbar-thumb,
.attachment-grid::-webkit-scrollbar-thumb {
  background: #64748b;
  border-radius: 10px;
}
.sol-card-left {
  flex-shrink: 0;
}
.sol-icon-wrap {
  width: 38px;
  height: 38px;
  border-radius: 8px;
  background: var(--accent-soft);
  color: var(--accent);
  border: 1px solid var(--accent-border);
  display: flex;
  align-items: center;
  justify-content: center;
  transition: all var(--transition);
}
.sol-icon-wrap.pinned {
  background: #f8fafc;
  color: var(--accent);
  border-color: #dbeafe;
  box-shadow: inset 0 0 0 1px rgba(128, 208, 199, 0.26);
}
.list-item:hover .sol-icon-wrap {
  transform: scale(1.05);
}

/* ========== Placeholder ========== */
.col-placeholder {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
  min-height: 200px;
}
.placeholder-inner {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  color: #94a3b8;
  font-size: 14px;
}
.placeholder-inner .el-icon {
  opacity: 0.5;
}

/* ========== Dialog Styling ========== */
.modern-dialog :deep(.el-dialog) {
  border-radius: 8px;
  overflow: hidden;
}
.modern-dialog :deep(.el-dialog__header) {
  padding: 20px 24px 16px;
  border-bottom: 1px solid var(--accent-border);
  font-weight: 900;
  font-size: 17px;
}
.modern-dialog :deep(.el-dialog__body) {
  padding: 24px;
}
.modern-dialog :deep(.el-dialog__footer) {
  padding: 16px 24px 20px;
  border-top: 1px solid var(--accent-border);
}

.opp-dialog :deep(.el-dialog) {
  max-width: calc(100vw - 32px);
}

.opp-dialog :deep(.el-dialog__body) {
  padding: 16px;
  background: #f8fafc;
}

.opp-dialog-body {
  display: grid;
  grid-template-columns: 260px minmax(0, 1fr);
  gap: 14px;
  max-height: 68vh;
  overflow-y: auto;
  padding-right: 4px;
}

.opp-helper {
  position: sticky;
  top: 0;
  display: flex;
  flex-direction: column;
  gap: 12px;
  align-self: start;
}

.opp-helper-card {
  padding: 14px;
  border: 1px solid var(--accent-border);
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 10px 24px rgba(15, 23, 42, 0.05);
}

.opp-helper-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 10px;
}

.opp-helper-title h3 {
  margin: 0;
  color: var(--text-main);
  font-size: 15px;
  font-weight: 900;
}

.opp-helper-title strong {
  color: var(--accent);
  font-size: 18px;
  font-weight: 900;
  font-family: 'SF Mono', 'Cascadia Code', 'Consolas', monospace;
}

.opp-helper-card p {
  margin: 10px 0 0;
  color: var(--text-sub);
  font-size: 12px;
  font-weight: 800;
  line-height: 1.6;
}

.opp-completion-bar {
  height: 8px;
  overflow: hidden;
  border-radius: 999px;
  background: #e2e8f0;
}

.opp-completion-bar i {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: #2563eb;
}

.opp-search {
  margin-bottom: 10px;
}

.opp-search :deep(.el-input__wrapper) {
  border-radius: 8px;
  box-shadow: 0 0 0 1px var(--accent-border) inset;
}

.opp-jump-list,
.opp-missing-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.opp-jump-list button,
.opp-missing-list button {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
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

.opp-jump-list button.on,
.opp-jump-list button:hover,
.opp-missing-list button:hover {
  color: var(--accent-dark);
  border-color: var(--accent-border);
  background: var(--accent-soft);
}

.opp-jump-list b {
  color: var(--accent);
  font-size: 12px;
  font-family: 'SF Mono', 'Cascadia Code', 'Consolas', monospace;
}

.opp-missing-list {
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px dashed var(--accent-border);
}

.opp-missing-list > span {
  color: var(--text-sub);
  font-size: 12px;
  font-weight: 900;
}

.opp-missing-list button {
  justify-content: flex-start;
  padding: 7px 9px;
  color: var(--accent-dark);
  background: #f8fafc;
  border-color: var(--accent-border);
}

.opp-smart-form {
  display: grid;
  gap: 14px;
  min-width: 0;
}

.opp-smart-form :deep(.el-form-item__label) {
  color: #334155;
  font-weight: 800;
}

.opp-smart-form :deep(.el-input__wrapper),
.opp-smart-form :deep(.el-textarea__inner),
.opp-smart-form :deep(.el-select__wrapper),
.opp-smart-form :deep(.el-input-number .el-input__wrapper) {
  border-radius: 8px;
  box-shadow: 0 0 0 1px #e2e8f0 inset;
}

.opp-smart-form :deep(.el-input-number) {
  width: 100%;
}

.owner-option-name {
  margin-right: 10px;
  color: #1e293b;
  font-weight: 700;
}

.owner-directory-error {
  display: block;
  margin-top: 5px;
  color: #b45309;
  font-size: 11px;
  line-height: 1.4;
}

.opp-form-section {
  padding: 16px;
  border: 1px solid var(--accent-border);
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 10px 24px rgba(15, 23, 42, 0.05);
}

.opp-section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 14px;
  padding-bottom: 12px;
  border-bottom: 1px solid #eef2f7;
}

.opp-section-head h3 {
  margin: 0;
  color: var(--text-main);
  font-size: 16px;
  font-weight: 900;
}

.opp-section-head span {
  color: var(--accent);
  font-size: 12px;
  font-weight: 900;
}

.order-type-selector {
  display: flex;
  width: 100%;
}

.order-type-selector :deep(.el-radio-button) {
  flex: 1;
}

.order-type-selector :deep(.el-radio-button__inner) {
  width: 100%;
}

.opp-dialog-body::-webkit-scrollbar {
  width: 5px;
}

.opp-dialog-body::-webkit-scrollbar-track {
  background: transparent;
}

.opp-dialog-body::-webkit-scrollbar-thumb {
  background: #64748b;
  border-radius: 10px;
}

/* ========== Scrollbar ========== */
.col-list::-webkit-scrollbar {
  display: none;
  width: 0;
}
.col-list::-webkit-scrollbar-track {
  background: transparent;
}
.col-list::-webkit-scrollbar-thumb {
  background: #64748b;
  border-radius: 10px;
}
.col-list::-webkit-scrollbar-thumb:hover {
  background: #dbeafe;
}

/* ========== Responsive ========== */
/* Candidate-management visual language: one quiet workspace with staged columns. */
.my-solutions {
  height: calc(100vh - 84px);
  min-height: 620px;
  gap: 0;
  overflow: hidden;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.05);
  --accent-border: #e2e8f0;
  --shadow: none;
  --shadow-hover: 0 8px 16px rgba(15, 23, 42, 0.1);
}

.workbench-top {
  min-height: 58px;
  flex: 0 0 58px;
  gap: 12px;
  padding: 8px 16px;
  border: 0;
  border-bottom: 1px solid #e2e8f0;
  border-radius: 0;
  background: #fff;
  box-shadow: none;
}

.workbench-title {
  gap: 10px;
}

.workbench-icon {
  width: 32px;
  height: 32px;
  border-color: #dbeafe;
  border-radius: 6px;
  background: #eff6ff;
}

.workbench-title h1 {
  font-size: 16px;
  font-weight: 750;
  line-height: 1.25;
}

.workbench-title p {
  margin-top: 2px;
  font-size: 12px;
  font-weight: 500;
}

.workbench-metrics {
  gap: 6px;
}

.metric {
  min-width: 68px;
  height: 38px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 0 10px;
  border-color: #e2e8f0;
  border-radius: 6px;
  background: #f8fafc;
}

.metric span {
  font-size: 11px;
  font-weight: 600;
}

.metric strong {
  margin: 0;
  font-size: 15px;
  font-weight: 800;
  font-variant-numeric: tabular-nums;
}

.history-lock-tools {
  border-radius: 6px;
  background: #f8fafc;
}

.history-edit-toggle {
  border-radius: 5px;
}

.tree-panel {
  width: 100%;
  min-width: 0;
  height: 100%;
  padding: 12px 16px 16px;
  overflow: visible;
  background: #fff;
}

.opportunity-col {
  --column-bg: #ecfeff;
  --column-border: #bdeef0;
  --column-accent: #0891b2;
  --column-text: #0e7490;
}

.solution-col {
  --column-bg: #fffbeb;
  --column-border: #f4e7b2;
  --column-accent: #d4a000;
  --column-text: #a16207;
}

.progress-col {
  --column-bg: #f4f9ec;
  --column-border: #dce9c7;
  --column-accent: #65a30d;
  --column-text: #4d7c0f;
  container-name: presales-progress;
  container-type: inline-size;
}

.tree-col,
.tree-col:last-child {
  overflow: hidden;
  border: 0;
  border-radius: 0;
  background: transparent;
  box-shadow: none;
}

.col-header {
  min-height: 72px;
  flex: 0 0 72px;
  margin-bottom: 12px;
  padding: 10px 14px;
  border: 1px solid var(--column-border);
  border-radius: 16px;
  background: var(--column-bg);
  box-shadow: 0 6px 18px rgba(30, 58, 95, 0.07);
}

.col-header-title {
  gap: 7px;
  color: var(--column-text);
  font-size: 13.5px;
  font-weight: 800;
}

.col-header-title::before {
  width: 8px;
  height: 8px;
  flex: 0 0 8px;
  border-radius: 50%;
  background: var(--column-accent);
  content: '';
}

.col-header-title > .el-icon {
  display: none;
}

.col-header-title small {
  max-width: 150px;
  color: color-mix(in srgb, var(--column-text) 68%, #64748b);
  font-size: 11.5px;
  font-weight: 600;
}

.col-header-title :deep(.el-tag) {
  min-width: 26px;
  height: 22px;
  padding: 0 7px;
  border-color: var(--column-border);
  border-radius: 999px;
  color: var(--column-text);
  background: #fff;
  font-size: 11.5px;
  font-weight: 800;
  font-variant-numeric: tabular-nums;
}

.col-add-btn {
  height: 30px;
  padding: 0 10px;
  border-color: var(--column-border);
  border-radius: 6px;
  color: var(--column-text);
  background: #fff;
  box-shadow: none;
  font-size: 12px;
  font-weight: 700;
}

.col-add-btn:hover {
  border-color: var(--column-accent);
  color: #fff;
  background: var(--column-accent);
  box-shadow: 0 4px 10px color-mix(in srgb, var(--column-accent) 18%, transparent);
  transform: translateY(-1px);
}

.col-list {
  padding: 2px 8px 12px;
  background: #fff;
}

.col-search {
  flex: 0 0 auto;
  padding: 0 8px 10px;
  background: #fff;
}

.col-search :deep(.el-input__wrapper) {
  min-height: 34px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #f8fafc;
  box-shadow: none;
  transition: border-color 0.2s ease, background 0.2s ease, box-shadow 0.2s ease;
}

.col-search :deep(.el-input__wrapper:hover) {
  border-color: var(--column-border);
  background: #fff;
}

.col-search :deep(.el-input__wrapper.is-focus) {
  border-color: var(--column-accent);
  background: #fff;
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--column-accent) 12%, transparent);
}

.col-search :deep(.el-input__prefix) {
  color: var(--column-text);
}

.progress-col .node-summary,
.progress-col .node-section {
  border-color: #e2e8f0;
  border-radius: 16px;
  background: #fff;
  box-shadow: 0 3px 10px rgba(15, 23, 42, 0.06);
}

.list-item,
.solution-col .list-item {
  min-height: 78px;
  margin-bottom: 12px;
  padding: 14px;
  border-color: color-mix(in srgb, var(--column-border) 78%, #e2e8f0);
  border-radius: 16px;
  background: #fff;
  box-shadow: 0 3px 10px rgba(15, 23, 42, 0.06);
  transition: border-color 0.2s ease, box-shadow 0.2s ease, transform 0.2s ease;
}

.list-item:hover {
  border-color: #cbd5e1;
  box-shadow: 0 8px 16px rgba(15, 23, 42, 0.1);
  transform: translateY(-2px);
}

.list-item.active,
.list-item.pinned,
.list-item.active.pinned,
.opportunity-col .list-item.active,
.solution-col .list-item.active {
  border-color: var(--column-accent);
  border-left: 1px solid var(--column-accent);
  background: color-mix(in srgb, var(--column-bg) 58%, #fff);
  box-shadow: 0 6px 16px color-mix(in srgb, var(--column-accent) 12%, transparent);
}

.list-item.pinned::after {
  background: var(--column-accent);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--column-accent) 16%, transparent);
}

.item-name {
  font-size: 13.5px;
  font-weight: 800;
}

.solution-col .item-name {
  font-size: 13.5px;
  font-weight: 800;
}

.item-count,
.item-meta {
  font-size: 11.5px;
}

.stage-pill {
  border-color: var(--column-border);
  color: var(--column-text);
  background: var(--column-bg);
  font-size: 11px;
  font-weight: 700;
}

.item-actions :deep(.el-button) {
  border-radius: 6px;
}

.history-opp-toggle,
.history-opp-item {
  border-color: var(--column-border);
  background: var(--column-bg);
}

.col-placeholder,
.col-list :deep(.el-empty) {
  border: 1px dashed #e2e8f0;
  border-radius: 16px;
  background: #fff;
}

.col-placeholder {
  min-height: 150px;
}

.col-list::-webkit-scrollbar-thumb {
  border: 1px solid transparent;
  border-radius: 999px;
  background: #cbd5e1;
  background-clip: padding-box;
}

.col-list::-webkit-scrollbar-thumb:hover {
  background: #94a3b8;
  background-clip: padding-box;
}

@container presales-progress (max-width: 720px) {
  .progress-list {
    gap: 14px;
    padding-inline: 10px;
  }

  .progress-strip {
    min-height: 104px;
    gap: 12px;
    padding: 10px 8px 18px;
    scroll-padding-inline: 8px;
    scroll-snap-type: x proximity;
  }

  .progress-strip::before {
    top: 27px;
  }

  .progress-step {
    width: 132px;
    flex-basis: 132px;
    gap: 8px;
    scroll-snap-align: start;
  }

  .step-dot {
    width: 38px;
    height: 38px;
    flex-basis: 38px;
  }

  .step-copy {
    gap: 4px;
  }

  .step-copy strong {
    font-size: 14px;
  }

  .step-copy em {
    font-size: 12px;
    line-height: 1.4;
  }

  .node-workspace {
    gap: 12px;
  }

  .node-summary {
    padding: 14px 16px;
    background: #fbfdff;
  }

  .task-list-section {
    gap: 12px;
    padding: 14px;
  }

  .task-compose {
    gap: 10px;
  }

  .task-compose :deep(.el-button) {
    min-width: 92px;
  }

  .task-board {
    grid-template-columns: minmax(0, 1fr);
    gap: 0;
    overflow: hidden;
    border: 1px solid #dbe4ef;
    border-radius: 8px;
    background: #fff;
  }

  .task-lane {
    display: grid;
    gap: 10px;
    padding: 14px;
    border: 0;
    border-bottom: 1px solid #e7edf5;
    border-left: 3px solid #94a3b8;
    border-radius: 0;
    background: #fff;
  }

  .task-lane:nth-child(2) {
    border-left-color: #2563eb;
    background: #fbfdff;
  }

  .task-lane:nth-child(3) {
    border-bottom: 0;
    border-left-color: #65a30d;
  }

  .lane-head {
    justify-content: flex-start;
  }

  .lane-head b {
    min-width: 24px;
    height: 22px;
    margin-left: auto;
    padding: 0 7px;
    border-radius: 999px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    color: #475569;
    background: #eef2f7;
    font-variant-numeric: tabular-nums;
  }

  .task-lane:nth-child(2) .lane-head b {
    color: #1d4ed8;
    background: #dbeafe;
  }

  .task-lane:nth-child(3) .lane-head b {
    color: #4d7c0f;
    background: #ecfccb;
  }

  .workflow-task {
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: start;
    gap: 12px;
    padding: 14px;
    border-color: #dbe4ef;
    background: #fff;
  }

  .workflow-task-main {
    min-width: 0;
  }

  .workflow-task strong {
    margin-bottom: 6px;
    font-size: 14px;
  }

  .workflow-task-stats {
    gap: 8px;
    margin-top: 10px;
  }

  .workflow-task-actions {
    min-width: 76px;
    flex-direction: column;
    align-items: stretch;
  }

  .workflow-task-actions :deep(.el-button) {
    width: 100%;
    min-height: 32px;
  }

  .task-history {
    grid-column: 1 / -1;
    gap: 5px;
    padding-top: 10px;
    line-height: 1.5;
  }

  .task-lane :deep(.el-empty) {
    min-height: 78px;
    padding: 8px 0 4px;
  }

  .task-lane :deep(.el-empty__image) {
    width: 34px;
  }

  .task-lane :deep(.el-empty__description) {
    margin-top: 6px;
  }
}

/* Opportunity cards: separate identity, commercial data and actions. */
.opportunity-item {
  min-height: 0;
  align-items: stretch;
  padding: 16px 14px 13px;
}

.opportunity-item .item-main {
  width: 100%;
}

.opportunity-item .item-name-row {
  align-items: flex-start;
  min-height: 40px;
  margin-bottom: 9px;
  padding-right: 66px;
}

.opportunity-item .item-name {
  display: -webkit-box;
  overflow: hidden;
  color: #172033;
  font-size: 14px;
  font-weight: 800;
  line-height: 1.45;
  text-overflow: ellipsis;
  white-space: normal;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.opportunity-item .opportunity-customer {
  display: grid;
  grid-template-columns: 34px minmax(0, 1fr);
  align-items: start;
  gap: 7px;
  margin: 0 0 12px;
  color: #475569;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.55;
}

.opportunity-item .opportunity-customer b {
  padding: 1px 0;
  border-radius: 4px;
  color: #0e7490;
  background: #ecfeff;
  font-size: 11px;
  text-align: center;
}

.opportunity-item .opportunity-customer span {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.opportunity-item .item-meta {
  display: grid;
  gap: 10px;
}

.opportunity-commercial {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  min-width: 0;
}

.opportunity-item .stage-pill {
  flex: 0 1 auto;
  max-width: 108px;
  padding: 3px 8px;
}

.opportunity-item .item-price {
  flex: 0 0 auto;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.opportunity-item .item-time {
  padding-top: 9px;
  border-top: 1px solid #edf2f7;
  color: #94a3b8;
  font-size: 11.5px;
  font-variant-numeric: tabular-nums;
}

.opportunity-item .item-actions {
  position: absolute;
  top: 11px;
  right: 10px;
  gap: 1px;
  opacity: 1;
  transform: none;
}

.opportunity-item .item-actions :deep(.el-button) {
  width: 28px;
  height: 28px;
  margin: 0;
  padding: 0;
  border: 1px solid transparent;
  color: #7c8ba1;
  background: transparent;
}

.opportunity-item .item-actions :deep(.el-button:hover) {
  border-color: var(--column-border);
  color: var(--column-text);
  background: #fff;
}

.opportunity-item.pinned::after {
  display: none;
}

@media (max-width: 900px) {
  .my-solutions {
    height: auto;
    min-height: calc(100vh - 24px);
    overflow: visible;
  }

  .workbench-top {
    min-height: 0;
    flex-basis: auto;
    align-items: flex-start;
    flex-direction: column;
  }

  .workbench-metrics {
    width: 100%;
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 5px;
  }

  .metric {
    min-width: 0;
    padding: 0 8px;
  }

  .tree-panel-scroll {
    overflow: visible;
    padding: 0;
    scrollbar-gutter: auto;
  }

  .tree-panel {
    width: 100%;
    min-width: 0;
    display: flex;
    height: auto;
    min-height: 0;
    gap: 12px;
    overflow-x: auto;
    overflow-y: visible;
    padding: 10px;
    scroll-snap-type: x mandatory;
    scrollbar-width: none;
  }
  .tree-panel::-webkit-scrollbar {
    display: none;
  }
  .tree-col {
    width: min(84vw, 360px);
    min-width: min(84vw, 360px);
    flex: 0 0 min(84vw, 360px);
    grid-column: auto;
    grid-row: auto;
    border: 0;
    max-height: 520px;
    scroll-snap-align: start;
  }
  .opportunity-col {
    order: 1;
  }
  .solution-col {
    order: 2;
  }
  .progress-col {
    order: 3;
  }

  .col-header {
    min-height: 64px;
    flex-basis: 64px;
    margin-bottom: 8px;
    border-radius: 12px;
  }
  .progress-col {
    max-height: 620px;
  }
  .collab-metric-grid,
  .task-board,
  .task-reminder-columns,
  .reminder-compose,
  .node-workbench,
  .reminder-workbench {
    grid-template-columns: 1fr;
  }
  .chat-entry {
    grid-template-columns: 1fr;
    gap: 4px;
  }
  .chat-entry-time {
    padding-top: 0;
  }
  .node-workbench {
    max-height: calc(100vh - 120px);
    overflow-y: auto;
  }
  .node-workbench-side {
    border-right: 0;
    border-bottom: 1px solid #e2e8f0;
  }
  .node-workbench-main {
    overflow: visible;
  }
  .node-pane {
    height: auto;
  }
  .pane-head,
  .compose-actions {
    flex-direction: column;
    align-items: stretch;
  }
  .attachment-grid {
    grid-template-columns: 1fr;
  }
  .tree-col:last-child {
    border-bottom: 1px solid var(--accent-border);
  }

  .opp-dialog-body {
    grid-template-columns: 1fr;
    max-height: 72vh;
  }

  .opp-helper {
    position: static;
  }

}

/* Project index: the landing view is intentionally limited to opportunities. */
.my-solutions {
  height: calc(100vh - 84px);
  min-height: 560px;
  gap: 12px;
  overflow: hidden;
  border: 0;
  border-radius: 0;
  background: transparent;
  box-shadow: none;
}

.project-page-header {
  min-height: 103px;
  display: flex;
  flex: 0 0 103px;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  padding: 12px 16px;
  border: 1px solid #dbe5ef;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 2px 8px rgba(15, 47, 84, 0.04);
}

.project-page-header-copy {
  min-width: 0;
}

.project-page-header-actions {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
}

.create-project-button {
  min-height: 36px;
  gap: 6px;
  border-radius: 7px;
  font-weight: 800;
}

.create-project-button :deep(svg) {
  flex: 0 0 auto;
}

.project-page-header > div > span {
  color: #64748b;
  font-size: 11px;
  font-weight: 750;
}

.project-page-header h1 {
  margin: 2px 0 0;
  color: #172033;
  font-size: 20px;
  font-weight: 850;
}

.project-page-header p {
  margin: 3px 0 0;
  color: #7b8da3;
  font-size: 12px;
}

.solution-create-dialog {
  max-width: calc(100vw - 32px);
  border: 1px solid #dbe5ef;
  border-radius: 12px;
  box-shadow: 0 24px 56px rgba(15, 52, 92, .18);
}

.solution-create-dialog :deep(.el-dialog) {
  border-radius: inherit;
}

.solution-create-dialog :deep(.el-dialog__header) {
  margin-right: 0;
  padding: 18px 22px 16px;
  border-bottom: 1px solid #e8eef5;
}

.solution-create-dialog :deep(.el-dialog__headerbtn) {
  top: 16px;
  right: 16px;
  width: 32px;
  height: 32px;
  border-radius: 8px;
}

.solution-create-dialog :deep(.el-dialog__headerbtn:hover) {
  background: #eff6ff;
}

.solution-create-dialog :deep(.el-dialog__headerbtn .el-dialog__close) {
  color: #64748b;
  font-size: 17px;
}

.solution-create-dialog :deep(.el-dialog__body) {
  padding: 20px 22px 6px;
  background: #fff;
}

.solution-create-dialog :deep(.el-dialog__footer) {
  padding: 14px 22px 18px;
  border-top: 1px solid #e8eef5;
  background: #fbfdff;
}

.solution-create-dialog-header {
  display: flex;
  align-items: center;
  gap: 11px;
  padding-right: 36px;
}

.solution-create-dialog-icon {
  display: inline-flex;
  width: 34px;
  height: 34px;
  flex: 0 0 34px;
  align-items: center;
  justify-content: center;
  border: 1px solid #bfdbfe;
  border-radius: 9px;
  background: #eff6ff;
  color: #2563eb;
}

.solution-create-dialog-title {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 2px;
}

.solution-create-dialog-title strong {
  color: #172033;
  font-size: 17px;
  font-weight: 800;
  line-height: 1.3;
}

.solution-create-dialog-title small {
  color: #7b8da3;
  font-size: 11px;
  line-height: 1.4;
}

.solution-create-form :deep(.el-form-item) {
  margin-bottom: 18px;
}

.solution-create-form :deep(.el-form-item__label) {
  height: auto;
  margin-bottom: 8px;
  color: #334155;
  font-size: 12px;
  font-weight: 800;
  line-height: 1.35;
}

.solution-create-mode {
  display: grid;
  width: 100%;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.solution-create-mode :deep(.el-radio-button) {
  min-width: 0;
}

.solution-create-mode :deep(.el-radio-button__inner) {
  display: flex;
  width: 100%;
  min-height: 40px;
  align-items: center;
  justify-content: center;
  padding: 0 8px;
  border: 1px solid #dbe5ef !important;
  border-radius: 8px !important;
  background: #fff;
  box-shadow: none !important;
  color: #475569;
  font-size: 12px;
  font-weight: 700;
  line-height: 1.2;
  transition: border-color .16s ease, background-color .16s ease, color .16s ease;
}

.solution-create-mode :deep(.el-radio-button__inner:hover) {
  border-color: #93c5fd !important;
  background: #f8fbff;
  color: #1d4ed8;
}

.solution-create-mode :deep(.el-radio-button__original-radio:checked + .el-radio-button__inner) {
  border-color: #2563eb !important;
  background: #eff6ff;
  box-shadow: 0 0 0 1px #2563eb inset !important;
  color: #1d4ed8;
}

.solution-create-form :deep(.el-input__wrapper),
.solution-create-form :deep(.el-select__wrapper) {
  min-height: 42px;
  padding: 1px 12px;
}

.solution-create-import-drop {
  min-height: 84px;
  flex-direction: row;
  justify-content: flex-start;
  gap: 12px;
  padding: 12px 14px;
  border-color: #bfdbfe;
  border-radius: 9px;
  background: #f8fbff;
}

.solution-create-import-drop strong {
  max-width: 100%;
  overflow: hidden;
  color: #1e293b;
  font-size: 13px;
  font-weight: 750;
  line-height: 1.35;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.solution-create-import-copy {
  display: flex;
  min-width: 0;
  flex: 1;
  flex-direction: column;
  align-items: flex-start;
  gap: 3px;
}

.solution-create-import-drop small {
  color: #64748b;
  font-size: 11px;
  line-height: 1.35;
}

.solution-create-import-icon {
  display: inline-flex;
  width: 42px;
  height: 34px;
  flex: 0 0 42px;
  align-items: center;
  justify-content: center;
  border: 1px solid #bfdbfe;
  border-radius: 8px;
  background: #eff6ff;
  color: #2563eb;
  font-size: 10px;
  font-weight: 850;
  letter-spacing: .3px;
}

.solution-create-file-meta {
  display: flex;
  min-height: 34px;
  align-items: center;
  justify-content: space-between;
  margin-top: 7px;
  padding: 0 10px;
  border: 1px solid #e2e8f0;
  border-radius: 7px;
  background: #f8fafc;
  color: #64748b;
  font-size: 11px;
}

.solution-create-file-meta :deep(.el-button) {
  min-height: 28px;
  padding: 0 4px;
  font-size: 11px;
}

.solution-create-import-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  margin-top: 9px;
  padding: 9px 11px;
  border-radius: 7px;
  background: #f8fafc;
  color: #64748b;
  font-size: 11px;
  line-height: 1.5;
}

.solution-create-import-actions > span {
  min-width: 0;
  flex: 1;
}

.solution-create-import-actions :deep(.el-button) {
  min-height: 28px;
  flex: 0 0 auto;
  padding: 0 2px;
  font-size: 11px;
  font-weight: 750;
}

.solution-create-dialog-shell {
  position: relative;
}

.solution-create-dialog-shell.is-file-dragging {
  outline: 2px solid #60a5fa;
  outline-offset: -8px;
  border-radius: 10px;
}

.solution-create-label-row {
  display: flex;
  min-width: 0;
  flex: 1 1 auto;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.solution-create-excel-item :deep(.el-form-item__label) {
  display: flex;
  width: 100%;
  align-items: center;
  gap: 0;
}

.solution-create-excel-item :deep(.el-form-item__content) {
  display: block;
}

.solution-create-template-button {
  min-height: 28px;
  margin-left: auto;
  padding: 0 10px;
  border-radius: 7px;
  font-size: 11px;
  font-weight: 750;
}

.solution-create-import-drop {
  width: 100%;
  box-sizing: border-box;
  min-height: 104px;
  padding: 15px 16px;
  border: 1.5px dashed #93c5fd;
  border-radius: 11px;
  background: #f7fbff;
  box-shadow: inset 0 0 0 1px rgba(219, 234, 254, .55);
}

.solution-create-import-drop:hover,
.solution-create-import-drop:focus-visible,
.solution-create-import-drop.is-dragging {
  border-color: #2563eb;
  background: #eff6ff;
  box-shadow: inset 0 0 0 1px rgba(147, 197, 253, .6), 0 5px 16px rgba(37, 99, 235, .08);
}

.solution-create-import-icon {
  width: 46px;
  height: 36px;
  border-color: #bbf7d0;
  border-radius: 9px;
  background: #dcfce7;
  color: #15803d;
  font-size: 11px;
}

.solution-create-import-actions {
  display: block;
  margin-top: 8px;
  padding: 0;
  background: transparent;
  color: #718096;
  font-size: 11px;
}

.solution-create-file-meta {
  width: 100%;
  box-sizing: border-box;
  min-height: 32px;
  margin-top: 7px;
  padding: 0 10px;
  border: 1px solid #e2e8f0;
  border-radius: 7px;
  background: #f8fafc;
}

.solution-create-drag-overlay {
  position: absolute;
  z-index: 20;
  inset: -6px 0;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-direction: column;
  gap: 7px;
  border: 2px dashed #2563eb;
  border-radius: 12px;
  background: rgba(239, 246, 255, .96);
  color: #1d4ed8;
  pointer-events: none;
}

.solution-create-drag-overlay strong { font-size: 15px; font-weight: 800; }
.solution-create-drag-overlay small { color: #64748b; font-size: 11px; }

.solution-create-footer {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
}

.solution-create-footer :deep(.el-button) {
  min-width: 76px;
  min-height: 36px;
  margin-left: 0;
  border-radius: 8px;
}

.solution-create-footer :deep(.el-button--primary) {
  min-width: 112px;
}

@media (max-width: 480px) {
  .solution-create-dialog :deep(.el-dialog__header),
  .solution-create-dialog :deep(.el-dialog__body),
  .solution-create-dialog :deep(.el-dialog__footer) {
    padding-right: 16px;
    padding-left: 16px;
  }

  .solution-create-mode :deep(.el-radio-button__inner) {
    padding: 0 5px;
    font-size: 11px;
  }

  .solution-create-import-actions {
    align-items: flex-start;
    flex-direction: column;
    gap: 5px;
  }

  .solution-create-import-actions :deep(.el-button) {
    align-self: flex-start;
  }
}

.solution-template-hint { margin-top: 7px; color: #64748b; font-size: 12px; line-height: 1.5; }

@media (max-width: 760px) {
  .my-solutions { height: auto; min-height: calc(100vh - 84px); overflow: visible; }
  .project-page-header { align-items: flex-start; flex-direction: column; }
  .project-page-header-actions,
  .create-project-button { width: 100%; }
  .create-project-button { justify-content: center; }
}
</style>
