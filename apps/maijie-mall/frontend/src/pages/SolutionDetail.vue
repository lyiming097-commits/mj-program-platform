<template>
  <div ref="solutionDetailRef" class="solution-detail" v-loading="loading" :inert="saving || deletingSolution || importingSolutionExcel || exportingSolution || wordAttachmentBusy">
    <!-- ========== Page Header ========== -->
    <div class="page-header" v-if="projectContext">
      <div class="header-left">
        <el-button class="back-btn" text @click="handleBack">
          <el-icon><ArrowLeft /></el-icon>
        </el-button>
        <div class="header-info">
          <h2 class="page-title">
            <el-icon class="title-icon"><Document /></el-icon>
            {{ sol?.name || opportunity?.name || '项目方案' }}
            <span v-if="sol && !isTemplateMode" class="version-badge">V{{ sol?.version_no ?? 0 }}</span>
            <span v-if="sol && !isTemplateMode" class="review-badge" :class="`is-${sol?.review_status || 'draft'}`">{{ reviewStatusLabel(sol?.review_status) }}</span>
            <el-button
              v-if="sol && !isHistoryLocked"
              class="title-edit-btn"
              text
              circle
              title="编辑方案信息"
              @click="openSolutionInfo"
            >
              <el-icon><EditPen /></el-icon>
            </el-button>
          </h2>
          <div class="header-meta">
            <span
              v-if="!isTemplateMode && (projectCustomerName || projectOpportunityName)"
              class="context-chain"
              @click="goOpportunityDetail"
            >
              <strong>{{ projectCustomerName || '--' }}</strong>
              <el-icon><ArrowRight /></el-icon>
              <strong>{{ projectOpportunityName || '--' }}</strong>
            </span>
            <span v-if="hasDirty" class="header-dirty">{{ isTemplateMode ? '模板工作草稿' : '工作草稿' }}</span>
          </div>
        </div>
        <div v-if="sol" class="solution-document-actions">
        <ClassroomDesignDocuments
          v-if="sol && !isProductBusiness && isDesktopPriceView"
          ref="classroomDesignDocumentsRef"
          :room-name="designDocumentRoomName"
          :shared-template="isCompanyTemplate"
          :model-value="activeDesignDocuments"
          :readonly="isHistoryLocked || saving || !draftReady || draftState === 'conflict'"
          @update:model-value="updateRoomDesignDocuments"
        />
        <SolutionWordAttachments
          v-for="documentType in WORD_DOCUMENT_TYPES"
          :key="documentType.key"
          :document-type="documentType.key"
          :object-id="sol.id"
          :template-mode="isTemplateMode"
          :shared-template="isCompanyTemplate"
          :room-name="wordAttachmentRoomName"
          :product-business="isProductBusiness"
          :model-value="wordAttachmentsForType(activeWordAttachments, documentType.key)"
          :readonly="!canEditWordAttachments || saving"
          :prepare-upload="prepareWordAttachmentUpload"
          @update:model-value="updateRoomWordAttachments(documentType.key, $event)"
          @busy-change="wordAttachmentBusyByType[documentType.key] = $event"
        />
        </div>
      </div>
      <div class="header-actions">
        <SolutionAnomalyReviewAction
          v-if="!isTemplateMode && sol?.version_no > 0"
          :key="sol.id" :solution-id="sol.id" :dirty="hasDirty"
        />
        <div v-if="isHistoryContext" class="history-lock-tools">
          <span>{{ historyEditEnabled ? '编辑已开启' : '已锁定' }}</span>
          <el-button size="small" text class="history-edit-toggle" @click="toggleHistoryEdit">
            {{ historyEditEnabled ? '锁定' : '开启编辑' }}
          </el-button>
        </div>
        <el-button v-if="!isTemplateMode" class="header-opportunity-btn" plain @click="goOpportunityDetail">
          <el-icon><OfficeBuilding /></el-icon>
          查看商机资料
        </el-button>
      </div>
    </div>

    <section v-if="sol" class="working-draft-status" :role="draftError ? 'alert' : 'status'" aria-live="polite">
      <span>{{ draftStatusText }}</span>
      <el-button v-if="draftState === 'error'" size="small" @click="retryWorkingDraft">重试保存</el-button>
      <el-button v-if="draftState === 'load-error' || draftState === 'conflict'" size="small" @click="reloadWorkingDraft">重新读取草稿</el-button>
    </section>
    <el-alert v-if="isCompanyTemplate && !templateAttachmentsSupported" title="公司模板附件共享尚未发布，当前仅可查看。" type="info" :closable="false" show-icon />

    <el-alert v-if="items.some(row => row.snapshot_json?.price_status === 'pending' || row.snapshot_json?.custom_option_product)" title="清单包含待核价定制产品；当前金额为参考报价，导出清单会保留待核价标记。" type="warning" :closable="false" show-icon />
    <!-- Tab bar -->
    <div class="tabs-nav" v-if="projectContext">
      <span class="tab-item" :class="{ on: activeTab === 'detail' }" @click="activeTab = 'detail'">方案详情</span>
      <span class="tab-item" :class="{ on: activeTab === 'summary' }" @click="activeTab = 'summary'">产品汇总</span>
      <span v-if="!isTemplateMode" class="tab-item" :class="{ on: activeTab === 'versions' }" @click="openVersionsTab">版本记录</span>
      <span v-if="!isTemplateMode" class="tab-item" :class="{ on: activeTab === 'logs' }" @click="activeTab = 'logs'">操作历史</span>
    </div>

    <div
      v-if="sol"
      :inert="!draftReady"
      class="solution-detail-workspace"
      :class="{ 'has-preview': selectedPreviewSections.length }"
      v-show="activeTab === 'detail'"
    >
    <main class="solution-body solution-editor-pane">
      <div v-if="!classrooms.length" class="empty-solution-workspace">
        <div class="empty-solution-main">
          <div class="empty-solution-icon"><el-icon><Document /></el-icon></div>
          <div>
            <strong>空白方案</strong>
            <span>{{ isProductBusiness ? '0 种 / 0 件产品' : '0 个教室 · 0 件商品' }}</span>
          </div>
        </div>
        <div class="empty-solution-actions">
          <el-button v-if="!isHistoryLocked" plain @click="openSolutionInfo">
            <el-icon><EditPen /></el-icon>编辑方案信息
          </el-button>
          <el-button
            v-if="isTemplateMode && isTemplateEditable"
            type="primary"
            :loading="saving"
            :disabled="!hasDirty"
            data-ai-action="solution-template.save"
            @click="saveAll"
          >
            <el-icon><Check /></el-icon>保存模板
          </el-button>
          <el-button v-if="!isHistoryProject && !isHistoryLocked" type="primary" @click="isProductBusiness ? openProductPicker('') : openAddClassroom()">
            <el-icon><Plus /></el-icon>{{ isProductBusiness ? '添加产品' : '新建教室' }}
          </el-button>
          <el-button
            v-if="canImportSolution"
            plain
            data-ai-action="solution.excel-import.open"
            @click="openSolutionImportDialog"
          >
            <el-icon><Upload /></el-icon>导入 Excel
          </el-button>
          <el-popconfirm v-if="canDeleteSolution && !isHistoryLocked" title="确定删除此方案?" @confirm="handleDelete">
            <template #reference>
              <el-button type="danger" plain><el-icon><Delete /></el-icon>删除</el-button>
            </template>
          </el-popconfirm>
        </div>
      </div>

      <Teleport v-if="summaryActionsTarget" :to="summaryActionsTarget">
        <footer v-if="classrooms.length" ref="summaryActionsRef" class="summary-actions" aria-label="方案操作">
          <div class="actions-left">
            <el-button type="primary" :loading="saving" :disabled="isHistoryLocked" @click="saveAll" class="btn-save">
              <el-icon><Check /></el-icon>{{ isTemplateMode ? '保存模板' : '保存为新版本' }}
              <span v-if="hasDirty" class="dirty-dot"></span>
            </el-button>
          </div>
          <div class="actions-right">
            <el-popconfirm v-if="canDeleteSolution && !isHistoryLocked" title="确定删除此方案?" @confirm="handleDelete">
              <template #reference>
                <el-button type="danger" plain>
                  <el-icon><Delete /></el-icon>删除
                </el-button>
              </template>
            </el-popconfirm>
            <el-button
              v-if="canImportSolution"
              class="import-solution-trigger"
              plain
              :disabled="importingSolutionExcel"
              data-ai-action="solution.excel-import.open"
              @click="openSolutionImportDialog"
            >
              <el-icon><Upload /></el-icon>
              <span>导入 Excel</span>
            </el-button>
            <el-button
              v-if="authStore.hasPermission('solution.export')"
              class="export-solution-trigger"
              plain
              :disabled="!sol || exportingSolution"
              @click="openExportDialog"
            >
              <el-icon><Download /></el-icon>
              <span>导出 Excel</span>
            </el-button>
          </div>
        </footer>
      </Teleport>

      <div v-if="showTempConversionPanel" class="conversion-panel">
        <div>
          <strong>待转正式产品</strong>
          <span>当前商机已进入{{ stageLabel(sol.opportunity_stage) }}，建议把方案中的临时商品提交给商品管理员补齐资料并纳入正式产品库。</span>
        </div>
        <el-button type="warning" plain @click="router.push('/temp-products')">
          进入临时商品页
        </el-button>
      </div>

      <!-- ========== Classroom Sections ========== -->
      <div class="classrooms-section" :class="{ 'is-product-business': isProductBusiness }" v-if="classrooms.length">
        <div ref="classroomToolbarRef" class="classroom-toolbar">
          <div class="toolbar-left">
            <div class="toolbar-title">{{ isProductBusiness ? '产品清单' : '教室清单' }}</div>
            <span class="toolbar-count">
              {{ isProductBusiness ? `${items.length} 种 / ${totalItemQty} 件` : `${classrooms.length} 类 / ${totalRoomCount} 间 / ${items.length} 种 / ${totalItemQty} 件` }}
            </span>
            <div class="toolbar-fee" :class="{ 'is-disabled': isHistoryLocked }">
              <span>费用</span>
              <el-input-number
                v-model="quoteTargets.fee"
                :min="0"
                :precision="2"
                :step="1"
                :controls="false"
                size="small"
                class="toolbar-fee-input"
                placeholder="请输入"
                :disabled="isHistoryLocked"
                aria-label="方案费用"
                @update:model-value="onListFeeChange"
              />
            </div>
          </div>
          <div class="toolbar-right">
            <template v-if="isProductBusiness">
              <el-popover
                placement="bottom-end"
                trigger="click"
                :width="300"
                popper-class="column-visibility-popover"
              >
                <template #reference>
                  <el-button
                    class="column-visibility-trigger"
                    plain
                    title="逐项设置字段显示"
                    aria-label="逐项设置字段显示"
                  >
                    <el-icon><EyeOff /></el-icon>
                    <span>字段设置</span>
                  </el-button>
                </template>
                <div class="column-visibility-panel">
                  <div class="column-visibility-panel-head">
                    <strong>字段显示</strong>
                    <div class="column-visibility-panel-actions">
                      <el-button text size="small" :disabled="isDefaultSolutionColumnOrder" @click="resetSolutionColumnOrder">还原排序</el-button>
                      <el-button
                        text
                        size="small"
                        :disabled="!hiddenSolutionColumns.length"
                        @click="showAllSolutionColumns"
                      >全部显示</el-button>
                    </div>
                  </div>
                  <TransitionGroup name="column-sort" tag="div" class="column-visibility-list">
                    <div
                      v-for="column in availableSolutionColumns"
                      :key="column.key"
                      class="column-visibility-option"
                      :class="{
                        'is-hidden': !isSolutionColumnVisible(column.key),
                        'is-dragging': draggingSolutionColumnKey === column.key,
                      }"
                      draggable="true"
                      @click="handleSolutionColumnCardClick(column.key)"
                      @dragstart="startSolutionColumnDrag(column.key, $event)"
                      @dragover.prevent="reorderSolutionColumnDuringDrag(column.key, $event)"
                      @drop.prevent="finishSolutionColumnDrag"
                      @dragend="finishSolutionColumnDrag"
                      role="button"
                      tabindex="0"
                      @keydown.enter="toggleSolutionColumn(column.key)"
                    >
                      <span
                        class="column-drag-handle"
                        title="拖动调整字段顺序"
                        aria-label="拖动调整字段顺序"
                      ><GripVertical :size="15" /></span>
                      <span>{{ solutionColumnLabel(column.key) }}</span>
                      <component :is="isSolutionColumnVisible(column.key) ? Eye : EyeOff" :size="15" />
                    </div>
                  </TransitionGroup>
                  <div v-if="hiddenSolutionColumns.length" class="column-visibility-note">
                    已隐藏：{{ hiddenSolutionColumnLabels.join('、') }}
                  </div>
                </div>
              </el-popover>
              <el-button
                class="quick-pricing-trigger"
                plain
                :disabled="isHistoryLocked"
                @click="openQuickPricing"
              >
                <el-icon><Zap /></el-icon>
                <span>快捷操作</span>
              </el-button>
              <el-radio-group
                v-model="pricingDirection"
                class="pricing-direction-switch"
                size="small"
                :disabled="isHistoryLocked"
                aria-label="价格修改方向"
              >
                <el-radio-button value="forward" title="修改后尽量向右计算">正向</el-radio-button>
                <el-radio-button value="reverse" title="修改后尽量向左反算">反向</el-radio-button>
              </el-radio-group>
            </template>
            <el-button
              class="section-collapse-button"
              plain
              size="small"
              :aria-expanded="!classroomListCollapsed"
              @click="classroomListCollapsed = !classroomListCollapsed"
            >
              <component :is="classroomListCollapsed ? ChevronDown : ChevronUp" :size="15" />
              {{ classroomListCollapsed ? '展开' : '收起' }}
            </el-button>
            <el-button
              v-if="!isHistoryProject"
              type="primary"
              plain
              class="btn-add-room"
              @click="isProductBusiness ? openProductPicker('') : openAddClassroom()"
            >
              <el-icon><Plus /></el-icon>{{ isProductBusiness ? '添加产品' : '新建教室' }}
            </el-button>
          </div>
        </div>

        <section v-if="!isProductBusiness" v-show="!classroomListCollapsed" class="classroom-overview-panel" aria-label="全部教室汇总">
          <div class="classroom-overview-scroll">
            <div class="classroom-overview-table" :class="{ 'has-admin-prices': showAdminPrices, 'has-auxiliary-fees': isDesktopPriceView }" :style="{ '--classroom-salesperson-metric-count': pricingGroupHeaders[0].metrics.length }" role="table" aria-label="全部教室报价汇总">
              <div class="classroom-overview-row classroom-overview-header" role="row">
                <div class="classroom-overview-room" role="columnheader">教室</div>
                <div class="classroom-overview-group" role="columnheader">业务员</div>
                <div class="classroom-overview-group" role="columnheader">经销商</div>
                <div class="classroom-overview-group" role="columnheader">预算</div>
              </div>
              <div class="classroom-overview-row classroom-overview-metric-header" role="row">
                <div class="classroom-overview-room" role="columnheader" aria-label="报价字段" />
                <div v-for="group in pricingGroupHeaders" :key="`metric-header-${group.key}`" class="classroom-overview-cell classroom-room-group" role="columnheader">
                  <div v-for="metric in group.metrics" :key="metric.key" class="classroom-metric-header-label">{{ metric.label }}</div>
                </div>
              </div>
              <div v-if="!selectedRoomName" class="classroom-overview-row classroom-overview-target-row" role="row">
                <div class="classroom-overview-room" role="rowheader"><strong>目标合计</strong></div>
                <div class="classroom-overview-cell classroom-room-group classroom-target-metric-group classroom-target-salesperson-group" role="cell">
                  <div v-for="metric in pricingGroupHeaders[0].metrics" :key="`target-salesperson-${metric.key}`" class="classroom-target-slot">
                    <span v-if="metric.key === 'unitCost' || metric.key === 'unitFactory'" class="classroom-target-dash">—</span>
                    <el-input-number
                      v-else-if="metric.key === 'roomCount'"
                      v-model="quoteTargets.classroom_count"
                      :min="1"
                      :max="999999"
                      :precision="0"
                      :controls="false"
                      :disabled="isHistoryLocked"
                      @update:model-value="markQuoteTargetDirty"
                    />
                    <el-input-number
                      v-else-if="metric.key === 'auxiliaryAmount'"
                      v-model="quoteTargets.salesperson.auxiliary_amount"
                      :min="0"
                      :precision="2"
                      :controls="false"
                      :disabled="isHistoryLocked"
                      aria-label="目标辅助费用"
                      @update:model-value="markQuoteTargetDirty"
                    />
                    <div v-else-if="metric.key === 'margin'" class="target-rate-input">
                      <el-input-number v-model="quoteTargets.salesperson.margin" :min="-100" :max="100" :precision="2" :controls="false" :disabled="isHistoryLocked" @update:model-value="markQuoteTargetDirty" />
                      <b>%</b>
                    </div>
                    <strong v-else class="classroom-target-value">{{ formatTargetMetric('salesperson', metric.key, metric.type) }}</strong>
                  </div>
                </div>
                <div class="classroom-overview-cell classroom-room-group classroom-target-metric-group classroom-target-dealer-group" role="cell">
                  <div v-for="metric in pricingGroupHeaders[1].metrics" :key="`target-dealer-${metric.key}`" class="classroom-target-slot">
                    <div v-if="metric.key === 'margin'" class="target-rate-input">
                      <el-input-number v-model="quoteTargets.dealer.margin" :min="-100" :max="100" :precision="2" :controls="false" :disabled="isHistoryLocked" @update:model-value="markQuoteTargetDirty" />
                      <b>%</b>
                    </div>
                    <strong v-else class="classroom-target-value">{{ formatTargetMetric('dealer', metric.key, metric.type) }}</strong>
                  </div>
                </div>
                <div class="classroom-overview-cell classroom-room-group classroom-target-metric-group classroom-target-budget-group" role="cell">
                  <div v-for="metric in pricingGroupHeaders[2].metrics" :key="`target-budget-${metric.key}`" class="classroom-target-slot">
                    <el-input-number v-if="metric.key === 'bidAmount'" v-model="bidPriceInput" :min="0" :precision="2" :step="10000" :controls="false" :disabled="isHistoryLocked" @update:model-value="onTargetBidAmountChange" />
                    <div v-else-if="metric.key === 'discountRate'" class="target-rate-input">
                      <el-input-number v-model="proposalDiscountPercent" :min="0" :max="100" :precision="2" :step="1" :controls="false" :disabled="isHistoryLocked" @update:model-value="markDirty('proposalDiscount')" />
                      <b>%</b>
                    </div>
                    <strong v-else class="classroom-target-value">{{ formatTargetMetric('budget', metric.key, metric.type) }}</strong>
                  </div>
                </div>
              </div>
              <div v-if="!selectedRoomName" class="classroom-overview-row classroom-overview-total-row" role="row">
                <div class="classroom-overview-room" role="rowheader"><strong>方案合计</strong><small>{{ classrooms.length }} 个教室 · {{ totalRoomCount }} 间</small><small v-if="!isDesktopPriceView && auxiliarySolutionTotal > 0">辅助费用 ¥{{ formatPrice(auxiliarySolutionTotal) }}</small></div>
                <div v-for="group in planPricingGroups" :key="`plan-${group.key}`" class="classroom-overview-cell classroom-room-group" role="cell">
                  <div v-for="metric in group.metrics" :key="metric.label" class="classroom-room-metric"><strong>{{ metric.type === 'rate' ? `${formatRate(metric.value)}%` : metric.type === 'count' ? formatQuantityTotal(metric.value) : `¥${formatPrice(metric.value)}` }}</strong></div>
                </div>
              </div>
              <template v-for="(room, roomIndex) in classrooms" :key="room.name">
                <div v-if="!selectedRoomName || selectedRoomName === room.name" class="classroom-overview-row classroom-overview-room-row" :class="{ active: selectedRoomName === room.name }" role="row" tabindex="0" @click="toggleRoom(room.name)" @keydown.enter="toggleRoom(room.name)">
                  <div class="classroom-overview-room" role="rowheader">
                    <span class="classroom-overview-index">{{ roomIndex + 1 }}</span>
                    <div class="classroom-overview-room-name"><strong>{{ room.name }}</strong><small>{{ getRoomItems(room.name).length }} 种 / {{ getRoomItemQty(room.name) }} 件</small></div>
                    <div class="classroom-overview-room-actions" @click.stop>
                      <div class="chip-room-count-control"><span>间数</span><el-input-number v-model="roomCounts[room.name]" :min="1" :max="999" size="small" :disabled="isHistoryLocked" @update:model-value="onRoomCountChange(room.name, $event)" /></div>
                      <el-button
                        class="classroom-number-button"
                        text
                        size="small"
                        :aria-label="`设置${room.name}的教室号`"
                        :title="`教室号：已填写 ${roomNumberFilledCount(room.name)} / ${getRoomCount(room.name)}`"
                        data-ai-action="solution.classroom-numbers.open"
                        @click="openRoomNumbers(room.name)"
                      >
                        <Hash :size="12" />
                        <span>教室号</span>
                        <b>{{ roomNumberFilledCount(room.name) }}/{{ getRoomCount(room.name) }}</b>
                      </el-button>
                      <div v-if="room.name !== '未分组'" class="classroom-row-actions">
                        <el-tooltip v-if="!isHistoryProject" content="复制教室及全部商品">
                          <el-button class="classroom-row-icon classroom-row-copy" text size="small" aria-label="复制教室" title="复制教室" @click="openCopyClassroom(room.name)"><el-icon><CopyDocument /></el-icon></el-button>
                        </el-tooltip>
                        <el-popconfirm v-if="!isHistoryLocked" title="确定删除此教室及其所有商品?" @confirm="deleteClassroom(room.name)">
                          <template #reference>
                            <el-button class="classroom-row-icon classroom-row-delete" text size="small" aria-label="删除教室" title="删除教室"><el-icon><Delete /></el-icon></el-button>
                          </template>
                        </el-popconfirm>
                      </div>
                      <el-button class="classroom-row-toggle" text size="small" :title="selectedRoomName === room.name ? '收起教室方案' : '展开教室方案'" @click="toggleRoom(room.name)"><component :is="selectedRoomName === room.name ? ChevronUp : ChevronDown" :size="14" />{{ selectedRoomName === room.name ? '收起' : '展开' }}</el-button>
                    </div>
                  </div>
                  <div v-for="group in roomPricingGroups(room.name)" :key="group.key" class="classroom-overview-cell classroom-room-group" role="cell">
                    <div v-for="metric in group.metrics" :key="metric.label" class="classroom-room-metric"><strong>{{ metric.value == null ? '—' : metric.type === 'rate' ? `${formatRate(metric.value)}%` : metric.type === 'count' ? formatQuantityTotal(metric.value) : `¥${formatPrice(metric.value)}` }}</strong></div>
                  </div>
                </div>
              </template>
            </div>
          </div>
        </section>

        <div v-if="activeClassroom" v-show="!classroomListCollapsed" :key="activeClassroom.name" ref="solutionTablePanelRef" class="classroom-detail-panel">
          <div v-if="!isProductBusiness" class="classroom-header">
            <div class="classroom-header-left">
              <div class="classroom-icon-wrap">
                <el-icon :size="18"><School /></el-icon>
              </div>
              <span class="classroom-title">{{ activeClassroom.name }}</span>
              <el-button
                v-if="activeClassroom.name !== '未分组' && !isHistoryLocked"
                text
                circle
                title="修改教室名称"
                aria-label="修改教室名称"
                @click="openRenameClassroom(activeClassroom.name)"
              >
                <el-icon><EditPen /></el-icon>
              </el-button>
              <el-tag size="small" type="info" effect="plain" round>
                {{ getRoomCount(activeClassroom.name) > 1
                  ? `${getRoomItems(activeClassroom.name).length} 种 / 单间 ${getRoomItemQty(activeClassroom.name)} 件 / 共 ${getRoomTotalQty(activeClassroom.name)} 件`
                  : `${getRoomItems(activeClassroom.name).length} 种 / ${getRoomItemQty(activeClassroom.name)} 件` }}
              </el-tag>
              <el-button
                v-if="!isHistoryProject"
                type="primary"
                size="small"
                class="classroom-add-product"
                @click="openProductPicker(activeClassroom.name)"
              >
                <el-icon><Plus /></el-icon>添加产品
              </el-button>
              <div class="classroom-table-tools">
                <el-popover
                  placement="bottom-start"
                  trigger="click"
                  :width="300"
                  popper-class="column-visibility-popover"
                >
                  <template #reference>
                    <el-button
                      class="column-visibility-trigger"
                      plain
                      title="逐项设置字段显示"
                      aria-label="逐项设置字段显示"
                    >
                      <el-icon><EyeOff /></el-icon>
                      <span>字段设置</span>
                    </el-button>
                  </template>
                  <div class="column-visibility-panel">
                    <div class="column-visibility-panel-head">
                      <strong>字段显示</strong>
                      <div class="column-visibility-panel-actions">
                        <el-button text size="small" :disabled="isDefaultSolutionColumnOrder" @click="resetSolutionColumnOrder">还原排序</el-button>
                        <el-button
                          text
                          size="small"
                          :disabled="!hiddenSolutionColumns.length"
                          @click="showAllSolutionColumns"
                        >全部显示</el-button>
                      </div>
                    </div>
                    <TransitionGroup name="column-sort" tag="div" class="column-visibility-list">
                      <div
                        v-for="column in availableSolutionColumns"
                        :key="column.key"
                        class="column-visibility-option"
                        :class="{
                          'is-hidden': !isSolutionColumnVisible(column.key),
                          'is-dragging': draggingSolutionColumnKey === column.key,
                        }"
                        draggable="true"
                        @click="handleSolutionColumnCardClick(column.key)"
                        @dragstart="startSolutionColumnDrag(column.key, $event)"
                        @dragover.prevent="reorderSolutionColumnDuringDrag(column.key, $event)"
                        @drop.prevent="finishSolutionColumnDrag"
                        @dragend="finishSolutionColumnDrag"
                        role="button"
                        tabindex="0"
                        @keydown.enter="toggleSolutionColumn(column.key)"
                      >
                        <span
                          class="column-drag-handle"
                          title="拖动调整字段顺序"
                          aria-label="拖动调整字段顺序"
                        ><GripVertical :size="15" /></span>
                        <span>{{ solutionColumnLabel(column.key) }}</span>
                        <component :is="isSolutionColumnVisible(column.key) ? Eye : EyeOff" :size="15" />
                      </div>
                    </TransitionGroup>
                    <div v-if="hiddenSolutionColumns.length" class="column-visibility-note">
                      已隐藏：{{ hiddenSolutionColumnLabels.join('、') }}
                    </div>
                  </div>
                </el-popover>
                <el-button
                  class="quick-pricing-trigger"
                  plain
                  :disabled="isHistoryLocked"
                  @click="openQuickPricing"
                >
                  <el-icon><Zap /></el-icon>
                  <span>快捷操作</span>
                </el-button>
                <el-radio-group
                  v-model="pricingDirection"
                  class="pricing-direction-switch"
                  size="small"
                  :disabled="isHistoryLocked"
                  aria-label="价格修改方向"
                >
                  <el-radio-button value="forward" title="修改后尽量向右计算">正向</el-radio-button>
                  <el-radio-button value="reverse" title="修改后尽量向左反算">反向</el-radio-button>
                </el-radio-group>
                <el-popover
                  v-if="pricingLinkGroups.length"
                  placement="bottom-end"
                  trigger="click"
                  :width="380"
                  popper-class="pricing-link-popover"
                >
                  <template #reference>
                    <el-button
                      class="pricing-link-trigger"
                      plain
                      :disabled="isHistoryLocked"
                      title="设置统一联动目标"
                      aria-label="设置统一联动目标"
                    >
                      <el-icon><Link2 /></el-icon>
                      <span>联动设置</span>
                      <em>{{ pricingLinkGroups.length }}</em>
                    </el-button>
                  </template>
                  <div class="pricing-link-panel">
                    <div class="pricing-link-panel-head">
                      <strong>统一联动设置</strong>
                      <span>{{ pricingDirection === 'forward' ? '正向默认' : '反向默认' }}</span>
                    </div>
                    <div v-for="group in pricingLinkGroups" :key="group.key" class="pricing-link-group">
                      <span>{{ group.label }}</span>
                      <el-radio-group
                        :model-value="group.value"
                        size="small"
                        :disabled="isHistoryLocked"
                        @update:model-value="value => setPricingLinkGroup(group.key, value)"
                      >
                        <el-radio-button
                          v-for="option in group.options"
                          :key="option.value"
                          :value="option.value"
                          :title="option.title"
                        >{{ option.label }}</el-radio-button>
                      </el-radio-group>
                    </div>
                  </div>
                </el-popover>
              </div>
              <el-tag
                v-if="solutionKeyword.trim()"
                size="small"
                type="success"
                effect="plain"
                round
              >
                命中 {{ getVisibleRoomItems(activeClassroom.name).length }} 项
              </el-tag>
            </div>
          </div>

          <div class="classroom-body">
            <p v-if="isDesktopPriceView && canEditSolutionItemOrder" class="solution-sort-instructions-hidden" id="solution-sort-instructions">
              拖动手柄可跨分类移动；键盘空格选中、↑↓选择位置、回车放置、Esc取消。
            </p>
            <span class="solution-sort-announcement" role="status" aria-live="polite">{{ itemReorder.announcement.value }}</span>
            <el-table
              :key="solutionTableLayoutKey"
              ref="solutionTableRef"
              :data="activeSolutionTableRows"
              :row-key="solutionTableRowKey"
              border
              stripe
              table-layout="fixed"
              :height="isDesktopPriceView ? solutionTableHeight : undefined"
              :max-height="isDesktopPriceView ? undefined : solutionTableMaxHeight"
              scrollbar-always-on
              show-overflow-tooltip
              size="small"
              class="solution-table"
              :class="{ 'template-detail-table': isDesktopTemplate }"
              @dragover="itemReorder.over"
              @drop="itemReorder.drop"
              @click.capture="itemReorder.click"
              show-summary
              :summary-method="solutionTableSummary"
              :span-method="solutionTableSpanMethod"
              :header-cell-class-name="solutionTableHeaderCellClassName"
              :row-class-name="solutionTableRowClassName"
              :cell-class-name="solutionTableCellClassName"
              :empty-text="solutionKeyword.trim() ? '未找到匹配商品' : (isProductBusiness ? '暂无产品，请点击上方“添加产品”' : '暂无教室分类或商品，请点击上方操作')"
            >
              <template v-for="column in orderedVisibleSolutionColumns" :key="column.key">
              <el-table-column v-if="column.key === 'index' && isSolutionColumnVisible('index')" column-key="index" label="序号" width="82" align="center">
                <template #header><div class="solution-column-header has-visibility-toggle"><span>序号</span><ColumnVisibilityToggle column-key="index" label="序号" /></div></template>
                <template #default="{row, $index}">
                  <div v-if="isClassroomCategoryRow(row)" class="classroom-inline-category-row" :data-solution-sort-key="solutionTableRowKey(row)">
                    <span class="classroom-inline-category-code">{{ row.__category.code }}</span>
                    <strong>{{ row.__category.name }}</strong>
                    <span class="classroom-inline-category-count">{{ row.__categoryCount }} 种 / {{ row.__categoryQuantity }} 件</span>
                    <template v-if="categoryRowShowsActions(row) && !isSolutionColumnVisible('model')">
                      <el-button
                        v-if="!isHistoryProject"
                        type="primary"
                        plain
                        size="small"
                        :aria-label="`添加产品到${row.__category.name}`"
                        @click.stop="openProductPicker(activeClassroom.name, row.__categoryAssignment)"
                      ><el-icon><Plus /></el-icon>添加</el-button>
                    </template>
                  </div>
                  <span v-else>{{ isProductBusiness ? solutionTablePageStart + $index + 1 : classroomItemDisplayIndex(row) }}</span>
                </template>
              </el-table-column>
              <el-table-column
                v-if="column.key === 'product' && isSolutionColumnVisible('product')"
                column-key="product"
                label="产品名称+图片"
                min-width="300"
                :fixed="isSolutionColumnFrozen('product') ? 'left' : false"
              >
                <template #header>
                  <div class="solution-product-column-header">
                    <el-input
                      v-model="solutionKeyword"
                      clearable
                      class="solution-column-filter"
                      placeholder="搜索商品、型号、品牌或备注"
                    >
                      <template #prefix><el-icon><Search /></el-icon></template>
                    </el-input>
                    <button
                      type="button"
                      class="column-freeze-toggle"
                      :class="{ active: isSolutionColumnFrozen('product') }"
                      :title="isSolutionColumnFrozen('product') ? '取消冻结产品列' : '冻结产品列'"
                      :aria-label="isSolutionColumnFrozen('product') ? '取消冻结产品列' : '冻结产品列'"
                      :aria-pressed="isSolutionColumnFrozen('product')"
                      @click.stop="toggleSolutionColumnFreeze('product')"
                    >
                      <Pin :size="13" />
                    </button>
                  </div>
                </template>
                <template #default="{row}">
                  <div v-if="isClassroomCategoryRow(row) && !isSolutionColumnVisible('index')" class="classroom-inline-category-row" :data-solution-sort-key="solutionTableRowKey(row)">
                    <span class="classroom-inline-category-code">{{ row.__category.code }}</span>
                    <strong>{{ row.__category.name }}</strong>
                    <span class="classroom-inline-category-count">{{ row.__categoryCount }} 种 / {{ row.__categoryQuantity }} 件</span>
                    <template v-if="categoryRowShowsActions(row) && !isSolutionColumnVisible('model')">
                      <el-button
                        v-if="!isHistoryProject"
                        type="primary"
                        plain
                        size="small"
                        :aria-label="`添加产品到${row.__category.name}`"
                        @click.stop="openProductPicker(activeClassroom.name, row.__categoryAssignment)"
                      ><el-icon><Plus /></el-icon>添加</el-button>
                    </template>
                  </div>
                  <div v-else-if="!isClassroomCategoryRow(row)" class="item-product" :data-solution-sort-key="solutionTableRowKey(row)">
                    <button
                      v-if="isDesktopPriceView && canEditSolutionItemOrder && canReorderSolutionItem(row)"
                      type="button"
                      class="solution-item-drag-handle"
                      :data-solution-sort-key="solutionTableRowKey(row)"
                      :aria-label="`移动产品：${row.snapshot_json?.name || row.product_name || '产品'}`"
                      :aria-pressed="itemReorder.source.value === row"
                      aria-describedby="solution-sort-instructions"
                      title="拖动排序；空格选中后可用方向键选择位置"
                      :disabled="!canSortSolutionItems"
                      :draggable="canSortSolutionItems"
                      @dragstart.stop="itemReorder.start(row, $event)"
                      @dragend="itemReorder.end"
                      @keydown="itemReorder.keydown(row, $event)"
                      @click.stop
                    ><GripVertical :size="16" /></button>
                    <span
                      v-else-if="isDesktopPriceView && canEditSolutionItemOrder"
                      class="solution-item-drag-placeholder"
                      aria-hidden="true"
                    ></span>
                    <div class="item-img">
                      <el-image v-if="itemImage(row)" :src="itemImage(row)" :fit="isDesktopTemplate ? 'contain' : 'cover'">
                        <template #error>
                          <div class="item-img-pl"><el-icon><PictureFilled /></el-icon></div>
                        </template>
                      </el-image>
                      <div v-else class="item-img-pl" :class="{ 'is-custom-option': row.snapshot_json?.custom_option_product }">
                        <span v-if="row.snapshot_json?.custom_option_product">需要定制</span>
                        <el-icon v-else><PictureFilled /></el-icon>
                      </div>
                    </div>
                    <div class="item-main">
                      <div class="product-name-line">
                        <div class="product-name-content">
                          <el-button type="primary" link class="product-link" @click="goProduct(row)">
                            {{ row.snapshot_json?.name || '--' }}
                          </el-button>
                          <button
                            v-if="isTempProductRow(row)"
                            type="button"
                            class="temp-product-badge"
                            :class="{ actionable: canEditTempProducts && !isHistoryLocked }"
                            :title="canEditTempProducts && !isHistoryLocked ? '补充资料或申请入库' : '临时产品'"
                            @click.stop="openSolutionTempEdit(row)"
                          >
                            临时产品
                          </button>
                          <button
                            v-if="row.snapshot_json?.import_unmatched"
                            class="import-unmatched-badge"
                            type="button"
                            data-ai-action="solution.import-match"
                            title="点击选择商城商品或临时产品替换此行"
                            aria-label="等待商品匹配，点击选择商品"
                            @click.stop="openImportMatchPicker(row)"
                          >
                            等待商品匹配
                          </button>
                          <button
                            v-else-if="row.snapshot_json?.import_parameter_unmatched"
                            class="import-unmatched-badge is-parameter"
                            type="button"
                            data-ai-action="solution.import-parameter-match"
                            title="商品已匹配，点击选择参数处理方式"
                            aria-label="等待参数匹配，点击选择参数"
                            @click.stop="openImportParameterMatch(row)"
                          >
                            等待参数匹配
                          </button>
                        </div>
                        <el-button
                          v-if="canReplaceSolutionItem(row)"
                          type="primary"
                          plain
                          size="small"
                          class="row-replace-button"
                          title="选择其他商品替换当前行"
                          :aria-label="`替换${row.snapshot_json?.name || row.product_name || '当前产品'}`"
                          data-ai-action="solution.item.replace"
                          @click.stop="openProductReplacement(row)"
                        >
                          <RefreshCw :size="12" />
                          <span>替换</span>
                        </el-button>
                      </div>
                    </div>
                  </div>
                </template>
              </el-table-column>
              <el-table-column
                v-if="column.key === 'parameter' && isSolutionColumnVisible('parameter')"
                column-key="parameter"
                label="参数"
                min-width="118"
                align="center"
              >
                <template #header>
                  <div class="solution-column-header has-visibility-toggle">
                    <span>参数</span>
                    <ColumnVisibilityToggle column-key="parameter" label="参数" />
                  </div>
                </template>
                <template #default="{row}">
                  <el-popover
                    v-if="!isClassroomCategoryRow(row)"
                    placement="right"
                    :width="420"
                    trigger="hover"
                    :show-after="220"
                    :hide-after="80"
                    popper-class="solution-parameter-popper"
                  >
                    <template #reference>
                      <el-button
                        link
                        type="primary"
                        class="solution-parameter-trigger"
                        :aria-label="`查看${row.snapshot_json?.name || row.product_name || '产品'}参数`"
                        data-ai-action="solution.item-parameter.open"
                        @click.stop="openItemParameter(row)"
                      >查看参数</el-button>
                    </template>
                    <div class="solution-parameter-preview">
                      <header>
                        <strong>{{ row.snapshot_json?.name || row.product_name || '产品参数' }}</strong>
                        <el-button
                          v-if="!isHistoryLocked"
                          link
                          type="primary"
                          data-ai-action="solution.item-parameter.edit"
                          @click="openItemParameter(row)"
                        >编辑参数</el-button>
                      </header>
                      <ol v-if="solutionParameterItems(row).length">
                        <li v-for="(item, index) in solutionParameterItems(row)" :key="`${index}-${item}`">
                          <span>{{ index + 1 }}</span>
                          <p>{{ item }}</p>
                        </li>
                      </ol>
                      <p v-else class="solution-parameter-empty">暂无参数</p>
                    </div>
                  </el-popover>
                </template>
              </el-table-column>
              <el-table-column v-if="column.key === 'model' && isSolutionColumnVisible('model')" column-key="model" label="型号" :min-width="isDesktopTemplate ? 180 : 85" align="center">
                <template #header><div class="solution-column-header has-visibility-toggle"><span>型号</span><ColumnVisibilityToggle column-key="model" label="型号" /></div></template>
                <template #default="{row}">
                  <div v-if="isClassroomCategoryRow(row)" class="classroom-inline-category-actions">
                    <template v-if="categoryRowShowsActions(row)">
                      <el-button
                        v-if="!isHistoryProject"
                        type="primary"
                        plain
                        size="small"
                        :aria-label="`添加产品到${row.__category.name}`"
                        @click.stop="openProductPicker(activeClassroom.name, row.__categoryAssignment)"
                      ><el-icon><Plus /></el-icon>添加</el-button>
                    </template>
                  </div>
                  <span v-else class="cell-text">{{ row.snapshot_json?.model || '--' }}</span>
                </template>
              </el-table-column>
              <el-table-column v-if="column.key === 'kingdeeCode' && isSolutionColumnVisible('kingdeeCode')" column-key="kingdeeCode" label="金蝶代码" min-width="140" align="center" show-overflow-tooltip>
                <template #header><div class="solution-column-header has-visibility-toggle"><span>金蝶代码</span><ColumnVisibilityToggle column-key="kingdeeCode" label="金蝶代码" /></div></template>
                <template #default="{row}"><span class="cell-text">{{ row.snapshot_json?.kingdee_code || '--' }}</span></template>
              </el-table-column>
              <el-table-column
                v-if="column.key === 'brand' && isSolutionColumnVisible('brand')"
                column-key="brand"
                label="品牌"
                min-width="75"
                align="center"
                :fixed="isSolutionColumnFrozen('brand') ? 'left' : false"
              >
                <template #header>
                  <div class="solution-column-header has-freeze-toggle">
                    <span>品牌</span>
                    <button
                      type="button"
                      class="column-freeze-toggle"
                      :class="{ active: isSolutionColumnFrozen('brand') }"
                      :title="isSolutionColumnFrozen('brand') ? '取消冻结品牌列' : '冻结品牌列'"
                      :aria-label="isSolutionColumnFrozen('brand') ? '取消冻结品牌列' : '冻结品牌列'"
                      :aria-pressed="isSolutionColumnFrozen('brand')"
                      @click.stop="toggleSolutionColumnFreeze('brand')"
                    >
                      <Pin :size="13" />
                    </button>
                  </div>
                </template>
                <template #default="{row}">
                  <el-tag v-if="row.snapshot_json?.brand" size="small" type="info" effect="plain">
                    {{ row.snapshot_json?.brand }}
                  </el-tag>
                  <span v-else class="cell-text muted">--</span>
                </template>
              </el-table-column>
              <el-table-column v-if="column.key === 'ownership' && isSolutionColumnVisible('ownership')" column-key="ownership" label="产品属性" min-width="90" align="center">
                <template #header><div class="solution-column-header has-visibility-toggle"><span>产品属性</span><ColumnVisibilityToggle column-key="ownership" label="产品属性" /></div></template>
                <template #default="{row}">
                  <el-tag size="small" :type="productOwnership(row) === '外购' ? 'warning' : 'success'" effect="plain">
                    {{ productOwnership(row) }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column v-if="column.key === 'customization' && isSolutionColumnVisible('customization')" column-key="customization" label="定制属性" min-width="120" align="center">
                <template #header><div class="solution-column-header has-visibility-toggle"><span>定制属性</span><ColumnVisibilityToggle column-key="customization" label="定制属性" /></div></template>
                <template #default="{row}">
                  <div class="customization-cell">
                    <el-button
                      size="small"
                      :type="row.snapshot_json?.quote_customization?.enabled ? 'primary' : 'default'"
                      :disabled="isHistoryLocked"
                      @click="openQuoteCustomization(row, true)"
                    >是</el-button>
                    <el-button
                      size="small"
                      :type="row.snapshot_json?.quote_customization?.enabled ? 'default' : 'primary'"
                      :disabled="isHistoryLocked"
                      @click="disableQuoteCustomization(row)"
                    >否</el-button>
                    <el-button
                      v-if="row.snapshot_json?.quote_customization?.enabled"
                      link type="primary" size="small" @click="openQuoteCustomization(row, false)"
                    >详情</el-button>
                  </div>
                </template>
              </el-table-column>
              <el-table-column v-if="column.key === 'optionSelection' && isSolutionColumnVisible('optionSelection')" column-key="optionSelection" label="选购详情" min-width="120" align="center">
                <template #header><div class="solution-column-header has-visibility-toggle"><span>选购详情</span><ColumnVisibilityToggle column-key="optionSelection" label="选购详情" /></div></template>
                <template #default="{row}">
                  <span v-if="row.snapshot_json?.option_component" class="cell-text muted">--</span>
                  <el-button
                    v-else
                    link
                    type="primary"
                    size="small"
                    @click="openOptionSelection(row)"
                  >{{ optionSelectionSummary(row) ? '查看选购' : '未选购' }}</el-button>
                </template>
              </el-table-column>
              <el-table-column v-if="column.key === 'quantity' && isSolutionColumnVisible('quantity')" prop="quantity" column-key="quantity" class-name="summary-quantity-column" :label="isProductBusiness ? '数量' : '单间数量'" min-width="95" align="center">
                <template #header><div class="solution-column-header has-visibility-toggle"><span>{{ solutionColumnLabel('quantity') }}</span><ColumnVisibilityToggle column-key="quantity" :label="solutionColumnLabel('quantity')" /></div></template>
                <template #default="{row}">
                  <el-input-number
                    v-model="row.quantity"
                    :min="SOLUTION_QUANTITY_MIN"
                    :step="SOLUTION_QUANTITY_STEP"
                    size="small"
                    class="table-input"
                    controls-position="right"
                    :disabled="isHistoryLocked"
                    @change="onQuantityChange(row)"
                  />
                </template>
              </el-table-column>
              <el-table-column v-if="column.key === 'totalQuantity' && !isProductBusiness && isSolutionColumnVisible('totalQuantity')" prop="total_quantity" column-key="totalQuantity" class-name="summary-quantity-column" label="总数量" min-width="90" align="center">
                <template #header><div class="solution-column-header has-visibility-toggle"><span>总数量</span><ColumnVisibilityToggle column-key="totalQuantity" label="总数量" /></div></template>
                <template #default="{row}">
                  <strong class="total-quantity">
                    {{ formatProductQuantity((Number(row.quantity) || 0) * (Number(roomCounts[activeClassroom.name]) || 1)) }}
                  </strong>
                </template>
              </el-table-column>
              <el-table-column v-if="column.key === 'unit' && isSolutionColumnVisible('unit')" column-key="unit" label="单位" min-width="72" align="center">
                <template #header><div class="solution-column-header has-visibility-toggle"><span>单位</span><ColumnVisibilityToggle column-key="unit" label="单位" /></div></template>
                <template #default="{row}"><span class="cell-text">{{ row.snapshot_json?.unit || '件' }}</span></template>
              </el-table-column>
              <el-table-column v-if="['a0', 'bom'].includes(column.key) && showAdminPrices && isSolutionColumnVisible(column.key)" :prop="`${column.key}_total`" :column-key="column.key" class-name="summary-money-column" :label="column.label" min-width="115" align="right">
                <template #header>
                  <div class="pricing-column-header">
                    <span title="默认来自产品档案；修改仅对当前方案生效。">{{ column.label }}</span>
                    <ColumnVisibilityToggle :column-key="column.key" :label="column.label" />
                    <button type="button" class="pricing-lock-button"
                      :class="{ unlocked: isPricingEditOpen(`${column.key}Price`) }" :disabled="isHistoryLocked"
                      :aria-label="`${isPricingEditOpen(`${column.key}Price`) ? '锁定' : '解锁'} ${column.label}`"
                      :title="`解锁后可修改当前方案的${column.label}，不会回写产品档案`"
                      @click="togglePricingVariable(`${column.key}Price`)">
                      <component :is="isPricingEditOpen(`${column.key}Price`) ? LockOpen : Lock" :size="14" />
                    </button>
                  </div>
                </template>
                <template #default="{row}">
                  <el-input-number v-if="isPricingEditOpen(`${column.key}Price`) && !isHistoryLocked"
                    :model-value="row[`${column.key}_unit_price`]" :min="0" :precision="2" :step="100" :controls="false"
                    size="small" class="pricing-number-input" :aria-label="`${row.product_name || row.snapshot_json?.name || '产品'}${column.label}`"
                    @update:model-value="value => onAdminPriceChange(row, `${column.key}Price`, value)" />
                  <span v-else class="cell-price">{{ row[`${column.key}_unit_price`] == null ? '--' : `¥${formatPrice(row[`${column.key}_unit_price`])}` }}</span>
                </template>
              </el-table-column>
              <el-table-column v-if="column.key === 'a1' && isSolutionColumnVisible('a1')" prop="a1_total" column-key="a1" class-name="summary-money-column" label="A1单价" min-width="105" align="right">
                <template #header>
                  <div class="pricing-column-header">
                    <span :title="canEditA1 ? '解锁修改仅对当前方案生效，不会回写产品档案。' : '只读；由商城管理员或 A1 核价员维护。'">A1单价</span>
                    <ColumnVisibilityToggle column-key="a1" label="A1单价" />
                    <button
                      v-if="canEditA1"
                      type="button"
                      class="pricing-lock-button"
                      :class="{ unlocked: isPricingEditOpen('a1Price') }"
                      :disabled="isHistoryLocked"
                      :aria-label="isPricingEditOpen('a1Price') ? '锁定 A1 单价' : '解锁 A1 单价进行编辑'"
                      :title="isPricingEditOpen('a1Price') ? '锁定 A1 单价' : '解锁后可修改当前方案的 A1 单价，不会回写产品档案'"
                      @click="togglePricingVariable('a1Price')"
                    >
                      <component :is="isPricingEditOpen('a1Price') ? LockOpen : Lock" :size="14" />
                    </button>
                  </div>
                </template>
                <template #default="{row}">
                  <el-input-number
                    v-if="canEditA1 && (row.snapshot_json?.manual_pricing || isPricingEditOpen('a1Price')) && !isHistoryLocked"
                    :model-value="row.a1_unit_price"
                    :min="0" :precision="2" :step="100" :controls="false"
                    size="small" class="pricing-number-input"
                    :aria-label="`${row.snapshot_json?.name || row.product_name || '产品'} A1 单价`"
                    @change="value => onManualA1PriceChange(row, value)"
                  />
                  <span v-else class="cell-price">{{ row.a1_unit_price == null ? '待核价' : `¥${formatImportedPrice(row, 'a1_unit_price')}` }}</span>
                </template>
              </el-table-column>
              <el-table-column v-if="column.key === 'dealer' && isSolutionColumnVisible('dealer')" prop="dealer_total" column-key="dealer" class-name="summary-money-column" label="推荐出厂价" min-width="115" align="right">
                <template #header><div class="solution-column-header has-visibility-toggle"><span title="来自商品或产品档案的推荐出厂价，不参与本页公式联动。">推荐出厂价</span><ColumnVisibilityToggle column-key="dealer" label="推荐出厂价" /></div></template>
                <template #default="{row}">
                  <span v-if="row.snapshot_json?.classroom_fixed_item" class="cell-text muted">--</span>
                  <span v-else class="cell-price">{{ formatImportedPrice(row, 'dealer_unit_price') === '--' ? '--' : `¥${formatImportedPrice(row, 'dealer_unit_price')}` }}</span>
                </template>
              </el-table-column>
              <el-table-column v-if="column.key === 'auxiliaryFee' && isProductBusiness && isSolutionColumnVisible('auxiliaryFee')" prop="auxiliary_fee_unit" column-key="auxiliaryFee" class-name="summary-money-column" min-width="112" align="center">
                <template #header><div class="solution-column-header has-visibility-toggle"><span title="当前产品分摊的我方承担辅助费用">辅助费用</span><ColumnVisibilityToggle column-key="auxiliaryFee" label="辅助费用" /></div></template>
                <template #default="{row}"><span class="cell-price">¥{{ formatPrice(productAuxiliaryFeeUnit(row)) }}</span></template>
              </el-table-column>
              <el-table-column v-if="column.key === 'costSubtotal' && isProductBusiness && isSolutionColumnVisible('costSubtotal')" prop="cost_subtotal_unit" column-key="costSubtotal" class-name="summary-money-column" min-width="118" align="center">
                <template #header><div class="solution-column-header has-visibility-toggle"><span title="成本小计 = A1 单价 + 辅助费用">成本小计</span><ColumnVisibilityToggle column-key="costSubtotal" label="成本小计" /></div></template>
                <template #default="{row}"><span class="cell-price">¥{{ formatPrice(productCostSubtotalUnit(row)) }}</span></template>
              </el-table-column>
              <el-table-column v-if="column.key === 'actualFactory' && isSolutionColumnVisible('actualFactory')" prop="actual_factory_total" column-key="actualFactory" class-name="summary-money-column" min-width="135" align="center">
                <template #header>
                  <div class="pricing-column-header">
                    <span :title="pricingFormulaTips.actualFactory">业务员报价</span>
                    <ColumnVisibilityToggle column-key="actualFactory" label="业务员报价" />
                    <button
                      type="button"
                      class="pricing-lock-button"
                      :class="{ unlocked: isPricingEditOpen('actualFactoryPrice') }"
                      :disabled="isHistoryLocked"
                      :aria-label="isPricingEditOpen('actualFactoryPrice') ? '锁定业务员报价' : '解锁业务员报价'"
                      :title="isPricingEditOpen('actualFactoryPrice') ? '当前变量：业务员报价，业务员毛利率随之联动' : '设为可编辑业务员报价，业务员毛利率将随之联动'"
                      @click="togglePricingVariable('actualFactoryPrice')"
                    >
                      <component :is="isPricingEditOpen('actualFactoryPrice') ? LockOpen : Lock" :size="14" />
                    </button>
                  </div>
                </template>
                <template #default="{row}">
                  <el-input-number
                    v-if="isPricingEditOpen('actualFactoryPrice')"
                    :model-value="row.actual_factory_unit_price"
                    :min="0" :precision="2" :step="100" :controls="false"
                    size="small" class="pricing-number-input" :disabled="isHistoryLocked"
                    @update:model-value="value => onActualFactoryPriceChange(row, value)"
                  />
                  <span v-else class="cell-price">{{ formatImportedPrice(row, 'actual_factory_unit_price') === '--' ? '--' : `¥${formatImportedPrice(row, 'actual_factory_unit_price')}` }}</span>
                </template>
              </el-table-column>
              <el-table-column v-if="column.key === 'salesMargin' && isSolutionColumnVisible('salesMargin')" prop="sales_margin_rate" column-key="salesMargin" class-name="summary-rate-column" min-width="120" align="center">
                <template #header>
                  <div class="pricing-column-header">
                    <span :title="pricingFormulaTips.salesMargin">业务员毛利率</span>
                    <ColumnVisibilityToggle column-key="salesMargin" label="业务员毛利率" />
                    <button
                      type="button"
                      class="pricing-lock-button"
                      :class="{ unlocked: isPricingEditOpen('salesMarginRate') }"
                      :disabled="isHistoryLocked"
                      :aria-label="isPricingEditOpen('salesMarginRate') ? '锁定业务员毛利率' : '解锁业务员毛利率'"
                      :title="isPricingEditOpen('salesMarginRate') ? '当前变量：业务员毛利率，业务员报价随之联动' : '设为可编辑变量，业务员报价将随之联动'"
                      @click="togglePricingVariable('salesMarginRate')"
                    >
                      <component :is="isPricingEditOpen('salesMarginRate') ? LockOpen : Lock" :size="14" />
                    </button>
                  </div>
                </template>
                <template #default="{row}">
                  <template v-if="isPricingEditOpen('salesMarginRate')">
                    <el-input-number
                      :model-value="isExcelImportedRow(row) && row.actual_factory_unit_price == null ? null : productSalesMarginRate(row)"
                      :min="0" :max="99.99" :precision="2" :step="1" :controls="false"
                      size="small" class="pricing-rate-input" :disabled="isHistoryLocked"
                      @update:model-value="value => onSalesMarginRateChange(row, value)"
                    /><span class="input-suffix">%</span>
                  </template>
                  <span v-else class="rate-value">{{ formatImportedRate(row, productSalesMarginRate(row), 'sales_margin') }}</span>
                </template>
              </el-table-column>
              <el-table-column v-if="column.key === 'dealerMargin' && !isProductBusiness && isSolutionColumnVisible('dealerMargin')" prop="dealer_margin_rate" column-key="dealerMargin" class-name="summary-rate-column" min-width="130" align="center">
                <template #header>
                  <div class="pricing-column-header">
                    <span :title="pricingFormulaTips.dealerMargin">经销商毛利率</span>
                    <ColumnVisibilityToggle column-key="dealerMargin" label="经销商毛利率" />
                    <button
                      type="button"
                      class="pricing-lock-button"
                      :class="{ unlocked: isPricingEditOpen('dealerMarginRate') }"
                      :disabled="isHistoryLocked"
                      :aria-label="isPricingEditOpen('dealerMarginRate') ? '锁定经销商毛利率' : '解锁经销商毛利率'"
                      :title="isPricingEditOpen('dealerMarginRate') ? '当前变量：经销商毛利率，拟中标价随之联动' : '设为可编辑变量，拟中标价将随之联动'"
                      @click="togglePricingVariable('dealerMarginRate')"
                    >
                      <component :is="isPricingEditOpen('dealerMarginRate') ? LockOpen : Lock" :size="14" />
                    </button>
                  </div>
                </template>
                <template #default="{row}">
                  <el-input-number
                    v-if="isPricingEditOpen('dealerMarginRate')"
                    :model-value="hasImportedRateAnchor(row, 'dealer_margin') ? (row.dealer_margin_rate ?? 0) : null"
                    :min="0" :max="99.99" :precision="2" :step="1" :controls="false"
                    size="small" class="pricing-rate-input" :disabled="isHistoryLocked"
                    @update:model-value="value => onDealerMarginRateChange(row, value)"
                  /><span v-if="isPricingEditOpen('dealerMarginRate')" class="input-suffix">%</span>
                  <span v-if="!isPricingEditOpen('dealerMarginRate')" class="rate-value">{{ formatImportedRate(row, row.dealer_margin_rate, 'dealer_margin') }}</span>
                </template>
              </el-table-column>
              <el-table-column v-if="column.key === 'proposedBid' && !isProductBusiness && isSolutionColumnVisible('proposedBid')" prop="proposed_bid_total" column-key="proposedBid" class-name="summary-money-column" min-width="135" align="center">
                <template #header>
                  <div class="pricing-column-header">
                    <span :title="pricingFormulaTips.proposedBid">经销商拟中标价</span>
                    <ColumnVisibilityToggle column-key="proposedBid" label="经销商拟中标价" />
                    <button
                      type="button"
                      class="pricing-lock-button"
                      :class="{ unlocked: isPricingEditOpen('proposedBidPrice') }"
                      :disabled="isHistoryLocked"
                      :aria-label="isPricingEditOpen('proposedBidPrice') ? '锁定经销商拟中标价' : '解锁经销商拟中标价'"
                      :title="isPricingEditOpen('proposedBidPrice') ? '当前变量：拟中标价，经销商毛利率随之联动' : '设为可编辑变量，经销商毛利率将随之联动'"
                      @click="togglePricingVariable('proposedBidPrice')"
                    >
                      <component :is="isPricingEditOpen('proposedBidPrice') ? LockOpen : Lock" :size="14" />
                    </button>
                  </div>
                </template>
                <template #default="{row}">
                  <el-input-number
                    v-if="isPricingEditOpen('proposedBidPrice')"
                    :model-value="hasImportedBidAnchor(row) ? proposedBidUnitPrice(row) : null"
                    :min="0" :precision="2" :step="100" :controls="false"
                    size="small" class="pricing-number-input" :disabled="isHistoryLocked"
                    @update:model-value="value => onProposedBidPriceChange(row, value)"
                  />
                  <span v-else class="cell-price emphasized">{{ formatImportedDerivedPrice(row, proposedBidUnitPrice(row), 'bid') === '--' ? '--' : `¥${formatImportedDerivedPrice(row, proposedBidUnitPrice(row), 'bid')}` }}</span>
                </template>
              </el-table-column>
              <el-table-column v-if="column.key === 'budgetAuditMargin' && !isProductBusiness && isSolutionColumnVisible('budgetAuditMargin')" prop="budget_audit_margin_rate" column-key="budgetAuditMargin" class-name="summary-rate-column" label="预算审计余量" min-width="130" align="center">
                <template #header>
                  <div class="pricing-column-header">
                    <span :title="pricingFormulaTips.budgetAuditMargin">预算审计余量</span>
                    <ColumnVisibilityToggle column-key="budgetAuditMargin" label="预算审计余量" />
                    <button
                      type="button"
                      class="pricing-lock-button"
                      :class="{ unlocked: isPricingEditOpen('budgetAuditMarginRate') }"
                      :disabled="isHistoryLocked"
                      :aria-label="isPricingEditOpen('budgetAuditMarginRate') ? '锁定预算审计余量' : '解锁预算审计余量'"
                      :title="isPricingEditOpen('budgetAuditMarginRate') ? '当前变量：预算审计余量，拟预算价随之联动' : '设为可编辑变量，拟预算价将随之联动'"
                      @click="togglePricingVariable('budgetAuditMarginRate')"
                    >
                      <component :is="isPricingEditOpen('budgetAuditMarginRate') ? LockOpen : Lock" :size="14" />
                    </button>
                  </div>
                </template>
                <template #default="{row}">
                  <template v-if="isPricingEditOpen('budgetAuditMarginRate')">
                    <el-input-number
                      :model-value="hasImportedRateAnchor(row, 'budget_margin') ? (row.budget_audit_margin_rate ?? 0) : null"
                      :min="0" :max="99.99" :precision="2" :step="1" :controls="false"
                      size="small" class="pricing-rate-input" :disabled="isHistoryLocked"
                      @update:model-value="value => onBudgetAuditMarginRateChange(row, value)"
                    /><span class="input-suffix">%</span>
                  </template>
                  <span v-else class="rate-value">{{ formatImportedRate(row, row.budget_audit_margin_rate, 'budget_margin') }}</span>
                </template>
              </el-table-column>
              <el-table-column v-if="column.key === 'proposedBudget' && !isProductBusiness && isSolutionColumnVisible('proposedBudget')" prop="proposed_budget_total" column-key="proposedBudget" class-name="summary-money-column" label="拟预算价" min-width="125" align="right">
                <template #header>
                  <div class="pricing-column-header">
                    <span :title="pricingFormulaTips.proposedBudget">拟预算价</span>
                    <ColumnVisibilityToggle column-key="proposedBudget" label="拟预算价" />
                    <button
                      type="button"
                      class="pricing-lock-button"
                      :class="{ unlocked: isPricingEditOpen('proposedBudgetPrice') }"
                      :disabled="isHistoryLocked"
                      :aria-label="isPricingEditOpen('proposedBudgetPrice') ? '锁定拟预算价' : '解锁拟预算价'"
                      :title="isPricingEditOpen('proposedBudgetPrice') ? '当前变量：拟预算价，预算审计余量随之联动' : '设为可编辑变量，预算审计余量将随之联动'"
                      @click="togglePricingVariable('proposedBudgetPrice')"
                    >
                      <component :is="isPricingEditOpen('proposedBudgetPrice') ? LockOpen : Lock" :size="14" />
                    </button>
                  </div>
                </template>
                <template #default="{row}">
                  <el-input-number
                    v-if="isPricingEditOpen('proposedBudgetPrice')"
                    :model-value="hasImportedBudgetAnchor(row) ? proposedBudgetUnitPrice(row) : null"
                    :min="0" :precision="2" :step="100" :controls="false"
                    size="small" class="pricing-number-input" :disabled="isHistoryLocked"
                    @update:model-value="value => onProposedBudgetPriceChange(row, value)"
                  />
                  <span v-else class="cell-price emphasized">{{ formatImportedDerivedPrice(row, proposedBudgetUnitPrice(row), 'budget') === '--' ? '--' : `¥${formatImportedDerivedPrice(row, proposedBudgetUnitPrice(row), 'budget')}` }}</span>
                </template>
              </el-table-column>
              <el-table-column v-if="column.key === 'remark' && isSolutionColumnVisible('remark')" column-key="remark" label="备注" width="100" align="center">
                <template #header><div class="solution-column-header has-visibility-toggle"><span>备注</span><ColumnVisibilityToggle column-key="remark" label="备注" /></div></template>
                <template #default="{row}">
                  <el-button
                    :type="row.remark ? 'primary' : 'default'"
                    :plain="Boolean(row.remark)"
                    size="small"
                    @click="openItemRemark(row)"
                  >{{ row.remark ? '查看备注' : '填写备注' }}</el-button>
                </template>
              </el-table-column>
              <el-table-column v-if="column.key === 'operation' && isSolutionColumnVisible('operation')" column-key="operation" label="操作" width="68" align="center">
                <template #header><div class="solution-column-header has-visibility-toggle"><span>操作</span><ColumnVisibilityToggle column-key="operation" label="操作" /></div></template>
                <template #default="{row}">
                  <el-popconfirm v-if="!isHistoryLocked" title="确认删除?" @confirm="deleteItem(row)">
                    <template #reference>
                      <el-button size="small" type="danger" :icon="'Delete'" circle plain />
                    </template>
                  </el-popconfirm>
                </template>
              </el-table-column>
              </template>
            </el-table>

            <div v-if="showSolutionTablePagination" class="solution-table-pagination">
              <span>{{ solutionTablePageStart + 1 }}-{{ solutionTablePageEnd }} / {{ activeSolutionTableAllRows.length }}</span>
              <el-pagination
                v-model:current-page="solutionTablePage"
                small
                background
                layout="prev, pager, next"
                :page-size="PRODUCT_TABLE_PAGE_SIZE"
                :total="activeSolutionTableAllRows.length"
                @current-change="handleSolutionTablePageChange"
              />
            </div>

          </div>
        </div>

      </div>

      <SolutionAuxiliaryFees
        v-if="isProductBusiness || isDesktopPriceView"
        v-show="!classroomListCollapsed"
        :model-value="auxiliaryFees"
        :items="items"
        :room-counts="roomCounts"
        :product-business="isProductBusiness"
        :final-total="baseFinalTotal"
        :readonly="isHistoryLocked || (!isTemplateMode && !authStore.hasPermission('solution.edit'))"
        :save-status="isTemplateMode ? '' : publicFeeStatus"
        :save-error="Boolean(publicFeeError)"
        :save-conflict="publicFeeState === 'conflict'"
        @update:model-value="updateAuxiliaryFees"
        @retry="retryPublicFees"
        @reload="reloadPublicFees"
      />

      <section class="preview-selector" aria-label="清单预览设置">
        <div class="preview-selector-copy">
          <strong>清单预览</strong>
          <span>勾选后在右侧实时生成，商品或价格修改会同步更新</span>
        </div>
        <el-checkbox-group v-model="selectedPreviewSections" class="preview-checkboxes">
          <el-checkbox value="quote">报价清单</el-checkbox>
          <el-checkbox value="parameters">参数清单</el-checkbox>
        </el-checkbox-group>
      </section>
    </main>

    <aside v-if="selectedPreviewSections.length" class="solution-preview-pane">
      <header class="preview-pane-header">
        <div>
          <strong>清单预览</strong>
          <span>{{ selectedPreviewSections.length }} 项内容实时生成</span>
        </div>
        <el-button text circle title="关闭预览" aria-label="关闭预览" @click="selectedPreviewSections = []">
          <el-icon><Close /></el-icon>
        </el-button>
      </header>
      <div class="preview-pane-scroll">
        <section v-if="selectedPreviewSections.includes('quote')" class="preview-section">
          <div class="preview-section-title">
            <strong>报价清单</strong>
            <span>{{ isProductBusiness ? '按产品总数量汇总' : '按教室间数汇总' }}</span>
          </div>
          <SolutionQuoteSheet
            :items="solutionQuoteItems"
            :preserve-order="hasManualSolutionItemOrder"
            :room-counts="roomCounts"
            :product-business="isProductBusiness"
            :project-name="projectOpportunityName"
            :quote-user="currentQuoteUser"
            :quote-units="quoteUnits"
            :auxiliary-total="auxiliarySolutionTotal"
            :readonly="isHistoryLocked"
            @update:quote-units="updateQuoteUnits"
          />
        </section>
        <section v-if="selectedPreviewSections.includes('parameters')" class="preview-section">
          <div class="preview-section-title">
            <strong>参数清单</strong>
            <span>汇总方案内全部已选产品</span>
          </div>
          <SolutionParameterSummary compact :items="items" />
        </section>
      </div>
    </aside>
    </div>

    <div v-if="projectContext && !sol && activeTab === 'detail'" class="solution-body">
      <SolutionAuxiliaryFees v-for="record in publicWorkspaceFees" :key="record.repository_id"
        :model-value="record.auxiliary_fees" :product-business="isProductBusiness" readonly
        save-status="辅助费用已公开保存，商品清单仍未创建公开版本" />
      <div class="empty-solution-workspace project-empty-solution">
        <div class="empty-solution-main">
          <div class="empty-solution-icon"><el-icon><Document /></el-icon></div>
          <div>
            <strong>尚未创建方案</strong>
            <span>{{ isProductBusiness ? '创建方案后即可添加产品并进行版本管理' : '创建方案后即可配置教室、添加商品并进行版本管理' }}</span>
          </div>
        </div>
        <div class="empty-solution-actions">
          <el-button v-if="!isHistoryContext" type="primary" :loading="creatingSolution" @click="createProjectSolution">
            <el-icon><Plus /></el-icon>创建方案
          </el-button>
        </div>
      </div>
    </div>

    <div v-if="sol && activeTab === 'summary'" class="solution-body product-summary-body">
      <SolutionProductSummary
        :items="items"
        :classrooms="classrooms"
        :room-counts="roomCounts"
        :product-business="isProductBusiness"
        :show-admin-prices="showAdminPrices"
        :can-edit-a1="canEditA1"
        :readonly="isHistoryLocked"
        :pricing-edit-key="activePricingEditKey"
        :auxiliary-fees="normalizedAuxiliaryFees"
        :show-auxiliary-fees="isDesktopPriceView"
        :auxiliary-fee-unit="productAuxiliaryFeeUnit"
        :final-total="baseFinalTotal"
        @toggle-pricing="togglePricingVariable"
        @price-change="onSummaryPriceChange"
      />
    </div>

    <div v-if="sol && activeTab === 'versions'" class="solution-body">
      <section class="version-panel" v-loading="versionsLoading">
        <header class="version-panel-head">
          <div><strong>方案版本</strong><span>从任意版本继续修改，保存后形成新版本</span></div>
          <b>{{ versions.length }} 个版本</b>
        </header>
        <div class="version-list">
          <article v-for="version in versions" :key="version.id" class="version-row" :class="{ current: version.is_current }">
            <div class="version-node">V{{ version.version_no }}</div>
            <div class="version-copy">
              <strong>{{ version.change_description || version.name }}</strong>
              <span>{{ version.created_by_name || '未知提交人' }} · {{ formatDateTime(version.created_at) }}</span>
              <small>{{ version.base_version_no != null ? `基于 V${version.base_version_no}` : '初始版本' }}</small>
            </div>
            <span class="review-badge" :class="`is-${version.review_status}`">{{ reviewStatusLabel(version.review_status) }}</span>
            <span v-if="version.is_current" class="effective-tag">当前生效</span>
            <div class="version-actions">
              <el-button size="small" plain @click="showVersionDiff(version)">查看 Diff</el-button>
              <el-button
                size="small"
                :loading="Number(openingVersionId) === Number(version.id)"
                @click="openVersion(version)"
              >同步版本</el-button>
            </div>
          </article>
        </div>
      </section>
    </div>

    <!-- ========== Operation History Tab ========== -->
    <div v-if="sol && activeTab === 'logs'" class="solution-body">
      <div class="logs-panel">
        <AuditLogTable :object-type="'solution'" :object-id="sol?.id" />
      </div>
    </div>

    <div v-if="projectContext && !sol && ['summary', 'versions', 'logs'].includes(activeTab)" class="solution-body">
      <div class="empty-solution-workspace project-empty-solution">
        <div class="empty-solution-main">
          <div class="empty-solution-icon"><el-icon><Document /></el-icon></div>
          <div>
            <strong>暂无方案数据</strong>
            <span>创建方案后可查看{{ activeTab === 'summary' ? '产品汇总' : activeTab === 'versions' ? '版本记录' : '操作历史' }}</span>
          </div>
        </div>
        <div v-if="!isHistoryContext" class="empty-solution-actions">
          <el-button type="primary" :loading="creatingSolution" @click="createProjectSolution">
            <el-icon><Plus /></el-icon>创建方案
          </el-button>
        </div>
      </div>
    </div>

    <RouteDrawer
      v-if="opportunityDetailVisible && !isTemplateMode"
      title="商机资料"
      size="72%"
      :level="2"
      :closing="opportunityDetailClosing"
      @close="closeOpportunityDetail"
      @closed="finishCloseOpportunityDetail"
    >
      <OpportunityDetail
        :opportunity-id="route.params.opportunityId"
        embedded
        @close="closeOpportunityDetail"
      />
    </RouteDrawer>

    <RouteDrawer
      v-if="solutionProductDetailVisible"
      :title="solutionProductDetail?.name || '产品详情'"
      size="72%"
      :level="2"
      :closing="solutionProductDetailClosing"
      @close="closeSolutionProductDetail"
      @closed="finishCloseSolutionProductDetail"
    >
      <TempProductDetail
        v-if="solutionProductDetail?.temp"
        :product-id="solutionProductDetail.id"
        embedded
      />
      <ProductDetail
        v-else
        ref="solutionProductDetailRef"
        :product-id="solutionProductDetail?.id"
        embedded
        view-only
        @close="closeSolutionProductDetail"
      />
    </RouteDrawer>

    <RouteDrawer
      v-if="pickerProductDetailVisible"
      :title="pickerProductDetailMode === 'options' ? `选配商品：${pickerProductDetail?.name || ''}` : (pickerProductDetail?.name || '商品详情')"
      size="72%"
      :level="3"
      :closing="pickerProductDetailClosing"
      @close="closePickerProductDetail"
      @closed="finishClosePickerProductDetail"
    >
      <ProductDetail
        ref="pickerProductDetailRef"
        :product-id="pickerProductDetail?.id"
        embedded
        :solution-item-id="pickerProductDetail?.solutionItemId"
        :initial-snapshot="pickerProductDetail?.initialSnapshot"
        :initial-quantity="pickerProductDetail?.initialQuantity"
        :selection-mode="pickerProductDetailMode === 'options' ? 'solution' : ''"
        :product-business="isProductBusiness"
        :defer-selection-notice="isReplacingImportedItem"
        @close="closePickerProductDetail"
        @select-option="handlePickerProductOption"
        @update-option="handlePickerProductOptionUpdate"
      />
    </RouteDrawer>

    <SolutionDiffDialog
      v-model="diffVisible"
      :loading="diffLoading"
      :diff-data="diffData"
      :product-business="isProductBusiness"
    />

    <!-- ========== Dialogs ========== -->
    <el-dialog v-model="solutionInfoDialogVisible" :title="isTemplateMode ? '编辑模板信息' : '编辑方案信息'" width="480px" class="modern-dialog" append-to-body :close-on-click-modal="false" :before-close="beforeCloseSolutionInfo">
      <el-form label-width="80px" @submit.prevent>
        <el-form-item :label="isTemplateMode ? '模板名称' : '方案名称'" required>
          <el-input
            v-model="solutionInfoForm.name"
            maxlength="200"
            show-word-limit
            :placeholder="isTemplateMode ? '请输入模板名称' : '请输入方案名称'"
            size="large"
          />
        </el-form-item>
        <el-form-item :label="isTemplateMode ? '模板备注' : '方案备注'">
          <el-input
            v-model="solutionInfoForm.remark"
            type="textarea"
            :rows="4"
            maxlength="1000"
            show-word-limit
            placeholder="填写方案范围、设计说明或补充信息"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="requestCloseSolutionInfo">取消</el-button>
        <el-button type="primary" :loading="solutionInfoSaving" @click="saveSolutionInfo">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="projectCreateDialogVisible"
      title="创建方案"
      width="520px"
      class="modern-dialog"
      append-to-body
      :close-on-click-modal="false"
      :before-close="beforeCloseProjectCreate"
    >
      <div class="project-create-dialog-shell">
      <el-form label-position="top" @submit.prevent>
        <el-form-item label="创建方式">
          <el-radio-group v-model="projectCreateForm.mode" class="project-create-mode" @change="handleProjectCreateModeChange">
            <el-radio-button value="blank">空白方案</el-radio-button>
            <el-radio-button value="template">从方案模板导入</el-radio-button>
            <el-radio-button value="excel">从 Excel 导入</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item v-if="projectCreateForm.mode === 'template'" label="方案模板" required>
          <SolutionTemplateSelect
            v-model="projectCreateForm.templateId"
            :templates="projectTemplates"
            :business-type="isProductBusiness ? 'product' : 'project'"
            :loading="projectTemplatesLoading"
            :show-business-type="false"
          />
          <div class="project-template-hint">导入后会生成独立方案，后续修改不会影响模板。</div>
        </el-form-item>
        <SolutionExcelImportPanel
          v-if="projectCreateForm.mode === 'excel'"
          v-model="projectImportFile"
          :business-type="isProductBusiness ? 'product' : 'project'"
          :import-mode="projectImportMode"
          :allow-direct-import="canUseDirectSolutionImport"
          :disabled="creatingSolution"
          @update:import-mode="handleProjectImportModeChange"
          @download-template="downloadProjectImportTemplate"
        />
        <el-form-item label="方案名称" required>
          <el-input v-model="projectCreateForm.name" maxlength="200" placeholder="请输入方案名称" @keyup.enter="submitProjectSolution" />
        </el-form-item>
      </el-form>
      </div>
      <template #footer>
        <el-button @click="requestCloseProjectCreate">取消</el-button>
        <el-button type="primary" :loading="creatingSolution" data-ai-action="solution.create.submit" @click="submitProjectSolution">
          {{ creatingSolution ? '创建中...' : projectCreateForm.mode === 'excel' ? '创建并导入' : '创建方案' }}
        </el-button>
      </template>
    </el-dialog>

    <!-- New Classroom -->
    <el-dialog
      v-if="!isProductBusiness"
      v-model="classroomDialogVisible"
      :title="classroomDialogMode === 'copy' ? '复制教室' : classroomDialogMode === 'rename' ? '修改教室名称' : '新建教室'"
      width="420px"
      class="modern-dialog"
      append-to-body
      :close-on-click-modal="false"
      :before-close="beforeCloseClassroom"
    >
      <el-form ref="classroomFormRef" :model="classroomForm" @submit.prevent>
        <el-form-item v-if="classroomDialogMode === 'create' && !isTemplateMode" label="创建方式">
          <el-radio-group v-model="classroomCreateSource" class="project-create-mode" @change="handleClassroomCreateSourceChange">
            <el-radio-button value="blank">空白教室</el-radio-button>
            <el-radio-button value="company">从公司模板导入</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item v-if="classroomDialogMode === 'create' && classroomCreateSource === 'company'" label="公司模板" required>
          <el-select
            v-model="selectedClassroomTemplateId"
            filterable
            clearable
            :loading="classroomTemplatesLoading"
            style="width: 100%"
            placeholder="搜索项目销售公司模板"
            no-data-text="暂无包含教室的公司模板"
            aria-label="选择项目销售公司模板"
            @change="loadSelectedClassroomTemplate"
          >
            <el-option
              v-for="template in classroomTemplates"
              :key="template.id"
              :label="template.name"
              :value="template.id"
            />
          </el-select>
          <div v-if="classroomTemplateError" class="classroom-template-error" role="alert">
            {{ classroomTemplateError }}
            <el-button text type="primary" @click="selectedClassroomTemplateId ? loadSelectedClassroomTemplate() : loadClassroomTemplates()">重试</el-button>
          </div>
          <div v-else-if="classroomTemplateLoading" class="project-template-hint" role="status">正在读取模板教室...</div>
        </el-form-item>
        <el-form-item label="教室名称" prop="name" :rules="[{ required: true, message: '请输入教室名称' }]">
          <el-input
            v-model="classroomForm.name"
            maxlength="100"
            placeholder="例如：多媒体教室、语音室"
            @keyup.enter="confirmClassroomDialog"
            size="large"
          />
        </el-form-item>
        <div v-if="classroomDialogMode === 'copy'" class="copy-classroom-hint">
          将复制“{{ copyingClassroom }}”的全部商品、数量和价格，只需修改新教室名称。
        </div>
      </el-form>
      <template #footer>
        <el-button @click="requestCloseClassroom">取消</el-button>
        <el-button type="primary" :disabled="classroomTemplateLoading || (classroomDialogMode === 'create' && classroomCreateSource === 'company' && !selectedClassroomTemplate)" @click="confirmClassroomDialog" size="large">
          {{ classroomDialogMode === 'copy' ? '确认复制' : classroomDialogMode === 'rename' ? '确认修改' : classroomCreateSource === 'company' ? '导入教室' : '确定' }}
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-if="!isProductBusiness"
      v-model="roomNumberDialogVisible"
      :title="`${roomNumberClassroom || '教室'} · 教室号`"
      width="560px"
      class="modern-dialog classroom-number-dialog"
      append-to-body
      :z-index="3300"
      :close-on-click-modal="false"
      :before-close="beforeCloseRoomNumbers"
    >
      <div class="classroom-number-summary">
        <span>教室数量</span>
        <strong>{{ roomNumberDraft.length }} 间</strong>
        <span>已填写</span>
        <strong>{{ roomNumberDraft.filter(value => String(value || '').trim()).length }} 个</strong>
      </div>
      <div class="classroom-number-grid" role="group" :aria-label="`${roomNumberClassroom}教室号`">
        <label v-for="(_value, index) in roomNumberDraft" :key="index" class="classroom-number-field">
          <span>第 {{ index + 1 }} 间</span>
          <el-input
            v-model="roomNumberDraft[index]"
            :readonly="isHistoryLocked"
            maxlength="100"
            clearable
            :placeholder="`输入第 ${index + 1} 间教室号`"
            :data-ai-field="`solution.classroom-number.${index + 1}`"
          />
        </label>
      </div>
      <template #footer>
        <el-button @click="requestCloseRoomNumbers">{{ isHistoryLocked ? '关闭' : '取消' }}</el-button>
        <el-button v-if="!isHistoryLocked" type="primary" data-ai-action="solution.classroom-numbers.save" @click="saveRoomNumbers">保存</el-button>
      </template>
    </el-dialog>

    <el-drawer
      v-model="productPickerVisible"
      direction="rtl"
      size="78vw"
      resizable
      :z-index="2300"
      append-to-body
      modal
      :close-on-click-modal="true"
      :before-close="beforeCloseProductPicker"
      class="solution-product-picker-drawer temp-product-drawer is-second-level-product-drawer"
      modal-class="solution-product-picker-mask"
    >
      <template #header>
        <div class="product-picker-heading">
          <span class="product-picker-icon"><el-icon><Plus /></el-icon></span>
          <div class="product-picker-title">
            <small>方案商品</small>
            <h2>{{ productPickerTitle }}</h2>
            <div class="product-picker-context">
              <strong>{{ productPickerTargetLabel }}</strong>
              <span v-if="sol?.name">所属方案：{{ sol.name }}</span>
              <span v-if="replacementItem">替换：{{ replacementItem.snapshot_json?.name || replacementItem.product_name || '待匹配产品' }}</span>
            </div>
          </div>
        </div>
      </template>

      <div class="product-picker-switcher">
        <el-segmented v-model="productPickerMode" :options="productPickerOptions" block />
      </div>

      <SolutionMallPickerDrawer
        ref="solutionMallPickerRef"
        v-show="productPickerMode === 'mall'"
        :active="productPickerVisible && productPickerMode === 'mall'"
        :room-name="productPickerTargetLabel"
        :solution-name="sol?.name || ''"
        :product-business="isProductBusiness"
        :session-key="productPickerSessionKey"
        :initial-keyword="importMatchSearchKeyword"
        hide-footer
        @open-detail="openPickerProductDetail"
        @open-options="openPickerProductOptions"
        @selection-change="setPickerSelection('mall', $event)"
      />

      <ExistingSolutionProductPicker
        v-show="productPickerMode === 'existing'"
        :active="productPickerVisible && productPickerMode === 'existing'"
        :items="items"
        :room-name="productPickerTargetLabel"
        :product-business="isProductBusiness"
        :session-key="productPickerSessionKey"
        hide-footer
        @selection-change="setPickerSelection('existing', $event)"
      />

      <CartSolutionPicker
        v-show="productPickerMode === 'cart'"
        :active="productPickerVisible && productPickerMode === 'cart'"
        :room-name="productPickerTargetLabel"
        :product-business="isProductBusiness"
        :session-key="productPickerSessionKey"
        hide-footer
        @selection-change="setPickerSelection('cart', $event)"
        @browse-mall="productPickerMode = 'mall'"
      />

      <div v-show="productPickerMode === 'temp'" class="temp-product-panel">
          <div class="temp-picker-shell">
            <div class="temp-picker-toolbar">
              <div class="temp-toolbar-field">
                <span class="temp-toolbar-label">搜索临时产品</span>
                <el-input v-model="tempSearch" placeholder="输入名称、型号、品牌或分类" clearable @input="searchTempProducts" @keyup.enter="selectFirstTempProduct">
                  <template #prefix><el-icon><Search /></el-icon></template>
                </el-input>
              </div>
              <el-button type="primary" plain class="temp-create-entry" @click="openTempCreate">
                <el-icon><Plus /></el-icon>新增临时产品
              </el-button>
            </div>

            <div class="temp-product-grid" v-loading="tempSearchLoading">
              <article
                v-for="row in tempSearchResults"
                :key="row.id"
                class="temp-product-card"
                :class="{ selected: selectedTempProductIds.includes(row.id) }"
                @click="toggleTempProduct(row)"
              >
                <div class="temp-product-image">
                  <el-image v-if="row.image_url" :src="row.image_url" fit="cover">
                    <template #error><div class="temp-image-placeholder"><el-icon><PictureFilled /></el-icon></div></template>
                  </el-image>
                  <div v-else class="temp-image-placeholder"><el-icon><PictureFilled /></el-icon></div>
                </div>
                <div class="temp-product-copy">
                  <div class="temp-product-context">
                    <span>{{ row.category || '未分类' }}<template v-if="authStore.hasPermission('product.admin')"> · {{ row.creator_name || '创建人未知' }}</template></span>
                    <em :class="`status-${row.conversion_status || 'draft'}`">{{ tempConversionStatusText(row) }}</em>
                  </div>
                  <h3 :title="row.name">{{ row.name }}</h3>
                  <p :title="[row.brand, row.model].filter(Boolean).join(' / ')">
                    {{ [row.brand, row.model].filter(Boolean).join(' / ') || '暂无品牌型号' }}
                  </p>
                  <div class="temp-product-footer">
                    <div>
                      <small>指导价 / {{ row.unit || '台' }}</small>
                      <strong>¥{{ formatPrice(row.guide_price) }}</strong>
                    </div>
                    <div class="temp-product-actions">
                      <el-button
                        v-if="canEditTempProduct(row)"
                        plain
                        @click.stop="openTempEdit(row)"
                      >
                        编辑
                      </el-button>
                      <el-button
                        :type="selectedTempProductIds.includes(row.id) ? 'success' : 'primary'"
                        plain
                        @click.stop="toggleTempProduct(row)"
                      >
                        <el-icon><Check v-if="selectedTempProductIds.includes(row.id)" /><Plus v-else /></el-icon>
                        {{ selectedTempProductIds.includes(row.id) ? '已选择' : '选择' }}
                      </el-button>
                    </div>
                  </div>
                </div>
              </article>

              <div v-if="!tempSearchLoading && !tempSearchResults.length" class="temp-pick-empty">
                <el-empty description="没有找到符合条件的临时产品" :image-size="72" />
              </div>
            </div>
          </div>
      </div>

      <div class="unified-picker-footer">
        <div class="unified-picker-summary">
          <span>已选择 <strong>{{ totalPickerSelectionCount }}</strong> 项产品</span>
          <div v-if="selectedPickerSources.length" class="unified-picker-sources">
            <em v-for="source in selectedPickerSources" :key="source.key">
              {{ source.label }} {{ source.count }}
            </em>
          </div>
        </div>
        <el-button
          type="primary"
          :disabled="!totalPickerSelectionCount"
          :loading="isReplacingImportedItem && importMatchComparisonPreparing"
          @click="confirmAllPickerSelections"
        >
          {{ pickerConfirmLabel }}
        </el-button>
      </div>
    </el-drawer>

    <el-dialog
      v-model="importParameterMatchVisible"
      title="核对并选择参数"
      width="900px"
      append-to-body
      :z-index="3200"
      class="modern-dialog import-parameter-match-dialog"
      data-ai-dialog="solution.import-parameter-match"
      :close-on-click-modal="false"
      :before-close="beforeCloseImportParameterMatch"
      @closed="resetImportParameterMatch"
    >
      <div class="import-parameter-match-body">
        <header class="import-parameter-product">
          <span>待匹配产品</span>
          <strong>{{ importParameterMatchContext?.rowName || '--' }}</strong>
          <small>逐项核对 Excel 与产品档案中的参数</small>
        </header>

        <nav class="import-parameter-tabs" role="tablist" aria-label="切换产品档案参数类型">
          <button
            v-for="parameter in importMatchParameterTypes"
            :id="`import-parameter-tab-${parameter.key}`"
            :key="parameter.key"
            type="button"
            role="tab"
            :aria-selected="importParameterMatchActiveType === parameter.key"
            :aria-controls="`import-parameter-panel-${parameter.key}`"
            :tabindex="importParameterMatchActiveType === parameter.key ? 0 : -1"
            :class="{ active: importParameterMatchActiveType === parameter.key }"
            @click="selectImportParameterMatchType(parameter.key)"
            @keydown.left.prevent="moveImportParameterMatchType(-1)"
            @keydown.right.prevent="moveImportParameterMatchType(1)"
          >
            {{ parameter.label }}
          </button>
        </nav>

        <div class="import-parameter-diff-toolbar">
          <div class="import-parameter-diff-legend" aria-label="参数差异颜色说明">
            <span class="is-extra"><i></i>Excel 多出</span>
            <span class="is-different"><i></i>内容不同</span>
            <span class="is-missing"><i></i>Excel 缺少</span>
          </div>
          <span class="import-parameter-diff-summary" aria-live="polite">
            {{ importParameterMatchDiffSummary }}
          </span>
        </div>

        <div class="import-parameter-selection-toolbar">
          <span>勾选需要保留的参数，可混合选择两侧内容</span>
          <div>
            <button type="button" @click="setImportParameterMatchSelection(importParameterMatchExcelItems)">全选 Excel</button>
            <button type="button" @click="setImportParameterMatchSelection(importParameterMatchArchiveItems)">全选当前档案</button>
            <button type="button" @click="setImportParameterMatchSelection([])">清空</button>
          </div>
        </div>

        <div
          :id="`import-parameter-panel-${importParameterMatchActiveType}`"
          class="import-parameter-compare-scroll"
          role="tabpanel"
          :aria-labelledby="`import-parameter-tab-${importParameterMatchActiveType}`"
          tabindex="0"
        >
          <table class="import-parameter-compare-table">
            <caption class="sr-only">Excel 参数与产品档案{{ importParameterMatchActiveLabel }}逐项对比</caption>
            <thead>
              <tr>
                <th scope="col">
                  <div class="import-parameter-source-heading">
                    <span>
                      <strong>Excel 参数</strong>
                      <small>逐项勾选需要保留的内容</small>
                    </span>
                  </div>
                </th>
                <th scope="col">
                  <div class="import-parameter-source-heading">
                    <span>
                      <strong>产品档案参数</strong>
                      <small>{{ importParameterMatchActiveLabel }}</small>
                    </span>
                  </div>
                </th>
              </tr>
            </thead>
            <tbody v-if="importParameterMatchDiffRows.length">
              <tr
                v-for="(comparison, index) in importParameterMatchDiffRows"
                :key="`${importParameterMatchActiveType}-${index}-${comparison.excelIndex || 0}-${comparison.archiveIndex || 0}`"
                :class="[
                  `is-${comparison.status}`,
                  {
                    'has-excel-extra': comparison.excelStatus === 'extra',
                    'has-archive-missing': comparison.archiveStatus === 'missing',
                  },
                ]"
              >
                <td>
                  <label
                    v-if="comparison.excel"
                    class="import-parameter-diff-item is-selectable"
                    :class="{ selected: isImportParameterItemSelected(comparison.excel) }"
                  >
                    <input
                      type="checkbox"
                      :checked="isImportParameterItemSelected(comparison.excel)"
                      :aria-label="`保留 Excel 参数第 ${comparison.excelIndex} 项`"
                      @change="toggleImportParameterItem(comparison.excel, $event.target.checked, comparison.excelIndex)"
                    />
                    <span class="import-parameter-item-index">{{ comparison.excelIndex }}</span>
                    <p>
                      <template v-for="(segment, segmentIndex) in comparison.excelSegments" :key="`excel-${segmentIndex}`">
                        <mark v-if="segment.changed && comparison.status === 'different'">{{ segment.text }}</mark>
                        <span v-else>{{ segment.text }}</span>
                      </template>
                    </p>
                    <em v-if="comparison.excelStatus === 'extra'">Excel 多出</em>
                    <em v-else-if="comparison.status === 'different'">内容不同</em>
                  </label>
                  <div v-else class="import-parameter-diff-item empty"><p>Excel 中无此项</p></div>
                </td>
                <td>
                  <label
                    v-if="comparison.archive"
                    class="import-parameter-diff-item is-selectable"
                    :class="{ selected: isImportParameterItemSelected(comparison.archive) }"
                  >
                    <input
                      type="checkbox"
                      :checked="isImportParameterItemSelected(comparison.archive)"
                      :aria-label="`保留产品档案参数第 ${comparison.archiveIndex} 项`"
                      @change="toggleImportParameterItem(comparison.archive, $event.target.checked, comparison.archiveIndex)"
                    />
                    <span class="import-parameter-item-index">{{ comparison.archiveIndex }}</span>
                    <p>
                      <template v-for="(segment, segmentIndex) in comparison.archiveSegments" :key="`archive-${segmentIndex}`">
                        <mark v-if="segment.changed && comparison.status === 'different'">{{ segment.text }}</mark>
                        <span v-else>{{ segment.text }}</span>
                      </template>
                    </p>
                    <em v-if="comparison.archiveStatus === 'missing'">Excel 缺少</em>
                  </label>
                  <div v-else class="import-parameter-diff-item empty"><p>产品档案中无此项</p></div>
                </td>
              </tr>
            </tbody>
            <tbody v-else>
              <tr class="is-empty">
                <td><div class="import-parameter-diff-item empty"><p>Excel 未填写参数</p></div></td>
                <td><div class="import-parameter-diff-item empty"><p>产品档案未填写{{ importParameterMatchActiveLabel }}</p></div></td>
              </tr>
            </tbody>
          </table>
        </div>

        <p class="import-parameter-choice-note">
          已选 {{ importParameterMatchSelectedItems.length }} 项；确认后按当前选择顺序重新编号，导出时使用这份结果
        </p>
      </div>
      <template #footer>
        <el-button @click="requestCloseImportParameterMatch">取消</el-button>
        <el-button
          type="primary"
          data-ai-action="solution.import-parameter-match.confirm"
          @click="confirmImportParameterMatch"
        >确认参数</el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="importMatchComparisonVisible"
      title="确认产品匹配字段"
      width="920px"
      append-to-body
      :z-index="3200"
      class="modern-dialog import-match-comparison-dialog"
      data-ai-dialog="solution.import-match-comparison"
      :close-on-click-modal="false"
      :close-on-press-escape="false"
      :before-close="beforeCloseImportMatchComparison"
      @closed="resetImportMatchComparison"
    >
      <div class="import-match-comparison-intro">
        <div>
          <span>待匹配产品</span>
          <strong>{{ importMatchComparisonContext?.currentName || '--' }}</strong>
        </div>
        <el-icon><ArrowRight /></el-icon>
        <div>
          <span>已选商城产品</span>
          <strong>{{ importMatchComparisonContext?.archiveName || '--' }}</strong>
        </div>
      </div>

      <div class="import-match-comparison-toolbar">
        <p>请核对导入内容；A1 单价、推荐出厂价和业务员报价将直接采用产品档案值。</p>
        <div v-if="importMatchComparisonFields.length">
          <el-button size="small" plain @click="setAllImportMatchChoices('current')">全部保留 Excel</el-button>
          <el-button size="small" type="primary" plain @click="setAllImportMatchChoices('archive')">全部使用产品档案</el-button>
        </div>
      </div>

      <div v-if="importMatchStandardFields.length" class="import-match-comparison-table" role="table" aria-label="Excel 与产品档案普通字段对比">
        <div class="import-match-comparison-row is-header" role="row">
          <div role="columnheader">字段</div>
          <div role="columnheader">Excel 当前值</div>
          <div role="columnheader">产品档案值</div>
        </div>
        <div
          v-for="field in importMatchStandardFields"
          :key="field.key"
          class="import-match-comparison-row"
          role="row"
        >
          <div class="import-match-field-name" role="cell">{{ field.label }}</div>
          <div
            class="import-match-value-option"
            :class="{ selected: importMatchComparisonChoices[field.key] === 'current' }"
            role="cell"
            :data-ai-field="`solution.import-match.${field.key}.current`"
            @click="importMatchComparisonChoices[field.key] = 'current'"
          >
            <el-radio v-model="importMatchComparisonChoices[field.key]" value="current">保留当前</el-radio>
            <el-image
              v-if="field.type === 'image' && field.currentPreview"
              :src="field.currentPreview"
              fit="contain"
              class="import-match-image-preview"
            >
              <template #error><span class="import-match-empty-value">图片无法预览</span></template>
            </el-image>
            <span v-else class="import-match-value-text" :class="{ empty: !field.currentDisplay }">
              {{ field.currentDisplay || '未填写' }}
            </span>
          </div>
          <div
            class="import-match-value-option"
            :class="{ selected: importMatchComparisonChoices[field.key] === 'archive' }"
            role="cell"
            :data-ai-field="`solution.import-match.${field.key}.archive`"
            @click="importMatchComparisonChoices[field.key] = 'archive'"
          >
            <el-radio v-model="importMatchComparisonChoices[field.key]" value="archive">使用档案值</el-radio>
            <el-image
              v-if="field.type === 'image' && field.archivePreview"
              :src="field.archivePreview"
              fit="contain"
              class="import-match-image-preview"
            >
              <template #error><span class="import-match-empty-value">图片无法预览</span></template>
            </el-image>
            <span v-else class="import-match-value-text" :class="{ empty: !field.archiveDisplay }">
              {{ field.archiveDisplay || '未填写' }}
            </span>
          </div>
        </div>
      </div>

      <section v-if="importMatchParameterFields.length" class="import-match-parameter-section" aria-label="参数逐项对比">
        <div class="import-match-parameter-section-head">
          <strong>参数</strong>
          <span>勾选需要保留的参数，可混合选择 Excel 与产品档案内容</span>
        </div>

        <nav class="import-parameter-tabs" role="tablist" aria-label="切换待匹配产品的档案参数类型">
          <button
            v-for="parameter in importMatchParameterTypes"
            :id="`import-match-parameter-tab-${parameter.key}`"
            :key="parameter.key"
            type="button"
            role="tab"
            :aria-selected="importMatchActiveParameterType === parameter.key"
            :aria-controls="`import-match-parameter-panel-${parameter.key}`"
            :tabindex="importMatchActiveParameterType === parameter.key ? 0 : -1"
            :class="{ active: importMatchActiveParameterType === parameter.key }"
            @click="selectImportMatchParameterType(parameter.key)"
            @keydown.left.prevent="moveImportMatchParameterType(-1)"
            @keydown.right.prevent="moveImportMatchParameterType(1)"
          >
            {{ parameter.label }}
          </button>
        </nav>

        <div class="import-parameter-diff-toolbar">
          <div class="import-parameter-diff-legend" aria-label="参数差异颜色说明">
            <span class="is-extra"><i></i>Excel 多出</span>
            <span class="is-different"><i></i>内容不同</span>
            <span class="is-missing"><i></i>Excel 缺少</span>
          </div>
          <span class="import-parameter-diff-summary" aria-live="polite">
            {{ importMatchParameterDiffSummary }}
          </span>
        </div>

        <div class="import-parameter-selection-toolbar">
          <span>三个 Tab 共享同一份最终选择，切换参数类型不会清空已勾选内容</span>
          <div>
            <button type="button" @click="setImportMatchParameterSelection(importMatchParameterExcelItems)">全选 Excel</button>
            <button type="button" @click="setImportMatchParameterSelection(importMatchParameterArchiveItems)">全选当前档案</button>
            <button type="button" @click="setImportMatchParameterSelection([])">清空</button>
          </div>
        </div>

        <div
          :id="`import-match-parameter-panel-${importMatchActiveParameterType}`"
          class="import-parameter-compare-scroll"
          role="tabpanel"
          :aria-labelledby="`import-match-parameter-tab-${importMatchActiveParameterType}`"
          tabindex="0"
        >
          <table class="import-parameter-compare-table">
            <caption class="sr-only">Excel 参数与产品档案{{ importMatchActiveParameterLabel }}逐项对比</caption>
            <thead>
              <tr>
                <th scope="col">
                  <div class="import-parameter-source-heading">
                    <span>
                      <strong>Excel 参数</strong>
                      <small>逐项勾选需要保留的内容</small>
                    </span>
                  </div>
                </th>
                <th scope="col">
                  <div class="import-parameter-source-heading">
                    <span>
                      <strong>产品档案参数</strong>
                      <small>{{ importMatchActiveParameterLabel }}</small>
                    </span>
                  </div>
                </th>
              </tr>
            </thead>
            <tbody v-if="importMatchParameterDiffRows.length">
              <tr
                v-for="(comparison, index) in importMatchParameterDiffRows"
                :key="`product-match-${importMatchActiveParameterType}-${index}-${comparison.excelIndex || 0}-${comparison.archiveIndex || 0}`"
                :class="[
                  `is-${comparison.status}`,
                  {
                    'has-excel-extra': comparison.excelStatus === 'extra',
                    'has-archive-missing': comparison.archiveStatus === 'missing',
                  },
                ]"
              >
                <td>
                  <label
                    v-if="comparison.excel"
                    class="import-parameter-diff-item is-selectable"
                    :class="{ selected: isImportMatchParameterItemSelected(comparison.excel) }"
                  >
                    <input
                      type="checkbox"
                      :checked="isImportMatchParameterItemSelected(comparison.excel)"
                      :aria-label="`保留 Excel 参数第 ${comparison.excelIndex} 项`"
                      @change="toggleImportMatchParameterItem(comparison.excel, $event.target.checked, comparison.excelIndex)"
                    />
                    <span class="import-parameter-item-index">{{ comparison.excelIndex }}</span>
                    <p>
                      <template v-for="(segment, segmentIndex) in comparison.excelSegments" :key="`product-excel-${segmentIndex}`">
                        <mark v-if="segment.changed && comparison.status === 'different'">{{ segment.text }}</mark>
                        <span v-else>{{ segment.text }}</span>
                      </template>
                    </p>
                    <em v-if="comparison.excelStatus === 'extra'">Excel 多出</em>
                    <em v-else-if="comparison.status === 'different'">内容不同</em>
                  </label>
                  <div v-else class="import-parameter-diff-item empty"><p>Excel 中无此项</p></div>
                </td>
                <td>
                  <label
                    v-if="comparison.archive"
                    class="import-parameter-diff-item is-selectable"
                    :class="{ selected: isImportMatchParameterItemSelected(comparison.archive) }"
                  >
                    <input
                      type="checkbox"
                      :checked="isImportMatchParameterItemSelected(comparison.archive)"
                      :aria-label="`保留产品档案参数第 ${comparison.archiveIndex} 项`"
                      @change="toggleImportMatchParameterItem(comparison.archive, $event.target.checked, comparison.archiveIndex)"
                    />
                    <span class="import-parameter-item-index">{{ comparison.archiveIndex }}</span>
                    <p>
                      <template v-for="(segment, segmentIndex) in comparison.archiveSegments" :key="`product-archive-${segmentIndex}`">
                        <mark v-if="segment.changed && comparison.status === 'different'">{{ segment.text }}</mark>
                        <span v-else>{{ segment.text }}</span>
                      </template>
                    </p>
                    <em v-if="comparison.archiveStatus === 'missing'">Excel 缺少</em>
                  </label>
                  <div v-else class="import-parameter-diff-item empty"><p>产品档案中无此项</p></div>
                </td>
              </tr>
            </tbody>
            <tbody v-else>
              <tr class="is-empty">
                <td><div class="import-parameter-diff-item empty"><p>Excel 未填写参数</p></div></td>
                <td><div class="import-parameter-diff-item empty"><p>产品档案未填写{{ importMatchActiveParameterLabel }}</p></div></td>
              </tr>
            </tbody>
          </table>
        </div>

        <p class="import-parameter-choice-note">
          已选 {{ importMatchParameterSelectedItems.length }} 项；完成匹配后按当前选择顺序重新编号
        </p>
      </section>

      <el-empty
        v-if="!importMatchStandardFields.length && !importMatchParameterFields.length"
        description="Excel 内容与产品档案一致，可直接完成匹配"
        :image-size="56"
      />

      <template #footer>
        <div class="import-match-comparison-footer">
          <span v-if="importMatchUnresolvedCount">还有 {{ importMatchUnresolvedCount }} 个字段未选择</span>
          <span v-else-if="importMatchParameterFields.length">普通字段已确认，参数已选 {{ importMatchParameterSelectedItems.length }} 项</span>
          <span v-else-if="importMatchComparisonFields.length">已完成全部字段选择</span>
          <span v-else>未发现字段差异</span>
          <div>
            <el-button @click="requestCloseImportMatchComparison">返回选品</el-button>
            <el-button
              type="primary"
              :disabled="!canConfirmImportMatchComparison"
              data-ai-action="solution.import-match.confirm"
              @click="confirmImportMatchComparison"
            >确认并完成匹配</el-button>
          </div>
        </div>
      </template>
    </el-dialog>

    <el-drawer
      v-model="tempCreateVisible"
      direction="rtl"
      size="72vw"
      resizable
      :z-index="2500"
      append-to-body
      destroy-on-close
      :with-header="false"
      :close-on-click-modal="true"
      :close-on-press-escape="false"
      :before-close="beforeCloseTempEditor"
      class="temp-create-drawer is-third-level-temp-drawer"
      modal-class="temp-create-drawer-mask"
    >
      <TempProductEdit
        v-if="tempCreateVisible"
        ref="tempProductEditRef"
        embedded
        :embedded-pick="!editingTempProductId"
        :product-id="editingTempProductId"
        :initial-data="tempCreateInitialData"
        :target-label="isProductBusiness ? '产品清单' : '当前教室'"
        @saved="handleEmbeddedTempSaved"
        @cancel-request="closeTempEditor"
      />
    </el-drawer>

    <el-dialog
      v-model="quickPricingVisible"
      title="快捷操作"
      width="480px"
      class="modern-dialog quick-pricing-dialog"
      append-to-body
      draggable
      :z-index="2800"
      :close-on-click-modal="false"
      :before-close="beforeCloseQuickPricing"
    >
      <div class="quick-pricing-scope">
        <span>作用范围</span>
        <strong>{{ quickPricingScopeLabel }}</strong>
        <em>{{ quickPricingTargets.length }} 项</em>
      </div>
      <el-form
        label-position="top"
        class="quick-pricing-form"
        :class="{ 'is-product-business': isProductBusiness }"
      >
        <el-form-item label="业务员毛利率">
          <div class="quick-rate-input">
            <el-input-number
              v-model="quickPricingForm.salesMarginRate"
              :min="0"
              :max="99.99"
              :precision="2"
              :step="1"
              :controls="false"
              placeholder="不填则不修改"
            />
            <span>%</span>
          </div>
        </el-form-item>
        <template v-if="!isProductBusiness">
          <el-form-item label="经销商毛利率">
            <div class="quick-rate-input">
              <el-input-number
                v-model="quickPricingForm.dealerMarginRate"
                :min="0"
                :max="99.99"
                :precision="2"
                :step="1"
                :controls="false"
                placeholder="不填则不修改"
              />
              <span>%</span>
            </div>
          </el-form-item>
          <el-form-item label="预算审计余量">
            <div class="quick-rate-input">
              <el-input-number
                v-model="quickPricingForm.budgetAuditMarginRate"
                :min="0"
                :max="99.99"
                :precision="2"
                :step="1"
                :controls="false"
                placeholder="不填则不修改"
              />
              <span>%</span>
            </div>
          </el-form-item>
        </template>
        <p class="quick-pricing-hint">
          快捷操作只批量修改毛利率，不受编辑锁影响，并按当前正向/反向规则联动价格。
        </p>
      </el-form>
      <template #footer>
        <el-button @click="requestCloseQuickPricing">取消</el-button>
        <el-button type="primary" :disabled="!quickPricingTargets.length" @click="applyQuickPricing">应用</el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="quoteCustomizationVisible"
      :title="`定制内容 - ${quoteCustomizationForm.name || '产品'}`"
      width="560px"
      class="modern-dialog quote-customization-dialog"
      append-to-body
      :close-on-click-modal="false"
      :before-close="beforeCloseQuoteCustomization"
    >
      <el-form label-position="top">
        <el-form-item label="定制内容" required>
          <el-input
            v-model="quoteCustomizationForm.content"
            type="textarea"
            :rows="5"
            maxlength="2000"
            show-word-limit
            placeholder="填写尺寸、材质、颜色、工艺、文字或其他定制要求"
          />
        </el-form-item>
        <el-form-item label="附件">
          <FileDropZone
            accept="image/*,.pdf,.doc,.docx,.xls,.xlsx"
            multiple
            :disabled="quoteCustomizationUploading"
            class="quote-customization-drop"
            @files="uploadQuoteCustomizationFiles"
          >
            <Upload :size="17" />
            <strong>上传附件</strong>
            <span class="upload-tip">支持点击、拖拽或粘贴；单个文件不超过 30MB</span>
          </FileDropZone>
          <div v-if="quoteCustomizationForm.attachments.length" class="customization-files">
            <div v-for="(file, index) in quoteCustomizationForm.attachments" :key="file.url" class="customization-file">
              <el-image
                v-if="isQuoteCustomizationImage(file)"
                class="customization-file-image"
                :src="file.url"
                :preview-src-list="[file.url]"
                :alt="file.name || '定制附件图片'"
                fit="cover"
                preview-teleported
                hide-on-click-modal
                title="点击查看大图"
              />
              <span v-else class="customization-file-type">文件</span>
              <a :href="file.url" target="_blank" rel="noopener">{{ file.name }}</a>
              <span>{{ formatFileSize(file.size) }}</span>
              <el-button link type="danger" @click="removeQuoteCustomizationFile(index)">删除</el-button>
            </div>
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="requestCloseQuoteCustomization">取消</el-button>
        <el-button type="primary" @click="saveQuoteCustomization">保存定制内容</el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="solutionImportDialogVisible"
      :title="isTemplateMode ? '导入模板 Excel' : '导入方案 Excel'"
      width="560px"
      class="modern-dialog solution-import-dialog"
      append-to-body
      :z-index="3200"
      modal-class="solution-import-dialog-mask"
      :close-on-click-modal="false"
      :close-on-press-escape="!importingSolutionExcel"
      :show-close="!importingSolutionExcel"
      data-ai-dialog="solution.excel-import"
      :before-close="beforeCloseSolutionImport"
      @closed="resetSolutionImportDialog"
    >
      <div class="solution-import-dialog-body">
        <div class="solution-import-warning" role="note">
          <strong>{{ isTemplateMode ? '导入后将覆盖当前模板工作草稿' : '导入后将覆盖当前方案内容' }}</strong>
          <span v-if="isTemplateMode">当前用户的模板工作草稿会被 Excel 内容替换；已保存的模板不会改变，保存模板后生效。</span>
          <span v-else>当前用户的工作草稿会被 Excel 内容替换；已保存并生效的方案版本不会改变。</span>
        </div>
        <SolutionExcelImportPanel
          v-model="currentSolutionImportFile"
          :business-type="isProductBusiness ? 'product' : 'project'"
          :import-mode="solutionImportMode"
          :allow-direct-import="canUseDirectSolutionImport"
          :disabled="importingSolutionExcel"
          :overlay-hint="isTemplateMode ? '文件将覆盖当前模板工作草稿' : '文件将覆盖当前方案工作草稿'"
          @update:import-mode="handleSolutionImportModeChange"
          @download-template="downloadProjectImportTemplate"
        />
      </div>
      <template #footer>
        <el-button :disabled="importingSolutionExcel" @click="requestCloseSolutionImport">取消</el-button>
        <el-button
          type="primary"
          :loading="importingSolutionExcel"
          :disabled="!currentSolutionImportFile"
          data-ai-action="solution.excel-import.confirm"
          @click="importCurrentSolutionExcel"
        >
          {{ importingSolutionExcel ? '导入中...' : '覆盖并导入' }}
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="exportDialogVisible"
      title="导出方案 Excel"
      width="520px"
      class="modern-dialog solution-export-dialog"
      append-to-body
      :z-index="3200"
      :close-on-click-modal="false"
    >
      <div class="solution-export-form">
        <section class="solution-export-section solution-export-project-field-section">
          <div class="solution-export-section-head">
            <strong>导出字段</strong>
            <span>{{ exportProjectFieldMode === 'full' ? '包含当前清单的全部业务字段' : (isProductBusiness ? '仅导出业务员报价' : '仅导出预算价') }}</span>
          </div>
          <el-radio-group
            v-model="exportProjectFieldMode"
            class="solution-export-parameter-options"
            :aria-label="`${isProductBusiness ? '产品销售' : '项目销售'}导出字段范围`"
            data-ai-field="solution-export.field-mode"
          >
            <el-radio-button value="minimal">{{ isProductBusiness ? '最小字段（仅业务员报价）' : '最小字段（仅预算价）' }}</el-radio-button>
            <el-radio-button value="full">完整字段（含成本价）</el-radio-button>
          </el-radio-group>
        </section>

        <section class="solution-export-section solution-export-parameter-section">
          <div class="solution-export-section-head">
            <strong>参数内容</strong>
            <span>{{ isProductBusiness ? '用于产品清单的参数列' : '每间教室分别生成一个工作表' }}</span>
          </div>
          <el-radio-group v-model="exportParameterType" class="solution-export-parameter-options">
            <el-radio-button value="scheme">方案参数</el-radio-button>
            <el-radio-button value="tender">招标参数</el-radio-button>
            <el-radio-button value="bid">投标参数</el-radio-button>
          </el-radio-group>
        </section>

        <p class="solution-export-note">导出内容来自当前方案工作区；Excel 会保留数量、金额和毛利率的计算公式，打开后可继续调整并自动重算。</p>
      </div>
      <template #footer>
        <el-button @click="exportDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="exportingSolution" @click="exportSolutionExcel">
          <el-icon><Download /></el-icon>导出
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="itemParameterVisible"
      :title="`产品参数 - ${itemParameterForm.name || '产品'}`"
      width="680px"
      append-to-body
      class="modern-dialog item-parameter-dialog"
      data-ai-dialog="solution.item-parameter"
      :close-on-click-modal="false"
      :before-close="beforeCloseItemParameter"
    >
      <div class="item-parameter-editor">
        <p>每行填写一项参数，保存后将自动重新编号，并同步用于方案预览和 Excel 导出。</p>
        <el-input
          v-model="itemParameterForm.text"
          type="textarea"
          :rows="12"
          maxlength="10000"
          show-word-limit
          :readonly="isHistoryLocked"
          :placeholder="isHistoryLocked ? '暂无参数' : '每行填写一项参数'"
          aria-label="方案产品参数"
        />
      </div>
      <template #footer>
        <el-button @click="requestCloseItemParameter">{{ isHistoryLocked ? '关闭' : '取消' }}</el-button>
        <el-button
          v-if="!isHistoryLocked"
          type="primary"
          data-ai-action="solution.item-parameter.save"
          @click="saveItemParameter"
        >保存参数</el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="itemRemarkVisible"
      :title="`产品备注 - ${itemRemarkForm.name || '产品'}`"
      width="520px"
      class="modern-dialog item-remark-dialog"
      append-to-body
      :close-on-click-modal="false"
      :before-close="beforeCloseItemRemark"
    >
      <el-input
        v-model="itemRemarkForm.remark"
        type="textarea"
        :rows="7"
        maxlength="2000"
        show-word-limit
        :readonly="isHistoryLocked"
        :placeholder="isHistoryLocked ? '暂无备注' : '填写产品相关说明、交付要求或其他补充信息'"
      />
      <template #footer>
        <el-button @click="requestCloseItemRemark">{{ isHistoryLocked ? '关闭' : '取消' }}</el-button>
        <el-button v-if="!isHistoryLocked" type="primary" @click="saveItemRemark">保存备注</el-button>
      </template>
    </el-dialog>

  </div>
</template>

<script setup>
import { ref, reactive, shallowRef, onMounted, onUnmounted, computed, watch, nextTick, defineComponent, h } from 'vue'
import { useRoute, useRouter, onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router'
import { useMediaQuery } from '@vueuse/core'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ChevronDown, ChevronUp, Download, Eye, EyeOff, GripVertical, Hash, Link2, Lock, LockOpen, Pin, RefreshCw, Upload, Zap } from 'lucide-vue-next'
import api, { apiFetchRaw } from '../api'
import { useAuthStore } from '../stores/auth'
import { confirmDiscardChanges, createUnsavedPromptBeforeClose, stableSnapshot } from '../utils/unsavedChanges'
import { copyTemplateClassroomItems, templateClassroom, uniqueClassroomName } from '../utils/classroomTemplate'
import {
  formatProductQuantity,
  normalizeSolutionQuantity,
  SOLUTION_QUANTITY_MIN,
  SOLUTION_QUANTITY_STEP,
} from '../utils/productQuantity'
import AuditLogTable from '../components/AuditLogTable.vue'
import CartSolutionPicker from '../components/solution/CartSolutionPicker.vue'
import ExistingSolutionProductPicker from '../components/solution/ExistingSolutionProductPicker.vue'
import SolutionDiffDialog from '../components/solution/SolutionDiffDialog.vue'
import SolutionAnomalyReviewAction from '../components/solution/SolutionAnomalyReviewAction.vue'
import SolutionExcelImportPanel from '../components/solution/SolutionExcelImportPanel.vue'
import { solutionImportSummary } from '../utils/solutionImportSummary'
import SolutionTemplateSelect from '../components/solution/SolutionTemplateSelect.vue'
import SolutionMallPickerDrawer from '../components/solution/SolutionMallPickerDrawer.vue'
import SolutionParameterSummary from '../components/solution/SolutionParameterSummary.vue'
import SolutionProductSummary from '../components/solution/SolutionProductSummary.vue'
import { applyA1PriceUpdates } from '../utils/solutionA1Access'
import SolutionQuoteSheet from '../components/solution/SolutionQuoteSheet.vue'
import SolutionAuxiliaryFees from '../components/solution/SolutionAuxiliaryFees.vue'
import { usePublicAuxiliaryFees } from '../composables/usePublicAuxiliaryFees'
import RouteDrawer from '../components/RouteDrawer.vue'
import FileDropZone from '../components/FileDropZone.vue'
import ClassroomDesignDocuments from '../components/solution/ClassroomDesignDocuments.vue'
import SolutionWordAttachments from '../components/solution/SolutionWordAttachments.vue'
import { normalizeWordAttachments, replaceWordAttachmentsForType, wordAttachmentsForType, WORD_DOCUMENT_TYPES } from '../utils/solutionWordAttachments'
import { normalizeClassroomDesignDocuments } from '../utils/classroomDesignDocuments'
import { sharedTemplateDesignDocuments, sharedTemplateWordAttachments } from '../utils/templateAttachments'
import {
  productOwnership,
  proposedBidUnitPrice,
  proposedBudgetUnitPrice,
} from '../utils/solutionPricing'
import {
  importedSalespersonQuote,
  matchedTemporaryImportMetadata,
  resolveTemporaryMatchPrices,
} from '../utils/solutionImportTempMatch'
import {
  SOLUTION_MANUAL_ORDER, sortSolutionItems, orderOptionBundleItems,
  canReorderSolutionItem, planSolutionItemMove, preserveSolutionItemOrder, nextSolutionManualOrder,
  solutionManualOrder, orderSolutionRoomItems,
} from '../utils/solutionItemSorting'
import { useSolutionItemReorder } from '../composables/useSolutionItemReorder'
import { unresolvedSolutionMatchMessage } from '../utils/solutionMatchCompletion'
import { matchesSearch } from '../utils/search'
import { compareParameterItems, splitParameterItems } from '../utils/parameterText'
import { isProductOrderType } from '../utils/orderType'
import { auxiliaryFeeTotal, auxiliaryFeeValidationMessage, emptyAuxiliaryFees, normalizeAuxiliaryFees, toManualAuxiliaryFees, withAutomaticAuxiliaryAmounts } from '../utils/auxiliaryFees'
import {
  classroomCategoryAssignment,
  classroomCategoryKey,
  cloneDefaultClassroomCategories,
  fallbackClassroomCategory,
  isUnassignedClassroomCategory,
  normalizeClassroomCategories,
} from '../utils/classroomCategories'
import OpportunityDetail from './OpportunityDetail.vue'
import ProductDetail from './ProductDetail.vue'
import TempProductDetail from './TempProductDetail.vue'
import TempProductEdit from './TempProductEdit.vue'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()
const canViewAdminPrices = computed(() => authStore.roles.includes('admin'))
const canEditA1 = computed(() => authStore.hasPermission('solution.a1.edit'))
const isDesktopPriceView = useMediaQuery('(min-width: 768px)')
const showAdminPrices = computed(() => canViewAdminPrices.value && isDesktopPriceView.value)
const solutionDetailRef = ref(null)
const templateRecord = ref(null)
const templateImportSource = ref('')
const templateImportedAt = ref('')
const isTemplateMode = computed(() => Boolean(route.params.templateId))
const isDesktopTemplate = computed(() => isTemplateMode.value && isDesktopPriceView.value)
const isCompanyTemplate = computed(() => isTemplateMode.value && templateRecord.value?.scope === 'company')
const templateAttachmentsSupported = computed(() => !isCompanyTemplate.value || templateRecord.value?.attachment_scope === 'template')
const isTemplateEditable = computed(() => Boolean(templateRecord.value?.can_edit) && templateAttachmentsSupported.value)

const finalOpportunityStages = new Set(['bid_won', 'contract_signed'])
const historyOpportunityStages = new Set(['bid_won', 'contract_signed', 'lost', 'paused'])
function goBack() {
  if (isTemplateMode.value) {
    router.push({ path: '/solution-templates', query: { tab: route.query.tab === 'company' ? 'company' : 'personal' } })
    return
  }
  const customer = sol.value?.customer_name || ''
  const oppId = route.params.opportunityId
  router.push({
    path: '/projects',
    query: {
      scope: route.query.scope === 'all' ? 'all' : 'mine',
      ...(customer ? { customer } : {}),
      oppId,
    },
  })
}

function handleBack() {
  goBack()
}

onUnmounted(() => {
  window.clearTimeout(workingDraftTimer)
  window.removeEventListener('beforeunload', protectWorkingDraftUnload)
  window.removeEventListener('resize', scheduleSolutionTableLayout)
  window.visualViewport?.removeEventListener('resize', scheduleSolutionTableLayout)
  solutionDrawerResizeObserver?.disconnect()
  if (solutionDrawerLayoutFrame !== null) window.cancelAnimationFrame(solutionDrawerLayoutFrame)
  summaryActionsTarget.value = null
})

const activeTab = ref('detail')
const classroomListCollapsed = shallowRef(false)
const solutionTableMaxHeight = 438
const solutionTableMinHeight = 240
const solutionTableHeight = shallowRef(solutionTableMaxHeight)
const solutionTableRef = ref(null)
const solutionTablePanelRef = ref(null)
const classroomToolbarRef = ref(null)
const summaryActionsRef = ref(null)
const solutionColumnLayoutRevision = shallowRef(0)
const selectedPreviewSections = ref([])
const exportDialogVisible = shallowRef(false)
const exportingSolution = shallowRef(false)
const solutionImportDialogVisible = shallowRef(false)
const importingSolutionExcel = shallowRef(false)
const currentSolutionImportFile = shallowRef(null)
const solutionImportInitialSnapshot = shallowRef('')
const exportSections = ref([])
const exportParameterType = shallowRef('scheme')
const exportProjectFieldMode = shallowRef('minimal')
const quoteUnits = ref([])
const quoteUnitOptions = ['迈杰', '优学', '宝诺']
function normalizeQuoteUnits(value) {
  const values = Array.isArray(value) ? value : [value]
  const unit = values.find(item => quoteUnitOptions.includes(String(item || '').trim()))
  return unit ? [String(unit).trim()] : []
}
function emptyQuoteTargets() {
  return {
    salesperson: { amount: null, margin: null, auxiliary_amount: null },
    dealer: { amount: null, margin: null },
    budget: { amount: null },
    classroom_count: null,
    fee: null,
  }
}
const quoteTargets = ref(emptyQuoteTargets())
const frozenSolutionColumns = reactive({
  product: false,
  brand: false,
})
const solutionTableLayoutKey = computed(() => (
  // ElementPlus retains an old numeric height when height becomes undefined.
  // Recreate at the breakpoint so mobile keeps its original max-height layout.
  `solution-table-${Number(isDesktopPriceView.value)}-${Number(frozenSolutionColumns.product)}-${Number(frozenSolutionColumns.brand)}-${solutionColumnLayoutRevision.value}`
))
// Keep template field choices independent from ordinary solution preferences.
const templateDefaultHiddenColumns = new Set([
  'kingdeeCode', 'dealer', 'actualFactory', 'salesMargin',
  'dealerMargin', 'proposedBid', 'budgetAuditMargin',
])
const solutionColumnVisibility = reactive({
  index: true,
  product: true,
  parameter: true,
  model: true,
  kingdeeCode: true,
  brand: true,
  ownership: true,
  customization: true,
  optionSelection: true,
  quantity: true,
  totalQuantity: true,
  unit: true,
  a0: true,
  bom: true,
  a1: true,
  auxiliaryFee: true,
  costSubtotal: true,
  dealer: true,
  actualFactory: true,
  salesMargin: true,
  dealerMargin: true,
  proposedBid: true,
  budgetAuditMargin: true,
  proposedBudget: true,
  remark: true,
  operation: true,
})

const solutionColumnDefinitions = [
  { key: 'index', label: '序号' },
  { key: 'product', label: '产品' },
  { key: 'parameter', label: '参数' },
  { key: 'model', label: '型号' },
  { key: 'kingdeeCode', label: '金蝶代码' },
  { key: 'brand', label: '品牌' },
  { key: 'ownership', label: '产品属性' },
  { key: 'customization', label: '定制属性' },
  { key: 'optionSelection', label: '选购详情' },
  { key: 'quantity', label: '数量' },
  { key: 'totalQuantity', label: '总数量', integrationOnly: true },
  { key: 'unit', label: '单位' },
  { key: 'bom', label: 'BOM价', adminOnly: true },
  { key: 'a0', label: 'A0单价', adminOnly: true },
  { key: 'a1', label: 'A1单价' },
  { key: 'auxiliaryFee', label: '辅助费用', productOnly: true },
  { key: 'costSubtotal', label: '成本小计', productOnly: true },
  { key: 'dealer', label: '推荐出厂价' },
  { key: 'actualFactory', label: '业务员报价' },
  { key: 'salesMargin', label: '业务员毛利率' },
  { key: 'dealerMargin', label: '经销商毛利率', integrationOnly: true },
  { key: 'proposedBid', label: '经销商拟中标价', integrationOnly: true },
  { key: 'budgetAuditMargin', label: '预算审计余量', integrationOnly: true },
  { key: 'proposedBudget', label: '拟预算价', integrationOnly: true },
  { key: 'remark', label: '备注' },
  { key: 'operation', label: '操作' },
]

const defaultSolutionColumnOrder = solutionColumnDefinitions.map(column => column.key)
const solutionColumnOrder = ref([...defaultSolutionColumnOrder])
const draggingSolutionColumnKey = shallowRef('')
const solutionColumnDragMoved = shallowRef(false)
const suppressSolutionColumnClick = shallowRef(false)
const isDefaultSolutionColumnOrder = computed(() => (
  solutionColumnOrder.value.length === defaultSolutionColumnOrder.length
  && solutionColumnOrder.value.every((key, index) => key === defaultSolutionColumnOrder[index])
))
const availableSolutionColumns = computed(() => {
  const rank = new Map(solutionColumnOrder.value.map((key, index) => [key, index]))
  return solutionColumnDefinitions
    .filter(column => (!column.integrationOnly || !isProductBusiness.value) && (!column.productOnly || isProductBusiness.value)
      && (!column.adminOnly || showAdminPrices.value))
    .slice()
    .sort((left, right) => (rank.get(left.key) ?? Number.MAX_SAFE_INTEGER) - (rank.get(right.key) ?? Number.MAX_SAFE_INTEGER))
})
const orderedVisibleSolutionColumns = computed(() => availableSolutionColumns.value.filter(column => isSolutionColumnVisible(column.key)))
const hiddenSolutionColumns = computed(() => availableSolutionColumns.value.filter(column => (
  !solutionColumnVisibility[column.key]
)))
const hiddenSolutionColumnLabels = computed(() => hiddenSolutionColumns.value.map(column => solutionColumnLabel(column.key)))

const solutionColumnPreferenceOwner = computed(() => {
  const user = authStore.user || {}
  return user.id || user.auth_user_id || authStore.session?.user_id || authStore.session?.auth_user_id || user.username || ''
})
const solutionColumnPreferencesReady = shallowRef(false)

function solutionColumnPreferenceStorageKey(owner) {
  return isDesktopTemplate.value
    ? `maijie-mall:template-columns:v1:${String(owner)}`
    : `maijie-mall:solution-columns:v2:${String(owner)}`
}

function legacySolutionColumnPreferenceStorageKey(owner) {
  return `maijie-mall:solution-columns:v1:${String(owner)}`
}

function restoreSolutionColumnPreferences(owner) {
  solutionColumnPreferencesReady.value = false
  solutionColumnDefinitions.forEach(column => {
    solutionColumnVisibility[column.key] = !(isDesktopTemplate.value && templateDefaultHiddenColumns.has(column.key))
  })
  solutionColumnOrder.value = [...defaultSolutionColumnOrder]
  if (!owner || typeof window === 'undefined') return
  try {
    const currentPreference = window.localStorage.getItem(solutionColumnPreferenceStorageKey(owner))
    const legacyPreference = currentPreference || isDesktopTemplate.value
      ? null
      : window.localStorage.getItem(legacySolutionColumnPreferenceStorageKey(owner))
    const stored = JSON.parse(currentPreference || legacyPreference || 'null')
    if (stored?.visibility && typeof stored.visibility === 'object') {
      solutionColumnDefinitions.forEach(column => {
        if (typeof stored.visibility[column.key] === 'boolean') solutionColumnVisibility[column.key] = stored.visibility[column.key]
      })
    }
    if (Array.isArray(stored?.order)) {
      const validKeys = new Set(defaultSolutionColumnOrder)
      let orderedKeys = [...new Set(stored.order.filter(key => validKeys.has(key)))]
      if (!orderedKeys.includes('parameter')) {
        const productIndex = orderedKeys.indexOf('product')
        orderedKeys.splice(productIndex >= 0 ? productIndex + 1 : orderedKeys.length, 0, 'parameter')
      }
      if (!orderedKeys.includes('kingdeeCode')) {
        const modelIndex = orderedKeys.indexOf('model')
        orderedKeys.splice(modelIndex >= 0 ? modelIndex + 1 : orderedKeys.length, 0, 'kingdeeCode')
      }
      for (const key of ['bom', 'a0']) {
        if (!orderedKeys.includes(key)) {
          const anchor = orderedKeys.indexOf('a1')
          orderedKeys.splice(anchor >= 0 ? anchor : orderedKeys.length, 0, key)
        }
      }
      if (stored.adminPriceOrderVersion !== 1) {
        const a0Index = orderedKeys.indexOf('a0')
        const bomIndex = orderedKeys.indexOf('bom')
        if (a0Index < bomIndex) {
          orderedKeys[a0Index] = 'bom'
          orderedKeys[bomIndex] = 'a0'
        }
      }
      if (legacyPreference) {
        orderedKeys = orderedKeys.filter(key => key !== 'unit')
        const quantityAnchor = orderedKeys.includes('totalQuantity') ? 'totalQuantity' : 'quantity'
        const quantityIndex = orderedKeys.indexOf(quantityAnchor)
        orderedKeys.splice(quantityIndex >= 0 ? quantityIndex + 1 : orderedKeys.length, 0, 'unit')
      }
      solutionColumnOrder.value = [...orderedKeys, ...defaultSolutionColumnOrder.filter(key => !orderedKeys.includes(key))]
    }
  } catch {
    // Ignore unavailable or malformed browser storage and keep the defaults.
  } finally {
    solutionColumnPreferencesReady.value = true
  }
}

function persistSolutionColumnPreferences() {
  const owner = solutionColumnPreferenceOwner.value
  if (!owner || !solutionColumnPreferencesReady.value || typeof window === 'undefined') return
  const visibility = Object.fromEntries(solutionColumnDefinitions.map(column => [column.key, isSolutionColumnVisible(column.key)]))
  try {
    window.localStorage.setItem(solutionColumnPreferenceStorageKey(owner), JSON.stringify({
      visibility,
      order: [...solutionColumnOrder.value],
      adminPriceOrderVersion: 1,
    }))
  } catch {
    // Column settings remain usable for the current page when storage is unavailable.
  }
}

watch(
  [solutionColumnPreferenceOwner, isDesktopTemplate],
  ([owner]) => restoreSolutionColumnPreferences(owner),
  { immediate: true },
)
watch(
  () => ({
    visibility: solutionColumnDefinitions.map(column => solutionColumnVisibility[column.key]),
    order: [...solutionColumnOrder.value],
  }),
  persistSolutionColumnPreferences,
  { deep: true },
)

function solutionColumnLabel(key) {
  if (key === 'quantity') return isProductBusiness.value ? '数量' : '单间数量'
  return solutionColumnDefinitions.find(column => column.key === key)?.label || key
}

function isSolutionColumnVisible(key) {
  return solutionColumnVisibility[key] !== false
}

function isSolutionColumnFrozen(key) {
  return frozenSolutionColumns[key] === true
}

function toggleSolutionColumnFreeze(key) {
  if (!(key in frozenSolutionColumns)) return
  frozenSolutionColumns[key] = !isSolutionColumnFrozen(key)
  nextTick(() => solutionTableRef.value?.doLayout?.())
}

function toggleSolutionColumn(key) {
  solutionColumnVisibility[key] = !isSolutionColumnVisible(key)
}

function showAllSolutionColumns() {
  availableSolutionColumns.value.forEach(column => {
    solutionColumnVisibility[column.key] = true
  })
}

function resetSolutionColumnOrder() {
  if (isDefaultSolutionColumnOrder.value) return
  draggingSolutionColumnKey.value = ''
  solutionColumnDragMoved.value = false
  solutionColumnOrder.value = [...defaultSolutionColumnOrder]
  solutionColumnLayoutRevision.value += 1
  nextTick(() => solutionTableRef.value?.doLayout?.())
}

function startSolutionColumnDrag(key, event) {
  draggingSolutionColumnKey.value = key
  solutionColumnDragMoved.value = false
  suppressSolutionColumnClick.value = false
  event.dataTransfer.effectAllowed = 'move'
  event.dataTransfer.setData('text/plain', key)
  const rect = event.currentTarget.getBoundingClientRect()
  event.dataTransfer.setDragImage(
    event.currentTarget,
    Math.max(0, Math.min(event.clientX - rect.left, rect.width)),
    Math.max(0, Math.min(event.clientY - rect.top, rect.height)),
  )
}

function reorderSolutionColumnDuringDrag(targetKey, event) {
  const sourceKey = draggingSolutionColumnKey.value
  if (!sourceKey || sourceKey === targetKey) return
  const rect = event.currentTarget.getBoundingClientRect()
  const position = event.clientY < rect.top + rect.height / 2 ? 'before' : 'after'
  if (event.dataTransfer) event.dataTransfer.dropEffect = 'move'
  const sourceIndex = solutionColumnOrder.value.indexOf(sourceKey)
  const currentTargetIndex = solutionColumnOrder.value.indexOf(targetKey)
  if (sourceIndex < 0 || currentTargetIndex < 0) return
  if (position === 'before' && sourceIndex === currentTargetIndex - 1) return
  if (position === 'after' && sourceIndex === currentTargetIndex + 1) return
  const next = solutionColumnOrder.value.filter(key => key !== sourceKey)
  const targetIndex = next.indexOf(targetKey)
  if (targetIndex < 0) return
  next.splice(targetIndex + (position === 'after' ? 1 : 0), 0, sourceKey)
  solutionColumnOrder.value = next
  solutionColumnDragMoved.value = true
}

function finishSolutionColumnDrag() {
  const moved = solutionColumnDragMoved.value
  if (moved) {
    solutionColumnLayoutRevision.value += 1
    suppressSolutionColumnClick.value = true
    nextTick(() => solutionTableRef.value?.doLayout?.())
    window.setTimeout(() => { suppressSolutionColumnClick.value = false }, 0)
  }
  draggingSolutionColumnKey.value = ''
  solutionColumnDragMoved.value = false
}

function handleSolutionColumnCardClick(key) {
  if (suppressSolutionColumnClick.value) return
  toggleSolutionColumn(key)
}

const ColumnVisibilityToggle = defineComponent({
  name: 'ColumnVisibilityToggle',
  props: {
    columnKey: { type: String, required: true },
    label: { type: String, required: true },
  },
  setup(props) {
    return () => {
      const visible = isSolutionColumnVisible(props.columnKey)
      const Icon = visible ? Eye : EyeOff
      return h('button', {
        type: 'button',
        class: ['column-visibility-toggle', { 'is-hidden': !visible }],
        title: visible ? `隐藏${props.label}` : `显示${props.label}`,
        'aria-label': visible ? `隐藏${props.label}` : `显示${props.label}`,
        'aria-pressed': visible,
        onClick: event => {
          event.stopPropagation()
          toggleSolutionColumn(props.columnKey)
        },
      }, [h(Icon, { size: 13, strokeWidth: 2 })])
    }
  },
})

const activePricingEditKey = shallowRef('')
const pricingDirection = shallowRef('forward')
const factoryLinkTarget = shallowRef('actualFactoryPrice')
const dealerLinkTarget = shallowRef('proposedBidPrice')
const budgetLinkTarget = shallowRef('proposedBudgetPrice')
const quickPricingVisible = shallowRef(false)
const quickPricingInitialSnapshot = shallowRef('')
const quickPricingForm = reactive({
  salesMarginRate: null,
  dealerMarginRate: null,
  budgetAuditMarginRate: null,
})
const loading = ref(false)
const sol = ref(null)
const opportunity = ref(null)
const creatingSolution = ref(false)
const projectCreateDialogVisible = shallowRef(false)
const projectTemplatesLoading = shallowRef(false)
const projectTemplates = ref([])
const projectCreateForm = reactive({ mode: 'blank', templateId: null, name: '' })
const projectImportFile = shallowRef(null)
const projectImportMode = shallowRef('match')
const solutionImportMode = shallowRef('match')
const projectCreateInitialSnapshot = shallowRef('')
const opportunityDetailVisible = shallowRef(false)
const opportunityDetailClosing = shallowRef(false)
const projectContext = computed(() => sol.value || opportunity.value)
const projectCustomerName = computed(() => sol.value?.customer_name || opportunity.value?.customer_name || '')
const projectOpportunityName = computed(() => sol.value?.opportunity_name || opportunity.value?.name || '')
const isProductBusiness = computed(() => isProductOrderType(
  sol.value?.opportunity_order_type || opportunity.value?.order_type,
))
const currentQuoteUser = computed(() => authStore.user?.name || authStore.user?.username || '')
const items = ref([])
const versions = ref([])
const versionsLoading = shallowRef(false)
const openingVersionId = shallowRef(null)
const diffVisible = shallowRef(false)
const diffLoading = shallowRef(false)
const diffData = ref({ changes: [] })
const currentUserId = computed(() => Number(
  authStore.user?.id
  || authStore.user?.auth_user_id
  || authStore.session?.user_id
  || authStore.session?.auth_user_id
  || 0,
))
const canDeleteSolution = computed(() => {
  if (isTemplateMode.value) return false
  if (authStore.hasPermission('solution.review')) return true
  const userId = currentUserId.value
  if (!userId) return false
  return [sol.value?.created_by_id, opportunity.value?.created_by_id]
    .some(value => Number(value) === userId)
})
const canEditTempProducts = computed(() => authStore.hasPermission('temp_product.edit'))
const productPickerVisible = shallowRef(false)
const solutionMallPickerRef = ref(null)
const pickerProductDetailVisible = shallowRef(false)
const pickerProductDetailRef = ref(null)
const pickerProductDetailClosing = shallowRef(false)
const pickerProductDetail = ref(null)
const pickerProductDetailMode = shallowRef('view')
const solutionProductDetailVisible = shallowRef(false)
const solutionProductDetailRef = ref(null)
const solutionProductDetailClosing = shallowRef(false)
const solutionProductDetail = ref(null)
const productPickerMode = shallowRef('mall')
const replacementItemId = shallowRef(null)
const importParameterMatchVisible = shallowRef(false)
const importParameterMatchContext = shallowRef(null)
const importParameterMatchSelectedItems = ref([])
const importParameterMatchInitialSnapshot = shallowRef('')
const importParameterMatchActiveType = shallowRef('scheme')
const importMatchComparisonVisible = shallowRef(false)
const importMatchComparisonPreparing = shallowRef(false)
const importMatchComparisonContext = shallowRef(null)
const importMatchComparisonChoices = reactive({})
const importMatchParameterSelectedItems = ref([])
const importMatchComparisonInitialSnapshot = shallowRef('')
const importMatchParameterTypes = Object.freeze([
  { key: 'scheme', label: '方案参数' },
  { key: 'tender', label: '招标参数' },
  { key: 'bid', label: '投标参数' },
])
const importParameterMatchActiveDefinition = computed(() => (
  importMatchParameterTypes.find(parameter => parameter.key === importParameterMatchActiveType.value)
  || importMatchParameterTypes[0]
))
const importParameterMatchActiveLabel = computed(() => importParameterMatchActiveDefinition.value.label)
const importParameterMatchExcelItems = computed(() => (
  splitParameterItems(importParameterMatchContext.value?.excelParameter || '')
))
const importParameterMatchArchiveItems = computed(() => (
  matchParameterValues(
    importParameterMatchContext.value?.row?.snapshot_json || {},
    importParameterMatchActiveType.value,
  ).flatMap(value => splitParameterItems(value))
))
const importParameterMatchDiffRows = computed(() => compareParameterItems(
  importParameterMatchExcelItems.value,
  importParameterMatchArchiveItems.value,
))
const importParameterMatchSelectedKeys = computed(() => new Set(
  importParameterMatchSelectedItems.value.map(importParameterSelectionIdentity),
))
const importParameterMatchDiffSummary = computed(() => {
  return summarizeParameterDiffRows(importParameterMatchDiffRows.value)
})
const importMatchActiveParameterType = shallowRef('scheme')
const productPickerSessionKey = ref(0)
const pickerSelections = reactive({ mall: [], cart: [], temp: [], existing: [] })
const replacementIntent = shallowRef('')
const pickerSourceLabels = {
  mall: '商城选品',
  cart: '购物车',
  temp: '临时产品',
  existing: '方案已有',
}
const totalPickerSelectionCount = computed(() => (
  Object.values(pickerSelections).reduce((sum, rows) => sum + rows.length, 0)
))
const selectedPickerSources = computed(() => (
  Object.entries(pickerSelections)
    .filter(([, rows]) => rows.length)
    .map(([key, rows]) => ({ key, label: pickerSourceLabels[key], count: rows.length }))
))
const replacementItem = computed(() => (
  replacementItemId.value
    ? items.value.find(item => String(item.id) === String(replacementItemId.value)) || null
    : null
))
const isReplacingImportedItem = computed(() => Boolean(replacementItem.value))
const isManualProductReplacement = computed(() => (
  Boolean(replacementItem.value) && replacementIntent.value === 'manual'
))
const productPickerTitle = computed(() => {
  if (isManualProductReplacement.value) return '替换产品'
  if (isReplacingImportedItem.value) return '匹配导入产品'
  return isProductBusiness.value ? '添加产品' : '添加商品到教室'
})
const importMatchSearchKeyword = computed(() => {
  if (isManualProductReplacement.value) return ''
  const row = replacementItem.value
  const snapshot = row?.snapshot_json || {}
  return String(snapshot.import_original_name || snapshot.name || row?.product_name || '').trim()
})
const importMatchComparisonFields = computed(() => importMatchComparisonContext.value?.fields || [])
const importMatchParameterFields = computed(() => importMatchComparisonFields.value.filter(field => field.type === 'parameter'))
const importMatchStandardFields = computed(() => importMatchComparisonFields.value.filter(field => field.type !== 'parameter'))
const importMatchActiveParameterDefinition = computed(() => (
  importMatchParameterTypes.find(parameter => parameter.key === importMatchActiveParameterType.value)
  || importMatchParameterTypes[0]
))
const importMatchActiveParameterLabel = computed(() => importMatchActiveParameterDefinition.value.label)
const importMatchParameterExcelItems = computed(() => (
  Array.isArray(importMatchComparisonContext.value?.excelParameterItems)
    ? importMatchComparisonContext.value.excelParameterItems
    : []
))
const importMatchParameterArchiveItems = computed(() => (
  matchParameterValues(
    importMatchComparisonContext.value?.archiveSnapshot || {},
    importMatchActiveParameterType.value,
  ).flatMap(value => splitParameterItems(value))
))
const importMatchParameterDiffRows = computed(() => compareParameterItems(
  importMatchParameterExcelItems.value,
  importMatchParameterArchiveItems.value,
))
const importMatchParameterSelectedKeys = computed(() => new Set(
  importMatchParameterSelectedItems.value.map(importParameterSelectionIdentity),
))
const importMatchParameterDiffSummary = computed(() => (
  summarizeParameterDiffRows(importMatchParameterDiffRows.value)
))
const importMatchUnresolvedCount = computed(() => importMatchStandardFields.value.reduce(
  (count, field) => count + (importMatchComparisonChoices[field.key] ? 0 : 1),
  0,
))
const canConfirmImportMatchComparison = computed(() => importMatchUnresolvedCount.value === 0)
const productPickerOptions = computed(() => {
  if (isReplacingImportedItem.value) {
    return [
      { label: '商城选品', value: 'mall' },
      { label: '临时产品', value: 'temp' },
    ]
  }
  return [
    { label: '商城选品', value: 'mall' },
    { label: '购物车', value: 'cart' },
    { label: '临时产品', value: 'temp' },
    ...(!isTemplateMode.value ? [{ label: '方案已有', value: 'existing' }] : []),
  ]
})
const pickerConfirmLabel = computed(() => (
  isReplacingImportedItem.value
    ? '确认替换'
    : `确认添加到${productPickerTargetLabel.value}`
))
const pricingFormulaTips = Object.freeze({
  a1: '来自产品档案同步的 A1 单价。',
  auxiliaryFee: '当前产品分摊的我方承担辅助费用。',
  costSubtotal: '成本小计 = A1 单价 + 辅助费用。',
  dealer: '来自商品或产品档案的推荐出厂价，不参与本页公式联动。',
  actualFactory: '产品销售：业务员报价 = 成本小计 / (1 - 业务员毛利率)；项目销售：业务员报价 = A1 单价 / (1 - 业务员毛利率)。',
  salesMargin: '产品销售：业务员毛利率 = (业务员报价 - 成本小计) / 业务员报价；项目销售：业务员毛利率 = (业务员报价 - A1 单价) / 业务员报价。',
  dealerMargin: '经销商毛利率 = (经销商拟中标价 - 业务员报价) / 经销商拟中标价 * 100%。',
  proposedBid: '经销商拟中标价 = 业务员报价 / (1 - 经销商毛利率)。',
  budgetAuditMargin: '预算审计余量 = (拟预算价 - 经销商拟中标价) / 拟预算价 * 100%。',
  proposedBudget: '拟预算价 = 经销商拟中标价 / (1 - 预算审计余量)。',
})
const addingClassroom = ref('')
const addingClassroomCategory = shallowRef(null)
const productPickerTargetLabel = computed(() => {
  if (isProductBusiness.value) return '产品清单'
  const room = addingClassroom.value || '未分组'
  const category = addingClassroomCategory.value
  return category
    ? `${room} · ${[category.group_name, category.child_name].filter(Boolean).join(' / ')}`
    : room
})
const solutionKeyword = ref('')
const classroomDialogVisible = ref(false)
const classroomDialogMode = shallowRef('create')
const classroomCreateSource = ref('blank')
const classroomTemplates = ref([])
const classroomTemplatesLoading = ref(false)
const selectedClassroomTemplateId = ref(null)
const selectedClassroomTemplate = ref(null)
const classroomTemplateLoading = ref(false)
const classroomTemplateError = ref('')
let classroomTemplateRequestId = 0
const copyingClassroom = shallowRef('')
const renamingClassroom = shallowRef('')
const classroomFormRef = ref(null)
const classroomForm = reactive({ name: '' })
const classroomInitialSnapshot = shallowRef('')
const solutionInfoDialogVisible = ref(false)
const solutionInfoSaving = ref(false)
const solutionInfoForm = reactive({ name: '', remark: '' })
const solutionInfoInitialSnapshot = shallowRef('')
// Temp product state
const tempCreateVisible = shallowRef(false)
const editingTempProductId = ref(null)
const tempCreateInitialData = ref(null)
const tempProductEditRef = ref(null)
const tempSearch = ref('')
const tempSearchLoading = ref(false)
const tempSearchResults = ref([])
const selectedTempProduct = ref(null)
const selectedTempProductIds = ref([])
const selectedTempProducts = computed(() => tempSearchResults.value.filter(row => selectedTempProductIds.value.includes(row.id)))

watch(productPickerVisible, (isVisible) => {
  if (!isVisible) {
    tempCreateVisible.value = false
    editingTempProductId.value = null
    tempCreateInitialData.value = null
    replacementItemId.value = null
    replacementIntent.value = ''
    addingClassroomCategory.value = null
    return
  }
  tempCreateVisible.value = false
  editingTempProductId.value = null
  tempCreateInitialData.value = null
  tempSearch.value = importMatchSearchKeyword.value
  selectedTempProduct.value = null
  selectedTempProductIds.value = []
  resetPickerSelections()
  productPickerSessionKey.value += 1
})

watch(productPickerMode, (mode) => {
  if (productPickerVisible.value && mode === 'temp') loadTempProducts(tempSearch.value)
})

const stageLabels = {
  new: '新建线索',
  following: '持续跟进',
  confirmed: '需求确认',
  solution_design: '方案渗透',
  bidding: '招标攻坚',
  bid_won: '中标确认',
  contract_signed: '合同签订',
  lost: '失败/放弃',
  paused: '暂停',
}
const historyEditEnabled = ref(false)
const isHistoryProject = computed(() => !isTemplateMode.value && Boolean(sol.value?.opportunity_presales_completed))
const isHistoryContext = computed(() => !isTemplateMode.value && (isHistoryProject.value || route.query.project_scope === 'history'))
const isHistoryLocked = computed(() => (
  (isTemplateMode.value && !isTemplateEditable.value)
  || sol.value?.review_status === 'pending'
  || (isHistoryContext.value && !historyEditEnabled.value)
))
const canImportSolution = computed(() => (
  Boolean(sol.value?.id)
  && !isHistoryLocked.value
  && authStore.hasPermission('solution.edit')
))
const canUseDirectSolutionImport = computed(() => authStore.hasPermission('solution.direct_import'))
const projectScope = computed(() => isHistoryContext.value ? 'history' : 'presales')
const projectListScope = computed(() => route.query.scope === 'all' ? 'all' : 'mine')

function scopedQuery(extra = {}) {
  return {
    ...extra,
    scope: projectListScope.value,
    project_scope: projectScope.value,
  }
}

function opportunityRoute(extra = {}) {
  return {
    path: `/opportunity/${route.params.opportunityId}`,
    query: scopedQuery(extra),
  }
}

function solutionRoute(solutionId) {
  return {
    path: `/opportunity/${route.params.opportunityId}/solution/${solutionId}`,
    query: scopedQuery(),
  }
}

function goOpportunityDetail() {
  if (isTemplateMode.value) return
  opportunityDetailClosing.value = false
  opportunityDetailVisible.value = true
}

function openExportDialog() {
  if (!sol.value?.id) return
  exportSections.value = isProductBusiness.value ? ['products'] : ['classrooms', 'products']
  exportParameterType.value = 'scheme'
  exportProjectFieldMode.value = 'minimal'
  exportDialogVisible.value = true
}

function openSolutionImportDialog() {
  if (!canImportSolution.value || importingSolutionExcel.value) return
  currentSolutionImportFile.value = null
  solutionImportMode.value = 'match'
  solutionImportInitialSnapshot.value = stableSnapshot({ importMode: 'match', importFile: null })
  solutionImportDialogVisible.value = true
}

function handleSolutionImportModeChange(mode) {
  solutionImportMode.value = mode === 'direct' && canUseDirectSolutionImport.value ? 'direct' : 'match'
}

function handleProjectImportModeChange(mode) {
  projectImportMode.value = mode === 'direct' && canUseDirectSolutionImport.value ? 'direct' : 'match'
}

function solutionImportSnapshot() {
  return stableSnapshot({
    importMode: solutionImportMode.value,
    importFile: fileSnapshot(currentSolutionImportFile.value),
  })
}

function hasUnsavedSolutionImport() {
  return solutionImportSnapshot() !== solutionImportInitialSnapshot.value
}

async function requestCloseSolutionImport() {
  if (importingSolutionExcel.value) return
  if (hasUnsavedSolutionImport() && !(await confirmDiscardChanges({
    message: '当前选择的 Excel 文件尚未导入，退出后将不会保留。',
  }))) return
  solutionImportDialogVisible.value = false
}

async function beforeCloseSolutionImport(done) {
  if (importingSolutionExcel.value) return
  if (hasUnsavedSolutionImport() && !(await confirmDiscardChanges({
    message: '当前选择的 Excel 文件尚未导入，退出后将不会保留。',
  }))) return
  done()
}

function resetSolutionImportDialog() {
  if (!importingSolutionExcel.value) {
    currentSolutionImportFile.value = null
    solutionImportMode.value = 'match'
  }
}

function exportResponseFilename(response, fallback) {
  const disposition = response.headers.get('Content-Disposition') || ''
  const encoded = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1]
  if (encoded) {
    try { return decodeURIComponent(encoded) } catch { /* use the ASCII fallback below */ }
  }
  const plain = disposition.match(/filename="?([^";]+)"?/i)?.[1]
  return plain || fallback
}

async function exportSolutionExcel() {
  if (!sol.value?.id || exportingSolution.value) return
  const sections = isProductBusiness.value ? ['products'] : ['products', 'classrooms']
  if (!sections.length) {
    ElMessage.warning('至少选择一项导出内容')
    return
  }
  const query = new URLSearchParams({ sections: sections.join(',') })
  query.set('use_working_draft', '1')
  if (isProductBusiness.value) {
    query.set('product_field_mode', exportProjectFieldMode.value)
  } else {
    query.set('project_field_mode', exportProjectFieldMode.value)
  }
  query.set('parameter_type', exportParameterType.value)
  exportingSolution.value = true
  try {
    if (!isTemplateMode.value) await publicFees.flush()
    window.clearTimeout(workingDraftTimer)
    await persistWorkingDraft()
    query.set('_draft_revision', draftRevision.value)
    const exportResource = isTemplateMode.value ? 'solution-templates' : 'solutions'
    const response = await apiFetchRaw(
      `/api/maijie-mall/exports/${exportResource}/${encodeURIComponent(sol.value.id)}?${query.toString()}`,
      { method: 'GET' },
      null,
      { timeoutMs: 60000 },
    )
    const blob = await response.blob()
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    const fieldModeSuffix = exportProjectFieldMode.value === 'full'
      ? '（含成本价）'
      : (isProductBusiness.value ? '（仅业务员报价）' : '（仅预算价）')
    link.download = exportResponseFilename(response, `方案-${sol.value.id}-清单${fieldModeSuffix}.xlsx`)
    document.body.appendChild(link)
    link.click()
    link.remove()
    URL.revokeObjectURL(url)
    exportDialogVisible.value = false
    ElMessage.success('方案 Excel 已导出')
  } catch (error) {
    markDraftConflict(error)
    ElMessage.error(error?.message || '导出方案失败')
  } finally {
    exportingSolution.value = false
  }
}

function closeOpportunityDetail() {
  opportunityDetailClosing.value = true
}

function finishCloseOpportunityDetail() {
  opportunityDetailVisible.value = false
  opportunityDetailClosing.value = false
}

function syncProjectScopeQuery() {
  if (isTemplateMode.value) return
  const expectedScope = sol.value?.opportunity_presales_completed ? 'history' : 'presales'
  if (route.query.project_scope !== expectedScope) {
    router.replace({
      query: {
        ...route.query,
        project_scope: expectedScope,
      },
    })
  }
}

function guardHistoryCreate() {
  if (!isHistoryProject.value) return false
  ElMessage.info('历史项目不支持新建内容，请在售前项目中处理')
  return true
}

function toggleHistoryEdit() {
  if (historyEditEnabled.value && hasDirty.value) {
    ElMessage.warning('当前有未保存修改，请先保存后再锁定')
    return
  }
  historyEditEnabled.value = !historyEditEnabled.value
  ElMessage.info(historyEditEnabled.value ? '历史项目编辑已开启' : '历史项目已锁定')
}

function ensureHistoryEditable() {
  if (!draftReady.value && sol.value) {
    ElMessage.warning('请先成功读取工作草稿后再编辑')
    return false
  }
  if (!isHistoryLocked.value) return true
  if (!templateAttachmentsSupported.value) {
    ElMessage.info('公司模板附件共享尚未发布，当前仅可查看')
    return false
  }
  if (isTemplateMode.value && !isTemplateEditable.value) {
    ElMessage.info('公司模板仅系统管理员或创建该模板的项目管理员可以编辑')
    return false
  }
  if (sol.value?.review_status === 'pending') {
    ElMessage.info('该版本正在审核，不能继续修改；可从其他版本打开后再生成新版本')
    return false
  }
  ElMessage.info('历史项目已锁定，请先点击「开启编辑」')
  return false
}

function reviewStatusLabel(status) {
  return { draft: '草稿', pending: '待审核', approved: '已通过', rejected: '已驳回' }[status] || '草稿'
}

function formatDateTime(value) {
  if (!value) return '--'
  return new Date(value).toLocaleString('zh-CN', { hour12: false })
}

async function loadVersions() {
  if (!sol.value?.id) return
  versionsLoading.value = true
  try {
    const res = await api.get(`/solutions/${sol.value.id}/versions`)
    versions.value = res.data || []
  } finally {
    versionsLoading.value = false
  }
}

function openVersionsTab() {
  activeTab.value = 'versions'
  loadVersions()
}

async function openVersion(version) {
  if (wordAttachmentBusy.value) return
  if (!version?.id || openingVersionId.value != null || !draftReady.value) return
  const versionId = Number(version.id)
  const isOpenVersion = versionId === Number(sol.value?.id)
  openingVersionId.value = versionId
  try {
    if (workingDraftRequest) await workingDraftRequest
    const target = isOpenVersion ? null : await api.get(`/solutions/${versionId}/working-draft`)
    const revision = isOpenVersion ? draftRevision.value : String(target.data?.revision ?? '0')
    if ((isOpenVersion ? hasDirty.value : target.data?.payload) && !(await confirmDiscardChanges({
      title: '是否放弃修改', message: `同步为 V${version.version_no} 会清除该版本的个人工作草稿，并恢复正式版本内容。`,
    }))) return
    if (isOpenVersion) {
      draftReady.value = false
      window.clearTimeout(workingDraftTimer)
      queuedWorkingDraftPayload = null
      if (workingDraftRequest) await workingDraftRequest
    }
    await api.delete(`/solutions/${versionId}/working-draft`, { data: { _draft_revision: revision } })
    activeTab.value = 'detail'
    if (isOpenVersion) await loadSolution()
    else await router.push(solutionRoute(versionId))
    ElMessage.success(`已同步为 V${version.version_no}`)
  } catch (error) {
    if (isOpenVersion) {
      draftReady.value = true
      markDraftConflict(error)
    }
    ElMessage.error('同步失败，本页修改已保留，请重新读取后重试')
  } finally {
    openingVersionId.value = null
  }
}

async function showVersionDiff(version) {
  diffVisible.value = true
  diffLoading.value = true
  diffData.value = { changes: [] }
  try {
    const res = await api.get(`/solutions/${version.id}/diff`)
    diffData.value = res.data || { changes: [] }
  } finally {
    diffLoading.value = false
  }
}

const extraClassrooms = ref([])
const roomCategoryConfigs = reactive({})
const selectedRoomCategoryKeys = reactive({})
const roomDeletedFixedItems = reactive({})
const roomDesignDocuments = reactive({})
const roomWordAttachments = reactive({})
const templateDesignDocuments = ref(normalizeClassroomDesignDocuments({}))
const templateWordAttachments = ref([])
const activeDesignDocuments = computed(() => isCompanyTemplate.value
  ? templateDesignDocuments.value : roomDesignDocuments[designDocumentRoomName.value] || {})
const activeWordAttachments = computed(() => isCompanyTemplate.value
  ? templateWordAttachments.value : roomWordAttachments[wordAttachmentRoomName.value] || [])
const wordAttachmentBusyByType = reactive({})
const wordAttachmentBusy = computed(() => Object.values(wordAttachmentBusyByType).some(Boolean))
const wordAttachmentRoomName = computed(() => isProductBusiness.value ? '未分组' : designDocumentRoomName.value)
const canEditWordAttachments = computed(() => draftReady.value && draftState.value !== 'conflict'
  && !isHistoryLocked.value && (isTemplateMode.value ? isTemplateEditable.value : authStore.hasPermission('solution.edit')))

function updateRoomWordAttachments(documentType, value) {
  if ((!isCompanyTemplate.value && !wordAttachmentRoomName.value) || !canEditWordAttachments.value || !ensureHistoryEditable()) return
  if (isCompanyTemplate.value) {
    templateWordAttachments.value = replaceWordAttachmentsForType(templateWordAttachments.value, documentType, value)
    markDirty('templateWordAttachments')
    return
  }
  roomWordAttachments[wordAttachmentRoomName.value] = replaceWordAttachmentsForType(
    roomWordAttachments[wordAttachmentRoomName.value], documentType, value,
  )
  markDirty('roomWordAttachments')
}

async function prepareWordAttachmentUpload() {
  if (!canEditWordAttachments.value || !ensureHistoryEditable()) throw new Error('当前方案不可编辑，请重新读取草稿或检查权限')
  await persistWorkingDraft()
  return draftRevision.value
}
const classroomDesignDocumentsRef = ref(null)
const designDocumentRoomName = computed(() => activeClassroom.value?.name
  || (classrooms.value.length === 1 ? classrooms.value[0].name : ''))

function updateRoomDesignDocuments(value) {
  if (draftState.value === 'conflict' || (!isCompanyTemplate.value && !designDocumentRoomName.value) || !ensureHistoryEditable()) return
  if (isCompanyTemplate.value) {
    templateDesignDocuments.value = normalizeClassroomDesignDocuments(value)
    markDirty('templateDesignDocuments')
    return
  }
  roomDesignDocuments[designDocumentRoomName.value] = normalizeClassroomDesignDocuments(value)
  markDirty('roomDesignDocuments')
}
const auxiliaryFees = ref(emptyAuxiliaryFees())
const publicWorkspaceFees = ref([])
const publicFees = usePublicAuxiliaryFees({
  fees: auxiliaryFees,
  editable: () => !isTemplateMode.value && !isHistoryLocked.value && authStore.hasPermission('solution.edit'),
  convert: value => editableAuxiliaryFees(value),
})
const { statusText: publicFeeStatus, error: publicFeeError, state: publicFeeState } = publicFees
async function retryPublicFees() {
  try { await publicFees.retry() } catch (error) { ElMessage.error(error.message) }
}
async function reloadPublicFees() {
  try {
    if (publicFees.pending.value) await ElMessageBox.confirm('重新读取会放弃尚未保存的辅助费用修改，是否继续？', '读取公共辅助费用', { type: 'warning', confirmButtonText: '重新读取', cancelButtonText: '取消' })
    await publicFees.refresh(true)
  } catch (error) { if (error !== 'cancel' && error !== 'close') ElMessage.error('读取辅助费用失败，请重试') }
}
const normalizedAuxiliaryFees = computed(() => withAutomaticAuxiliaryAmounts(auxiliaryFees.value, items.value, itemTotalQuantity))
function updateAuxiliaryFees(value) {
  if (isHistoryLocked.value || (!isTemplateMode.value && !authStore.hasPermission('solution.edit'))) return
  const nextFees = normalizeAuxiliaryFees(value)
  const currentFees = normalizeAuxiliaryFees(auxiliaryFees.value)
  if (JSON.stringify(nextFees) === JSON.stringify(currentFees)) return
  auxiliaryFees.value = nextFees
  if (isTemplateMode.value) markDirty('auxiliaryFees')
  else publicFees.schedule()
}

function editableAuxiliaryFees(value) {
  // Old project payloads never contributed fees. Only new manual fee rows
  // should become project costs; product sales retain their legacy conversion.
  return isProductBusiness.value || value?.mode === 'manual'
    ? toManualAuxiliaryFees(value, items.value, itemTotalQuantity)
    : emptyAuxiliaryFees()
}

const bidPriceInput = ref(null)
const budgetPriceInput = ref(null)
const proposalDiscountPercent = ref(100)
const roomDiscounts = reactive({})
const roomCounts = reactive({})
const roomNumbers = reactive({})
const roomNumberDialogVisible = shallowRef(false)
const roomNumberClassroom = shallowRef('')
const roomNumberDraft = ref([])
const roomNumberInitialSnapshot = shallowRef('')
const selectedRoomName = shallowRef('')

function normalizeRoomNumbers(values, count) {
  const roomCount = Math.max(Number.parseInt(count, 10) || 1, 1)
  const source = Array.isArray(values) ? values : []
  return Array.from({ length: roomCount }, (_, index) => String(source[index] ?? '').trim())
}

function roomNumberFilledCount(name) {
  return normalizeRoomNumbers(roomNumbers[name], getRoomCount(name)).filter(Boolean).length
}

function onRoomCountChange(name, value) {
  roomNumbers[name] = normalizeRoomNumbers(roomNumbers[name], value)
  markDirty('roomConfig')
}

function openRoomNumbers(name) {
  roomNumberClassroom.value = name
  roomNumberDraft.value = normalizeRoomNumbers(roomNumbers[name], getRoomCount(name))
  roomNumberInitialSnapshot.value = stableSnapshot(roomNumberDraft.value)
  roomNumberDialogVisible.value = true
}

function hasUnsavedRoomNumbers() {
  return !isHistoryLocked.value && stableSnapshot(roomNumberDraft.value) !== roomNumberInitialSnapshot.value
}

async function requestCloseRoomNumbers() {
  if (hasUnsavedRoomNumbers() && !(await confirmDiscardChanges())) return
  roomNumberDialogVisible.value = false
}

async function beforeCloseRoomNumbers(done) {
  if (hasUnsavedRoomNumbers() && !(await confirmDiscardChanges())) return
  done()
}

function saveRoomNumbers() {
  if (!ensureHistoryEditable()) return
  const name = roomNumberClassroom.value
  if (!name) return
  roomNumbers[name] = normalizeRoomNumbers(roomNumberDraft.value, getRoomCount(name))
  markDirty('roomConfig')
  roomNumberDialogVisible.value = false
  ElMessage.success('教室号已保存到当前方案草稿')
}

function toggleRoom(name) {
  if (wordAttachmentBusy.value) return
  if (selectedRoomName.value === name) {
    selectedRoomName.value = ''
    return
  }
  selectedRoomName.value = name
}

function ensureRoomDiscounts() {
  for (const room of classrooms.value) {
    if (roomDiscounts[room.name] === undefined) roomDiscounts[room.name] = 1
    if (roomCounts[room.name] === undefined) roomCounts[room.name] = 1
    roomNumbers[room.name] = normalizeRoomNumbers(roomNumbers[room.name], roomCounts[room.name])
    ensureRoomCategoryConfig(room.name)
    if (!Array.isArray(roomDeletedFixedItems[room.name])) roomDeletedFixedItems[room.name] = []
  }
}

function ensureRoomCategoryConfig(roomName, categories) {
  if (!roomName || isProductBusiness.value) return []
  if (categories !== undefined || !Array.isArray(roomCategoryConfigs[roomName])) {
    roomCategoryConfigs[roomName] = normalizeClassroomCategories(categories)
  }
  const groups = roomCategoryConfigs[roomName]
  const selectedKey = selectedRoomCategoryKeys[roomName]
  const selectionExists = groups.some(group => (
    classroomCategoryKey(group.key) === selectedKey
    || group.children.some(child => classroomCategoryKey(group.key, child.key) === selectedKey)
  ))
  if (!selectionExists) selectedRoomCategoryKeys[roomName] = groups[0]?.key || ''
  return groups
}

function roomCategoryGroups(roomName) {
  return ensureRoomCategoryConfig(roomName)
}

function selectedRoomCategory(roomName) {
  const groups = roomCategoryGroups(roomName)
  const selectedKey = selectedRoomCategoryKeys[roomName]
  for (const group of groups) {
    if (classroomCategoryKey(group.key) === selectedKey) return classroomCategoryAssignment(group)
    const child = group.children.find(row => classroomCategoryKey(group.key, row.key) === selectedKey)
    if (child) return classroomCategoryAssignment(group, child)
  }
  return null
}

function selectRoomCategory(roomName, group, child = null) {
  selectedRoomCategoryKeys[roomName] = classroomCategoryKey(group.key, child?.key)
}

function itemClassroomCategory(item) {
  return fallbackClassroomCategory(item)
}

function itemMatchesRoomCategory(item, category) {
  if (!category) return true
  const itemCategory = itemClassroomCategory(item)
  if (itemCategory.group_key !== category.group_key) return false
  return !category.child_key || itemCategory.child_key === category.child_key
}

function selectedRoomCategoryLabel(roomName) {
  const category = selectedRoomCategory(roomName)
  if (!category) return '未指定分类'
  return [category.group_name, category.child_name].filter(Boolean).join(' / ')
}

const classrooms = computed(() => {
  if (isProductBusiness.value) return [{ name: '未分组' }]
  const fromItems = [...new Set(items.value.map(i => i.classroom_type || '未分组'))]
  const fromExtra = extraClassrooms.value.map(c => c.name)
  const all = [...new Set([...fromItems, ...fromExtra])]
  return all.map(n => ({ name: n }))
})

const sortedItems = computed(() => sortSolutionItems(items.value))
const hasManualSolutionItemOrder = computed(() => items.value.some(row => solutionManualOrder(row) !== null))
const solutionQuoteItems = computed(() => hasManualSolutionItemOrder.value ? orderedSolutionDraftItems() : items.value)

const activeClassroom = computed(() => (
  isProductBusiness.value
    ? classrooms.value[0] || null
    : classrooms.value.find(room => room.name === selectedRoomName.value) || null
))

function getRoomItems(name) {
  if (isProductBusiness.value) return sortedItems.value
  if (name === '未分组') return sortedItems.value.filter(i => !i.classroom_type)
  return sortedItems.value.filter(i => i.classroom_type === name)
}

function getRoomItemQty(name) {
  return getRoomItems(name).reduce((s, i) => s + (i.quantity || 0), 0)
}

function getRoomCount(name) {
  return Number(roomCounts[name]) || 1
}

function getRoomTotalQty(name) {
  return getRoomItemQty(name) * getRoomCount(name)
}

const totalRoomCount = computed(() => {
  return classrooms.value.reduce((sum, room) => sum + getRoomCount(room.name), 0)
})

const totalItemQty = computed(() => {
  return classrooms.value.reduce((sum, room) => sum + getRoomTotalQty(room.name), 0)
})

function itemMatchesKeyword(item, keyword) {
  const snap = item.snapshot_json || {}
  return matchesSearch(keyword, [
    snap.name,
    snap.model,
    snap.brand,
    snap.sku,
    snap.specs,
    ...solutionParameterItems(item),
    item.remark,
  ])
}

function getVisibleRoomItems(name) {
  const keyword = solutionKeyword.value
  return getRoomItems(name).filter(item => (
    itemMatchesKeyword(item, keyword)
  ))
}

function isClassroomCategoryRow(row) {
  return row?.__row_type === 'category-group' || row?.__row_type === 'category-child'
}

const localSolutionRowKeys = new WeakMap()
let nextLocalSolutionRowKey = 0
function solutionTableRowKey(row) {
  if (isClassroomCategoryRow(row)) {
    const category = row.__categoryAssignment || {}
    return JSON.stringify(['category', activeClassroom.value?.name, row.__row_type, category.group_key, category.child_key])
  }
  if (row.id != null) return `item:${row.id}`
  if (row.lineage_key) return `lineage:${row.lineage_key}`
  if (!localSolutionRowKeys.has(row)) localSolutionRowKeys.set(row, `local:${++nextLocalSolutionRowKey}`)
  return localSolutionRowKeys.get(row)
}

function solutionTableRowClassName({ row }) {
  const categoryClass = isClassroomCategoryRow(row) ? `solution-category-row solution-category-${row.__row_type === 'category-child' ? 'child' : 'group'}` : ''
  return `${categoryClass} ${itemReorder.rowClass(row)}`.trim()
}

function solutionTableSpanMethod({ row, columnIndex }) {
  if (!isClassroomCategoryRow(row)) return [1, 1]
  const columns = orderedVisibleSolutionColumns.value
  const modelIndex = columns.findIndex(column => column.key === 'model')
  if (modelIndex <= 0) return columnIndex === 0 ? [1, columns.length] : [0, 0]
  if (columnIndex === 0) return [1, modelIndex]
  if (columnIndex === modelIndex) return [1, columns.length - modelIndex]
  return [0, 0]
}

function solutionTableCellClassName({ row, columnIndex }) {
  if (!isClassroomCategoryRow(row)) return ''
  const modelIndex = orderedVisibleSolutionColumns.value.findIndex(column => column.key === 'model')
  if (columnIndex === 0) return 'solution-category-span-cell'
  if (modelIndex > 0 && columnIndex === modelIndex) return 'solution-category-actions-cell'
  return 'solution-category-hidden-cell'
}

function categoryRowShowsActions(row) {
  return row?.__row_type === 'category-child' || !row?.__category?.group?.children?.length
}

function getProductBusinessTableRows(name) {
  return orderOptionBundleItems(getVisibleRoomItems(name))
}

function categoryDisplayItems(name, group, child = null) {
  const category = classroomCategoryAssignment(group, child)
  return orderOptionBundleItems(
    getVisibleRoomItems(name).filter(item => itemMatchesRoomCategory(item, category)),
  )
}

function unassignedCategoryDisplayItems(name, group) {
  return orderOptionBundleItems(
    getVisibleRoomItems(name).filter(item => isUnassignedClassroomCategory(item, group)),
  )
}

const classroomItemDisplayIndexes = new WeakMap()

function classroomItemDisplayIndex(item) {
  return classroomItemDisplayIndexes.get(item) || ''
}

function pushIndexedClassroomItem(rows, item, index) {
  classroomItemDisplayIndexes.set(item, index)
  rows.push(item)
}

function getClassroomTableRows(name) {
  const rows = []
  const groups = roomCategoryGroups(name)
  for (const group of groups) {
    const groupAssignment = classroomCategoryAssignment(group)
    const groupItems = categoryDisplayItems(name, group)
    rows.push({
      __row_type: 'category-group',
      __category: { group, child: null, code: group.code, name: group.name },
      __categoryAssignment: groupAssignment,
      __categoryCount: groupItems.length,
      __categoryQuantity: groupItems.reduce((sum, item) => sum + (Number(item.quantity) || 0), 0),
    })
    if (group.children.length) {
      const unassignedItems = unassignedCategoryDisplayItems(name, group)
      if (unassignedItems.length) {
        rows.push({
          __row_type: 'category-child',
          __category: { group, child: null, code: '', name: '未分类' },
          __categoryAssignment: groupAssignment,
          __categoryCount: unassignedItems.length,
          __categoryQuantity: unassignedItems.reduce((sum, item) => sum + (Number(item.quantity) || 0), 0),
        })
        unassignedItems.forEach((item, index) => pushIndexedClassroomItem(rows, item, index + 1))
      }
      for (const child of group.children) {
        let itemIndex = 0
        const childAssignment = classroomCategoryAssignment(group, child)
        const childItems = categoryDisplayItems(name, group, child)
        rows.push({
          __row_type: 'category-child',
          __category: { group, child, code: child.code, name: child.name },
          __categoryAssignment: childAssignment,
          __categoryCount: childItems.length,
          __categoryQuantity: childItems.reduce((sum, item) => sum + (Number(item.quantity) || 0), 0),
        })
        childItems.forEach(item => pushIndexedClassroomItem(rows, item, ++itemIndex))
      }
    } else {
      let itemIndex = 0
      groupItems.forEach(item => pushIndexedClassroomItem(rows, item, ++itemIndex))
    }
  }
  return rows
}

const PRODUCT_TABLE_PAGE_SIZE = 20
const solutionTablePage = shallowRef(1)
const activeSolutionTableAllRows = computed(() => {
  const roomName = activeClassroom.value?.name
  if (!roomName) return []
  return isProductBusiness.value
    ? getProductBusinessTableRows(roomName)
    : getClassroomTableRows(roomName)
})
const solutionTablePageStart = computed(() => (
  isProductBusiness.value ? (solutionTablePage.value - 1) * PRODUCT_TABLE_PAGE_SIZE : 0
))
const activeSolutionTableRows = computed(() => {
  if (!isProductBusiness.value) return activeSolutionTableAllRows.value
  return activeSolutionTableAllRows.value.slice(
    solutionTablePageStart.value,
    solutionTablePageStart.value + PRODUCT_TABLE_PAGE_SIZE,
  )
})
const solutionTablePageEnd = computed(() => Math.min(
  solutionTablePageStart.value + PRODUCT_TABLE_PAGE_SIZE,
  activeSolutionTableAllRows.value.length,
))
const showSolutionTablePagination = computed(() => (
  isProductBusiness.value && activeSolutionTableAllRows.value.length > PRODUCT_TABLE_PAGE_SIZE
))

watch([solutionKeyword, () => activeClassroom.value?.name], () => {
  solutionTablePage.value = 1
})

watch(() => activeSolutionTableAllRows.value.length, (rowCount) => {
  const lastPage = Math.max(1, Math.ceil(rowCount / PRODUCT_TABLE_PAGE_SIZE))
  if (solutionTablePage.value > lastPage) solutionTablePage.value = lastPage
})

function handleSolutionTablePageChange() {
  nextTick(() => solutionTableRef.value?.setScrollTop?.(0))
}

function solutionTableHeaderCellClassName({ column }) {
  return isSolutionColumnFrozen(column.columnKey) ? 'is-frozen-column-header' : ''
}

function solutionTableSummary({ columns, data }) {
  const summaryRows = isProductBusiness.value ? activeSolutionTableAllRows.value : data
  const itemRows = summaryRows.filter(row => !isClassroomCategoryRow(row))
  const roomCount = isProductBusiness.value ? 1 : (Number(roomCounts[activeClassroom.value?.name]) || 1)
  const unitQuantity = row => Number(row.quantity) || 0
  const totalQuantity = row => unitQuantity(row) * roomCount
  const sum = value => itemRows.reduce((total, row) => total + (Number(value(row)) || 0), 0)
  const money = value => `¥${formatPrice(value)}`
  const rate = (cost, amount) => amount > 0 ? `${formatRate((amount - cost) / amount * 100)}%` : '0.00%'
  const auxiliaryTotal = isProductBusiness.value
    ? productAuxiliaryTotal('solution')
    : 0
  const a1Total = sum(row => Number(row.a1_unit_price ?? row.cost_price) * totalQuantity(row))

  const totals = {
    quantity: sum(unitQuantity),
    total_quantity: sum(totalQuantity),
    a1_total: a1Total,
    a0_total: sum(row => Number(row.a0_unit_price) * totalQuantity(row)),
    bom_total: sum(row => Number(row.bom_unit_price) * totalQuantity(row)),
    // Manual fees are scheme costs only; product rows keep their own costs.
    auxiliary_fee_total: auxiliaryTotal,
    cost_subtotal_total: isProductBusiness.value ? a1Total + auxiliaryTotal : 0,
    dealer_total: sum(row => Number(row.dealer_unit_price) * totalQuantity(row)),
    actual_factory_total: sum(row => Number(row.actual_factory_unit_price) * totalQuantity(row)),
    proposed_bid_total: sum(row => proposedBidUnitPrice(row) * totalQuantity(row)),
    proposed_budget_total: sum(row => proposedBudgetUnitPrice(row) * totalQuantity(row)),
  }

  const firstVisibleColumnIndex = columns.findIndex(column => column.columnKey === 'index') >= 0
    ? columns.findIndex(column => column.columnKey === 'index')
    : 0

  return columns.map((column, index) => {
    if (index === firstVisibleColumnIndex) return '合计'
    switch (column.property) {
      case 'quantity': return formatQuantityTotal(totals.quantity)
      case 'total_quantity': return formatQuantityTotal(totals.total_quantity)
      case 'a1_total': return money(totals.a1_total)
      case 'a0_total': return money(totals.a0_total)
      case 'bom_total': return money(totals.bom_total)
      case 'auxiliary_fee_unit': return money(totals.auxiliary_fee_total)
      case 'cost_subtotal_unit': return money(totals.cost_subtotal_total)
      case 'dealer_total': return money(totals.dealer_total)
      case 'actual_factory_total': return money(totals.actual_factory_total)
      case 'sales_margin_rate': return isProductBusiness.value && totals.actual_factory_total <= 0
        ? '--'
        : rate(
          isProductBusiness.value ? totals.cost_subtotal_total : totals.a1_total,
          totals.actual_factory_total > 0
            ? totals.actual_factory_total
            : 0,
        )
      case 'dealer_margin_rate': return rate(totals.actual_factory_total, totals.proposed_bid_total)
      case 'proposed_bid_total': return money(totals.proposed_bid_total)
      case 'budget_audit_margin_rate': return rate(totals.proposed_bid_total, totals.proposed_budget_total)
      case 'proposed_budget_total': return money(totals.proposed_budget_total)
      default: return ''
    }
  })
}

function formatQuantityTotal(value) {
  return formatProductQuantity(value)
}

function roomSubtotal(name) {
  return getRoomItems(name).reduce((sum, i) => sum + (Number(i.subtotal) || 0), 0)
}

function roomQuoteSubtotal(name, key) {
  return getRoomItems(name).reduce((sum, item) => sum + itemQuoteValue(item, key), 0)
}

// Classroom-bubble figures. Unit prices stay at the single-room level while
// amount/profit fields include the editable classroom count.
function roomPricingGroups(name) {
  const rows = getRoomItems(name)
  const sum = getter => rows.reduce((total, row) => (
    total + (Number(getter(row)) || 0) * (Number(row.quantity) || 0)
  ), 0)
  const a1 = sum(row => row.a1_unit_price ?? row.cost_price)
  const actual = sum(row => row.actual_factory_unit_price)
  const bid = sum(row => proposedBidUnitPrice(row))
  const budget = sum(row => proposedBudgetUnitPrice(row))
  const roomCount = Number(roomCounts[name]) || 1
  const ratio = (numerator, denominator) => denominator > 0 ? (numerator / denominator) * 100 : 0
  return [
    {
      key: 'salesperson',
      label: '业务员',
      metrics: [
        ...(showAdminPrices.value ? [
          { key: 'bomAmount', label: 'BOM金额', value: sum(row => row.bom_unit_price) * roomCount, type: 'money' },
          { key: 'a0Amount', label: 'A0金额', value: sum(row => row.a0_unit_price) * roomCount, type: 'money' },
        ] : []),
        { key: 'unitCost', label: '单间成本价', value: a1, type: 'money' },
        { key: 'unitFactory', label: '单间出厂价', value: actual, type: 'money' },
        { key: 'roomCount', label: '间数', value: roomCount, type: 'count' },
        { key: 'costAmount', label: '成本金额', value: a1 * roomCount, type: 'money' },
        ...(isDesktopPriceView.value ? [
          { key: 'auxiliaryAmount', label: '辅助费用', value: null, type: 'money' },
        ] : []),
        { key: 'shipmentAmount', label: '出货金额', value: actual * roomCount, type: 'money' },
        { key: 'profit', label: '毛利润', value: (actual - a1) * roomCount, type: 'money' },
        { key: 'margin', label: '毛利率', value: ratio(actual - a1, actual), type: 'rate' },
      ],
    },
    {
      key: 'dealer',
      label: '经销商',
      metrics: [
        { key: 'costAmount', label: '成本金额', value: actual * roomCount, type: 'money' },
        { key: 'bidAmount', label: '拟投标金额', value: bid * roomCount, type: 'money' },
        { key: 'profit', label: '毛利润', value: (bid - actual) * roomCount, type: 'money' },
        { key: 'margin', label: '毛利率', value: ratio(bid - actual, bid), type: 'rate' },
      ],
    },
    {
      key: 'budget',
      label: '预算',
      metrics: [
        { key: 'bidAmount', label: '拟投标金额', value: bid * roomCount, type: 'money' },
        { key: 'discountRate', label: '预算折扣率', value: ratio(bid, budget), type: 'rate' },
        { key: 'budgetAmount', label: '预算金额', value: budget * roomCount, type: 'money' },
      ],
    },
  ]
}

const pricingGroupHeaders = computed(() => roomPricingGroups('').map(group => ({
  key: group.key,
  metrics: group.metrics.map(({ key, label, type }) => ({ key, label, type })),
})))

// The target row is intentionally driven by a small set of anchors. Tender
// Targets use only manually entered target anchors, including target fees.
// Actual product prices, classroom quantities and public fees do not feed back
// into this comparison row.
function targetMetricValue(groupKey, metricKey) {
  const tenderAmount = Math.max(Number(bidPriceInput.value) || 0, 0)
  const budgetDiscount = Math.max(Number(proposalDiscountPercent.value) || 0, 0)
  const budgetAmount = budgetDiscount > 0 ? tenderAmount * 100 / budgetDiscount : 0
  const dealerMargin = Number(quoteTargets.value?.dealer?.margin) || 0
  // Dealer bid amount is the tender anchor; budget amount is only derived from
  // the tender amount and discount rate.
  const dealerReference = tenderAmount
  const dealerProfit = dealerReference * dealerMargin / 100
  const dealerCost = dealerReference - dealerProfit
  const salespersonMargin = Number(quoteTargets.value?.salesperson?.margin) || 0
  const salespersonProfit = dealerCost * salespersonMargin / 100
  const auxiliaryAmount = Math.max(Number(quoteTargets.value?.salesperson?.auxiliary_amount) || 0, 0)

  const values = {
    salesperson: {
      costAmount: dealerCost - salespersonProfit - (isDesktopPriceView.value ? auxiliaryAmount : 0),
      auxiliaryAmount,
      shipmentAmount: dealerCost,
      profit: salespersonProfit,
    },
    dealer: {
      costAmount: dealerCost,
      bidAmount: dealerReference,
      profit: dealerProfit,
    },
    budget: {
      bidAmount: tenderAmount,
      budgetAmount,
    },
  }
  return values[groupKey]?.[metricKey] ?? null
}

function formatTargetMetric(groupKey, metricKey, type) {
  const value = targetMetricValue(groupKey, metricKey)
  if (value === null) return '—'
  if (type === 'rate') return `${formatRate(value)}%`
  if (type === 'count') return formatQuantityTotal(value)
  return `¥${formatPrice(value)}`
}

const planPricingGroups = computed(() => {
  const groups = ['salesperson', 'dealer', 'budget'].map(key => {
    const source = classrooms.value
      .flatMap(room => roomPricingGroups(room.name))
      .find(group => group.key === key)
    if (!source) return null
    const values = source.metrics.map(metric => {
      const total = classrooms.value.reduce((sum, room) => {
        const group = roomPricingGroups(room.name).find(item => item.key === key)
        return sum + (Number(group?.metrics.find(item => item.key === metric.key)?.value) || 0)
      }, 0)
      return { ...metric, value: total }
    })
    if (key === 'salesperson') {
      const actual = values.find(metric => metric.key === 'shipmentAmount')?.value || 0
      const cost = values.find(metric => metric.key === 'costAmount')
      const totalCost = (cost?.value || 0) + auxiliarySolutionTotal.value
      // The desktop overview shows product cost and solution fees separately.
      // Profit always deducts both; fees are never allocated to classrooms.
      const auxiliary = values.find(metric => metric.key === 'auxiliaryAmount')
      if (auxiliary) auxiliary.value = auxiliarySolutionTotal.value
      else if (cost) cost.value = totalCost
      const profit = values.find(metric => metric.key === 'profit')
      if (profit) profit.value = actual - totalCost
      const margin = values.find(metric => metric.key === 'margin')
      if (margin) margin.value = actual > 0 ? (actual - totalCost) / actual * 100 : 0
    } else if (key === 'dealer') {
      const bid = values.find(metric => metric.key === 'bidAmount')?.value || 0
      const actual = values.find(metric => metric.key === 'costAmount')?.value || 0
      const margin = values.find(metric => metric.key === 'margin')
      if (margin) margin.value = bid > 0 ? (bid - actual) / bid * 100 : 0
    } else if (key === 'budget') {
      const budget = values.find(metric => metric.key === 'budgetAmount')?.value || 0
      const bid = values.find(metric => metric.key === 'bidAmount')?.value || 0
      const discount = values.find(metric => metric.key === 'discountRate')
      if (discount) discount.value = budget > 0 ? bid / budget * 100 : 0
    }
    return { ...source, metrics: values }
  }).filter(Boolean)
  return groups
})

const pendingTempItems = computed(() => {
  return items.value.filter(i => i.snapshot_json?.temp_product_id && !i.snapshot_json?.converted_product_id)
})

const showTempConversionPanel = computed(() => {
  return Boolean(sol.value?.opportunity_stage && finalOpportunityStages.has(sol.value.opportunity_stage) && pendingTempItems.value.length)
})

// 价格均来自产品快照，按教室间数和商品数量汇总。
const a1Price = computed(() => {
  return classrooms.value.reduce((sum, room) => {
    const roomItems = getRoomItems(room.name)
    const roomTotal = roomItems.reduce((s, i) => s + (Number(i.a1_unit_price ?? i.cost_price) || 0) * (Number(i.quantity) || 0), 0)
    return sum + roomTotal * (isProductBusiness.value ? 1 : (roomCounts[room.name] || 1))
  }, 0)
})

const dealerPrice = computed(() => classrooms.value.reduce((sum, room) => {
  const roomItems = getRoomItems(room.name)
  const roomTotal = roomItems.reduce((s, i) => s + (Number(i.dealer_unit_price) || 0) * (Number(i.quantity) || 0), 0)
  return sum + roomTotal * (isProductBusiness.value ? 1 : (roomCounts[room.name] || 1))
}, 0))

const bidPrice = computed(() => Number(bidPriceInput.value) || 0)
const budgetPrice = computed(() => Number(budgetPriceInput.value) || 0)
const targetBudgetAmount = computed(() => {
  const discount = Number(proposalDiscountPercent.value) || 0
  return discount > 0 ? bidPrice.value * 100 / discount : 0
})

function itemTotalQuantity(item) {
  if (isProductBusiness.value) return Number(item.quantity) || 0
  return (Number(item.quantity) || 0) * (Number(roomCounts[item.classroom_type || '未分组']) || 1)
}

function measurementNumber(value) {
  if (value === null || value === undefined || value === '') return 0
  if (typeof value === 'number') return Number.isFinite(value) ? value : 0
  const match = String(value).replace(/,/g, '').match(/-?\d+(?:\.\d+)?/)
  return match ? Number(match[0]) || 0 : 0
}

function snapshotMeasurement(row, kind) {
  const snapshot = row?.snapshot_json || {}
  const containers = [
    snapshot,
    snapshot.archive_parameters,
    snapshot.archiveParameters,
    snapshot.parameters,
    snapshot.product_parameters,
    snapshot.productParameters,
    snapshot.product_archive,
    snapshot.productArchive,
    snapshot.attrs,
    snapshot.attributes,
    snapshot.base_info,
    snapshot.baseInfo,
  ]
  const names = kind === 'weight'
    ? ['weight_kg', 'gross_weight_kg', 'net_weight_kg', 'weight', 'gross_weight', 'grossWeight', 'netWeight']
    : ['volume_m3', 'package_volume_m3', 'volume', 'package_volume', 'volumeM3']
  const normalizedNames = names.map(name => name.replace(/[^a-z0-9]/gi, '').toLowerCase())
  for (const container of containers) {
    if (!container || typeof container !== 'object') continue
    for (const name of names) {
      if (container[name] !== undefined && container[name] !== null && container[name] !== '') return measurementNumber(container[name])
    }
    const rows = Array.isArray(container) ? container : Object.values(container)
    const match = rows.find(value => {
      if (!value || typeof value !== 'object') return false
      const key = String(value.key || value.name || value.label || value.field || '').replace(/[^a-z0-9]/gi, '').toLowerCase()
      return normalizedNames.includes(key)
    })
    if (match) return measurementNumber(match.value ?? match.text ?? match.content ?? match.val)
  }
  if (kind === 'volume') {
    for (const container of containers) {
      const packageSize = container?.packageSize || container?.package_size
      if (!packageSize || typeof packageSize !== 'object') continue
      const value = packageSize.volumeM3 ?? packageSize.volume_m3 ?? packageSize.volume
      if (value !== undefined && value !== null && value !== '') return measurementNumber(value)
    }
  }
  return 0
}

function configuredAuxiliaryUnit(row, key, source = normalizedAuxiliaryFees.value, responsibility = 'solution') {
  const item = source.items.find(value => value.key === key)
  if (!item?.enabled || item.responsibility !== responsibility) return 0
  const pricing = source.pricing?.[key]
  let unitPrice = null
  let metric = 0
  let multiplier = 1
  if (key === 'freight') {
    unitPrice = source.freightUnitPrice
    metric = snapshotMeasurement(row, 'volume')
    multiplier = Number(source.distanceKm) || 0
  } else {
    const basis = pricing?.basis === 'weight' ? 'weight' : 'volume'
    unitPrice = basis === 'weight' ? pricing?.weightUnitPrice : pricing?.volumeUnitPrice
    metric = snapshotMeasurement(row, basis)
    multiplier = key === 'upstairs' ? Math.max(Number(pricing?.floors) || 1, 1) : 1
  }
  if (unitPrice !== null && unitPrice !== undefined && unitPrice !== '') {
    return Math.max(metric * (Number(unitPrice) || 0) * multiplier, 0)
  }
  return 0
}

const LOGISTICS_AUXILIARY_KEYS = Object.freeze(['freight', 'unloading', 'upstairs'])
const SERVICE_AUXILIARY_KEYS = Object.freeze(['installation', 'debugging'])

// Logistics and service fees are attributed to product rows. Service entries
// carry the unit amount captured when the user selected the product, so a
// later product-archive price change cannot rewrite an existing draft/version.
function productLogisticsFeeUnit(row, responsibility = 'solution') {
  return LOGISTICS_AUXILIARY_KEYS.reduce(
    (total, key) => total + configuredAuxiliaryUnit(row, key, normalizedAuxiliaryFees.value, responsibility),
    0,
  )
}

function serviceSelectionFor(row, key) {
  const selections = normalizedAuxiliaryFees.value.serviceSelections
  if (!selections || typeof selections !== 'object') return null
  const identity = String(row?.lineage_key || row?.id || '')
  const entry = selections[identity]
  return entry && typeof entry === 'object' ? entry[key] : null
}

function serviceFeeUnit(row, key) {
  const selection = serviceSelectionFor(row, key)
  if (!selection?.selected) return 0
  const captured = Number(selection.unitAmount ?? selection.unit_amount)
  if (Number.isFinite(captured) && captured >= 0) return captured
  const snapshot = row?.snapshot_json || {}
  const value = Number(snapshot[`${key}_fee`] ?? snapshot[`${key}Fee`] ?? 0)
  return Number.isFinite(value) && value > 0 ? value : 0
}

function productServiceFeeUnit(row, responsibility = 'solution') {
  return SERVICE_AUXILIARY_KEYS.reduce((total, key) => {
    const item = normalizedAuxiliaryFees.value.items.find(value => value.key === key)
    if (!item?.enabled || item.responsibility !== responsibility) return total
    return total + serviceFeeUnit(row, key)
  }, 0)
}

function serviceAuxiliaryTotal(responsibility = 'solution') {
  const hasSelections = normalizedAuxiliaryFees.value.serviceSelections
    && typeof normalizedAuxiliaryFees.value.serviceSelections === 'object'
  if (hasSelections) {
    return items.value.reduce(
      (total, row) => total + productServiceFeeUnit(row, responsibility) * itemTotalQuantity(row),
      0,
    )
  }
  return normalizedAuxiliaryFees.value.items.reduce((total, item) => (
    SERVICE_AUXILIARY_KEYS.includes(item.key)
      && item.enabled
      && item.responsibility === responsibility
      ? total + (Number(item.amount) || 0)
      : total
  ), 0)
}

function productAuxiliaryFeeUnit(row, responsibility = 'solution') {
  if (normalizedAuxiliaryFees.value.mode === 'manual') {
    return 0
  }
  return productLogisticsFeeUnit(row, responsibility) + productServiceFeeUnit(row, responsibility)
}

function productCostSubtotalUnit(row) {
  return Math.max(Number(row?.a1_unit_price ?? row?.cost_price) || 0, 0) + productAuxiliaryFeeUnit(row)
}

function productAuxiliaryTotal(responsibility = 'solution') {
  if (normalizedAuxiliaryFees.value.mode === 'manual') return auxiliaryFeeTotal(normalizedAuxiliaryFees.value, responsibility)
  return items.value.reduce(
    (total, row) => total + productAuxiliaryFeeUnit(row, responsibility) * itemTotalQuantity(row),
    0,
  )
}

function productSalesMarginRate(row) {
  const actual = Number(row?.actual_factory_unit_price) || 0
  const cost = productCostSubtotalUnit(row)
  return actual > 0 ? ((actual - cost) / actual) * 100 : 0
}

function sumByUnitPrice(unitPrice) {
  return items.value.reduce((sum, item) => sum + (Number(unitPrice(item)) || 0) * itemTotalQuantity(item), 0)
}

const proposedTenderTotal = computed(() => (
  isProductBusiness.value
    ? budgetPrice.value * (Number(proposalDiscountPercent.value) || 0) / 100
    : bidPrice.value
))
const actualFactoryTotal = computed(() => sumByUnitPrice(item => item.actual_factory_unit_price))
const auxiliarySolutionTotal = computed(() => (
  productAuxiliaryTotal('solution')
))
const auxiliaryCustomerTotal = computed(() => (
  productAuxiliaryTotal('customer')
))
// Product sales use the actual factory total as the customer-facing base;
// project sales use the final tender total (or the calculated item total when
// no tender anchor has been entered yet). Auxiliary fees borne by the scheme
// are added after this base amount.
const baseFinalTotal = computed(() => {
  if (isProductBusiness.value) return actualFactoryTotal.value
  return bidPriceInput.value == null || Number(bidPriceInput.value) <= 0
    ? bidAdjustedTotal.value
    : Number(bidPriceInput.value)
})
const finalSolutionTotal = computed(() => baseFinalTotal.value + auxiliarySolutionTotal.value)
const a1QuoteTotal = computed(() => {
  if (normalizedAuxiliaryFees.value.mode === 'manual') {
    return sumByUnitPrice(item => item.a1_unit_price ?? item.cost_price) + auxiliarySolutionTotal.value
  }
  const lineCostTotal = sumByUnitPrice(item => (
    isProductBusiness.value ? productCostSubtotalUnit(item) : (item.a1_unit_price ?? item.cost_price)
  ))
  return lineCostTotal
})
const ownItems = computed(() => items.value.filter(item => productOwnership(item) === '自有'))
const ownActualFactoryTotal = computed(() => ownItems.value.reduce(
  (sum, item) => sum + (Number(item.actual_factory_unit_price) || 0) * itemTotalQuantity(item),
  0,
))
const ownA1Total = computed(() => ownItems.value.reduce(
  (sum, item) => sum + (Number(isProductBusiness.value ? productCostSubtotalUnit(item) : (item.a1_unit_price ?? item.cost_price)) || 0) * itemTotalQuantity(item),
  0,
))
const cooperativeItems = computed(() => items.value.filter(item => productOwnership(item) === '外购'))
const ownProposedBidTotal = computed(() => ownItems.value.reduce(
  (sum, item) => sum + (Number(proposedBidUnitPrice(item)) || 0) * itemTotalQuantity(item),
  0,
))
const cooperativeActualFactoryTotal = computed(() => cooperativeItems.value.reduce(
  (sum, item) => sum + (Number(item.actual_factory_unit_price) || 0) * itemTotalQuantity(item),
  0,
))
const cooperativeProposedBidTotal = computed(() => cooperativeItems.value.reduce(
  (sum, item) => sum + (Number(proposedBidUnitPrice(item)) || 0) * itemTotalQuantity(item),
  0,
))
const integrationBidDifference = computed(() => Number((proposedTenderTotal.value - actualFactoryTotal.value).toFixed(2)))
const ownProductRatio = computed(() => actualFactoryTotal.value > 0
  ? Math.min(100, Math.max(0, ownActualFactoryTotal.value / actualFactoryTotal.value * 100))
  : 0)
const cooperativeProductRatio = computed(() => Math.max(0, 100 - ownProductRatio.value))
const ownProductProfit = computed(() => ownProposedBidTotal.value - ownActualFactoryTotal.value)
const ownProductMargin = computed(() => profitRate(ownProductProfit.value, ownProposedBidTotal.value))
const cooperativeProductProfit = computed(() => cooperativeProposedBidTotal.value - cooperativeActualFactoryTotal.value)
const cooperativeProductMargin = computed(() => profitRate(cooperativeProductProfit.value, cooperativeProposedBidTotal.value))

function profitRate(profit, amount) {
  return Number(amount) ? Number(profit) / Number(amount) * 100 : 0
}

const proposedBidTotal = computed(() => sumByUnitPrice(item => proposedBidUnitPrice(item)))

const quoteProfitGroups = computed(() => {
  const dealerProfit = proposedBidTotal.value - actualFactoryTotal.value
  const salespersonProfit = actualFactoryTotal.value - a1QuoteTotal.value
  const ownProfit = ownActualFactoryTotal.value - ownA1Total.value
  return [
    {
      key: 'dealer', label: '经销商',
      description: isProductBusiness.value ? '实际出厂价汇总' : '拟投标总价减经销商方案成本',
      showAmount: !isProductBusiness.value, showProfit: !isProductBusiness.value,
      amountLabel: '经销商拟投标金额',
      amount: proposedBidTotal.value,
      costLabel: '经销商成本金额',
      cost: actualFactoryTotal.value, profit: dealerProfit,
      margin: profitRate(dealerProfit, proposedBidTotal.value),
    },
    {
      key: 'salesperson', label: '业务员', description: '经销商方案成本减业务员方案成本', showAmount: true, showProfit: true,
      amountLabel: '业务员报价金额', amount: actualFactoryTotal.value, costLabel: '业务员成本',
      cost: a1QuoteTotal.value, profit: salespersonProfit,
      margin: profitRate(salespersonProfit, actualFactoryTotal.value),
    },
    {
      key: 'own', label: '自有产品', description: '仅统计产品属性为自有的产品', showAmount: true, showProfit: true,
      amountLabel: '自有产品报价金额', costLabel: '自有产品成本金额',
      amount: ownActualFactoryTotal.value, cost: ownA1Total.value, profit: ownProfit,
      margin: profitRate(ownProfit, ownActualFactoryTotal.value),
    },
  ]
})

const quoteTargetGroups = computed(() => (
  quoteProfitGroups.value.filter(group => group.key === 'salesperson' || (!isProductBusiness.value && group.key === 'dealer'))
))
function quoteTargetGroupByKey(key) {
  return quoteTargetGroups.value.find(group => group.key === key) || null
}
const quoteTargetMetrics = [
  { key: 'amount', label: '总额' },
  { key: 'margin', label: '毛利率' },
]

function normalizeQuoteTargets(value) {
  const defaults = emptyQuoteTargets()
  if (!value || typeof value !== 'object') return defaults
  for (const key of ['salesperson', 'dealer', 'budget']) {
    const source = value[key]
    if (!source || typeof source !== 'object') continue
    for (const field of Object.keys(defaults[key])) {
      const numeric = source[field]
      const parsed = Number(numeric)
      defaults[key][field] = numeric === null || numeric === '' || numeric === undefined || !Number.isFinite(parsed)
        ? null
        : parsed
    }
  }
  const roomCount = Number(value.classroom_count)
  defaults.classroom_count = value.classroom_count === null
    || value.classroom_count === ''
    || value.classroom_count === undefined
    || !Number.isFinite(roomCount)
    ? null
    : Math.max(Math.round(roomCount), 1)
  const fee = Number(value.fee)
  defaults.fee = value.fee === null
    || value.fee === ''
    || value.fee === undefined
    || !Number.isFinite(fee)
    ? null
    : Math.max(fee, 0)
  return defaults
}

function targetDifference(group, field) {
  const target = quoteTargets.value?.[group.key]?.[field]
  if (target === null || target === undefined || target === '') return null
  return Number(group[field] || 0) - Number(target || 0)
}

function markQuoteTargetDirty() {
  markDirty('quoteTargets')
}

function onListFeeChange(value) {
  quoteTargets.value.fee = value === null || value === undefined || value === ''
    ? null
    : Math.max(Number(value) || 0, 0)
  markQuoteTargetDirty()
}

function onTargetBidAmountChange(value) {
  bidPriceInput.value = value
  quoteTargets.value.budget.amount = value
  markQuoteTargetDirty()
}

function derivedRate(base, sell) {
  const denominator = Number(sell) || 0
  return denominator ? ((Number(sell) - Number(base)) / denominator) * 100 : 0
}

const salesMarginRate = computed(() => derivedRate(a1Price.value, dealerPrice.value))
const dealerMarginRate = computed(() => derivedRate(dealerPrice.value, bidPrice.value))
const budgetDiscountRate = computed(() => derivedRate(bidPrice.value, budgetPrice.value))

const bidAdjustedTotal = computed(() => classrooms.value.reduce((sum, room) => {
  const roomTotal = getRoomItems(room.name).reduce((s, i) => s + itemQuoteValue(i, 'bid'), 0)
  return sum + roomTotal * (isProductBusiness.value ? 1 : (roomCounts[room.name] || 1))
}, 0))
const bidDifference = computed(() => Number((bidAdjustedTotal.value - bidPrice.value).toFixed(2)))

function itemQuotePrices(row) {
  const quantity = Number(row?.quantity) || 0
  const a1 = (Number(row?.a1_unit_price ?? row?.cost_price) || 0) * quantity
  const dealer = (Number(row?.dealer_unit_price) || 0) * quantity
  const bid = (Number(row?.bid_unit_price) || 0) * quantity
  return { a1, dealer, bid }
}

function itemQuoteValue(row, key) {
  return itemQuotePrices(row)[key] || 0
}

function autoBidTotal(row) {
  return autoBidUnitPrice(row) * (Number(row?.quantity) || 0)
}

function itemQuoteUnitValue(row, key) {
  const quantity = Number(row?.quantity) || 0
  if (quantity <= 0) return 0
  return itemQuoteValue(row, key) / quantity
}

function autoBidUnitPrice(row) {
  const dealer = Number(row?.dealer_unit_price) || 0
  if (!dealerPrice.value || !bidPrice.value) return dealer
  return dealer * bidPrice.value / dealerPrice.value
}

function roundMoney(value) {
  return Number(Number(value || 0).toFixed(2))
}

function allocateBidPrice() {
  if (isHistoryLocked.value) return
  markDirty('bidPrice')
  if (!bidPrice.value || !dealerPrice.value) return
  for (const row of items.value) {
    row.bid_unit_price = roundMoney(autoBidUnitPrice(row))
    row.final_bid_total_input = roundMoney(itemQuoteValue(row, 'bid'))
    row.bid_adjustment = 0
    dirtyItems.value.add(row.id)
  }
}

function onBidUnitPriceChange(row) {
  if (!ensureHistoryEditable()) return
  row.bid_unit_price = roundMoney(Number(String(row.bid_unit_price ?? '').replace(/,/g, '')) || 0)
  row.final_bid_total_input = roundMoney(itemQuoteValue(row, 'bid'))
  dirtyItems.value.add(row.id)
}

function onFinalBidTotalChange(row) {
  if (!ensureHistoryEditable()) return
  const total = Number(String(row.final_bid_total_input ?? '').replace(/,/g, ''))
  const quantity = Number(row.quantity) || 1
  if (Number.isFinite(total) && total >= 0) row.bid_unit_price = roundMoney(total / quantity)
  dirtyItems.value.add(row.id)
}

function onPricingChange(row) {
  if (!ensureHistoryEditable()) return
  dirtyItems.value.add(row.id)
}

function isPricingEditOpen(key) {
  return activePricingEditKey.value === key
}

function togglePricingVariable(variable) {
  if (!ensureHistoryEditable()) return
  if (variable === 'a1Price' && !canEditA1.value) return
  if (['a0Price', 'bomPrice'].includes(variable) && !canViewAdminPrices.value) return
  activePricingEditKey.value = activePricingEditKey.value === variable ? '' : variable
}

const quickPricingTargets = computed(() => {
  const roomName = activeClassroom.value?.name
  return roomName ? getVisibleRoomItems(roomName) : []
})

const factoryLinkOptions = [
  {
    value: 'actualFactoryPrice',
    label: '变实际出厂价',
    title: '联动实际出厂价',
  },
  {
    value: 'salesMarginRate',
    label: '变业务员毛利率',
    title: '联动业务员毛利率',
  },
]

const dealerLinkOptions = [
  {
    value: 'dealerMarginRate',
    label: '变经销商毛利率',
    title: '联动经销商毛利率',
  },
  {
    value: 'proposedBidPrice',
    label: '变经销商拟中标价',
    title: '联动经销商拟中标价',
  },
]

const budgetLinkOptions = [
  {
    value: 'budgetAuditMarginRate',
    label: '变预算审计余量',
    title: '联动预算审计余量',
  },
  {
    value: 'proposedBudgetPrice',
    label: '变拟预算价',
    title: '联动拟预算价',
  },
]

const pricingLinkGroups = computed(() => {
  if (isProductBusiness.value) return []
  return [
    {
      key: 'factorySegment',
      label: '业务员段的联动值',
      value: factoryLinkTarget.value,
      options: factoryLinkOptions,
    },
    {
      key: 'dealerSegment',
      label: '经销商段的联动值',
      value: dealerLinkTarget.value,
      options: dealerLinkOptions,
    },
    {
      key: 'budgetSegment',
      label: '预算段的联动值',
      value: budgetLinkTarget.value,
      options: budgetLinkOptions,
    },
  ]
})

function resetPricingLinkDefaults() {
  const direction = pricingDirection.value
  factoryLinkTarget.value = direction === 'reverse' ? 'salesMarginRate' : 'actualFactoryPrice'
  dealerLinkTarget.value = direction === 'reverse' ? 'dealerMarginRate' : 'proposedBidPrice'
  budgetLinkTarget.value = direction === 'reverse' ? 'budgetAuditMarginRate' : 'proposedBudgetPrice'
}

function setPricingLinkGroup(key, value) {
  if (key === 'factorySegment') factoryLinkTarget.value = value
  if (key === 'dealerSegment') dealerLinkTarget.value = value
  if (key === 'budgetSegment') budgetLinkTarget.value = value
}

watch(pricingDirection, () => {
  resetPricingLinkDefaults()
})

const quickPricingScopeLabel = computed(() => (
  isProductBusiness.value ? '产品清单' : (activeClassroom.value?.name || '当前教室')
))

function openQuickPricing() {
  if (!ensureHistoryEditable()) return
  quickPricingForm.salesMarginRate = null
  quickPricingForm.dealerMarginRate = null
  quickPricingForm.budgetAuditMarginRate = null
  quickPricingInitialSnapshot.value = stableSnapshot(quickPricingForm)
  quickPricingVisible.value = true
}

function hasUnsavedQuickPricing() {
  return stableSnapshot(quickPricingForm) !== quickPricingInitialSnapshot.value
}

async function requestCloseQuickPricing() {
  if (hasUnsavedQuickPricing() && !(await confirmDiscardChanges())) return
  quickPricingVisible.value = false
}

async function beforeCloseQuickPricing(done) {
  if (hasUnsavedQuickPricing() && !(await confirmDiscardChanges())) return
  done()
}

function optionalQuickRate(value) {
  if (value === null || value === undefined || value === '') return null
  return Math.min(Math.max(Number(value) || 0, 0), 99.99)
}

function applyQuickPricing() {
  if (!ensureHistoryEditable()) return
  if (!quickPricingTargets.value.length) return
  const salesRate = optionalQuickRate(quickPricingForm.salesMarginRate)
  const dealerRate = isProductBusiness.value ? null : optionalQuickRate(quickPricingForm.dealerMarginRate)
  const budgetRate = isProductBusiness.value ? null : optionalQuickRate(quickPricingForm.budgetAuditMarginRate)
  if (salesRate === null && dealerRate === null && budgetRate === null) {
    ElMessage.warning('请至少填写一个要批量应用的毛利率')
    return
  }
  for (const target of quickPricingTargets.value) {
    if (salesRate !== null) applyPricingEditValue(target, 'salesMarginRate', salesRate)
    if (dealerRate !== null) applyPricingEditValue(target, 'dealerMarginRate', dealerRate)
    if (budgetRate !== null) applyPricingEditValue(target, 'budgetAuditMarginRate', budgetRate)
  }
  quickPricingVisible.value = false
  const labels = [
    salesRate !== null ? '业务员毛利率' : '',
    dealerRate !== null ? '经销商毛利率' : '',
    budgetRate !== null ? '预算审计余量' : '',
  ].filter(Boolean).join('、')
  ElMessage.success(`已批量更新 ${quickPricingTargets.value.length} 项产品的${labels}`)
}

function roundPricingRate(value) {
  return Number(Number(value || 0).toFixed(4))
}

function setDealerBidAnchor(target, requestedPrice) {
  const actualFactoryPrice = Number(target.actual_factory_unit_price) || 0
  const bidPrice = Math.max(Number(requestedPrice) || 0, 0)
  target.dealer_margin_rate = bidPrice > 0
    ? roundPricingRate((bidPrice - actualFactoryPrice) / bidPrice * 100)
    : 0
  return bidPrice
}

function setBudgetPriceAnchor(target, requestedPrice) {
  const bidPrice = proposedBidUnitPrice(target)
  const budgetPrice = Math.max(Number(requestedPrice) || 0, 0)
  target.budget_audit_margin_rate = budgetPrice > 0
    ? roundPricingRate((budgetPrice - bidPrice) / budgetPrice * 100)
    : 0
  return budgetPrice
}

function setPricingOverride(target, key, value) {
  const snapshot = target.snapshot_json || {}
  target.snapshot_json = {
    ...snapshot,
    pricing_overrides: {
      ...(snapshot.pricing_overrides || {}),
      [key]: roundMoney(value),
    },
  }
}

function clearPricingOverrides(target) {
  const snapshot = target.snapshot_json || {}
  if (!snapshot.pricing_overrides) return
  const nextSnapshot = { ...snapshot }
  delete nextSnapshot.pricing_overrides
  target.snapshot_json = nextSnapshot
}

function clampPricingRate(value) {
  return optionalQuickRate(value) ?? 0
}

function normalizePricingMoney(value) {
  return Math.max(Number(value) || 0, 0)
}

function setProposedBidBySource(target, requestedPrice) {
  const bidPrice = normalizePricingMoney(requestedPrice)
  // An explicitly requested bid is an input, including one calculated from a
  // budget edit. The salesperson quote stays fixed, so the dealer margin must
  // balance these prices regardless of the direction's default link target.
  setDealerBidAnchor(target, bidPrice)
  return bidPrice
}

function preserveBidAndBudgetAnchors(target, bidPrice, budgetPrice) {
  setPricingOverride(target, 'proposed_bid_unit_price', bidPrice)
  setPricingOverride(target, 'proposed_budget_unit_price', budgetPrice)
}

// A changed bid always determines one of the two budget-side values. The
// selected target decides whether the budget price or the audit margin moves,
// regardless of the current direction mode.
function applyBidDownstream(target, bidPrice, previousBudgetPrice) {
  if (budgetLinkTarget.value === 'budgetAuditMarginRate') {
    setBudgetPriceAnchor(target, previousBudgetPrice)
    setPricingOverride(target, 'proposed_budget_unit_price', previousBudgetPrice)
  }
}

function applyDealerSegmentEdit(target, previousBidPrice, previousBudgetPrice, field) {
  if (field === 'dealerMarginRate') {
    // The edited dealer margin is already the chosen input; the bid follows it.
    const nextBidPrice = proposedBidUnitPrice(target)
    applyBidDownstream(target, nextBidPrice, previousBudgetPrice)
    return
  }
  const choice = dealerLinkTarget.value
  if (choice === 'dealerMarginRate') {
    // Keep the bid fixed and use the dealer margin as the balancing value.
    setDealerBidAnchor(target, previousBidPrice)
    preserveBidAndBudgetAnchors(target, previousBidPrice, previousBudgetPrice)
    return
  }

  // The bid is allowed to move while the other dealer-side value stays fixed.
  const nextBidPrice = proposedBidUnitPrice(target)
  applyBidDownstream(target, nextBidPrice, previousBudgetPrice)
}

function applyPricingEditValue(target, field, value) {
  const previousBidPrice = proposedBidUnitPrice(target)
  const previousBudgetPrice = proposedBudgetUnitPrice(target)
  clearPricingOverrides(target)
  if (field === 'actualFactoryPrice') {
    target.actual_factory_unit_price = roundMoney(normalizePricingMoney(value))
    if (!isProductBusiness.value) {
      applyDealerSegmentEdit(target, previousBidPrice, previousBudgetPrice, field)
    }
  } else if (field === 'salesMarginRate') {
    const rate = clampPricingRate(value)
    const costSubtotal = productCostSubtotalUnit(target)
    target.actual_factory_unit_price = roundMoney(costSubtotal / (1 - rate / 100))
    if (!isProductBusiness.value) {
      applyDealerSegmentEdit(target, previousBidPrice, previousBudgetPrice, field)
    }
  } else if (field === 'dealerMarginRate') {
    const rate = clampPricingRate(value)
    target.dealer_margin_rate = rate
    applyDealerSegmentEdit(target, previousBidPrice, previousBudgetPrice, field)
  } else if (field === 'proposedBidPrice') {
    const bidPrice = setProposedBidBySource(target, value)
    setPricingOverride(target, 'proposed_bid_unit_price', bidPrice)
    // Editing the bid always recalculates its dealer margin. The budget-side
    // choice still decides whether the budget price or audit margin moves.
    applyBidDownstream(target, bidPrice, previousBudgetPrice)
  } else if (field === 'budgetAuditMarginRate') {
    const rate = clampPricingRate(value)
    target.budget_audit_margin_rate = rate
    if (budgetLinkTarget.value === 'budgetAuditMarginRate') {
      // Keep the budget price fixed and move the bid.
      const bidPrice = previousBudgetPrice * (1 - rate / 100)
      setProposedBidBySource(target, bidPrice)
      setPricingOverride(target, 'proposed_bid_unit_price', bidPrice)
      setPricingOverride(target, 'proposed_budget_unit_price', previousBudgetPrice)
    } else {
      // Keep the bid fixed and let the budget price move with the new margin.
      setPricingOverride(target, 'proposed_bid_unit_price', previousBidPrice)
    }
  } else if (field === 'proposedBudgetPrice') {
    const budgetPrice = normalizePricingMoney(value)
    if (budgetLinkTarget.value === 'proposedBudgetPrice') {
      // Keep the audit margin fixed and move the bid.
      const rate = Number(target.budget_audit_margin_rate) || 0
      const bidPrice = budgetPrice * (1 - rate / 100)
      setProposedBidBySource(target, bidPrice)
      setPricingOverride(target, 'proposed_bid_unit_price', bidPrice)
    } else {
      // Keep the bid fixed and adjust the audit margin.
      setBudgetPriceAnchor(target, budgetPrice)
      setPricingOverride(target, 'proposed_bid_unit_price', previousBidPrice)
    }
    setPricingOverride(target, 'proposed_budget_unit_price', budgetPrice)
  }
  if (isExcelImportedRow(target)) {
    const snapshot = target.snapshot_json || {}
    const metadata = snapshot._excel_import || {}
    const marker = {
      actualFactoryPrice: 'actual',
      salesMarginRate: 'sales_margin',
      dealerMarginRate: 'dealer_margin',
      proposedBidPrice: 'dealer_bid',
      budgetAuditMarginRate: 'budget_margin',
      proposedBudgetPrice: 'budget',
    }[field]
    target.snapshot_json = {
      ...snapshot,
      _excel_import: {
        ...metadata,
        provided_fields: [...new Set([...(metadata.provided_fields || []), marker].filter(Boolean))],
      },
    }
  }
  dirtyItems.value.add(target.id)
}

function onActualFactoryPriceChange(row, value) {
  if (!ensureHistoryEditable()) return
  applyPricingEditValue(row, 'actualFactoryPrice', value)
}

function onSalesMarginRateChange(row, value) {
  if (!ensureHistoryEditable()) return
  applyPricingEditValue(row, 'salesMarginRate', value)
}

function onDealerMarginRateChange(row, value) {
  if (!ensureHistoryEditable()) return
  applyPricingEditValue(row, 'dealerMarginRate', value)
}

function onProposedBidPriceChange(row, value) {
  if (!ensureHistoryEditable()) return
  applyPricingEditValue(row, 'proposedBidPrice', value)
}

function onBudgetAuditMarginRateChange(row, value) {
  if (!ensureHistoryEditable()) return
  applyPricingEditValue(row, 'budgetAuditMarginRate', value)
}

function onProposedBudgetPriceChange(row, value) {
  if (!ensureHistoryEditable()) return
  applyPricingEditValue(row, 'proposedBudgetPrice', value)
}

function onSummaryPriceChange({ items: sourceItems, field, value }) {
  if (!ensureHistoryEditable() || !Array.isArray(sourceItems)) return
  const handled = new Set()
  for (const row of sourceItems) {
    const key = row?.id ?? row
    if (!row || handled.has(key)) continue
    handled.add(key)
    if (field === 'a1Price') onManualA1PriceChange(row, value)
    else if (field === 'a0Price' || field === 'bomPrice') onAdminPriceChange(row, field, value)
    else applyPricingEditValue(row, field, value)
  }
}

const quoteCustomizationVisible = ref(false)
const quoteCustomizationUploading = ref(false)
const quoteCustomizationRow = ref(null)
const quoteCustomizationForm = reactive({ name: '', content: '', attachments: [] })
const quoteCustomizationInitialSnapshot = shallowRef('')

function optionSelectionSummary(row) {
  const groups = Array.isArray(row?.snapshot_json?.option_selection)
    ? row.snapshot_json.option_selection
    : []
  // Prefer the structured snapshot so quantities added by product-archive
  // option groups remain visible even for rows saved by an older client.
  if (!groups.length) return String(row?.snapshot_json?.option_summary || '').trim()
  return groups
    .map(group => {
      const labels = Array.isArray(group?.products)
        ? group.products.map(option => {
          const label = String(option?.label || '').trim()
          const quantity = formatOptionQuantity(option?.quantity)
          return quantity ? `${label} ×${quantity}` : label
        }).filter(Boolean)
        : []
      return labels.length ? `${String(group?.label || '').trim()}：${labels.join('、')}` : ''
    })
    .filter(Boolean)
    .join('；')
}

function formatOptionQuantity(value) {
  const quantity = Number(value)
  if (!Number.isFinite(quantity) || quantity <= 1) return ''
  return Number.isInteger(quantity) ? String(quantity) : String(quantity).replace(/\.0+$/, '')
}

function openOptionSelection(row) {
  if (!ensureHistoryEditable()) return
  if (guardHistoryCreate()) return
  const productId = Number(
    row?.product_id
      || row?.snapshot_json?.custom_option_source_product_id
      || row?.snapshot_json?.converted_product_id
      || 0,
  )
  if (!productId) {
    ElMessage.info('该行没有可编辑的商城产品选配，请先打开产品详情处理')
    return
  }
  pickerProductDetail.value = {
    id: productId,
    name: row?.snapshot_json?.name || row?.product_name || '产品选配',
    solutionItemId: row.id,
    initialSnapshot: row.snapshot_json || {},
    initialQuantity: row.quantity ?? 1,
  }
  pickerProductDetailMode.value = 'options'
  pickerProductDetailClosing.value = false
  pickerProductDetailVisible.value = true
}

function updateQuoteUnits(value) {
  if (!ensureHistoryEditable()) return
  quoteUnits.value = normalizeQuoteUnits(value)
  markDirty('quoteUnits')
}

function openQuoteCustomization(row, enable = false) {
  if (enable && !ensureHistoryEditable()) return
  const data = row.snapshot_json?.quote_customization || {}
  quoteCustomizationRow.value = row
  quoteCustomizationForm.name = row.snapshot_json?.name || row.product_name || ''
  quoteCustomizationForm.content = data.content || ''
  quoteCustomizationForm.attachments = Array.isArray(data.attachments) ? data.attachments.map(file => ({ ...file })) : []
  quoteCustomizationInitialSnapshot.value = quoteCustomizationSnapshot()
  quoteCustomizationVisible.value = true
}

function quoteCustomizationSnapshot() {
  return stableSnapshot({
    content: quoteCustomizationForm.content,
    attachments: quoteCustomizationForm.attachments,
  })
}

function hasUnsavedQuoteCustomization() {
  return quoteCustomizationSnapshot() !== quoteCustomizationInitialSnapshot.value
}

async function requestCloseQuoteCustomization() {
  if (quoteCustomizationUploading.value) return
  if (hasUnsavedQuoteCustomization() && !(await confirmDiscardChanges())) return
  quoteCustomizationVisible.value = false
}

async function beforeCloseQuoteCustomization(done) {
  if (quoteCustomizationUploading.value) return
  if (hasUnsavedQuoteCustomization() && !(await confirmDiscardChanges())) return
  done()
}

function disableQuoteCustomization(row) {
  if (!ensureHistoryEditable()) return
  row.snapshot_json = { ...(row.snapshot_json || {}), quote_customization: { enabled: false, content: '', attachments: [] } }
  dirtyItems.value.add(row.id)
}

async function uploadQuoteCustomizationFiles(files) {
  const selectedFiles = Array.from(files || [])
  if (!selectedFiles.length) return
  if (selectedFiles.some(file => file.size > 30 * 1024 * 1024)) {
    ElMessage.warning('单个附件不能超过 30MB')
    return
  }
  quoteCustomizationUploading.value = true
  try {
    for (const file of selectedFiles) {
      const formData = new FormData()
      formData.append('file', file)
      const res = await api.post('/upload/product-file', formData)
      quoteCustomizationForm.attachments.push({
        name: res.data.filename || file.name,
        url: res.data.url,
        size: res.data.size || file.size,
      })
    }
    ElMessage.success('附件上传成功')
  } finally {
    quoteCustomizationUploading.value = false
  }
}

async function removeQuoteCustomizationFile(index) {
  const [file] = quoteCustomizationForm.attachments.splice(index, 1)
  if (!file?.url) return
  try {
    await api.delete('/upload/product-file', { data: { url: file.url } })
  } catch {}
}

function saveQuoteCustomization() {
  const row = quoteCustomizationRow.value
  if (!row || !ensureHistoryEditable()) return
  const content = quoteCustomizationForm.content.trim()
  if (!content) {
    ElMessage.warning('请填写定制内容')
    return
  }
  row.snapshot_json = {
    ...(row.snapshot_json || {}),
    quote_customization: {
      enabled: true,
      content,
      attachments: quoteCustomizationForm.attachments.map(file => ({ ...file })),
    },
  }
  dirtyItems.value.add(row.id)
  quoteCustomizationVisible.value = false
}

function formatFileSize(value) {
  const size = Number(value) || 0
  if (size >= 1024 * 1024) return `${(size / 1024 / 1024).toFixed(1)} MB`
  if (size >= 1024) return `${Math.round(size / 1024)} KB`
  return size ? `${size} B` : ''
}

function isQuoteCustomizationImage(file) {
  return String(file?.url || '').startsWith('data:image/')
    || [file?.name, file?.url].some(value => (
      /\.(png|jpe?g|gif|webp|bmp|svg|avif|heic|heif)$/.test(String(value || '').toLowerCase().split(/[?#]/)[0])
    ))
}

function fileSnapshot(file) {
  if (!file) return null
  return {
    name: file.name || '',
    size: Number(file.size) || 0,
    lastModified: Number(file.lastModified) || 0,
  }
}

const itemRemarkVisible = ref(false)
const itemRemarkRow = ref(null)
const itemRemarkForm = reactive({ name: '', remark: '' })
const itemRemarkInitialSnapshot = shallowRef('')

const itemParameterVisible = ref(false)
const itemParameterRow = shallowRef(null)
const itemParameterForm = reactive({ name: '', text: '' })
const itemParameterInitialSnapshot = shallowRef('')

function solutionParameterItems(row) {
  const snapshot = row?.snapshot_json || {}
  if (snapshot.classroom_fixed_item && Object.prototype.hasOwnProperty.call(snapshot, 'project_parameter')) {
    return splitParameterItems(snapshot.project_parameter)
  }
  const resolution = snapshot.import_parameter_resolution
  if (Array.isArray(resolution?.selected_items)) {
    return normalizeParameterSelection(resolution.selected_items)
  }
  return normalizeParameterSelection(
    matchParameterValues(snapshot, exportParameterType.value).flatMap(value => splitParameterItems(value)),
  )
}

function openItemParameter(row) {
  if (!row || isClassroomCategoryRow(row)) return
  itemParameterRow.value = row
  itemParameterForm.name = row.snapshot_json?.name || row.product_name || ''
  itemParameterForm.text = solutionParameterItems(row).join('\n')
  itemParameterInitialSnapshot.value = stableSnapshot(itemParameterForm)
  itemParameterVisible.value = true
}

function hasUnsavedItemParameter() {
  return !isHistoryLocked.value && stableSnapshot(itemParameterForm) !== itemParameterInitialSnapshot.value
}

async function requestCloseItemParameter() {
  if (hasUnsavedItemParameter() && !(await confirmDiscardChanges())) return
  itemParameterVisible.value = false
}

async function beforeCloseItemParameter(done) {
  if (hasUnsavedItemParameter() && !(await confirmDiscardChanges())) return
  done()
}

function saveItemParameter() {
  const row = itemParameterRow.value
  if (!row || !ensureHistoryEditable()) return
  const selectedItems = normalizeParameterSelection(splitParameterItems(itemParameterForm.text))
  const nextSnapshot = { ...(row.snapshot_json || {}) }
  if (nextSnapshot.classroom_fixed_item) {
    nextSnapshot.project_parameter = selectedItems.join('\n')
  } else {
    nextSnapshot.import_parameter_resolution = {
      version: 2,
      source: 'manual_edit',
      selected_items: selectedItems,
      compared_parameter_type: 'scheme',
      excel_parameter: String(nextSnapshot.import_parameter_resolution?.excel_parameter || ''),
    }
  }
  delete nextSnapshot.import_parameter_unmatched
  delete nextSnapshot.import_original_parameter
  row.snapshot_json = nextSnapshot
  markDirtyItem(row)
  itemParameterVisible.value = false
  ElMessage.success(`参数已保存，共 ${selectedItems.length} 项`)
}

function openItemRemark(row) {
  itemRemarkRow.value = row
  itemRemarkForm.name = row.snapshot_json?.name || row.product_name || ''
  itemRemarkForm.remark = row.remark || ''
  itemRemarkInitialSnapshot.value = stableSnapshot(itemRemarkForm)
  itemRemarkVisible.value = true
}

function hasUnsavedItemRemark() {
  return !isHistoryLocked.value && stableSnapshot(itemRemarkForm) !== itemRemarkInitialSnapshot.value
}

async function requestCloseItemRemark() {
  if (hasUnsavedItemRemark() && !(await confirmDiscardChanges())) return
  itemRemarkVisible.value = false
}

async function beforeCloseItemRemark(done) {
  if (hasUnsavedItemRemark() && !(await confirmDiscardChanges())) return
  done()
}

function saveItemRemark() {
  const row = itemRemarkRow.value
  if (!row || !ensureHistoryEditable()) return
  row.remark = itemRemarkForm.remark.trim()
  markDirtyItem(row)
  itemRemarkVisible.value = false
}

function openAddClassroom() {
  if (!ensureHistoryEditable()) return
  if (guardHistoryCreate()) return
  if (isProductBusiness.value) {
    openProductPicker('')
    return
  }
  classroomDialogMode.value = 'create'
  classroomCreateSource.value = 'blank'
  selectedClassroomTemplateId.value = null
  selectedClassroomTemplate.value = null
  classroomTemplateLoading.value = false
  classroomTemplateError.value = ''
  classroomTemplateRequestId += 1
  copyingClassroom.value = ''
  classroomForm.name = ''
  classroomInitialSnapshot.value = classroomDialogSnapshot()
  classroomDialogVisible.value = true
}

function classroomDialogSnapshot() {
  return stableSnapshot({ name: classroomForm.name, source: classroomCreateSource.value, templateId: selectedClassroomTemplateId.value })
}

async function loadClassroomTemplates() {
  classroomTemplatesLoading.value = true
  classroomTemplateError.value = ''
  try {
    const response = await api.get('/solution-templates', { params: { scope: 'company', business_type: 'project' } })
    classroomTemplates.value = (response.data || []).filter(template => template.classroom_count === 1)
  } catch {
    classroomTemplateError.value = '加载公司模板失败，请重试'
  } finally {
    classroomTemplatesLoading.value = false
  }
}

function handleClassroomCreateSourceChange() {
  classroomTemplateRequestId += 1
  classroomForm.name = ''
  selectedClassroomTemplateId.value = null
  selectedClassroomTemplate.value = null
  classroomTemplateLoading.value = false
  classroomTemplateError.value = ''
  if (classroomCreateSource.value === 'company') loadClassroomTemplates()
}

async function loadSelectedClassroomTemplate(id = selectedClassroomTemplateId.value) {
  const requestId = ++classroomTemplateRequestId
  selectedClassroomTemplate.value = null
  classroomTemplateLoading.value = false
  classroomTemplateError.value = ''
  classroomForm.name = ''
  if (!id) return
  classroomTemplateLoading.value = true
  try {
    const response = await api.get(`/solution-templates/${encodeURIComponent(id)}`)
    if (requestId !== classroomTemplateRequestId || !classroomDialogVisible.value) return
    if (response.data?.scope !== 'company' || response.data?.business_type !== 'project') {
      throw new Error('只能导入项目销售的公司模板')
    }
    const room = templateClassroom(response.data.payload)
    selectedClassroomTemplate.value = room
    classroomForm.name = uniqueClassroomName(room.sourceName, classrooms.value.map(item => item.name))
  } catch (error) {
    if (requestId === classroomTemplateRequestId) {
      classroomTemplateError.value = error?.message || '读取模板教室失败，请重试'
    }
  } finally {
    if (requestId === classroomTemplateRequestId) classroomTemplateLoading.value = false
  }
}

function openCopyClassroom(name) {
  if (!ensureHistoryEditable()) return
  classroomDialogMode.value = 'copy'
  copyingClassroom.value = name
  classroomForm.name = `${name} 副本`
  classroomInitialSnapshot.value = classroomDialogSnapshot()
  classroomDialogVisible.value = true
}

function openRenameClassroom(name) {
  if (!ensureHistoryEditable()) return
  classroomDialogMode.value = 'rename'
  copyingClassroom.value = ''
  renamingClassroom.value = name
  classroomForm.name = name
  classroomInitialSnapshot.value = classroomDialogSnapshot()
  classroomDialogVisible.value = true
}

function hasUnsavedClassroom() {
  return classroomDialogSnapshot() !== classroomInitialSnapshot.value
}

async function requestCloseClassroom() {
  if (hasUnsavedClassroom() && !(await confirmDiscardChanges())) return
  classroomDialogVisible.value = false
}

async function beforeCloseClassroom(done) {
  if (hasUnsavedClassroom() && !(await confirmDiscardChanges())) return
  done()
}

function confirmClassroomDialog() {
  if (classroomDialogMode.value === 'copy') {
    confirmCopyClassroom()
    return
  }
  if (classroomDialogMode.value === 'rename') {
    confirmRenameClassroom()
    return
  }
  confirmAddClassroom()
}

function confirmRenameClassroom() {
  if (!ensureHistoryEditable()) return
  const oldName = renamingClassroom.value
  const name = classroomForm.name.trim()
  if (!name) {
    ElMessage.warning('请输入教室名称')
    return
  }
  if (name === oldName) {
    classroomDialogVisible.value = false
    return
  }
  if (classrooms.value.some(room => room.name === name)) {
    ElMessage.warning('教室名称已存在')
    return
  }

  for (const row of items.value) {
    if ((row.classroom_type || '未分组') === oldName) {
      row.classroom_type = name
      if (!pendingAddedItems.value.has(row.id)) dirtyItems.value.add(row.id)
    }
  }
  extraClassrooms.value = extraClassrooms.value
    .filter(room => room.name !== oldName)
    .concat({ name })
  roomCounts[name] = roomCounts[oldName] ?? 1
  roomNumbers[name] = normalizeRoomNumbers(roomNumbers[oldName], roomCounts[name])
  roomDiscounts[name] = roomDiscounts[oldName] ?? 1
  roomCategoryConfigs[name] = normalizeClassroomCategories(roomCategoryConfigs[oldName])
  selectedRoomCategoryKeys[name] = selectedRoomCategoryKeys[oldName] || roomCategoryConfigs[name][0]?.key || ''
  roomDeletedFixedItems[name] = [...(roomDeletedFixedItems[oldName] || [])]
  roomDesignDocuments[name] = normalizeClassroomDesignDocuments(roomDesignDocuments[oldName])
  roomWordAttachments[name] = normalizeWordAttachments(roomWordAttachments[oldName])
  delete roomCounts[oldName]
  delete roomNumbers[oldName]
  delete roomDiscounts[oldName]
  delete roomCategoryConfigs[oldName]
  delete selectedRoomCategoryKeys[oldName]
  delete roomDeletedFixedItems[oldName]
  delete roomDesignDocuments[oldName]
  delete roomWordAttachments[oldName]
  if (selectedRoomName.value === oldName) selectedRoomName.value = name
  markDirty('roomConfig')
  classroomDialogVisible.value = false
  ElMessage.success(`教室名称已修改为“${name}”，保存方案后生效`)
}

function confirmCopyClassroom() {
  if (!ensureHistoryEditable()) return
  const name = classroomForm.name.trim()
  if (!name) {
    ElMessage.warning('请输入教室名称')
    return
  }
  if (classrooms.value.some(room => room.name === name)) {
    ElMessage.warning('教室名称已存在')
    return
  }

  const sourceName = copyingClassroom.value
  extraClassrooms.value.push({ name })
  roomCounts[name] = getRoomCount(sourceName)
  roomNumbers[name] = normalizeRoomNumbers([], roomCounts[name])
  roomDiscounts[name] = roomDiscounts[sourceName] ?? 1
  roomCategoryConfigs[name] = normalizeClassroomCategories(roomCategoryConfigs[sourceName])
  selectedRoomCategoryKeys[name] = selectedRoomCategoryKeys[sourceName] || roomCategoryConfigs[name][0]?.key || ''
  roomDeletedFixedItems[name] = [...(roomDeletedFixedItems[sourceName] || [])]
  roomDesignDocuments[name] = normalizeClassroomDesignDocuments(roomDesignDocuments[sourceName])
  roomWordAttachments[name] = normalizeWordAttachments(roomWordAttachments[sourceName])
  for (const row of getRoomItems(sourceName)) {
    addItemLocal({
      preserveManualOrder: true,
      productId: row.product_id,
      quantity: row.quantity,
      unitPrice: row.unit_price,
      discount: row.discount,
      costPrice: row.cost_price,
      a1Price: row.a1_unit_price ?? row.cost_price,
      a0Price: row.a0_unit_price,
      bomPrice: row.bom_unit_price,
      remark: row.remark,
      classroom: name,
      snapshot: {
        ...row.snapshot_json,
        _scheme_price_source: { lineage_key: row.lineage_key || row.id },
      },
    })
  }
  markDirty('roomConfig')
  selectedRoomName.value = name
  classroomDialogVisible.value = false
  ElMessage.success(`已复制“${sourceName}”，保存方案后生效`)
}

function addSystemIntegrationRows(roomName) {
  if (!roomName || isProductBusiness.value) return
  const group = roomCategoryGroups(roomName).find(item => item.key === 'system-integration')
  if (!group) return
  const existing = new Set(
    getRoomItems(roomName)
      .map(row => row.snapshot_json?.classroom_fixed_item)
      .filter(Boolean),
  )
  const deleted = new Set(roomDeletedFixedItems[roomName] || [])
  for (const entry of [
    { key: 'wiring-accessories', name: '线材附件' },
    { key: 'installation-debugging', name: '安装调试' },
  ]) {
    if (existing.has(entry.key) || deleted.has(entry.key)) continue
    addItemLocal({
      productId: null,
      quantity: 1,
      unitPrice: 0,
      discount: 1,
      costPrice: 0,
      a1Price: 0,
      salespersonPrice: 0,
      dealerPrice: 0,
      classroom: roomName,
      classroomCategory: classroomCategoryAssignment(group),
      snapshot: {
        name: entry.name,
        short_name: entry.name,
        model: '定制',
        brand: '定制',
        unit: '项',
        guide_price: 0,
        classroom_fixed_item: entry.key,
        manual_pricing: true,
      },
    })
  }
}

function openSolutionInfo() {
  if (!ensureHistoryEditable()) return
  solutionInfoForm.name = sol.value?.name || ''
  solutionInfoForm.remark = sol.value?.remark || ''
  solutionInfoInitialSnapshot.value = stableSnapshot(solutionInfoForm)
  solutionInfoDialogVisible.value = true
}

function hasUnsavedSolutionInfo() {
  return stableSnapshot(solutionInfoForm) !== solutionInfoInitialSnapshot.value
}

async function requestCloseSolutionInfo() {
  if (solutionInfoSaving.value) return
  if (hasUnsavedSolutionInfo() && !(await confirmDiscardChanges())) return
  solutionInfoDialogVisible.value = false
}

async function beforeCloseSolutionInfo(done) {
  if (solutionInfoSaving.value) return
  if (hasUnsavedSolutionInfo() && !(await confirmDiscardChanges())) return
  done()
}

async function saveSolutionInfo() {
  if (!ensureHistoryEditable()) return
  const name = solutionInfoForm.name.trim()
  if (!name) {
    ElMessage.warning(isTemplateMode.value ? '请输入模板名称' : '请输入方案名称')
    return
  }
  sol.value.name = name
  sol.value.remark = solutionInfoForm.remark.trim()
  markDirty('solutionInfo')
  solutionInfoDialogVisible.value = false
  ElMessage.success(isTemplateMode.value ? '模板信息已更新，保存模板后生效' : '方案信息已更新，保存方案时生成新版本')
}

async function confirmAddClassroom() {
  if (guardHistoryCreate()) {
    classroomDialogVisible.value = false
    return
  }
  if (!classroomForm.name.trim()) {
    ElMessage.warning('请输入教室名称')
    return
  }
  if (classrooms.value.some(c => c.name === classroomForm.name.trim())) {
    ElMessage.warning('教室名称已存在')
    return
  }
  const fromTemplate = classroomCreateSource.value === 'company' && !isTemplateMode.value
  const sourceRoom = fromTemplate ? selectedClassroomTemplate.value : null
  if (fromTemplate && !sourceRoom) {
    ElMessage.warning('请选择公司模板并等待教室内容加载完成')
    return
  }
  const name = classroomForm.name.trim()
  extraClassrooms.value.push({ name })
  roomDiscounts[name] = 1
  roomCounts[name] = 1
  roomNumbers[name] = ['']
  roomCategoryConfigs[name] = sourceRoom
    ? normalizeClassroomCategories(sourceRoom.categories)
    : cloneDefaultClassroomCategories()
  selectedRoomCategoryKeys[name] = roomCategoryConfigs[name][0]?.key || ''
  roomDeletedFixedItems[name] = sourceRoom ? [...sourceRoom.deletedFixedItems] : []
  roomDesignDocuments[name] = normalizeClassroomDesignDocuments(sourceRoom?.designDocuments)
  roomWordAttachments[name] = normalizeWordAttachments(sourceRoom?.wordAttachments)
  if (sourceRoom) {
    roomDiscounts[name] = sourceRoom.discount
    const newItems = copyTemplateClassroomItems(
      sourceRoom.items, name, sol.value.id,
      () => `pending-item-${Date.now()}-${Math.random().toString(36).slice(2, 9)}`,
    )
    newItems.forEach((row, index) => {
      row.snapshot_json = {
        ...(row.snapshot_json || {}),
        _scheme_price_source: {
          template_id: selectedClassroomTemplateId.value,
          lineage_key: sourceRoom.items[index].lineage_key || sourceRoom.items[index].id,
        },
      }
    })
    items.value = [...items.value, ...newItems]
    for (const row of newItems) pendingAddedItems.value.set(row.id, row)
  } else {
    addSystemIntegrationRows(name)
  }
  selectedRoomName.value = name
  classroomDialogVisible.value = false
  ensureRoomDiscounts()
  markDirty('roomConfig')
  if (sourceRoom) ElMessage.success(`已从公司模板导入“${name}”，保存方案后生效`)
}

function deleteClassroom(name) {
  if (!ensureHistoryEditable()) return
  pendingDeletedClassrooms.value.add(name)
  for (const [itemId, row] of pendingDeletedItems.value) {
    if ((row.classroom_type || '未分组') === name) pendingDeletedItems.value.delete(itemId)
  }
  for (const row of items.value) {
    if ((row.classroom_type || '未分组') === name) {
      dirtyItems.value.delete(row.id)
      pendingAddedItems.value.delete(row.id)
    }
  }
  items.value = items.value.filter(i => (i.classroom_type || '未分组') !== name)
  extraClassrooms.value = extraClassrooms.value.filter(c => c.name !== name)
  delete roomDiscounts[name]
  delete roomCounts[name]
  delete roomNumbers[name]
  delete roomCategoryConfigs[name]
  delete selectedRoomCategoryKeys[name]
  delete roomDeletedFixedItems[name]
  delete roomDesignDocuments[name]
  delete roomWordAttachments[name]
  if (selectedRoomName.value === name) selectedRoomName.value = ''
  ElMessage.info(`教室「${name}」已标记删除，保存方案后生效`)
}

function goProduct(row) {
  if (row.snapshot_json?.converted_product_id) {
    openSolutionProductDetail({
      id: row.snapshot_json.converted_product_id,
      name: row.snapshot_json?.name,
      temp: false,
    })
    return
  }
  if (!row.product_id) {
    const tempId = row.snapshot_json?.temp_product_id
    if (tempId) {
      openSolutionProductDetail({ id: tempId, name: row.snapshot_json?.name, temp: true })
      return
    }
    ElMessage.info('临时商品可在当前方案内编辑')
    return
  }
  openSolutionProductDetail({ id: row.product_id, name: row.snapshot_json?.name, temp: false })
}

function openSolutionProductDetail(product) {
  solutionProductDetail.value = product
  solutionProductDetailClosing.value = false
  solutionProductDetailVisible.value = true
}

function closeSolutionProductDetail() {
  if (solutionProductDetailRef.value?.cardCoverSaving) return
  solutionProductDetailClosing.value = true
}

function finishCloseSolutionProductDetail() {
  solutionProductDetailVisible.value = false
  solutionProductDetailClosing.value = false
  solutionProductDetail.value = null
}

function isTempProductRow(row) {
  return Boolean(row?.snapshot_json?.temp_product_id && !row?.snapshot_json?.converted_product_id)
}

function canEditTempProduct(product) {
  return Boolean(
    canEditTempProducts.value
    && product
    && !product.converted
    && product.conversion_status !== 'pending'
  )
}

async function openSolutionTempEdit(row) {
  if (!canEditTempProducts.value || isHistoryLocked.value) return
  const tempId = row?.snapshot_json?.temp_product_id
  if (!tempId) return
  try {
    const res = await api.get(`/temp-products/${tempId}`)
    const product = res.data
    if (product?.converted) {
      ElMessage.info('该临时产品已转为正式商品')
      return
    }
    if (product?.conversion_status === 'pending') {
      ElMessage.info('该临时产品正在等待入库审核，暂时不能修改')
      return
    }
    openTempEdit(product || { id: tempId })
  } catch {
    ElMessage.error('临时产品信息加载失败')
  }
}

function firstImageValue(value) {
  if (Array.isArray(value)) return value[0] || null
  if (!value) return null
  const text = String(value).trim()
  if (!text.startsWith('[')) return text
  try {
    const parsed = JSON.parse(text)
    return Array.isArray(parsed) ? parsed[0] || null : null
  } catch {
    return null
  }
}

function tempProductSnapshotCompatFields(source = {}, fallback = {}) {
  const readValue = (keys) => {
    for (const container of [source, fallback]) {
      if (!container || typeof container !== 'object') continue
      let firstDefined
      let hasDefined = false
      for (const key of keys) {
        if (container[key] === undefined) continue
        if (!hasDefined) {
          firstDefined = container[key]
          hasDefined = true
        }
        if (container[key] !== null && container[key] !== '') return container[key]
      }
      if (hasDefined) return firstDefined
    }
    return undefined
  }
  const cloneValue = value => (
    value && typeof value === 'object'
      ? JSON.parse(JSON.stringify(value))
      : value
  )
  const result = {}
  const productType = readValue(['temp_product_type', 'product_type'])
  if (productType !== undefined) result.temp_product_type = cloneValue(productType)
  const lifecycle = readValue(['lifecycle'])
  const packageSize = readValue(['package_size', 'packageSize'])
  const grossWeight = readValue(['gross_weight', 'grossWeight'])
  const optionalProductIds = readValue(['optional_product_archive_ids', 'optionalProductIds'])
  if (lifecycle !== undefined) result.lifecycle = cloneValue(lifecycle)
  if (packageSize !== undefined) {
    result.package_size = cloneValue(packageSize)
    result.packageSize = cloneValue(packageSize)
  }
  if (grossWeight !== undefined) {
    result.gross_weight = cloneValue(grossWeight)
    result.grossWeight = cloneValue(grossWeight)
  }
  if (optionalProductIds !== undefined) {
    result.optional_product_archive_ids = cloneValue(optionalProductIds)
    result.optionalProductIds = cloneValue(optionalProductIds)
  }
  return result
}

function itemImage(row) {
  const snap = row?.snapshot_json || {}
  const direct = firstImageValue(snap.image_urls || snap.image_url)
  if (direct) return direct
  if (Array.isArray(snap.images) && snap.images.length) {
    const first = snap.images[0]
    return typeof first === 'string' ? first : first?.url
  }
  return null
}

function openProductPicker(roomName, category = undefined) {
  if (!ensureHistoryEditable()) return
  if (guardHistoryCreate()) return
  addingClassroom.value = isProductBusiness.value ? '' : (roomName || '未分组')
  addingClassroomCategory.value = isProductBusiness.value
    ? null
    : cloneDraftValue(category === undefined ? selectedRoomCategory(addingClassroom.value) : category)
  replacementItemId.value = null
  replacementIntent.value = ''
  productPickerMode.value = 'mall'
  productPickerVisible.value = true
}

async function beforeCloseProductPicker(done) {
  if (solutionMallPickerRef.value && !await solutionMallPickerRef.value.canClose()) return
  if (tempCreateVisible.value && !(await canCloseTempEditor())) return
  if (totalPickerSelectionCount.value && !(await confirmDiscardChanges({
    message: '当前选择的商品尚未添加，退出后将不会保留。',
  }))) return
  done()
}

function openImportMatchPicker(row) {
  if (!row?.snapshot_json?.import_unmatched) return
  if (!ensureHistoryEditable()) return
  if (guardHistoryCreate()) return
  replacementItemId.value = row.id
  replacementIntent.value = 'import-match'
  addingClassroom.value = isProductBusiness.value ? '' : (row.classroom_type || '未分组')
  addingClassroomCategory.value = isProductBusiness.value ? null : itemClassroomCategory(row)
  productPickerMode.value = 'mall'
  productPickerVisible.value = true
}

function canReplaceSolutionItem(row) {
  const snapshot = row?.snapshot_json || {}
  return Boolean(
    row
    && !isHistoryLocked.value
    && !isClassroomCategoryRow(row)
    && !snapshot.classroom_fixed_item
    && !snapshot.option_component
    && !snapshot.import_unmatched
  )
}

function openProductReplacement(row) {
  if (!canReplaceSolutionItem(row) || !ensureHistoryEditable()) return
  if (guardHistoryCreate()) return
  replacementItemId.value = row.id
  replacementIntent.value = 'manual'
  addingClassroom.value = isProductBusiness.value ? '' : (row.classroom_type || '未分组')
  addingClassroomCategory.value = isProductBusiness.value ? null : itemClassroomCategory(row)
  productPickerMode.value = 'mall'
  productPickerVisible.value = true
}

function openImportParameterMatch(row) {
  if (!row?.snapshot_json?.import_parameter_unmatched) return
  if (!ensureHistoryEditable()) return
  if (guardHistoryCreate()) return
  const snapshot = row.snapshot_json || {}
  const defaultParameter = importMatchParameterTypes.find(parameter => (
    matchParameterValues(snapshot, parameter.key).some(value => splitParameterItems(value).length)
  )) || importMatchParameterTypes[0]
  const excelParameter = String(row.snapshot_json?.import_original_parameter || '').trim()
  importParameterMatchContext.value = {
    row,
    rowName: row.snapshot_json?.name || row.product_name || '',
    excelParameter,
  }
  importParameterMatchActiveType.value = defaultParameter.key
  setImportParameterMatchSelection(splitParameterItems(excelParameter))
  importParameterMatchInitialSnapshot.value = stableSnapshot(importParameterMatchSelectedItems.value)
  importParameterMatchVisible.value = true
}

function resetImportParameterMatch() {
  importParameterMatchContext.value = null
  importParameterMatchSelectedItems.value = []
  importParameterMatchActiveType.value = 'scheme'
  importParameterMatchInitialSnapshot.value = ''
}

function hasUnsavedImportParameterMatch() {
  return stableSnapshot(importParameterMatchSelectedItems.value) !== importParameterMatchInitialSnapshot.value
}

async function requestCloseImportParameterMatch() {
  if (hasUnsavedImportParameterMatch() && !(await confirmDiscardChanges({
    message: '当前参数选择尚未确认，退出后将不会保留。',
  }))) return
  importParameterMatchVisible.value = false
}

async function beforeCloseImportParameterMatch(done) {
  if (hasUnsavedImportParameterMatch() && !(await confirmDiscardChanges({
    message: '当前参数选择尚未确认，退出后将不会保留。',
  }))) return
  done()
}

function selectImportParameterMatchType(parameterType) {
  importParameterMatchActiveType.value = parameterType
}

function moveImportParameterMatchType(offset) {
  const currentIndex = importMatchParameterTypes.findIndex(parameter => (
    parameter.key === importParameterMatchActiveType.value
  ))
  const nextIndex = (currentIndex + offset + importMatchParameterTypes.length) % importMatchParameterTypes.length
  const nextType = importMatchParameterTypes[nextIndex].key
  selectImportParameterMatchType(nextType)
  nextTick(() => document.getElementById(`import-parameter-tab-${nextType}`)?.focus())
}

function summarizeParameterDiffRows(rows) {
  const counts = (Array.isArray(rows) ? rows : []).reduce((result, row) => {
    if (row.status === 'different') result.different = (result.different || 0) + 1
    if (row.excelStatus === 'extra') result.extra = (result.extra || 0) + 1
    if (row.archiveStatus === 'missing') result.missing = (result.missing || 0) + 1
    return result
  }, {})
  const differences = [
    counts.extra ? `多出 ${counts.extra} 项` : '',
    counts.different ? `不同 ${counts.different} 项` : '',
    counts.missing ? `缺少 ${counts.missing} 项` : '',
  ].filter(Boolean)
  return differences.length ? differences.join('，') : '参数内容一致'
}

function importParameterSelectionIdentity(value) {
  return String(value || '').normalize('NFKC').replace(/\s+/g, '').toLocaleLowerCase()
}

function normalizeParameterSelection(values) {
  const seen = new Set()
  return (Array.isArray(values) ? values : [])
    .map(value => String(value || '').trim())
    .filter(value => {
      const key = importParameterSelectionIdentity(value)
      if (!key || seen.has(key)) return false
      seen.add(key)
      return true
    })
}

function updateParameterSelection(items, value, selected, sourceIndex = null) {
  const text = String(value || '').trim()
  const key = importParameterSelectionIdentity(text)
  if (!key) return normalizeParameterSelection(items)
  const currentItems = normalizeParameterSelection(items)
  const selectedKeys = new Set(currentItems.map(importParameterSelectionIdentity))
  if (selected) {
    if (!selectedKeys.has(key)) {
      const insertionIndex = sourceIndex === null
        ? currentItems.length
        : Math.min(Math.max(Number(sourceIndex) - 1, 0), currentItems.length)
      currentItems.splice(insertionIndex, 0, text)
    }
    return currentItems
  }
  return currentItems.filter(item => importParameterSelectionIdentity(item) !== key)
}

function setImportParameterMatchSelection(values) {
  importParameterMatchSelectedItems.value = normalizeParameterSelection(values)
}

function isImportParameterItemSelected(value) {
  return importParameterMatchSelectedKeys.value.has(importParameterSelectionIdentity(value))
}

function toggleImportParameterItem(value, selected, sourceIndex = null) {
  importParameterMatchSelectedItems.value = updateParameterSelection(
    importParameterMatchSelectedItems.value,
    value,
    selected,
    sourceIndex,
  )
}

function selectImportMatchParameterType(parameterType) {
  importMatchActiveParameterType.value = parameterType
}

function moveImportMatchParameterType(offset) {
  const currentIndex = importMatchParameterTypes.findIndex(parameter => (
    parameter.key === importMatchActiveParameterType.value
  ))
  const nextIndex = (currentIndex + offset + importMatchParameterTypes.length) % importMatchParameterTypes.length
  const nextType = importMatchParameterTypes[nextIndex].key
  selectImportMatchParameterType(nextType)
  nextTick(() => document.getElementById(`import-match-parameter-tab-${nextType}`)?.focus())
}

function setImportMatchParameterSelection(values) {
  importMatchParameterSelectedItems.value = normalizeParameterSelection(values)
}

function isImportMatchParameterItemSelected(value) {
  return importMatchParameterSelectedKeys.value.has(importParameterSelectionIdentity(value))
}

function toggleImportMatchParameterItem(value, selected, sourceIndex = null) {
  importMatchParameterSelectedItems.value = updateParameterSelection(
    importMatchParameterSelectedItems.value,
    value,
    selected,
    sourceIndex,
  )
}

function confirmImportParameterMatch() {
  const context = importParameterMatchContext.value
  const row = context?.row
  if (!row) return
  const nextSnapshot = { ...(row.snapshot_json || {}) }
  const selectedItems = [...importParameterMatchSelectedItems.value]
  nextSnapshot.import_parameter_resolution = {
    version: 2,
    source: 'item_selection',
    selected_items: selectedItems,
    compared_parameter_type: importParameterMatchActiveType.value,
    excel_parameter: context.excelParameter,
  }
  delete nextSnapshot.import_parameter_unmatched
  delete nextSnapshot.import_original_parameter
  row.snapshot_json = nextSnapshot
  markDirtyItem(row)
  importParameterMatchInitialSnapshot.value = stableSnapshot(importParameterMatchSelectedItems.value)
  importParameterMatchVisible.value = false
  ElMessage.success(`已保留 ${selectedItems.length} 项参数，序号将在展示和导出时重新排列`)
}

function openPickerProductDetail(product) {
  pickerProductDetail.value = product
  pickerProductDetailMode.value = 'view'
  pickerProductDetailClosing.value = false
  pickerProductDetailVisible.value = true
}

function openPickerProductOptions(product) {
  if (!ensureHistoryEditable()) return
  if (guardHistoryCreate()) return
  const pickerKey = product?._solution_picker_key
  const selected = pickerKey ? pickerSelections.mall.find(row => (
    row?._solution_picker_key === pickerKey
  )) : null
  const source = selected || product
  const optionConfig = source?._solution_option_config
  pickerProductDetail.value = {
    ...source,
    id: source?.id || source?._solution_picker_source_id || product?.id,
    name: source?.name || product?.name || '',
    initialSnapshot: optionConfig?.snapshot || null,
    initialQuantity: optionConfig?.quantity || 1,
    pickerSourceProduct: {
      ...product,
      ...(pickerKey ? { _solution_picker_key: pickerKey } : {}),
    },
  }
  pickerProductDetailMode.value = 'options'
  pickerProductDetailClosing.value = false
  pickerProductDetailVisible.value = true
}

function optionBundleComponents(snapshot = {}) {
  const groups = Array.isArray(snapshot.option_selection) ? snapshot.option_selection : []
  return groups.flatMap((group, groupIndex) => (
    group?.key !== 'commodity-style' && Array.isArray(group?.products)
      ? group.products
        .map((product, productIndex) => ({
          ...product,
          option_group_label: group.label || '',
          option_component_key: `${group.key || groupIndex}:${product.key || product.label || productIndex}`,
        }))
        .filter(product => Number(product.product_id || product.mall_product_id || product.archive_product_id) > 0)
      : []
  ))
}

function optionBundleUnitTotal(components) {
  return components.reduce((total, component) => (
    total + (Number(component.unit_price ?? component.guide_price ?? 0) || 0) * (Number(component.quantity) || 1)
  ), 0)
}

function optionBundleKey(parent) {
  // Bind accessories to the actual scheme row. Different customizations or
  // classrooms can contain the same product and option selection.
  return parent.snapshot_json?.option_bundle_key
    || `bundle:row:${parent.lineage_key || parent.id}`
}

function addOptionBundleComponents(parent, components, parentQuantity) {
  if (!parent || !components.length) return
  const bundleKey = parent.snapshot_json?.option_bundle_key
  if (!bundleKey) return
  for (const component of components) {
    // Archive option IDs and mall product IDs are different namespaces.  Use
    // the explicit mall relation when present; only fall back to product_id
    // for legacy mall-owned option snapshots without archive_product_id.
    const productId = Number(component.mall_product_id || (
      component.archive_product_id ? 0 : component.product_id
    ) || 0) || null
    const quantity = normalizeSolutionQuantity(parentQuantity) * (Number(component.quantity) || 1)
    const price = Number(component.unit_price ?? component.guide_price ?? 0) || 0
    const solutionPriceOverride = component.solution_price_override
    const overridePrice = solutionPriceOverride ? Number(solutionPriceOverride.price) || 0 : null
    const salespersonPrice = solutionPriceOverride?.field === 'actual_factory_unit_price'
      ? overridePrice
      : Number(component.salesperson_price ?? component.a1_price ?? component.cost_price ?? price) || 0
    const dealerPrice = solutionPriceOverride?.field === 'dealer_unit_price'
      ? overridePrice
      : Number(component.dealer_price ?? component.guide_price ?? price) || 0
    addItemLocal({
      productId,
      quantity,
      unitPrice: price,
      discount: 1,
      costPrice: Number(component.a1_price ?? component.cost_price ?? price) || 0,
      a1Price: Number(component.a1_price ?? component.cost_price ?? price) || 0,
      salespersonPrice,
      dealerPrice,
      classroom: parent.classroom_type,
      classroomCategory: parent.snapshot_json?.classroom_category,
      snapshot: {
        name: component.label || '--',
        short_name: component.label || '--',
        model: component.model || '',
        brand: component.brand || '',
        unit: component.unit || '件',
        image_url: component.image || '',
        guide_price: price,
        a1_price: Number(component.a1_price ?? component.cost_price ?? price) || 0,
        a0_price: component.a0_price,
        bom_price: component.bom_price,
        salesperson_price: Number(component.salesperson_price ?? component.a1_price ?? component.cost_price ?? price) || 0,
        dealer_price: Number(component.dealer_price ?? component.guide_price ?? price) || 0,
        ...(solutionPriceOverride ? {
          mall_solution_price_source: { ...solutionPriceOverride, price: overridePrice },
        } : {}),
        option_component: true,
        option_group_label: component.option_group_label || '',
        option_component_key: component.option_component_key || '',
        option_component_quantity: Number(component.quantity) || 1,
        option_bundle_key: bundleKey,
        option_parent_lineage: parent.lineage_key,
      },
    })
  }
}

function restoreLegacyProductOptionBundles() {
  if (!isProductBusiness.value || isHistoryLocked.value) return false
  let restored = false
  for (const parent of [...items.value]) {
    const snapshot = parent?.snapshot_json || {}
    if (snapshot.option_component || snapshot.option_parent) continue
    const components = optionBundleComponents(snapshot)
    if (!components.length) continue
    const bundleKey = optionBundleKey(parent)
    parent.snapshot_json = {
      ...snapshot,
      option_parent: true,
      option_bundle_key: bundleKey,
    }
    parent.unit_price = Math.max(
      (Number(parent.unit_price) || 0) - optionBundleUnitTotal(components),
      0,
    )
    parent.subtotal = (Number(parent.unit_price) || 0)
      * (Number(parent.quantity) || 0)
      * (Number(parent.discount) || 1)
    if (!pendingAddedItems.value.has(parent.id)) dirtyItems.value.add(parent.id)
    addOptionBundleComponents(parent, components, parent.quantity ?? 1)
    restored = true
  }
  return restored
}

function optionCandidateIdentity(value) {
  return String(value || '').trim().toLocaleLowerCase().replace(/\s+/g, '')
}

function importedRowMatchesOptionCandidate(row, candidates) {
  const snapshot = row?.snapshot_json || {}
  const rowMallProductId = Number(row?.product_id || 0) || null
  const rowArchiveProductId = Number(snapshot.product_archive_id || 0) || null
  const rowName = optionCandidateIdentity(snapshot.name || row?.product_name)
  const rowModel = optionCandidateIdentity(snapshot.model)
  return candidates.some(candidate => {
    const mallProductId = Number(candidate?.mall_product_id || 0) || null
    const archiveProductId = Number(candidate?.archive_product_id || 0) || null
    const genericProductId = Number(candidate?.product_id || 0) || null
    if (mallProductId && rowMallProductId === mallProductId) return true
    if (archiveProductId && rowArchiveProductId === archiveProductId) return true
    if (!mallProductId && !archiveProductId && genericProductId
      && (rowMallProductId === genericProductId || rowArchiveProductId === genericProductId)) return true
    const candidateName = optionCandidateIdentity(candidate?.name)
    const candidateModel = optionCandidateIdentity(candidate?.model)
    return Boolean(rowName && rowModel && candidateName && candidateModel && rowName === candidateName && rowModel === candidateModel)
  })
}

function legacyImportedOptionRows(parent, candidates) {
  if (!Array.isArray(candidates) || !candidates.length || !isExcelImportedRow(parent)) return []
  const parentIndex = items.value.indexOf(parent)
  if (parentIndex < 0) return []
  const classroom = parent.classroom_type || '未分组'
  const parentImport = parent.snapshot_json?._excel_import || {}
  const sourceSheet = String(parentImport.source_sheet || '')
  const result = []
  for (let index = parentIndex + 1; index < items.value.length; index += 1) {
    const row = items.value[index]
    if ((row.classroom_type || '未分组') !== classroom) break
    if (!isExcelImportedRow(row) || row.snapshot_json?.option_component) break
    const rowSourceSheet = String(row.snapshot_json?._excel_import?.source_sheet || '')
    if (sourceSheet && rowSourceSheet && rowSourceSheet !== sourceSheet) break
    if (!importedRowMatchesOptionCandidate(row, candidates)) break
    result.push(row)
  }
  return result
}

function removeDraftRows(rows) {
  for (const row of rows) {
    if (pendingAddedItems.value.has(row.id)) pendingAddedItems.value.delete(row.id)
    else pendingDeletedItems.value.set(row.id, row)
    dirtyItems.value.delete(row.id)
  }
  if (rows.length) items.value = items.value.filter(row => !rows.includes(row))
}

function removeOptionBundleComponents(parent, candidates = []) {
  const bundleKey = parent?.snapshot_json?.option_bundle_key
  const linked = bundleKey
    ? items.value.filter(row => (
        row.snapshot_json?.option_component && row.snapshot_json?.option_bundle_key === bundleKey
      ))
    : []
  const legacyImported = linked.length ? [] : legacyImportedOptionRows(parent, candidates)
  removeDraftRows([...linked, ...legacyImported])
  return legacyImported.length
}

function applyOptionBundleToParent(parent, product, quantity, unitPrice, snapshot) {
  const components = optionBundleComponents(snapshot)
  removeOptionBundleComponents(parent, snapshot?.option_candidate_products)
  const componentTotal = optionBundleUnitTotal(components)
  const resolvedUnitPrice = components.length
    ? Math.max((Number(unitPrice) || 0) - componentTotal, 0)
    : (Number(unitPrice) || 0)
  const nextSnapshot = {
    ...(parent.snapshot_json || {}),
    ...(snapshot || {}),
    option_parent: components.length > 0,
    option_bundle_key: components.length ? optionBundleKey(parent) : undefined,
  }
  if (!components.length) delete nextSnapshot.option_bundle_key
  parent.product_id = snapshot?.custom_option_product
    ? null
    : (Number(product?.id || parent.product_id) || parent.product_id)
  parent.product_name = nextSnapshot.name || product?.name || parent.product_name
  parent.quantity = normalizeSolutionQuantity(quantity)
  parent.unit_price = resolvedUnitPrice
  parent.cost_price = Number(product?.cost_price ?? product?.a1_price ?? resolvedUnitPrice) || 0
  parent.a1_unit_price = Number(product?.a1_price ?? product?.cost_price ?? resolvedUnitPrice) || 0
  if (canViewAdminPrices.value) {
    parent.a0_unit_price = numericValue(product?.a0_price)
    parent.bom_unit_price = numericValue(product?.bom_price)
  }
  parent.dealer_unit_price = Number(product?.dealer_price ?? product?.guide_price ?? resolvedUnitPrice) || 0
  parent.actual_factory_unit_price = numericValue(product?.salesperson_price)
    ?? numericValue(parent.a1_unit_price)
    ?? numericValue(parent.dealer_unit_price)
    ?? 0
  parent.bid_unit_price = parent.dealer_unit_price
  parent.snapshot_json = nextSnapshot
  parent.subtotal = (Number(parent.unit_price) || 0) * parent.quantity * (Number(parent.discount) || 1)
  dirtyItems.value.add(parent.id)
  markDirtyItem(parent)
  addOptionBundleComponents(parent, components, parent.quantity)
}

async function handlePickerProductOption({ product, quantity, unitPrice, snapshot }) {
  if (!product || !ensureHistoryEditable()) return
  if (isManualProductReplacement.value) {
    const row = replacementItem.value
    if (!row) return
    replaceSolutionItemWithMall(row, product, { snapshot, unitPrice })
    finishManualProductReplacement()
    return
  }
  if (isReplacingImportedItem.value) {
    const row = replacementItem.value
    if (!row) return
    await prepareImportMatchComparison(row, product, { snapshot, unitPrice, quantity })
    return
  }
  const sourceProduct = pickerProductDetail.value?.pickerSourceProduct || product
  solutionMallPickerRef.value?.setConfiguredSelection(sourceProduct, {
    product,
    quantity,
    unitPrice,
    snapshot,
  })
  pickerProductDetailMode.value = 'view'
}

function handlePickerProductOptionUpdate({ itemId, product, quantity, unitPrice, snapshot }) {
  if (!ensureHistoryEditable()) return
  const row = items.value.find(item => String(item.id) === String(itemId))
  if (!row) return
  const nextSnapshot = {
    ...(row.snapshot_json || {}),
    ...(snapshot || {}),
    ...(product && typeof product === 'object'
      ? {
          name: snapshot?.name || product.name || product.short_name || row.snapshot_json?.name || row.product_name || '',
          short_name: snapshot?.short_name || product.short_name || product.name || row.snapshot_json?.short_name || '',
          full_name: snapshot?.full_name || product.full_name || row.snapshot_json?.full_name || '',
          model: snapshot?.model || product.model || row.snapshot_json?.model || '',
          brand: snapshot?.brand || product.brand || row.snapshot_json?.brand || '',
          unit: snapshot?.unit || product.unit || row.snapshot_json?.unit || '件',
        }
      : {}),
  }
  applyOptionBundleToParent(row, product || {}, quantity, unitPrice, nextSnapshot)
}

function closePickerProductDetail() {
  if (pickerProductDetailRef.value?.cardCoverSaving) return
  pickerProductDetailClosing.value = true
}

function finishClosePickerProductDetail() {
  pickerProductDetailVisible.value = false
  pickerProductDetailClosing.value = false
  pickerProductDetail.value = null
  pickerProductDetailMode.value = 'view'
}

function openTempCreate() {
  editingTempProductId.value = null
  const row = replacementItem.value
  const snapshot = row?.snapshot_json || {}
  const isImportedUnmatched = snapshot.import_source === 'excel' && snapshot.import_unmatched
  tempCreateInitialData.value = row
    ? {
        name: snapshot.import_original_name || snapshot.name || row.product_name || '',
        full_name: snapshot.full_name || snapshot.import_original_name || snapshot.name || row.product_name || '',
        model: snapshot.model || '',
        brand: snapshot.brand || '',
        unit: snapshot.unit || '台',
        guide_price: isImportedUnmatched ? null : (snapshot.guide_price ?? row.unit_price ?? null),
        cost_price: snapshot.a1_price ?? row.a1_unit_price ?? row.cost_price ?? null,
        archive_parameters: Array.isArray(snapshot.archive_parameters) ? snapshot.archive_parameters : [],
        specs: snapshot.specs || '',
        image_url: snapshot.image_urls || snapshot.image_url || '',
      }
    : null
  tempCreateVisible.value = true
}

function openTempEdit(product) {
  if (!canEditTempProduct(product)) return
  editingTempProductId.value = product.id
  tempCreateInitialData.value = null
  tempCreateVisible.value = true
}

function resetTempEditorState() {
  editingTempProductId.value = null
  tempCreateInitialData.value = null
}

async function canCloseTempEditor() {
  return !tempProductEditRef.value || await tempProductEditRef.value.confirmDiscard()
}

async function closeTempEditor() {
  if (!(await canCloseTempEditor())) return
  tempCreateVisible.value = false
  resetTempEditorState()
}

async function beforeCloseTempEditor(done) {
  if (!(await canCloseTempEditor())) return
  resetTempEditorState()
  done()
}

function stageLabel(stage) {
  return stageLabels[stage] || '当前阶段'
}

function formatPrice(v) {
  if (v == null) return '0.00'
  return Number(v).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

function isExcelImportedRow(row) {
  return row?.snapshot_json?.import_source === 'excel'
}

function excelImportProvided(row, field) {
  const provided = row?.snapshot_json?._excel_import?.provided_fields
  if (row?.snapshot_json?._excel_import?.catalogue_price_source === 'product_archive') {
    const archivePrice = {
      a1: row?.a1_unit_price,
      recommended: row?.dealer_unit_price,
      actual: row?.actual_factory_unit_price,
    }[field]
    if (archivePrice !== undefined && archivePrice !== null) return true
  }
  return !isExcelImportedRow(row) || (Array.isArray(provided) && provided.includes(field))
}

function formatImportedPrice(row, field) {
  const retainedField = {
    a1_unit_price: 'a1',
    dealer_unit_price: 'dealer',
    actual_factory_unit_price: 'actual',
  }[field]
  if (retainedField && retainedImportFields(row).includes(retainedField)
    && (row?.[field] === null || row?.[field] === undefined)) return '--'
  if (isExcelImportedRow(row) && (row?.[field] === null || row?.[field] === undefined) && !excelImportProvided(row, field)) {
    return '--'
  }
  return formatPrice(row?.[field])
}

function retainedImportFields(row) {
  const fields = row?.snapshot_json?.manual_match_resolution?.retained_fields
  return Array.isArray(fields) ? fields : []
}

function formatImportedRate(row, value, field) {
  if (!hasImportedRateAnchor(row, field)) return '--'
  return `${formatRate(value)}%`
}

function hasImportedRateAnchor(row, field) {
  if (!isExcelImportedRow(row)) return true
  const hasActual = numericValue(row?.actual_factory_unit_price) !== null
  if (field === 'sales_margin') return hasActual
  if (field === 'dealer_margin') {
    return excelImportProvided(row, field) || (hasActual && hasImportedBidAnchor(row))
  }
  if (field === 'budget_margin') {
    return excelImportProvided(row, field) || (hasImportedBidAnchor(row) && hasImportedBudgetAnchor(row))
  }
  return true
}

function hasImportedBidAnchor(row) {
  // Availability follows the current calculator inputs, including edited
  // overrides and a known quote with the default zero margin. Original Excel
  // omission markers must not hide prices that now have a valid source.
  return !isExcelImportedRow(row)
    || numericValue(row?.proposed_bid_unit_price ?? row?.snapshot_json?.pricing_overrides?.proposed_bid_unit_price) !== null
    || numericValue(row?.actual_factory_unit_price) !== null
}

function hasImportedBudgetAnchor(row) {
  return !isExcelImportedRow(row)
    || numericValue(row?.proposed_budget_unit_price ?? row?.snapshot_json?.pricing_overrides?.proposed_budget_unit_price) !== null
    || hasImportedBidAnchor(row)
}

function formatImportedDerivedPrice(row, value, field) {
  if (isExcelImportedRow(row) && !(field === 'bid' ? hasImportedBidAnchor(row) : hasImportedBudgetAnchor(row))) return '--'
  return formatPrice(value)
}

function formatDiscount(v) {
  if (v == null || Number.isNaN(Number(v))) return '1.00'
  return Number(v).toFixed(2)
}

function formatRate(v) {
  return Number(v || 0).toFixed(2)
}

async function loadSolution() {
  await publicFees.initialize(null)
  publicWorkspaceFees.value = []
  draftReady.value = false
  window.clearTimeout(workingDraftTimer)
  resetWorkingDraftState()
  draftState.value = 'loading'
  draftError.value = ''
  draftRevision.value = '0'
  savedWorkingDraftSignature.value = ''
  loading.value = true
  activePricingEditKey.value = ''
  pricingDirection.value = 'forward'
  resetPricingLinkDefaults()
  try {
    let solId = route.params.solutionId
    const opportunityId = route.params.opportunityId
    const templateId = route.params.templateId
    const opportunityRequest = !isTemplateMode.value && opportunityId
      ? api.get(`/opportunities/${opportunityId}`, { params: { view: 'summary' } })
      : null
    let solutionRequest = !isTemplateMode.value && solId
      ? api.get(`/solutions/${solId}`)
      : null
    let templateBasePayload = null
    if (isTemplateMode.value) {
      const templateResponse = await api.get(`/solution-templates/${templateId}`)
      templateRecord.value = templateResponse.data
      templateBasePayload = templateResponse.data?.payload || {}
      templateImportSource.value = templateBasePayload.importSource || ''
      templateImportedAt.value = templateBasePayload.importedAt || ''
      const productTemplate = templateResponse.data?.business_type === 'product'
      opportunity.value = {
        id: null,
        name: '方案模板',
        customer_name: '',
        order_type: productTemplate ? '产品销售' : '集成业务',
      }
    } else if (opportunityId) {
      templateImportSource.value = ''
      templateImportedAt.value = ''
      const opportunityRes = await opportunityRequest
      opportunity.value = opportunityRes.data || null
    }
    if (!solId && !isTemplateMode.value && opportunityId) {
      const resumableResponse = await api.get('/solutions', { params: { opportunity_id: opportunityId } })
      const resumableSolution = Array.isArray(resumableResponse.data) ? resumableResponse.data[0] : null
      if (resumableSolution?.id) {
        solId = resumableSolution.id
        solutionRequest = api.get(`/solutions/${solId}`)
        await router.replace(solutionRoute(solId))
      }
    }
    if (!solId && !isTemplateMode.value) {
      sol.value = null
      items.value = []
      versions.value = []
      auxiliaryFees.value = emptyAuxiliaryFees()
      const feesResponse = await api.get(`/opportunities/${opportunityId}/solution-auxiliary-fees`)
      publicWorkspaceFees.value = feesResponse.data || []
      return
    }
    const res = isTemplateMode.value
      ? {
          data: {
            id: templateRecord.value.id,
            name: templateBasePayload.name || templateRecord.value.name,
            remark: templateBasePayload.remark || '',
            items: templateBasePayload.items || [],
            opportunity_name: '方案模板',
            customer_name: '',
            opportunity_order_type: opportunity.value.order_type,
            opportunity_presales_completed: false,
            review_status: 'draft',
            version_no: 0,
            budget_price: templateBasePayload.budgetPriceInput,
            bid_price: templateBasePayload.bidPriceInput,
            discount: Number(templateBasePayload.proposalDiscountPercent ?? 100) / 100,
            quote_targets: templateBasePayload.quoteTargets || {},
            quote_units: normalizeQuoteUnits(templateBasePayload.quoteUnits),
            auxiliary_fees: templateBasePayload.auxiliaryFees || {},
            classroom_configs: Object.fromEntries(
              Object.entries(templateBasePayload.roomCounts || {}).map(([name, count]) => [name, {
                count,
                numbers: normalizeRoomNumbers(templateBasePayload.roomNumbers?.[name], count),
              }]),
            ),
          },
        }
      : await solutionRequest
    sol.value = res.data
    historyEditEnabled.value = false
    selectedRoomName.value = ''
    syncProjectScopeQuery()
    items.value = res.data.items || []
    auxiliaryFees.value = editableAuxiliaryFees(res.data.auxiliary_fees)
    quoteTargets.value = normalizeQuoteTargets(res.data.quote_targets)
    for (const row of items.value) {
      if (row.snapshot_json?.temp_product_id) {
        row.snapshot_json = {
          ...row.snapshot_json,
          ...tempProductSnapshotCompatFields(row.snapshot_json),
        }
      }
      const imported = isExcelImportedRow(row)
      row.a1_unit_price = imported
        ? (row.a1_unit_price == null ? null : Number(row.a1_unit_price))
        : numericValue(row.a1_unit_price ?? row.cost_price)
      row.dealer_unit_price = imported
        ? (row.dealer_unit_price == null ? null : Number(row.dealer_unit_price))
        : Number(row.dealer_unit_price ?? row.snapshot_json?.dealer_price ?? row.unit_price ?? 0)
      row.actual_factory_unit_price = imported
        ? (row.actual_factory_unit_price == null ? null : Number(row.actual_factory_unit_price))
        : Number(row.actual_factory_unit_price ?? row.snapshot_json?.salesperson_price ?? row.dealer_unit_price ?? 0)
      row.dealer_margin_rate = imported
        ? (hasImportedRateAnchor(row, 'dealer_margin') ? Number(row.dealer_margin_rate ?? 0) : null)
        : Number(row.dealer_margin_rate ?? 0)
      if (imported && numericValue(row.actual_factory_unit_price) !== null
        && numericValue(row.proposed_bid_unit_price ?? row.snapshot_json?.pricing_overrides?.proposed_bid_unit_price) !== null) {
        setDealerBidAnchor(row, proposedBidUnitPrice(row))
      }
      row.budget_audit_margin_rate = imported
        ? (hasImportedRateAnchor(row, 'budget_margin') ? Number(row.budget_audit_margin_rate ?? 0) : null)
        : Number(row.budget_audit_margin_rate ?? 0)
      if (imported && hasImportedBidAnchor(row)
        && numericValue(row.proposed_budget_unit_price ?? row.snapshot_json?.pricing_overrides?.proposed_budget_unit_price) !== null) {
        setBudgetPriceAnchor(row, proposedBudgetUnitPrice(row))
      }
      row.bid_unit_price = imported
        ? (row.bid_unit_price == null ? null : Number(row.bid_unit_price))
        : Number(row.bid_unit_price ?? row.dealer_unit_price ?? 0)
      row.bid_adjustment = Number(row.bid_adjustment ?? 0)
      row.final_bid_total_input = roundMoney(itemQuoteValue(row, 'bid'))
    }
    extraClassrooms.value = []
    for (const key of Object.keys(roomCategoryConfigs)) delete roomCategoryConfigs[key]
    for (const key of Object.keys(selectedRoomCategoryKeys)) delete selectedRoomCategoryKeys[key]
    for (const key of Object.keys(roomDeletedFixedItems)) delete roomDeletedFixedItems[key]
    for (const key of Object.keys(roomNumbers)) delete roomNumbers[key]
    for (const key of Object.keys(roomDesignDocuments)) delete roomDesignDocuments[key]
    for (const key of Object.keys(roomWordAttachments)) delete roomWordAttachments[key]
    budgetPriceInput.value = res.data.budget_price == null ? null : Number(res.data.budget_price)
    proposalDiscountPercent.value = Number(res.data.discount ?? 1) * 100
    const savedTargetBid = quoteTargets.value.budget?.amount
    if (isProductBusiness.value) {
      // Product sales has no tender/budget target block. Keep any legacy
      // values inert instead of deriving a hidden bid from the budget.
      bidPriceInput.value = res.data.bid_price == null ? null : Number(res.data.bid_price)
    } else {
      bidPriceInput.value = savedTargetBid == null
        ? (res.data.bid_price == null
          ? (budgetPriceInput.value == null ? null : Number(budgetPriceInput.value) * proposalDiscountPercent.value / 100)
          : Number(res.data.bid_price))
        : Number(savedTargetBid)
      quoteTargets.value.budget.amount = bidPriceInput.value
    }
    quoteUnits.value = normalizeQuoteUnits(res.data.quote_units)
    const configs = res.data.classroom_configs || {}
    for (const [name, config] of Object.entries(configs)) {
      roomDesignDocuments[name] = normalizeClassroomDesignDocuments(config?.design_documents)
      roomWordAttachments[name] = normalizeWordAttachments(config?.word_attachments)
    }
    const allNames = [...new Set(items.value.map(i => i.classroom_type || '未分组'))]
    for (const name of allNames) {
      roomDiscounts[name] = configs[name]?.discount ?? 1
      roomCounts[name] = configs[name]?.count ?? 1
      roomNumbers[name] = normalizeRoomNumbers(configs[name]?.numbers, roomCounts[name])
      roomDeletedFixedItems[name] = Array.isArray(configs[name]?.deleted_fixed_items)
        ? [...new Set(configs[name].deleted_fixed_items.map(String))]
        : []
      ensureRoomCategoryConfig(name, configs[name]?.categories)
    }
    for (const name of Object.keys(configs)) {
      if (!allNames.includes(name) && !extraClassrooms.value.some(c => c.name === name)) {
        extraClassrooms.value.push({ name })
        roomDiscounts[name] = configs[name]?.discount ?? 1
        roomCounts[name] = configs[name]?.count ?? 1
        roomNumbers[name] = normalizeRoomNumbers(configs[name]?.numbers, roomCounts[name])
        roomDeletedFixedItems[name] = Array.isArray(configs[name]?.deleted_fixed_items)
          ? [...new Set(configs[name].deleted_fixed_items.map(String))]
          : []
        ensureRoomCategoryConfig(name, configs[name]?.categories)
      }
    }
    ensureRoomDiscounts()
    if (templateBasePayload) applyWorkingDraft(templateBasePayload)
    if (quoteTargets.value.classroom_count == null) {
      quoteTargets.value.classroom_count = totalRoomCount.value || 1
    }
    // 加载完成后清脏标记，避免 v-model 初始化误触发
    dirtyItems.value.clear()
    dirtyMeta.value.clear()
    pendingAddedItems.value.clear()
    pendingDeletedItems.value.clear()
    pendingDeletedClassrooms.value.clear()
    if (!(await loadWorkingDraft())) return
    if (!isTemplateMode.value) {
      const legacyFees = auxiliaryFees.value
      await publicFees.initialize(sol.value.id, res.data.public_auxiliary_fees)
      if (!publicFees.hasPublic.value && !isHistoryLocked.value && authStore.hasPermission('solution.edit')
        && (legacyFees.items?.length || JSON.stringify(legacyFees) !== JSON.stringify(auxiliaryFees.value))) publicFees.publishLegacy(legacyFees)
    }
    draftReady.value = true
    if (restoreLegacyProductOptionBundles()) scheduleWorkingDraftSave()
    if (!isProductBusiness.value && !isHistoryLocked.value) {
      const beforeCount = items.value.length
      for (const room of classrooms.value) addSystemIntegrationRows(room.name)
      if (items.value.length !== beforeCount) scheduleWorkingDraftSave()
    }
  } catch (error) {
    draftState.value = 'load-error'
    draftError.value = error?.response?.data?.message || '方案或工作草稿读取失败，请重试'
  } finally { loading.value = false }
}

function handleProjectCreateModeChange(mode) {
  projectCreateForm.templateId = null
  if (mode !== 'excel') {
    projectImportFile.value = null
    projectImportMode.value = 'match'
  }
}

async function createProjectSolution() {
  if (!opportunity.value || creatingSolution.value) return
  Object.assign(projectCreateForm, {
    mode: 'blank',
    templateId: null,
    name: `${opportunity.value.name || '项目'}方案`,
  })
  projectImportFile.value = null
  projectImportMode.value = 'match'
  projectCreateInitialSnapshot.value = projectCreateSnapshot()
  projectCreateDialogVisible.value = true
  projectTemplatesLoading.value = true
  try {
    const businessType = isProductBusiness.value ? 'product' : 'project'
    const [company, personal] = await Promise.all([
      api.get('/solution-templates', { params: { scope: 'company', business_type: businessType } }),
      api.get('/solution-templates', { params: { scope: 'personal', business_type: businessType } }),
    ])
    projectTemplates.value = [...(company.data || []), ...(personal.data || [])]
  } finally {
    projectTemplatesLoading.value = false
  }
}

function projectCreateSnapshot() {
  return stableSnapshot({
    ...projectCreateForm,
    importMode: projectImportMode.value,
    importFile: fileSnapshot(projectImportFile.value),
  })
}

function hasUnsavedProjectCreate() {
  return projectCreateSnapshot() !== projectCreateInitialSnapshot.value
}

async function requestCloseProjectCreate() {
  if (creatingSolution.value) return
  if (hasUnsavedProjectCreate() && !(await confirmDiscardChanges())) return
  projectCreateDialogVisible.value = false
}

async function beforeCloseProjectCreate(done) {
  if (creatingSolution.value) return
  if (hasUnsavedProjectCreate() && !(await confirmDiscardChanges())) return
  done()
}

async function submitProjectSolution() {
  if (!opportunity.value || creatingSolution.value) return
  const name = projectCreateForm.name.trim()
  if (!name) {
    ElMessage.warning('请输入方案名称')
    return
  }
  if (projectCreateForm.mode === 'template' && !projectCreateForm.templateId) {
    ElMessage.warning('请选择方案模板')
    return
  }
  if (projectCreateForm.mode === 'excel' && !projectImportFile.value) {
    ElMessage.warning('请选择要导入的 Excel 文件')
    return
  }
  const opportunityId = Number(route.params.opportunityId || opportunity.value.id)
  if (!Number.isInteger(opportunityId) || opportunityId <= 0) {
    ElMessage.error('项目编号无效，请退出详情后重新进入')
    return
  }
  creatingSolution.value = true
  try {
    let res
    if (projectCreateForm.mode === 'template') {
      res = await api.post(`/solution-templates/${projectCreateForm.templateId}/instantiate`, {
        opportunity_id: opportunityId,
        name,
      })
    } else {
      res = await api.post('/solutions', { opportunity_id: opportunityId, name })
      if (projectCreateForm.mode === 'excel') {
        const formData = new FormData()
        formData.append('file', projectImportFile.value)
        formData.append('import_mode', projectImportMode.value)
        await api.post(`/solutions/${encodeURIComponent(res.data.id)}/import`, formData)
      }
    }
    ElMessage.success(projectCreateForm.mode === 'template' ? '已从方案模板创建方案' : projectCreateForm.mode === 'excel' ? '方案已创建并导入 Excel' : '方案已创建')
    projectCreateDialogVisible.value = false
    router.replace(solutionRoute(res.data.id))
  } catch (error) {
    // The API interceptor handles HTTP errors; surface business errors returned
    // with a successful response as well (for example, a duplicate solution).
    const responseStatus = Number(error?.response?.status || 0)
    if (!error?.response || responseStatus < 400) {
      ElMessage.error(error?.message || '创建方案失败')
    }
  } finally {
    creatingSolution.value = false
  }
}

function projectImportTemplateFilename(response, fallback) {
  const disposition = response.headers.get('Content-Disposition') || ''
  const encoded = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1]
  if (encoded) {
    try { return decodeURIComponent(encoded) } catch { /* use fallback */ }
  }
  return disposition.match(/filename="?([^";]+)"?/i)?.[1] || fallback
}

async function downloadProjectImportTemplate() {
  try {
    const businessType = isProductBusiness.value ? 'product' : 'project'
    const importMode = projectCreateDialogVisible.value ? projectImportMode.value : solutionImportMode.value
    const response = await apiFetchRaw(
      `/api/maijie-mall/solutions/import-template?business_type=${businessType}&import_mode=${encodeURIComponent(importMode)}`,
      { method: 'GET' },
      null,
      { timeoutMs: 60000 },
    )
    const blob = await response.blob()
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = projectImportTemplateFilename(response, `迈杰商城-${isProductBusiness.value ? '产品销售' : '项目销售'}方案模板.xlsx`)
    document.body.appendChild(link)
    link.click()
    link.remove()
    URL.revokeObjectURL(url)
    ElMessage.success('Excel 模板已下载')
  } catch (error) {
    ElMessage.error(error?.message || '模板下载失败')
  }
}

// ========== Dirty & Save ==========
const dirtyItems = ref(new Set())
const dirtyMeta = ref(new Set())
const pendingAddedItems = ref(new Map())
const pendingDeletedItems = ref(new Map())
const pendingDeletedClassrooms = ref(new Set())
const saving = ref(false)
const deletingSolution = shallowRef(false)
const draftReady = shallowRef(false)
const draftRevision = shallowRef('0')
const draftState = shallowRef('loading')
const draftError = shallowRef('')
const savedWorkingDraftSignature = shallowRef('')
const hasUnpersistedDraft = computed(() => hasDirty.value && workingDraftSignature.value !== savedWorkingDraftSignature.value)
const draftStatusText = computed(() => draftError.value || (draftState.value === 'saving'
  ? '工作草稿正在保存…' : !draftReady.value ? '正在读取工作草稿…'
    : hasUnpersistedDraft.value ? '工作草稿等待保存…' : '工作草稿已保存'))
let workingDraftTimer = null
let workingDraftRequest = null
let queuedWorkingDraftPayload = null
let solutionDrawerResizeObserver = null
let solutionDrawerLayoutFrame = null
const summaryActionsTarget = shallowRef(null)
const hasDirty = computed(() => (
  dirtyItems.value.size > 0
  || dirtyMeta.value.size > 0
  || pendingAddedItems.value.size > 0
  || pendingDeletedItems.value.size > 0
  || pendingDeletedClassrooms.value.size > 0
))

const workingDraftSignature = computed(() => JSON.stringify({
  name: sol.value?.name || '',
  remark: sol.value?.remark || '',
  items: orderedSolutionDraftItems(),
  extraClassrooms: extraClassrooms.value,
  roomDiscounts: { ...roomDiscounts },
  roomCounts: { ...roomCounts },
  roomNumbers: cloneDraftValue(roomNumbers),
  roomCategoryConfigs: cloneDraftValue(roomCategoryConfigs),
  roomDeletedFixedItems: cloneDraftValue(roomDeletedFixedItems),
  ...(isCompanyTemplate.value ? {
    templateDesignDocuments: cloneDraftValue(templateDesignDocuments.value),
    templateWordAttachments: cloneDraftValue(templateWordAttachments.value),
  } : {
    roomDesignDocuments: cloneDraftValue(roomDesignDocuments),
    roomWordAttachments: cloneDraftValue(roomWordAttachments),
  }),
  bidPriceInput: bidPriceInput.value,
  budgetPriceInput: budgetPriceInput.value,
  proposalDiscountPercent: proposalDiscountPercent.value,
  quoteTargets: quoteTargets.value,
  quoteUnits: quoteUnits.value,
  ...(isTemplateMode.value ? {
    auxiliaryFees: normalizedAuxiliaryFees.value,
    importSource: templateImportSource.value,
    importedAt: templateImportedAt.value,
  } : {}),
}))

function workingDraftPayload() {
  return JSON.parse(workingDraftSignature.value)
}

function orderedSolutionDraftItems() {
  let ordered = items.value
  let manual = false
  for (const room of classrooms.value) {
    const roomItems = getRoomItems(room.name)
    if (!roomItems.some(row => solutionManualOrder(row) !== null)) continue
    manual = true
    const roomOrder = orderSolutionRoomItems(roomItems, isProductBusiness.value ? [] : roomCategoryGroups(room.name))
    const included = new Set(roomItems)
    let index = 0
    ordered = ordered.map(row => included.has(row) ? roomOrder[index++] : row)
  }
  return manual ? ordered.map((row, index) => ({ ...row, sort_order: index })) : ordered
}

function personalWorkingDraftData(value) {
  const payload = cloneDraftValue(value) || {}
  for (const key of [
    'pricingVariable',
    'pricingVariables',
    'activePricingEditKey',
    'pricingDirection',
    'factoryLinkTarget',
    'dealerLinkTarget',
    'budgetLinkTarget',
    'proposedBidSourceKey',
    'proposedBidLinkTarget',
    'proposedBudgetLinkTarget',
    'batchColumnEditEnabled',
    'selectedBatchColumn',
    'frozenSolutionColumns',
    'visibleSolutionColumns',
  ]) delete payload[key]
  return payload
}

function cloneDraftValue(value) {
  return value === undefined ? undefined : JSON.parse(JSON.stringify(value))
}

function resetWorkingDraftState() {
  queuedWorkingDraftPayload = null
}

function markDraftConflict(error) {
  if ((error?.response?.data?.code || error?.code) !== 'WORKING_DRAFT_CONFLICT') return false
  draftState.value = 'conflict'
  draftError.value = '草稿已在其他页面更新，本页修改已保留，请重新读取后核对'
  return true
}

async function persistWorkingDraft() {
  window.clearTimeout(workingDraftTimer)
  if (!sol.value?.id || deletingSolution.value) return
  if (!draftReady.value || draftState.value === 'conflict') {
    throw new Error(draftError.value || '请先成功读取工作草稿')
  }
  if (isTemplateMode.value && !isTemplateEditable.value) return
  if (!hasUnpersistedDraft.value && !workingDraftRequest) return
  queuedWorkingDraftPayload = workingDraftPayload()
  if (workingDraftRequest) return workingDraftRequest
  const solutionId = sol.value.id
  const templateMode = isTemplateMode.value
  const worker = (async () => {
    try {
      while (queuedWorkingDraftPayload) {
        const payload = queuedWorkingDraftPayload
        queuedWorkingDraftPayload = null
        draftState.value = 'saving'
        draftError.value = ''
        const response = await api.put(templateMode
          ? `/solution-templates/${solutionId}/working-draft`
          : `/solutions/${solutionId}/working-draft`, { ...payload, _draft_revision: draftRevision.value })
        draftRevision.value = String(response.data?.revision ?? draftRevision.value)
        if (!canEditA1.value && Array.isArray(response.data?.price_updates)) {
          applyA1PriceUpdates(items.value, payload.items, response.data.price_updates)
          if (queuedWorkingDraftPayload) applyA1PriceUpdates(queuedWorkingDraftPayload.items, payload.items, response.data.price_updates)
          applyA1PriceUpdates(payload.items, payload.items, response.data.price_updates)
        }
        savedWorkingDraftSignature.value = JSON.stringify(payload)
        draftState.value = 'saved'
      }
    } catch (error) {
      queuedWorkingDraftPayload = null
      if (!markDraftConflict(error)) {
        draftState.value = 'error'
        draftError.value = '工作草稿未保存，请检查网络后重试'
      }
      throw new Error(draftError.value)
    }
  })()
  workingDraftRequest = worker
  try { await worker } finally { if (workingDraftRequest === worker) workingDraftRequest = null }
}

function scheduleWorkingDraftSave() {
  window.clearTimeout(workingDraftTimer)
  if (deletingSolution.value || !draftReady.value || !hasUnpersistedDraft.value
    || ['conflict', 'error'].includes(draftState.value)) return
  workingDraftTimer = window.setTimeout(() => { persistWorkingDraft().catch(() => {}) }, 600)
}

async function retryWorkingDraft() {
  try { await persistWorkingDraft() } catch { /* the persistent error offers retry */ }
}

async function reloadWorkingDraft() {
  if (workingDraftRequest || saving.value) return
  if (hasUnpersistedDraft.value && !(await confirmDiscardChanges({
    title: '是否放弃修改', message: '重新读取会替换本页尚未保存的修改，服务器上的草稿会保留。',
  }))) return
  await loadSolution()
}

function protectWorkingDraftUnload(event) {
  if (!wordAttachmentBusy.value && !hasUnpersistedDraft.value && !workingDraftRequest && !saving.value && !deletingSolution.value && !importingSolutionExcel.value) return
  event.preventDefault()
  event.returnValue = ''
}

function updateSolutionTableHeight() {
  if (!isDesktopPriceView.value) return
  const panel = solutionTablePanelRef.value
  const table = solutionTableRef.value?.$el
  if (!panel || !table || !panel.getClientRects().length) return

  const viewport = window.visualViewport
  const viewportTop = viewport?.offsetTop || 0
  const viewportBottom = viewportTop + (viewport?.height || window.innerHeight)
  const scrollport = solutionDetailRef.value?.closest('.el-drawer__body, .route-content')
  const bounds = scrollport?.getBoundingClientRect()
  const top = Math.max(bounds?.top ?? viewportTop, viewportTop)
  const bottom = Math.min(
    bounds?.bottom ?? viewportBottom,
    viewportBottom,
    summaryActionsRef.value?.getBoundingClientRect().top ?? viewportBottom,
  )
  // Use the panel's own chrome, not its position in the scrolling document:
  // the editor fills the visible area after the earlier summaries scroll away.
  let chromeHeight = panel.getBoundingClientRect().height - table.getBoundingClientRect().height
  if (isProductBusiness.value && classroomToolbarRef.value) {
    chromeHeight += classroomToolbarRef.value.getBoundingClientRect().height
      + (parseFloat(getComputedStyle(panel.parentElement).rowGap) || 0)
  }
  solutionTableHeight.value = Math.max(solutionTableMinHeight, Math.floor(bottom - top - chromeHeight))
}

function scheduleSolutionTableLayout() {
  if (solutionDrawerLayoutFrame !== null) return
  solutionDrawerLayoutFrame = window.requestAnimationFrame(() => {
    solutionDrawerLayoutFrame = null
    updateSolutionTableHeight()
    nextTick(() => solutionTableRef.value?.doLayout?.())
  })
}

function connectSolutionDrawerResize() {
  solutionDrawerResizeObserver?.disconnect()
  const drawer = solutionDetailRef.value?.closest('.module-route-drawer')
  summaryActionsTarget.value = drawer || null
  solutionDrawerResizeObserver = new ResizeObserver(scheduleSolutionTableLayout)
  const panel = solutionTablePanelRef.value
  const elements = [
    drawer,
    solutionDetailRef.value?.closest('.el-drawer__body, .route-content'),
    summaryActionsRef.value,
    isProductBusiness.value ? classroomToolbarRef.value : panel?.querySelector('.classroom-header'),
    panel?.querySelector('.solution-table-pagination'),
  ]
  elements.filter(Boolean).forEach(element => solutionDrawerResizeObserver.observe(element))
  scheduleSolutionTableLayout()
}

function applyWorkingDraft(state) {
  state = state || {}
  if (isTemplateMode.value) {
    if ('importSource' in state) templateImportSource.value = state.importSource || ''
    if ('importedAt' in state) templateImportedAt.value = state.importedAt || ''
  }
  dirtyItems.value.clear()
  dirtyMeta.value.clear()
  pendingAddedItems.value.clear()
  pendingDeletedItems.value.clear()
  pendingDeletedClassrooms.value.clear()
  if (sol.value) {
    sol.value.name = String(state.name ?? sol.value.name ?? '')
    sol.value.remark = String(state.remark ?? sol.value.remark ?? '')
  }
  const persistedItems = new Map(items.value.filter(row => row.id != null).map(row => [String(row.id), row]))
  items.value = Array.isArray(state.items)
    ? state.items.map(row => {
        const persistedSnapshot = row.id == null ? {} : persistedItems.get(String(row.id))?.snapshot_json || {}
        const draftSnapshot = row.snapshot_json || {}
        const categoryPath = persistedSnapshot.category_path
        const categoryOrderPath = persistedSnapshot.category_order_path
        const primaryCategoryName = persistedSnapshot.primary_category_name
        const tempCompatFields = (draftSnapshot.temp_product_id || persistedSnapshot.temp_product_id)
          ? tempProductSnapshotCompatFields(draftSnapshot, persistedSnapshot)
          : {}
        return {
          ...row,
          snapshot_json: {
            ...draftSnapshot,
            ...tempCompatFields,
            ...(Array.isArray(categoryPath) ? { category_path: [...categoryPath] } : {}),
            ...(Array.isArray(categoryOrderPath) ? { category_order_path: [...categoryOrderPath] } : {}),
            ...(primaryCategoryName ? { primary_category_name: primaryCategoryName } : {}),
          },
        }
      })
    : items.value
  extraClassrooms.value = Array.isArray(state.extraClassrooms)
    ? state.extraClassrooms.map(room => ({ ...room }))
    : []
  for (const key of Object.keys(roomDiscounts)) delete roomDiscounts[key]
  for (const key of Object.keys(roomCounts)) delete roomCounts[key]
  for (const key of Object.keys(roomNumbers)) delete roomNumbers[key]
  for (const key of Object.keys(roomCategoryConfigs)) delete roomCategoryConfigs[key]
  for (const key of Object.keys(selectedRoomCategoryKeys)) delete selectedRoomCategoryKeys[key]
  for (const key of Object.keys(roomDeletedFixedItems)) delete roomDeletedFixedItems[key]
  for (const key of Object.keys(roomDesignDocuments)) delete roomDesignDocuments[key]
  for (const key of Object.keys(roomWordAttachments)) delete roomWordAttachments[key]
  templateDesignDocuments.value = isCompanyTemplate.value ? sharedTemplateDesignDocuments(state) : normalizeClassroomDesignDocuments({})
  templateWordAttachments.value = isCompanyTemplate.value ? sharedTemplateWordAttachments(state) : []
  for (const [name, files] of Object.entries(state.roomWordAttachments || {})) {
    roomWordAttachments[name] = normalizeWordAttachments(files)
  }
  for (const [name, documents] of Object.entries(state.roomDesignDocuments || {})) {
    roomDesignDocuments[name] = normalizeClassroomDesignDocuments(documents)
  }
  Object.assign(roomDiscounts, state.roomDiscounts || {})
  Object.assign(roomCounts, state.roomCounts || {})
  for (const [name, values] of Object.entries(state.roomNumbers || {})) {
    roomNumbers[name] = normalizeRoomNumbers(values, roomCounts[name])
  }
  if (state.roomCategoryConfigs && typeof state.roomCategoryConfigs === 'object') {
    for (const [name, categories] of Object.entries(state.roomCategoryConfigs)) {
      ensureRoomCategoryConfig(name, categories)
    }
  }
  if (state.roomDeletedFixedItems && typeof state.roomDeletedFixedItems === 'object') {
    for (const [name, keys] of Object.entries(state.roomDeletedFixedItems)) {
      roomDeletedFixedItems[name] = Array.isArray(keys) ? [...new Set(keys.map(String))] : []
    }
  }
  budgetPriceInput.value = state.budgetPriceInput ?? null
  proposalDiscountPercent.value = Number(state.proposalDiscountPercent ?? 100)
  bidPriceInput.value = isProductBusiness.value
    ? (state.bidPriceInput ?? null)
    : (state.bidPriceInput ?? (
        budgetPriceInput.value == null
          ? null
          : Number(budgetPriceInput.value) * proposalDiscountPercent.value / 100
      ))
  quoteTargets.value = normalizeQuoteTargets(state.quoteTargets ?? quoteTargets.value)
  if (!isProductBusiness.value) quoteTargets.value.budget.amount = bidPriceInput.value
  quoteUnits.value = normalizeQuoteUnits(state.quoteUnits)
  if (isTemplateMode.value || !publicFees.hasPublic.value) {
    auxiliaryFees.value = editableAuxiliaryFees(state.auxiliaryFees ?? auxiliaryFees.value)
  }
  ensureRoomDiscounts()
  dirtyMeta.value.add('workingDraft')
}

async function importCurrentSolutionExcel() {
  if (!canImportSolution.value || importingSolutionExcel.value || !draftReady.value) return
  if (!currentSolutionImportFile.value) {
    ElMessage.warning('请选择要导入的 Excel 文件')
    return
  }

  importingSolutionExcel.value = true
  window.clearTimeout(workingDraftTimer)
  try {
    if (!isTemplateMode.value) await publicFees.flush()
    await persistWorkingDraft()
    draftReady.value = false
    queuedWorkingDraftPayload = null

    const formData = new FormData()
    formData.append('file', currentSolutionImportFile.value)
    formData.append('import_mode', solutionImportMode.value)
    formData.append('_draft_revision', draftRevision.value)
    if (!isTemplateMode.value) formData.append('auxiliary_fees_revision', String(publicFees.revision.value))
    const response = await api.post(
      isTemplateMode.value
        ? `/solution-templates/${encodeURIComponent(sol.value.id)}/import`
        : `/solutions/${encodeURIComponent(sol.value.id)}/import`,
      formData,
    )
    const importedDraft = response.data?.payload
    if (!importedDraft) throw new Error('导入结果缺少方案内容，请重试')

    if (!isTemplateMode.value && response.data?.public_auxiliary_fees) publicFees.accept(response.data.public_auxiliary_fees)
    applyWorkingDraft(personalWorkingDraftData(importedDraft))
    draftRevision.value = String(response.data.revision)
    savedWorkingDraftSignature.value = workingDraftSignature.value
    draftState.value = 'saved'
    draftError.value = ''
    selectedRoomName.value = ''
    classroomListCollapsed.value = false
    solutionTablePage.value = 1
    activeTab.value = 'detail'
    await nextTick()
    scheduleSolutionTableLayout()

    const productUnmatchedCount = Number(response.data?.unmatched_count || 0)
      + Number(response.data?.ambiguous_count || 0)
    const parameterUnmatchedCount = Number(response.data?.parameter_unmatched_count || 0)
    const unresolvedParts = [
      isDesktopPriceView.value ? solutionImportSummary(response.data) : '',
      productUnmatchedCount ? `${productUnmatchedCount} 项等待商品匹配` : '',
      parameterUnmatchedCount ? `${parameterUnmatchedCount} 项等待参数匹配` : '',
    ].filter(Boolean)
    solutionImportDialogVisible.value = false
    ElMessage.success(
      unresolvedParts.length
        ? `Excel 已覆盖当前${isTemplateMode.value ? '模板' : '方案'}，其中${unresolvedParts.join('，')}`
        : `Excel 已覆盖当前${isTemplateMode.value ? '模板' : '方案'}工作草稿`,
    )
  } catch (error) {
    markDraftConflict(error)
    if (!error?.response) ElMessage.error(error?.message || (isTemplateMode.value ? '导入模板失败' : '导入方案失败'))
  } finally {
    importingSolutionExcel.value = false
    draftReady.value = true
  }
}

async function loadWorkingDraft() {
  if (!sol.value?.id) return true
  try {
    const res = await api.get(isTemplateMode.value
      ? `/solution-templates/${sol.value.id}/working-draft`
      : `/solutions/${sol.value.id}/working-draft`)
    if (res.data?.payload) applyWorkingDraft(personalWorkingDraftData(res.data.payload))
    draftRevision.value = String(res.data?.revision ?? '0')
    savedWorkingDraftSignature.value = workingDraftSignature.value
    draftState.value = 'saved'
    draftError.value = ''
    return true
  } catch {
    draftState.value = 'load-error'
    draftError.value = '工作草稿读取失败，已暂停编辑以保护原有内容，请重新读取'
    return false
  }
}

function samePrice(left, right) {
  return Math.abs((Number(left) || 0) - (Number(right) || 0)) < 0.01
}

function syncTempProductRow(row, product) {
  const snapshot = row.snapshot_json || {}
  const previousGuidePrice = Number(snapshot.guide_price ?? row.unit_price ?? 0)
  const previousCostPrice = Number(snapshot.cost_price ?? row.cost_price ?? 0)
  const nextGuidePrice = Number(product.guide_price ?? 0)
  const nextCostPrice = Number(product.cost_price ?? 0)
  let changed = false

  // Preserve prices that were manually adjusted in the solution. Values still
  // matching the previous temporary-product snapshot follow the source price.
  const synchronizedGuidePriceFields = importedSalespersonQuote(row) === null
    ? ['unit_price', 'dealer_unit_price', 'actual_factory_unit_price', 'bid_unit_price']
    : ['unit_price', 'dealer_unit_price', 'bid_unit_price']
  for (const field of synchronizedGuidePriceFields) {
    if (samePrice(row[field], previousGuidePrice) && !samePrice(row[field], nextGuidePrice)) {
      row[field] = nextGuidePrice
      changed = true
    }
  }
  if (samePrice(row.cost_price, previousCostPrice) && !samePrice(row.cost_price, nextCostPrice)) {
    row.cost_price = nextCostPrice
    changed = true
  }
  if (samePrice(row.a1_unit_price, previousCostPrice) && !samePrice(row.a1_unit_price, nextCostPrice)) {
    row.a1_unit_price = nextCostPrice
    changed = true
  }

  const nextSnapshot = {
    ...snapshot,
    name: product.name || snapshot.name,
    full_name: product.full_name || '',
    kingdee_code: product.kingdee_code || '',
    ...tempProductSnapshotCompatFields(product, snapshot),
    packaging_method: product.packaging_method || '',
    configuration_info: product.configuration_info || '',
    sku: product.sku || '',
    model: product.model || '',
    brand: product.brand || '',
    category: product.category || '',
            category_path: Array.isArray(product.category_path) ? [...product.category_path] : [],
            category_order_path: Array.isArray(product.category_order_path) ? [...product.category_order_path] : [],
    primary_category_name: product.primary_category_name || '',
    target_category_id: product.target_category_id || null,
    target_mall_catalog_id: product.target_mall_catalog_id || null,
    unit: product.unit || '台',
    guide_price: nextGuidePrice,
    cost_price: nextCostPrice,
    tags: product.tags || '',
    usage_guide: product.usage_guide || '',
    description: product.description || '',
    specs: product.specs || '',
    archive_parameters: Array.isArray(product.archive_parameters) ? product.archive_parameters : [],
    attrs: product.attrs || [],
    customization_config: product.customization_config || null,
    image_url: firstImageValue(product.image_urls || product.image_url) || '',
  }
  if (JSON.stringify(nextSnapshot) !== JSON.stringify(snapshot)) {
    row.snapshot_json = nextSnapshot
    row.product_name = nextSnapshot.name || row.product_name
    changed = true
  }
  if (changed) {
    row.subtotal = (Number(row.unit_price) || 0) * (Number(row.quantity) || 0) * (Number(row.discount) || 1)
    row.final_bid_total_input = roundMoney(itemQuoteValue(row, 'bid'))
    if (pendingAddedItems.value.has(row.id)) pendingAddedItems.value.set(row.id, row)
    else dirtyItems.value.add(row.id)
  }
  return changed
}

function syncTempProductIntoItems(product) {
  if (!product?.id) return false
  let changed = false
  for (const row of items.value) {
    if (Number(row.snapshot_json?.temp_product_id) !== Number(product.id)) continue
    changed = syncTempProductRow(row, product) || changed
  }
  return changed
}

watch(workingDraftSignature, scheduleWorkingDraftSave)
watch(hasDirty, isDirty => {
  if (isDirty) scheduleWorkingDraftSave()
})

function markDirty(what) {
  if (isHistoryLocked.value) return
  dirtyMeta.value.add(what)
}
function markDirtyItem(row) {
  if (isHistoryLocked.value) return
  row.subtotal = (row.unit_price || 0) * (row.quantity || 0) * (row.discount ?? 1)
  dirtyItems.value.add(row.id)
}

function onQuantityChange(row) {
  if (!ensureHistoryEditable()) return
  const quantity = normalizeSolutionQuantity(row.quantity)
  row.quantity = quantity
  row.final_bid_total_input = roundMoney(itemQuoteValue(row, 'bid'))
  markDirtyItem(row)
  const bundleKey = row.snapshot_json?.option_bundle_key
  if (row.snapshot_json?.option_parent && bundleKey) {
    for (const child of items.value.filter(item => item.snapshot_json?.option_component && item.snapshot_json?.option_bundle_key === bundleKey)) {
      child.quantity = quantity * (Number(child.snapshot_json?.option_component_quantity) || 1)
      child.final_bid_total_input = roundMoney(itemQuoteValue(child, 'bid'))
      markDirtyItem(child)
    }
  }
}

function onUnitPriceChange(row) {
  if (!ensureHistoryEditable()) return
  const guide = row.snapshot_json?.guide_price
  if (guide && guide > 0) {
    row.discount = parseFloat((row.unit_price / guide).toFixed(4))
  }
  markDirtyItem(row)
}

function onManualA1PriceChange(row, value) {
  if (!canEditA1.value || !ensureHistoryEditable()) return
  // Commit the complete input on change: A1 participates in display sorting,
  // so updating it on every keystroke would move the row while typing.
  const price = roundMoney(Number(value) || 0)
  row.a1_unit_price = price
  // Regular products keep the archived cost snapshot. This A1 override lives
  // only on the current solution row/version and never updates the product.
  if (row.snapshot_json?.manual_pricing) row.cost_price = price
  markDirtyItem(row)
}

function onAdminPriceChange(row, field, value) {
  if (!canViewAdminPrices.value || !ensureHistoryEditable()) return
  row[field === 'a0Price' ? 'a0_unit_price' : 'bom_unit_price'] = value == null ? null : roundMoney(value)
  markDirtyItem(row)
}

function onDiscountChange(row) {
  if (!ensureHistoryEditable()) return
  const guide = row.snapshot_json?.guide_price
  if (guide && guide > 0) {
    row.unit_price = parseFloat((guide * row.discount).toFixed(2))
  }
  markDirtyItem(row)
}

async function saveAll() {
  if (wordAttachmentBusy.value) return
  if (saving.value || importingSolutionExcel.value || exportingSolution.value) return
  if (classroomDesignDocumentsRef.value?.isBusy()) return
  if (!ensureHistoryEditable()) return
  try {
    if (!isTemplateMode.value) await publicFees.flush()
  } catch (error) { ElMessage.error(error.message); return }
  const feeMessage = auxiliaryFeeValidationMessage(auxiliaryFees.value)
  if (feeMessage) {
    ElMessage.warning(feeMessage)
    return
  }
  if (!isTemplateMode.value) {
    const matchMessage = unresolvedSolutionMatchMessage(items.value)
    if (matchMessage) {
      ElMessage.warning(matchMessage)
      return
    }
  }
  if (!hasDirty.value) {
    ElMessage.info('没有需要保存的更改')
    return
  }
  if (isTemplateMode.value) {
    saving.value = true
    try {
      window.clearTimeout(workingDraftTimer)
      await persistWorkingDraft()
      const response = await api.put(`/solution-templates/${sol.value.id}`, {
        name: sol.value.name,
        payload: workingDraftPayload(),
        _draft_revision: draftRevision.value,
      })
      templateRecord.value = response.data
      await loadWorkingDraft()
      sol.value.name = response.data?.name || sol.value.name
      dirtyItems.value.clear()
      dirtyMeta.value.clear()
      pendingAddedItems.value.clear()
      pendingDeletedItems.value.clear()
      pendingDeletedClassrooms.value.clear()
      queuedWorkingDraftPayload = null
      ElMessage.success('模板已保存')
    } catch (error) {
      markDraftConflict(error)
      ElMessage.error('模板保存失败，请重试')
    } finally {
      saving.value = false
      draftReady.value = draftState.value !== 'load-error'
    }
    return
  }
  let changeDescription = ''
  try {
    const result = await ElMessageBox.prompt('说明这次版本修改了什么，便于后续追溯。', '保存新版本', {
      confirmButtonText: '生成版本',
      cancelButtonText: '取消',
      inputPlaceholder: isProductBusiness.value
        ? '例如：调整产品数量和报价'
        : '例如：调整智慧教室设备数量和报价',
      inputValidator: value => Boolean(String(value || '').trim()) || '请填写版本说明',
      beforeClose: createUnsavedPromptBeforeClose({
        message: '当前填写的版本说明尚未提交，退出后将不会保留。',
      }),
    })
    changeDescription = String(result.value || '').trim()
  } catch {
    return
  }
  saving.value = true
  try {
    window.clearTimeout(workingDraftTimer)
    await persistWorkingDraft()
    draftReady.value = false
    const configs = {}
    if (!isProductBusiness.value) {
      for (const room of classrooms.value) {
        configs[room.name] = {
          count: roomCounts[room.name] ?? 1,
          numbers: normalizeRoomNumbers(roomNumbers[room.name], roomCounts[room.name]),
          categories: normalizeClassroomCategories(roomCategoryConfigs[room.name]),
          deleted_fixed_items: [...(roomDeletedFixedItems[room.name] || [])],
          design_documents: normalizeClassroomDesignDocuments(roomDesignDocuments[room.name]),
          word_attachments: normalizeWordAttachments(roomWordAttachments[room.name]),
        }
      }
    }
    if (isProductBusiness.value && roomWordAttachments['未分组']?.length) {
      configs['未分组'] = { word_attachments: normalizeWordAttachments(roomWordAttachments['未分组']) }
    }
    if (!isProductBusiness.value) quoteTargets.value.budget.amount = bidPriceInput.value
    const versionQuoteTargets = normalizeQuoteTargets(quoteTargets.value)
    if (isProductBusiness.value) {
      delete versionQuoteTargets.dealer
      delete versionQuoteTargets.budget
    }
    const res = await api.post(`/solutions/${sol.value.id}/versions`, {
      name: sol.value.name,
      remark: sol.value.remark || '',
      change_description: changeDescription,
      _draft_revision: draftRevision.value,
      discount: (Number(proposalDiscountPercent.value) || 0) / 100,
      bid_price: isProductBusiness.value ? null : bidPriceInput.value,
      budget_price: isProductBusiness.value ? null : targetBudgetAmount.value,
      quote_targets: versionQuoteTargets,
      auxiliary_fees: normalizedAuxiliaryFees.value,
      classroom_configs: configs,
      quote_units: quoteUnits.value,
      items: orderedSolutionDraftItems().map((row, index) => ({
        id: row.id,
        lineage_key: row.lineage_key,
        product_id: row.product_id,
        snapshot_json: row.snapshot_json || {},
        quantity: row.quantity,
        unit_price: row.unit_price,
        discount: row.discount,
        cost_price: row.cost_price,
        a1_unit_price: row.a1_unit_price,
        ...(canViewAdminPrices.value ? {
          a0_unit_price: row.a0_unit_price,
          bom_unit_price: row.bom_unit_price,
        } : {}),
        dealer_unit_price: row.dealer_unit_price,
        actual_factory_unit_price: row.actual_factory_unit_price,
        dealer_margin_rate: row.dealer_margin_rate,
        budget_audit_margin_rate: row.budget_audit_margin_rate,
        bid_unit_price: row.bid_unit_price,
        bid_adjustment: row.bid_adjustment,
        remark: row.remark || '',
        classroom_type: row.classroom_type,
        sort_order: index,
      })),
    })
    dirtyItems.value.clear()
    dirtyMeta.value.clear()
    pendingAddedItems.value.clear()
    pendingDeletedItems.value.clear()
    pendingDeletedClassrooms.value.clear()
    window.clearTimeout(workingDraftTimer)
    ElMessage.success(`方案 V${res.data.version_no} 已保存并生效`)
    saving.value = false
    await router.replace(solutionRoute(res.data.id))
  } catch (error) {
    draftReady.value = true
    markDraftConflict(error)
    ElMessage.error('保存失败，请重试')
  } finally {
    saving.value = false
  }
}

async function persistUnsavedWorkingDraft() {
  if (wordAttachmentBusy.value) return false
  if (saving.value || deletingSolution.value || importingSolutionExcel.value || exportingSolution.value
    || classroomDesignDocumentsRef.value?.isBusy()) return false
  try {
    if (!isTemplateMode.value) await publicFees.flush()
    if (hasUnpersistedDraft.value || workingDraftRequest) await persistWorkingDraft()
    return true
  } catch (error) {
    if (!(await confirmDiscardChanges({ title: '是否放弃修改',
      message: `${error.message}。继续退出将放弃本页未保存的修改。`,
    }))) return false
    window.clearTimeout(workingDraftTimer)
    queuedWorkingDraftPayload = null
    savedWorkingDraftSignature.value = workingDraftSignature.value
    return true
  }
}

async function guardUnsavedRoute(next) {
  next(await persistUnsavedWorkingDraft())
}

onBeforeRouteLeave((_to, _from, next) => guardUnsavedRoute(next))
onBeforeRouteUpdate((_to, _from, next) => guardUnsavedRoute(next))

function deleteItem(row) {
  if (!ensureHistoryEditable()) return
  if (isClassroomCategoryRow(row)) return
  const roomName = row.classroom_type
  const fixedItemKey = String(row.snapshot_json?.classroom_fixed_item || '').trim()
  if (fixedItemKey && roomName) {
    roomDeletedFixedItems[roomName] = [...new Set([...(roomDeletedFixedItems[roomName] || []), fixedItemKey])]
    markDirty('roomConfig')
  }
  const rowsToDelete = row.snapshot_json?.option_parent && row.snapshot_json?.option_bundle_key
    ? [row, ...items.value.filter(item => item.snapshot_json?.option_component && item.snapshot_json?.option_bundle_key === row.snapshot_json.option_bundle_key)]
    : [row]
  for (const target of rowsToDelete) {
    if (pendingAddedItems.value.has(target.id)) pendingAddedItems.value.delete(target.id)
    else pendingDeletedItems.value.set(target.id, target)
    dirtyItems.value.delete(target.id)
  }
  items.value = items.value.filter(i => !rowsToDelete.includes(i))
  // 如果该教室已无商品，保留空教室
  const remaining = items.value.filter(i => (i.classroom_type || '未分组') === (roomName || '未分组'))
  if (remaining.length === 0 && roomName && !extraClassrooms.value.some(room => room.name === roomName)) {
    extraClassrooms.value.push({ name: roomName })
  }
  ElMessage.info('商品已标记删除，保存方案后生效')
}

function numericValue(value) {
  if (value === null || value === undefined || value === '') return null
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : null
}

function preserveImportedSnapshotFields(previous = {}, next = {}) {
  const preservedKeys = [
    'quote_customization',
    'option_selection',
    'option_summary',
    'product_attribute',
    'classroom_category',
    SOLUTION_MANUAL_ORDER,
  ]
  for (const key of preservedKeys) {
    if (previous[key] !== undefined) next[key] = cloneDraftValue(previous[key])
  }
  return next
}

function clearImportSnapshotMetadata(snapshot = {}) {
  const next = { ...snapshot }
  for (const key of [
    'import_source',
    'import_original_name',
    'import_match_status',
    'import_unmatched',
    'import_parameter_unmatched',
    'import_original_parameter',
    'import_parameter_resolution',
    '_excel_import',
  ]) delete next[key]
  return next
}

const importMatchSnapshotFieldGroups = Object.freeze({
  name: ['name', 'short_name', 'full_name'],
  model: ['model'],
  brand: ['brand'],
  unit: ['unit'],
  image: ['image_url', 'image_urls', 'images', 'media'],
})

function copySnapshotFieldGroup(target, source, field) {
  const keys = importMatchSnapshotFieldGroups[field] || []
  for (const key of keys) {
    delete target[key]
    if (Object.prototype.hasOwnProperty.call(source || {}, key)) {
      target[key] = cloneDraftValue(source[key])
    }
  }
}

function matchParameterRows(snapshot = {}) {
  const rows = snapshot.archive_parameters ?? snapshot.archiveParameters
  if (Array.isArray(rows)) {
    return rows.map(row => ({
      ...(row && typeof row === 'object' ? row : {}),
      scheme: String(row?.scheme ?? '').trim(),
      tender: String(row?.tender ?? '').trim(),
      bid: String(row?.bid ?? '').trim(),
    }))
  }
  const fallback = String(snapshot.specs || snapshot.usage_guide || '').trim()
  return fallback ? [{ scheme: fallback, tender: '', bid: '' }] : []
}

function matchParameterValues(snapshot = {}, parameterType = 'scheme') {
  return matchParameterRows(snapshot).map(row => String(row?.[parameterType] || '').trim())
}

function formatMatchParameters(snapshot = {}, parameterType = 'scheme') {
  const rows = matchParameterRows(snapshot)
  if (!rows.length) return ''
  return rows
    .map((row, index) => String(row?.[parameterType] || '').trim() ? `${index + 1}. ${String(row[parameterType]).trim()}` : '')
    .filter(Boolean)
    .join('\n')
}

function importedMatchParameterItems(snapshot = {}) {
  const originalItems = splitParameterItems(snapshot.import_original_parameter || '')
  if (originalItems.length) return originalItems
  for (const parameter of importMatchParameterTypes) {
    const items = matchParameterValues(snapshot, parameter.key).flatMap(value => splitParameterItems(value))
    if (items.length) return items
  }
  return []
}

function normalizedMatchValue(value, type = 'text', parameterType = '') {
  if (type === 'parameter') return JSON.stringify(matchParameterValues(value || {}, parameterType))
  if (type === 'image') {
    return String(value || '')
      .replace(/([?&])width=\d+(&?)/, (_match, prefix, suffix) => suffix ? prefix : '')
      .replace(/[?&]$/, '')
      .trim()
  }
  return String(value ?? '').trim()
}

function buildImportMatchComparisonFields(row, source, archiveSnapshot) {
  const currentSnapshot = row?.snapshot_json || {}
  const currentImage = firstImageValue(currentSnapshot.image_urls || currentSnapshot.image_url) || ''
  const archiveImage = firstImageValue(archiveSnapshot.image_urls || archiveSnapshot.image_url) || ''
  const definitions = [
    { key: 'name', label: '产品名称', current: currentSnapshot.name || row?.product_name || '', archive: archiveSnapshot.name || source?.name || '', type: 'text' },
    { key: 'model', label: '型号', current: currentSnapshot.model || '', archive: archiveSnapshot.model || source?.model || '', type: 'text' },
    { key: 'brand', label: '品牌', current: currentSnapshot.brand || '', archive: archiveSnapshot.brand || source?.brand || '', type: 'text' },
    { key: 'unit', label: '单位', current: currentSnapshot.unit || '', archive: archiveSnapshot.unit || source?.unit || '', type: 'text' },
    { key: 'image', label: '图片', current: currentImage, archive: archiveImage, type: 'image' },
  ]
  const hasParameterContent = [...matchParameterRows(currentSnapshot), ...matchParameterRows(archiveSnapshot)]
    .some(row => importMatchParameterTypes.some(parameter => String(row?.[parameter.key] || '').trim()))
  const parameterDefinitions = hasParameterContent
    ? importMatchParameterTypes.map(parameter => ({
        key: `parameter_${parameter.key}`,
        label: '参数',
        current: currentSnapshot,
        archive: archiveSnapshot,
        type: 'parameter',
        parameterType: parameter.key,
      }))
    : []
  return [
    ...definitions.filter(field => normalizedMatchValue(field.current, field.type) !== normalizedMatchValue(field.archive, field.type)),
    ...parameterDefinitions,
  ]
    .map(field => ({
      ...field,
      matches: normalizedMatchValue(field.current, field.type, field.parameterType) === normalizedMatchValue(field.archive, field.type, field.parameterType),
      currentDisplay: field.type === 'parameter'
        ? formatMatchParameters(field.current, field.parameterType)
        : field.type === 'image' ? '' : String(field.current ?? '').trim(),
      archiveDisplay: field.type === 'parameter'
        ? formatMatchParameters(field.archive, field.parameterType)
        : field.type === 'image' ? '' : String(field.archive ?? '').trim(),
      currentPreview: field.type === 'image' ? currentImage : '',
      archivePreview: field.type === 'image' ? archiveImage : '',
    }))
}

function resetImportMatchComparison() {
  importMatchComparisonContext.value = null
  importMatchActiveParameterType.value = 'scheme'
  importMatchParameterSelectedItems.value = []
  for (const key of Object.keys(importMatchComparisonChoices)) delete importMatchComparisonChoices[key]
  importMatchComparisonInitialSnapshot.value = ''
}

function importMatchComparisonSnapshot() {
  return stableSnapshot({
    choices: importMatchComparisonChoices,
    parameterItems: importMatchParameterSelectedItems.value,
  })
}

function hasUnsavedImportMatchComparison() {
  return importMatchComparisonSnapshot() !== importMatchComparisonInitialSnapshot.value
}

async function requestCloseImportMatchComparison() {
  if (importMatchComparisonPreparing.value) return
  if (hasUnsavedImportMatchComparison() && !(await confirmDiscardChanges({
    message: '当前字段和参数选择尚未确认，退出后将不会保留。',
  }))) return
  importMatchComparisonVisible.value = false
}

async function beforeCloseImportMatchComparison(done) {
  if (importMatchComparisonPreparing.value) return
  if (hasUnsavedImportMatchComparison() && !(await confirmDiscardChanges({
    message: '当前字段和参数选择尚未确认，退出后将不会保留。',
  }))) return
  done()
}

function setAllImportMatchChoices(value) {
  for (const field of importMatchStandardFields.value) importMatchComparisonChoices[field.key] = value
  if (!importMatchParameterFields.value.length) return
  setImportMatchParameterSelection(
    value === 'current'
      ? importMatchParameterExcelItems.value
      : importMatchParameterArchiveItems.value,
  )
}

async function prepareImportMatchComparison(row, product, { snapshot = null, unitPrice = null, quantity = null } = {}) {
  if (!row || !product || importMatchComparisonPreparing.value) return
  importMatchComparisonPreparing.value = true
  try {
    let detail = null
    try {
      const response = await api.get(`/products/${product.id}`)
      detail = response.data || response
    } catch {
      // The picker summary still has enough data for a safe comparison when
      // a removed or stale catalogue item can no longer load its detail.
    }
    const source = {
      ...(product || {}),
      ...(detail || {}),
      ...(unitPrice === null || unitPrice === undefined ? {} : { guide_price: unitPrice }),
    }
    const archiveSnapshot = clearImportSnapshotMetadata({
      ...buildMatchedMallSnapshot(row, source),
      ...(snapshot || {}),
      archive_parameters: source.archive_parameters || source.archiveParameters || snapshot?.archive_parameters || [],
    })
    const currentSnapshot = row.snapshot_json || {}
    const excelParameterItems = importedMatchParameterItems(currentSnapshot)
    const fields = buildImportMatchComparisonFields(row, source, archiveSnapshot)
    for (const key of Object.keys(importMatchComparisonChoices)) delete importMatchComparisonChoices[key]
    for (const field of fields) {
      if (field.type !== 'parameter' && field.matches) importMatchComparisonChoices[field.key] = 'archive'
    }
    const defaultParameter = importMatchParameterTypes.find(parameter => (
      matchParameterValues(archiveSnapshot, parameter.key).some(value => splitParameterItems(value).length)
    )) || importMatchParameterTypes[0]
    importMatchActiveParameterType.value = defaultParameter.key
    setImportMatchParameterSelection(excelParameterItems)
    importMatchComparisonContext.value = {
      row,
      previousRow: cloneDraftValue(row),
      source,
      archiveSnapshot,
      optionSnapshot: snapshot ? cloneDraftValue(snapshot) : null,
      unitPrice,
      quantity,
      fields,
      excelParameterItems,
      excelParameter: excelParameterItems.join('\n'),
      currentName: row.snapshot_json?.name || row.product_name || '',
      archiveName: archiveSnapshot.name || source.name || '',
    }
    importMatchComparisonInitialSnapshot.value = importMatchComparisonSnapshot()
    importMatchComparisonVisible.value = true
  } catch {
    ElMessage.error('产品字段对比准备失败，请重新选择产品')
  } finally {
    importMatchComparisonPreparing.value = false
  }
}

function applyImportMatchRetainedFields(row, context, retainedFields) {
  const previous = context.previousRow || {}
  const previousSnapshot = previous.snapshot_json || {}
  const nextSnapshot = clearImportSnapshotMetadata({ ...(row.snapshot_json || {}) })

  for (const field of retainedFields) copySnapshotFieldGroup(nextSnapshot, previousSnapshot, field)
  if (retainedFields.includes('name')) row.product_name = previous.product_name || previousSnapshot.name || '--'
  if (context.fields.some(field => field.type === 'parameter')) {
    nextSnapshot.import_parameter_resolution = {
      version: 2,
      source: 'item_selection',
      selected_items: [...importMatchParameterSelectedItems.value],
      compared_parameter_type: importMatchActiveParameterType.value,
      excel_parameter: context.excelParameter || '',
    }
  }
  delete nextSnapshot.manual_product_ownership
  if (['自有', '外购'].includes(String(nextSnapshot.product_attribute || '').trim())) delete nextSnapshot.product_attribute
  nextSnapshot.manual_match_resolution = {
    version: 1,
    product_id: Number(context.source.id) || context.source.id,
    retained_fields: [...retainedFields],
  }
  row.snapshot_json = nextSnapshot

  const explicitBid = numericValue(nextSnapshot.pricing_overrides?.proposed_bid_unit_price)
  if (!isProductBusiness.value && explicitBid !== null && explicitBid > 0) {
    row.dealer_margin_rate = roundPricingRate((explicitBid - (Number(row.actual_factory_unit_price) || 0)) / explicitBid * 100)
  }
  row.final_bid_total_input = roundMoney(itemQuoteValue(row, 'bid'))
  markDirtyItem(row)
}

function confirmImportMatchComparison() {
  const context = importMatchComparisonContext.value
  if (!context || !canConfirmImportMatchComparison.value) return
  const row = context.row
  const retainedFields = context.fields
    .filter(field => importMatchComparisonChoices[field.key] === 'current')
    .map(field => field.key)
  const components = optionBundleComponents(context.archiveSnapshot)
  const optionCandidates = context.archiveSnapshot?.option_candidate_products
  if (components.length || (Array.isArray(optionCandidates) && optionCandidates.length)) {
    applyOptionBundleToParent(
      row,
      context.source,
      row.quantity ?? context.quantity ?? 1,
      context.unitPrice ?? context.source.guide_price,
      context.archiveSnapshot,
    )
  } else {
    applyMatchedProductToRow(row, context.source, context.archiveSnapshot)
  }
  applyImportMatchRetainedFields(row, context, retainedFields)
  replacementItemId.value = null
  importMatchComparisonInitialSnapshot.value = importMatchComparisonSnapshot()
  importMatchComparisonVisible.value = false
  pickerProductDetailVisible.value = false
  productPickerVisible.value = false
  ElMessage.success(importMatchParameterFields.value.length
    ? '匹配已完成，已保存字段和参数选择'
    : retainedFields.length ? '匹配已完成，已保留选择的 Excel 原值' : '匹配已完成，已使用产品档案数据')
}

function buildMatchedMallSnapshot(row, product) {
  const previous = row?.snapshot_json || {}
  const snapshot = preserveImportedSnapshotFields(previous, {
    ...(product || {}),
    name: product?.name || product?.short_name || previous.name || row?.product_name || '',
    full_name: product?.full_name ?? previous.full_name ?? '',
    model: product?.model ?? previous.model ?? '',
    brand: product?.brand ?? previous.brand ?? '',
    unit: product?.unit || previous.unit || '台',
    guide_price: product?.guide_price ?? product?.dealer_price ?? null,
    a1_price: product?.a1_price ?? product?.cost_price ?? null,
    salesperson_price: product?.salesperson_price ?? product?.a1_price ?? product?.cost_price ?? null,
    dealer_price: product?.dealer_price ?? product?.guide_price ?? null,
    image_url: firstImageValue(product?.image_urls || product?.image_url) || '',
  })
  delete snapshot.temp_product_id
  delete snapshot.converted_product_id
  delete snapshot.converted_product_archive_id
  return clearImportSnapshotMetadata(snapshot)
}

function buildMatchedTempSnapshot(row, product) {
  const previous = row?.snapshot_json || {}
  const previousGuidePrice = previous.import_source === 'excel' && previous.import_unmatched
    ? null
    : previous.guide_price
  const snapshot = preserveImportedSnapshotFields(previous, {
    name: product?.name || previous.name || row?.product_name || '',
    full_name: product?.full_name || '',
    kingdee_code: product?.kingdee_code || '',
    ...tempProductSnapshotCompatFields(product, previous),
    packaging_method: product?.packaging_method || '',
    configuration_info: product?.configuration_info || '',
    sku: product?.sku || '',
    model: product?.model || '',
    brand: product?.brand || '',
    category: product?.category || '',
    category_path: Array.isArray(product?.category_path) ? [...product.category_path] : [],
    category_order_path: Array.isArray(product?.category_order_path) ? [...product.category_order_path] : [],
    primary_category_name: product?.primary_category_name || '',
    target_category_id: product?.target_category_id || null,
    target_mall_catalog_id: product?.target_mall_catalog_id || null,
    unit: product?.unit || '台',
    guide_price: product?.guide_price ?? previousGuidePrice ?? null,
    cost_price: product?.cost_price ?? previous.cost_price ?? null,
    tags: product?.tags || '',
    usage_guide: product?.usage_guide || '',
    description: product?.description || '',
    specs: product?.specs || '',
    archive_parameters: Array.isArray(product?.archive_parameters) ? product.archive_parameters : [],
    attrs: product?.attrs || [],
    customization_config: product?.customization_config || null,
    image_url: firstImageValue(product?.image_urls || product?.image_url) || '',
    temp_product_id: product?.id,
  })
  delete snapshot.converted_product_id
  delete snapshot.converted_product_archive_id
  return clearImportSnapshotMetadata(snapshot)
}

function applyMatchedProductToRow(row, source, snapshot, { temporary = false } = {}) {
  if (!row || !source) return false
  const previous = row.snapshot_json || {}
  const temporaryPrices = temporary ? resolveTemporaryMatchPrices(row, source, snapshot) : null
  const guidePrice = temporaryPrices?.guidePrice ?? numericValue(source.guide_price)
    ?? numericValue(source.dealer_price)
    ?? numericValue(snapshot.guide_price)
    ?? (temporary ? null : 0)
  const a1Price = temporaryPrices?.a1Price ?? numericValue(source.a1_price)
    ?? numericValue(source.cost_price)
    ?? numericValue(snapshot.a1_price)
    ?? (temporary ? null : 0)
  const actualPrice = temporary
    ? temporaryPrices.actualPrice
    : numericValue(source.salesperson_price) ?? numericValue(snapshot.salesperson_price) ?? a1Price
  const dealerPrice = temporary
    ? temporaryPrices.dealerPrice
    : numericValue(source.dealer_price) ?? guidePrice
  const costPrice = temporary
    ? temporaryPrices.costPrice
    : numericValue(source.cost_price) ?? a1Price
  const previousBidOverride = numericValue(previous.pricing_overrides?.proposed_bid_unit_price)
  const previousBudgetOverride = numericValue(previous.pricing_overrides?.proposed_budget_unit_price)
  const previousBid = previousBidOverride ?? numericValue(row.bid_unit_price)
  let dealerMargin = numericValue(row.dealer_margin_rate)
  if (dealerMargin === null && previousBid !== null && previousBid > 0) {
    dealerMargin = actualPrice > 0 ? ((previousBid - actualPrice) / previousBid) * 100 : 0
  }
  dealerMargin = Math.min(Math.max(dealerMargin ?? 0, 0), 99.99)
  const bidPrice = previousBid ?? (actualPrice === null
    ? null
    : (dealerMargin < 100 ? actualPrice / (1 - dealerMargin / 100) : actualPrice))
  let budgetMargin = numericValue(row.budget_audit_margin_rate)
  if (budgetMargin === null && previousBudgetOverride !== null && previousBudgetOverride > 0) {
    budgetMargin = bidPrice > 0 ? ((previousBudgetOverride - bidPrice) / previousBudgetOverride) * 100 : 0
  }
  budgetMargin = Math.min(Math.max(budgetMargin ?? 0, 0), 99.99)
  const budgetPrice = previousBudgetOverride ?? (bidPrice === null
    ? null
    : (budgetMargin < 100 ? bidPrice / (1 - budgetMargin / 100) : bidPrice))

  row.product_id = temporary ? null : Number(source.id) || source.id
  row.product_name = snapshot.name || row.product_name || '--'
  row.unit_price = guidePrice === null ? null : roundMoney(guidePrice)
  row.discount = 1
  row.cost_price = costPrice === null ? null : roundMoney(costPrice)
  row.a1_unit_price = a1Price === null ? null : roundMoney(a1Price)
  if (canViewAdminPrices.value) {
    row.a0_unit_price = temporary ? null : numericValue(source.a0_price ?? snapshot.a0_price)
    row.bom_unit_price = temporary ? null : numericValue(source.bom_price ?? snapshot.bom_price)
  }
  row.dealer_unit_price = dealerPrice === null ? null : roundMoney(dealerPrice)
  row.actual_factory_unit_price = actualPrice === null ? null : roundMoney(actualPrice)
  row.dealer_margin_rate = roundPricingRate(dealerMargin)
  row.bid_unit_price = bidPrice === null ? null : roundMoney(bidPrice)
  row.budget_audit_margin_rate = roundPricingRate(budgetMargin)
  row.final_bid_total_input = roundMoney(itemQuoteValue(row, 'bid'))
  row.subtotal = roundMoney((Number(row.unit_price) || 0) * (Number(row.quantity) || 0) * (Number(row.discount) || 1))

  const nextOverrides = {}
  if (previousBidOverride !== null) nextOverrides.proposed_bid_unit_price = roundMoney(previousBidOverride)
  if (previousBudgetOverride !== null) nextOverrides.proposed_budget_unit_price = roundMoney(previousBudgetOverride)
  const nextSnapshot = { ...snapshot }
  const temporaryImportMetadata = temporary
    ? matchedTemporaryImportMetadata(row, source, temporaryPrices.preservesImportedQuote)
    : null
  if (temporaryImportMetadata) Object.assign(nextSnapshot, temporaryImportMetadata)
  if (temporary && actualPrice !== null) nextSnapshot.salesperson_price = roundMoney(actualPrice)
  if (Object.keys(nextOverrides).length) nextSnapshot.pricing_overrides = nextOverrides
  else delete nextSnapshot.pricing_overrides
  row.snapshot_json = preserveSolutionItemOrder(nextSnapshot, previous)
  dirtyItems.value.add(row.id)
  return true
}

function replacementSnapshotValue(source, optionSnapshot, key) {
  if (optionSnapshot && Object.prototype.hasOwnProperty.call(optionSnapshot, key)) return optionSnapshot[key]
  if (source && Object.prototype.hasOwnProperty.call(source, key)) return source[key]
  return undefined
}

function buildManualReplacementSnapshot(row, source, optionSnapshot = null) {
  const snapshot = clearImportSnapshotMetadata({
    ...buildMatchedMallSnapshot(row, source),
    ...(optionSnapshot || {}),
  })
  for (const key of ['quote_customization', 'option_selection', 'option_summary', 'product_attribute']) {
    const value = replacementSnapshotValue(source, optionSnapshot, key)
    if (value === undefined) delete snapshot[key]
    else snapshot[key] = cloneDraftValue(value)
  }
  const classroomCategory = row?.snapshot_json?.classroom_category
  if (classroomCategory) snapshot.classroom_category = cloneDraftValue(classroomCategory)
  return preserveSolutionItemOrder(snapshot, row?.snapshot_json)
}

function replaceSolutionItemWithMall(row, product, { snapshot: optionSnapshot = null, unitPrice = null } = {}) {
  const source = { ...(product || {}) }
  delete source._solution_picker_key
  delete source._solution_picker_source_id
  delete source._solution_option_config
  if (unitPrice !== null && unitPrice !== undefined) source.guide_price = unitPrice
  const nextSnapshot = buildManualReplacementSnapshot(row, source, optionSnapshot)
  removeOptionBundleComponents(row, row.snapshot_json?.option_candidate_products)
  row.snapshot_json = nextSnapshot.classroom_category
    ? { classroom_category: cloneDraftValue(nextSnapshot.classroom_category) }
    : {}
  applyOptionBundleToParent(
    row,
    source,
    normalizeSolutionQuantity(row.quantity),
    unitPrice ?? source.guide_price ?? source.dealer_price ?? 0,
    nextSnapshot,
  )
  return true
}

function replaceSolutionItemWithTemp(row, product, { manual = false } = {}) {
  if (!manual) {
    return applyMatchedProductToRow(row, product, buildMatchedTempSnapshot(row, product), { temporary: true })
  }
  const nextSnapshot = preserveSolutionItemOrder(buildMatchedTempSnapshot(row, product), row.snapshot_json)
  const classroomCategory = row?.snapshot_json?.classroom_category
  removeOptionBundleComponents(row, row.snapshot_json?.option_candidate_products)
  for (const key of ['quote_customization', 'option_selection', 'option_summary', 'product_attribute']) {
    if (!Object.prototype.hasOwnProperty.call(product || {}, key)) delete nextSnapshot[key]
  }
  if (classroomCategory) nextSnapshot.classroom_category = cloneDraftValue(classroomCategory)
  row.snapshot_json = classroomCategory
    ? { classroom_category: cloneDraftValue(classroomCategory) }
    : {}
  const replaced = applyMatchedProductToRow(row, product, nextSnapshot, { temporary: true })
  const replacementQuote = numericValue(product?.dealer_price)
    ?? numericValue(product?.guide_price)
    ?? numericValue(row.actual_factory_unit_price)
    ?? 0
  row.bid_unit_price = roundMoney(replacementQuote)
  row.dealer_margin_rate = replacementQuote > 0
    ? roundPricingRate((replacementQuote - (Number(row.actual_factory_unit_price) || 0)) / replacementQuote * 100)
    : 0
  row.budget_audit_margin_rate = 0
  row.final_bid_total_input = roundMoney(itemQuoteValue(row, 'bid'))
  markDirtyItem(row)
  return replaced
}

function finishManualProductReplacement() {
  replacementItemId.value = null
  replacementIntent.value = ''
  pickerProductDetailVisible.value = false
  productPickerVisible.value = false
  scheduleWorkingDraftSave()
  ElMessage.success('产品已替换，保存方案后生效')
}

function setPickerSelection(source, rows) {
  pickerSelections[source] = Array.isArray(rows) ? rows : []
}

function resetPickerSelections() {
  for (const source of Object.keys(pickerSelections)) pickerSelections[source] = []
}

async function confirmAllPickerSelections() {
  if (guardHistoryCreate() || !totalPickerSelectionCount.value) return
  if (isReplacingImportedItem.value) {
    if (totalPickerSelectionCount.value !== 1) {
      ElMessage.warning('替换产品时只能选择一项商城商品或临时产品')
      return
    }
    const row = replacementItem.value
    const selectedMall = pickerSelections.mall[0]
    const selectedTemp = pickerSelections.temp[0]
    if (!row || (!selectedMall && !selectedTemp)) {
      ElMessage.warning('请选择一个商城商品或临时产品')
      return
    }
    if (isManualProductReplacement.value) {
      if (selectedMall) {
        const optionConfig = selectedMall._solution_option_config || {}
        replaceSolutionItemWithMall(row, selectedMall, {
          snapshot: optionConfig.snapshot || null,
          unitPrice: optionConfig.unitPrice ?? null,
        })
      } else {
        replaceSolutionItemWithTemp(row, selectedTemp, { manual: true })
      }
      finishManualProductReplacement()
      return
    }
    if (selectedMall) {
      await prepareImportMatchComparison(row, selectedMall)
      return
    }
    replaceSolutionItemWithTemp(row, selectedTemp)
    replacementItemId.value = null
    productPickerVisible.value = false
    ElMessage.success('待匹配产品已替换，保存方案后生效')
    return
  }
  const count = totalPickerSelectionCount.value
  confirmMallProducts(pickerSelections.mall, false)
  confirmFavoriteItems(pickerSelections.cart, false)
  await confirmTempProducts(false)
  confirmExistingProducts(pickerSelections.existing, false)
  finishBatchSelection(count)
}

function confirmMallProducts(products, finish = true) {
  if (guardHistoryCreate()) return
  for (const product of products) {
    const optionConfig = product?._solution_option_config
    const cleanProduct = { ...(product || {}) }
    delete cleanProduct._solution_picker_key
    delete cleanProduct._solution_picker_source_id
    delete cleanProduct._solution_option_config
    const snapshot = {
      ...cleanProduct,
      ...(optionConfig?.snapshot || {}),
    }
    if (product.quote_customization?.enabled) {
      snapshot.quote_customization = { ...product.quote_customization }
    }
    const components = optionConfig ? optionBundleComponents(optionConfig.snapshot) : []
    const componentTotal = optionBundleUnitTotal(components)
    const quantity = Number(optionConfig?.quantity) > 0 ? Number(optionConfig.quantity) : 1
    const configuredUnitPrice = optionConfig?.unitPrice ?? product.guide_price
    const solutionPriceOverride = product.solution_price_override
    const displayComponentTotal = components.reduce((total, component) => (
      total + (Number(component.display_price ?? component.unit_price ?? component.guide_price ?? 0) || 0)
        * (Number(component.quantity) || 1)
    ), 0)
    const nonComponentOptionDelta = Math.max(
      (Number(optionConfig?.snapshot?.option_display_price_delta
        ?? optionConfig?.snapshot?.option_price_delta) || 0) - displayComponentTotal,
      0,
    )
    const overridePrice = solutionPriceOverride
      ? (Number(solutionPriceOverride.price) || 0) + nonComponentOptionDelta
      : null
    const salespersonPrice = solutionPriceOverride?.field === 'actual_factory_unit_price'
      ? overridePrice
      : product.salesperson_price ?? product.a1_price ?? product.cost_price ?? product.guide_price
    const dealerPrice = solutionPriceOverride?.field === 'dealer_unit_price'
      ? overridePrice
      : product.dealer_price ?? product.guide_price ?? Math.max((Number(configuredUnitPrice) || 0) - componentTotal, 0)
    const parentSnapshot = {
      ...snapshot,
      ...(solutionPriceOverride ? { mall_solution_price_source: { ...solutionPriceOverride } } : {}),
      option_parent: components.length > 0,
      option_bundle_key: undefined,
    }
    if (!components.length) delete parentSnapshot.option_bundle_key
    const parent = addItemLocal({
      productId: product.id,
      quantity,
      unitPrice: components.length
        ? Math.max((Number(configuredUnitPrice) || 0) - componentTotal, 0)
        : configuredUnitPrice,
      discount: 1,
      costPrice: product.cost_price ?? product.a1_price ?? product.guide_price,
      a1Price: product.a1_price ?? product.cost_price ?? product.guide_price,
      salespersonPrice,
      dealerPrice,
      classroom: addingClassroom.value,
      classroomCategory: addingClassroomCategory.value,
      snapshot: parentSnapshot,
    })
    if (components.length) parent.snapshot_json.option_bundle_key = optionBundleKey(parent)
    addOptionBundleComponents(parent, components, quantity)
  }
  if (finish) finishBatchSelection(products.length)
}

function confirmExistingProducts(rows, finish = true) {
  if (guardHistoryCreate()) return
  for (const row of rows) {
    addItemLocal({
      productId: row.snapshot_json?.custom_option_product ? null : row.product_id,
      quantity: row.quantity,
      unitPrice: row.unit_price,
      discount: row.discount,
      costPrice: row.cost_price,
      a1Price: row.a1_unit_price ?? row.cost_price,
      a0Price: row.a0_unit_price,
      bomPrice: row.bom_unit_price,
      salespersonPrice: row.actual_factory_unit_price ?? row.snapshot_json?.salesperson_price ?? row.a1_unit_price ?? row.cost_price,
      dealerPrice: row.dealer_unit_price ?? row.unit_price,
      remark: row.remark,
      classroom: addingClassroom.value,
      classroomCategory: addingClassroomCategory.value,
      snapshot: {
        ...row.snapshot_json,
        _scheme_price_source: { lineage_key: row.lineage_key || row.id },
      },
    })
  }
  if (finish) finishBatchSelection(rows.length)
}

function confirmFavoriteItems(rows, finish = true) {
  if (guardHistoryCreate()) return
  for (const row of rows) {
    const solutionPriceOverride = row.solution_price_override
    const optionPriceDelta = Number(
      row.snapshot_json?.option_display_price_delta
        ?? row.snapshot_json?.option_price_delta,
    ) || 0
    const overridePrice = solutionPriceOverride
      ? (Number(solutionPriceOverride.price) || 0) + optionPriceDelta
      : null
    addItemLocal({
      productId: row.snapshot_json?.custom_option_product ? null : row.product_id,
      quantity: row.quantity,
      unitPrice: row.unit_price,
      discount: 1,
      costPrice: row.snapshot_json?.cost_price,
      a1Price: row.snapshot_json?.a1_price ?? row.snapshot_json?.cost_price,
      salespersonPrice: solutionPriceOverride?.field === 'actual_factory_unit_price'
        ? overridePrice
        : row.snapshot_json?.salesperson_price ?? row.snapshot_json?.a1_price ?? row.snapshot_json?.cost_price,
      dealerPrice: solutionPriceOverride?.field === 'dealer_unit_price'
        ? overridePrice
        : row.snapshot_json?.dealer_price ?? row.unit_price,
      classroom: addingClassroom.value,
      classroomCategory: addingClassroomCategory.value,
      snapshot: {
        ...(row.snapshot_json || {}),
        ...(solutionPriceOverride ? { mall_solution_price_source: { ...solutionPriceOverride, price: overridePrice } } : {}),
      },
    })
  }
  if (finish) finishBatchSelection(rows.length)
}

function finishBatchSelection(count) {
  productPickerVisible.value = false
  ElMessage.success(`已添加 ${count} 项商品，保存方案后生效`)
}

// ========== Temp Products ==========
async function loadTempProducts(keyword) {
  tempSearchLoading.value = true
  try {
    const params = { scope: authStore.hasPermission('product.admin') ? 'all' : 'mine' }
    if (keyword) params.keyword = keyword
    const res = await api.get('/temp-products', { params })
    tempSearchResults.value = res.data || []
    if (!selectedTempProduct.value || !tempSearchResults.value.some(p => p.id === selectedTempProduct.value?.id)) {
      selectedTempProduct.value = tempSearchResults.value[0] || null
    }
  } finally { tempSearchLoading.value = false }
}

function tempConversionStatusText(product) {
  if (product?.converted) return '已转正式商品'
  if (product?.conversion_status === 'pending') return '待商品审批'
  if (product?.conversion_status === 'rejected') return '审批已驳回'
  return '临时商品'
}

function tempConversionTagType(product) {
  if (product?.converted) return 'success'
  if (product?.conversion_status === 'rejected') return 'danger'
  return 'warning'
}

function searchTempProducts() {
  return loadTempProducts(tempSearch.value)
}

async function selectFirstTempProduct() {
  await searchTempProducts()
  const first = tempSearchResults.value[0]
  if (first && !selectedTempProductIds.value.includes(first.id)) toggleTempProduct(first)
}

function toggleTempProduct(row) {
  if (isManualProductReplacement.value) {
    const currentRow = replacementItem.value
    if (!currentRow) return
    replaceSolutionItemWithTemp(currentRow, row, { manual: true })
    finishManualProductReplacement()
    return
  }
  const selected = new Set(selectedTempProductIds.value)
  if (selected.has(row.id)) selected.delete(row.id)
  else selected.add(row.id)
  selectedTempProductIds.value = [...selected]
  const next = new Map(pickerSelections.temp.map(product => [product.id, product]))
  if (next.has(row.id)) next.delete(row.id)
  else next.set(row.id, row)
  setPickerSelection('temp', [...next.values()])
}

async function confirmTempProducts(finish = true) {
  if (guardHistoryCreate()) return
  for (const row of pickerSelections.temp) {
    await addOrMergeItemLocal(
      row.id, row.name, 1, row.guide_price || 0, 1,
      addingClassroom.value, row, addingClassroomCategory.value,
    )
  }
  if (finish) {
    finishBatchSelection(pickerSelections.temp.length)
    selectedTempProductIds.value = []
  }
}

async function handleEmbeddedTempSaved(product) {
  if (guardHistoryCreate()) return
  if (isReplacingImportedItem.value && !editingTempProductId.value) {
    const row = replacementItem.value
    if (row && product) {
      replaceSolutionItemWithTemp(row, product, { manual: isManualProductReplacement.value })
      const wasManualReplacement = isManualProductReplacement.value
      replacementItemId.value = null
      replacementIntent.value = ''
      tempCreateVisible.value = false
      productPickerVisible.value = false
      ElMessage.success(wasManualReplacement ? '产品已替换，保存方案后生效' : '待匹配产品已替换为临时产品，保存方案后生效')
      await loadTempProducts(tempSearch.value)
    }
    return
  }
  if (editingTempProductId.value) {
    const priceSynced = syncTempProductIntoItems(product)
    ElMessage.success('临时产品已更新')
    closeTempEditor()
    await loadTempProducts(tempSearch.value)
    if (priceSynced) scheduleWorkingDraftSave()
    return
  }
  await addOrMergeItemLocal(
    product.id, product.name, 1, product.guide_price || 0, 1,
    addingClassroom.value, product, addingClassroomCategory.value,
  )
  ElMessage.success(`临时产品已录入并加入${isProductBusiness.value ? '产品清单' : '当前教室'}`)
  closeTempEditor()
  await loadTempProducts(tempSearch.value)
}

async function addOrMergeItemLocal(
  productId,
  productName,
  qty,
  unitPrice,
  discount,
  classroom,
  tempProduct = null,
  classroomCategory = undefined,
) {
  if (guardHistoryCreate()) return
  const snapshot = {
    name: productName,
    full_name: tempProduct?.full_name || '',
    kingdee_code: tempProduct?.kingdee_code || '',
    ...tempProductSnapshotCompatFields(tempProduct),
    packaging_method: tempProduct?.packaging_method || '',
    configuration_info: tempProduct?.configuration_info || '',
    sku: tempProduct?.sku || '',
    model: tempProduct?.model || '',
    brand: tempProduct?.brand || '',
    category: tempProduct?.category || '',
    category_path: Array.isArray(tempProduct?.category_path) ? [...tempProduct.category_path] : [],
    primary_category_name: tempProduct?.primary_category_name || '',
    target_category_id: tempProduct?.target_category_id || null,
    target_mall_catalog_id: tempProduct?.target_mall_catalog_id || null,
    unit: tempProduct?.unit || '台',
    guide_price: unitPrice,
    cost_price: tempProduct?.cost_price || 0,
    salesperson_price: tempProduct?.salesperson_price ?? tempProduct?.a1_price ?? tempProduct?.cost_price ?? unitPrice,
    tags: tempProduct?.tags || '',
    usage_guide: tempProduct?.usage_guide || '',
    description: tempProduct?.description || '',
    specs: tempProduct?.specs || '',
    archive_parameters: Array.isArray(tempProduct?.archive_parameters) ? tempProduct.archive_parameters : [],
    attrs: tempProduct?.attrs || '',
    customization_config: tempProduct?.customization_config || null,
    image_url: firstImageValue(tempProduct?.image_urls || tempProduct?.image_url) || '',
    temp_product_id: productId,
  }
  addItemLocal({
    productId: null,
    quantity: qty,
    unitPrice,
    discount,
    costPrice: tempProduct?.cost_price || 0,
    a1Price: tempProduct?.a1_price ?? tempProduct?.cost_price ?? unitPrice,
    salespersonPrice: tempProduct?.salesperson_price ?? tempProduct?.a1_price ?? tempProduct?.cost_price ?? unitPrice,
    dealerPrice: tempProduct?.dealer_price ?? unitPrice,
    classroom,
    classroomCategory,
    snapshot,
  })
}

function selectionIdentity(productId, snapshot = {}) {
  const base = productId
    ? `product:${productId}`
    : snapshot.temp_product_id
      ? `temp:${snapshot.temp_product_id}`
      : `snapshot:${snapshot.name || ''}:${snapshot.sku || ''}:${snapshot.model || ''}`
  const customization = snapshot.quote_customization || snapshot.customization
  const optionIdentity = snapshot.option_component
    ? `${snapshot.option_bundle_key || ''}:${snapshot.option_component_key || snapshot.name || ''}`
    : (Array.isArray(snapshot.option_selection)
      ? JSON.stringify(snapshot.option_selection.map(group => ({ key: group?.key, selected: group?.selected, products: group?.products })))
      : snapshot.option_bundle_key || '')
  const category = fallbackClassroomCategory({ snapshot_json: snapshot })
  const categoryIdentity = classroomCategoryKey(category.group_key, category.child_key)
  if (!customization?.enabled && !customization?.content && !customization?.points?.length) {
    return `${base}:category:${categoryIdentity}:options:${optionIdentity || 'standard'}`
  }
  const attachments = Array.isArray(customization.attachments)
    ? customization.attachments.map(file => `${file?.name || ''}:${file?.url || ''}`).sort()
    : []
  const points = Array.isArray(customization.points)
    ? customization.points.map(point => `${point?.key || ''}:${point?.note || ''}:${point?.image || ''}`).sort()
    : []
  return `${base}:category:${categoryIdentity}:options:${optionIdentity || 'standard'}:custom:${JSON.stringify({ content: customization.content || '', attachments, points })}`
}

function addItemLocal({
  productId = null,
  quantity = 1,
  unitPrice = 0,
  discount = 1,
  costPrice = 0,
  a1Price = costPrice,
  a0Price,
  bomPrice,
  salespersonPrice = a1Price,
  dealerPrice = unitPrice,
  remark = '',
  classroom,
  classroomCategory = undefined,
  snapshot = {},
  preserveManualOrder = false,
}) {
  const normalizedQuantity = normalizeSolutionQuantity(quantity)
  const baseSnapshot = snapshot?.temp_product_id
    ? { ...snapshot, ...tempProductSnapshotCompatFields(snapshot) }
    : { ...snapshot }
  // A newly picked product gets this classroom's next rank, never a rank
  // copied from another solution. Whole-classroom copies keep their ranks.
  if (!preserveManualOrder) delete baseSnapshot[SOLUTION_MANUAL_ORDER]
  const resolvedClassroomCategory = isProductBusiness.value
    ? null
    : (classroomCategory === undefined
        ? itemClassroomCategory({ snapshot_json: baseSnapshot })
        : classroomCategory)
  const itemSnapshot = resolvedClassroomCategory
    ? { ...baseSnapshot, classroom_category: cloneDraftValue(resolvedClassroomCategory) }
    : baseSnapshot
  const identity = selectionIdentity(productId, itemSnapshot)
  const roomItems = getRoomItems(classroom)
  const same = roomItems.find(row =>
    selectionIdentity(row.product_id, row.snapshot_json || {}) === identity &&
    Math.abs((Number(row.unit_price) || 0) - (Number(unitPrice) || 0)) < 0.01 &&
    Math.abs((Number(row.discount) || 1) - (Number(discount) || 1)) < 0.001 &&
    (row.remark || '') === (remark || '') &&
    (!canViewAdminPrices.value || (
      (a0Price === undefined || numericValue(row.a0_unit_price) === numericValue(a0Price)) &&
      (bomPrice === undefined || numericValue(row.bom_unit_price) === numericValue(bomPrice))
    ))
  )
  if (same) {
    same.quantity += normalizedQuantity
    if (itemSnapshot?.temp_product_id) {
      same.snapshot_json = {
        ...(same.snapshot_json || {}),
        ...tempProductSnapshotCompatFields(itemSnapshot, same.snapshot_json || {}),
      }
    }
    same.subtotal = (Number(same.unit_price) || 0) * same.quantity * (Number(same.discount) || 1)
    if (canEditA1.value) same.a1_unit_price = numericValue(a1Price)
    same.dealer_unit_price = Number(dealerPrice) || 0
    same.final_bid_total_input = roundMoney(itemQuoteValue(same, 'bid'))
    if (!pendingAddedItems.value.has(same.id)) dirtyItems.value.add(same.id)
    markDirty('items')
    scheduleWorkingDraftSave()
    return same
  }

  const localId = `pending-item-${Date.now()}-${Math.random().toString(36).slice(2, 9)}`
  const nextRank = nextSolutionManualOrder(roomItems)
  if (nextRank !== null && solutionManualOrder({ snapshot_json: itemSnapshot }) === null) itemSnapshot[SOLUTION_MANUAL_ORDER] = nextRank
  const item = {
    id: localId,
    solution_id: sol.value.id,
    product_id: productId,
    product_name: itemSnapshot.name || '--',
    quantity: normalizedQuantity,
    unit_price: Number(unitPrice) || 0,
    discount: discount,
    cost_price: numericValue(costPrice),
    a1_unit_price: numericValue(a1Price),
    ...(canViewAdminPrices.value ? {
      a0_unit_price: numericValue(a0Price ?? itemSnapshot.a0_price),
      bom_unit_price: numericValue(bomPrice ?? itemSnapshot.bom_price),
    } : {}),
    dealer_unit_price: Number(dealerPrice) || 0,
    actual_factory_unit_price: numericValue(salespersonPrice)
      ?? numericValue(a1Price)
      ?? numericValue(dealerPrice)
      ?? 0,
    dealer_margin_rate: 0,
    budget_audit_margin_rate: 0,
    bid_unit_price: Number(dealerPrice) || 0,
    bid_adjustment: 0,
    final_bid_total_input: roundMoney((Number(dealerPrice) || 0) * normalizedQuantity),
    subtotal: (Number(unitPrice) || 0) * normalizedQuantity * (Number(discount) || 1),
    remark: remark || '',
    classroom_type: classroom,
    snapshot_json: JSON.parse(JSON.stringify(itemSnapshot || {})),
  }
  items.value = [...items.value, item]
  pendingAddedItems.value.set(localId, item)
  markDirty('items')
  scheduleWorkingDraftSave()
  return item
}

async function handleDelete() {
  if (wordAttachmentBusy.value) return
  if (deletingSolution.value || saving.value || !ensureHistoryEditable()) return
  deletingSolution.value = true
  window.clearTimeout(workingDraftTimer)
  queuedWorkingDraftPayload = null
  try {
    if (workingDraftRequest) await workingDraftRequest.catch(() => {})
    await api.delete(`/solutions/${sol.value.id}`)
    dirtyItems.value.clear()
    dirtyMeta.value.clear()
    pendingAddedItems.value.clear()
    pendingDeletedItems.value.clear()
    pendingDeletedClassrooms.value.clear()
    draftReady.value = false
    deletingSolution.value = false
    ElMessage.success('方案已删除')
    await router.push(opportunityRoute({ tab: 'solutions' }))
  } catch {
    deletingSolution.value = false
    scheduleWorkingDraftSave()
  }
}

async function handleCopy() {
  if (guardHistoryCreate()) return
  const canContinue = ensureSavedBeforeAction('复制')
  if (!canContinue) return
  try {
    const res = await api.post(`/solutions/${sol.value.id}/copy`)
    ElMessage.success('方案已复制')
    router.push(solutionRoute(res.data.solution?.id || res.data.id))
  } catch {}
}

function ensureSavedBeforeAction(actionLabel) {
  if (!hasDirty.value) return true
  ElMessage.warning(`当前方案有未保存修改，请先点击“保存方案”再${actionLabel}`)
  return false
}

const canEditSolutionItemOrder = computed(() => (
  !isHistoryLocked.value && (isTemplateMode.value ? isTemplateEditable.value : authStore.hasPermission('solution.edit'))
))
const canSortSolutionItems = computed(() => (
  isDesktopPriceView.value && canEditSolutionItemOrder.value && draftReady.value
  && !['load-error', 'conflict'].includes(draftState.value)
  && !saving.value && !importingSolutionExcel.value && !exportingSolution.value && !deletingSolution.value
  && activeTab.value === 'detail' && !classroomListCollapsed.value && Boolean(activeClassroom.value)
))

function commitSolutionItemMove(source, target, position) {
  if (!canSortSolutionItems.value) return false
  const room = activeClassroom.value?.name
  const categories = isProductBusiness.value ? [] : roomCategoryGroups(room)
  // Move against the full classroom order so filtering and pagination do not
  // pull hidden products out of their existing relative positions.
  const roomItems = orderSolutionRoomItems(getRoomItems(room), categories)
  const category = isClassroomCategoryRow(target) ? target.__categoryAssignment : null
  const move = planSolutionItemMove(roomItems, source, category ? null : target, {
    position, category, productBusiness: isProductBusiness.value,
    categories,
  })
  if (!move) return false
  if (move.category) for (const row of move.moving) {
    row.snapshot_json = { ...(row.snapshot_json || {}), classroom_category: cloneDraftValue(move.category) }
  }
  move.ordered.forEach((row, index) => {
    row.snapshot_json = { ...(row.snapshot_json || {}), [SOLUTION_MANUAL_ORDER]: index }
    if (!pendingAddedItems.value.has(row.id)) dirtyItems.value.add(row.id)
  })
  const affected = new Set(roomItems)
  let index = 0
  items.value = items.value.map(row => affected.has(row) ? move.ordered[index++] : row)
  items.value.forEach((row, order) => { row.sort_order = order })
  markDirty('itemOrder')
  scheduleWorkingDraftSave()
  return true
}

const itemReorder = useSolutionItemReorder({
  enabled: canSortSolutionItems,
  roomName: computed(() => activeClassroom.value?.name), rows: activeSolutionTableRows,
  table: solutionTableRef,
  rowKey: solutionTableRowKey, commit: commitSolutionItemMove,
})

onMounted(async () => {
  window.addEventListener('beforeunload', protectWorkingDraftUnload)
  window.addEventListener('resize', scheduleSolutionTableLayout)
  window.visualViewport?.addEventListener('resize', scheduleSolutionTableLayout)
  await nextTick()
  connectSolutionDrawerResize()
  await loadSolution()
})
watch(
  [solutionTableRef, solutionTablePanelRef, summaryActionsRef, isDesktopPriceView,
    activeTab, classroomListCollapsed, showSolutionTablePagination,
    () => selectedPreviewSections.value.length],
  connectSolutionDrawerResize,
  { flush: 'post' },
)
watch(
  () => [route.params.solutionId, route.params.templateId],
  ([solutionId, templateId], [previousSolutionId, previousTemplateId] = []) => {
    const currentId = templateId || solutionId
    const previousId = previousTemplateId || previousSolutionId
    if (!currentId || previousId === undefined || currentId === previousId) return
    activeTab.value = 'detail'
    loadSolution()
  },
)
</script>

<style scoped>
.working-draft-status { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 8px 12px; margin-bottom: 10px; border: 1px solid var(--el-border-color); border-radius: var(--el-border-radius-base); background: var(--el-fill-color-light); color: var(--el-text-color-secondary); font-size: var(--el-font-size-small); }
.working-draft-status[role="alert"] { color: var(--el-color-danger); border-color: var(--el-color-danger-light-7); }
.solution-sort-instructions-hidden, .solution-sort-announcement { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
.solution-item-drag-handle, .solution-item-drag-placeholder { flex: 0 0 24px; width: 24px; }
.solution-item-drag-handle { display: inline-flex; align-items: center; justify-content: center; height: 32px; padding: 0; border: 1px solid transparent; border-radius: 4px; color: var(--text-sub); background: transparent; cursor: grab; }
.solution-item-drag-handle:enabled:hover, .solution-item-drag-handle:focus-visible, .solution-item-drag-handle[aria-pressed="true"] { color: var(--accent); background: var(--accent-soft); border-color: var(--accent); outline: none; }
.solution-item-drag-handle:enabled:active { cursor: grabbing; }
.solution-item-drag-handle:disabled { opacity: .45; cursor: not-allowed; }
.solution-table :deep(.solution-sort-source > td) { opacity: .55; }
.solution-table :deep(.solution-sort-before > td) { box-shadow: inset 0 3px var(--accent); }
.solution-table :deep(.solution-sort-after > td), .solution-table :deep(.solution-sort-append > td) { box-shadow: inset 0 -3px var(--accent); }
/* ========== Design Tokens ========== */
.solution-detail {
  width: 100%;
  min-height: 100%;
  padding-bottom: 84px;
  --accent: #2563eb;
  --accent-dark: #1d4ed8;
  --accent-soft: #eff6ff;
  --accent-border: #cbd5e1;
  --border-color: #e2e8f0;
  --text-main: #111827;
  --text-sub: #64748b;
  --danger: #e11d48;
  --card-shadow: 0 10px 28px rgba(15, 23, 42, 0.05);
  --card-shadow-hover: 0 14px 34px rgba(19, 84, 122, 0.08);
  --transition: 0.2s cubic-bezier(0.4, 0, 0.2, 1);
}

.version-badge, .review-badge, .effective-tag { display: inline-flex; min-width: max-content; min-height: 24px; align-items: center; padding: 0 8px; border-radius: 999px; font-size: 11px; font-weight: 750; line-height: 1; white-space: nowrap; vertical-align: middle; }
.version-badge { color: #155eef; background: #eaf2ff; }
.review-badge { color: #475569; background: #f1f5f9; }
.review-badge.is-pending { color: #b45309; background: #fff7ed; }
.review-badge.is-approved, .effective-tag { color: #047857; background: #ecfdf5; }
.review-badge.is-rejected { color: #be123c; background: #fff1f2; }
.version-panel { overflow: hidden; border: 1px solid #dbe5ef; border-radius: 8px; background: #fff; }
.version-panel-head { min-height: 68px; display: flex; align-items: center; justify-content: space-between; gap: 16px; padding: 12px 16px; border-bottom: 1px solid #e2e8f0; }
.version-panel-head strong, .version-panel-head span { display: block; }
.version-panel-head strong { color: #172033; font-size: 15px; }
.version-panel-head span { margin-top: 4px; color: #7b8da3; font-size: 11px; }
.version-panel-head b { color: #155eef; font-size: 13px; }
.version-list { padding: 0 16px; }
.version-row { min-height: 82px; display: grid; grid-template-columns: 52px minmax(220px, 1fr) auto auto auto; align-items: center; gap: 12px; border-bottom: 1px solid #edf2f7; }
.version-row:last-child { border-bottom: 0; }
.version-row.current { background: #f8fbff; }
.version-node { width: 42px; height: 32px; display: grid; place-items: center; border: 1px solid #bfdbfe; border-radius: 6px; color: #155eef; background: #eff6ff; font-weight: 800; }
.version-copy { min-width: 0; }
.version-copy strong, .version-copy span, .version-copy small { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.version-copy strong { color: #1e293b; font-size: 13px; }
.version-copy span, .version-copy small { margin-top: 4px; color: #7b8da3; font-size: 10px; }
.version-actions { display: flex; align-items: center; gap: 6px; }

.tabs-nav {
  display: flex;
  gap: 0;
  width: 100%;
  margin-bottom: 10px;
  padding: 0 10px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
  overflow-x: auto;
}

.solution-detail-workspace { width: 100%; }
.solution-detail-workspace.has-preview {
  display: grid;
  grid-template-columns: minmax(640px, 1fr) minmax(480px, 0.92fr);
  align-items: start;
  gap: 12px;
}
.solution-editor-pane { min-width: 0; }
.preview-selector {
  min-height: 68px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  margin-top: 14px;
  padding: 12px 16px;
  border: 1px solid #cfd9e6;
  border-radius: 8px;
  background: #fff;
}
.preview-selector-copy strong, .preview-selector-copy span { display: block; }
.preview-selector-copy strong { color: #172033; font-size: 14px; }
.preview-selector-copy span { margin-top: 4px; color: #718096; font-size: 11px; }
.preview-checkboxes { display: flex; flex: 0 0 auto; align-items: center; gap: 4px; }
.preview-checkboxes :deep(.el-checkbox) { min-height: 34px; margin-right: 0; padding: 0 10px; border: 1px solid #d8e1eb; border-radius: 6px; background: #f8fafc; }
.preview-checkboxes :deep(.el-checkbox.is-checked) { border-color: #9bbcf5; background: #eff6ff; }
.export-solution-trigger {
  height: 30px;
  min-height: 30px;
  gap: 6px;
  padding: 0 10px;
  border-color: #bfdbfe;
  border-radius: 7px;
  color: #1d4ed8;
  background: #eff6ff;
  font-size: 12px;
  font-weight: 800;
  line-height: 28px;
}
.export-solution-trigger:hover,
.export-solution-trigger:focus-visible {
  border-color: #2563eb;
  color: #fff;
  background: #2563eb;
}
.solution-export-form { display: grid; gap: 16px; }
.solution-export-section {
  display: grid;
  gap: 10px;
  padding: 13px 14px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #f8fafc;
}
.solution-export-section-head { display: flex; align-items: baseline; justify-content: space-between; gap: 12px; }
.solution-export-section-head strong { color: #172033; font-size: 13px; font-weight: 850; }
.solution-export-section-head span { color: #718096; font-size: 11px; }
.solution-export-parameter-section { gap: 12px; }
.solution-export-parameter-options { display: flex; width: 100%; }
.solution-export-parameter-options :deep(.el-radio-button) { flex: 1; }
.solution-export-parameter-options :deep(.el-radio-button__inner) {
  width: 100%;
  padding: 9px 12px;
  font-size: 13px;
}
.solution-export-unit-options { display: flex; width: 100%; }
.solution-export-unit-options :deep(.el-radio-button) { flex: 1; }
.solution-export-unit-options :deep(.el-radio-button__inner) {
  width: 100%;
  padding: 9px 12px;
  font-size: 13px;
}
.solution-export-scope { display: flex; flex-wrap: wrap; gap: 8px 18px; }
.solution-export-scope :deep(.el-radio) { margin-right: 0; }
.solution-export-field-options {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 7px 12px;
  max-height: 250px;
  overflow-y: auto;
  scrollbar-width: thin;
  padding: 9px 10px;
  border: 1px solid #dbe3ee;
  border-radius: 6px;
  background: #fff;
}
.solution-export-field-options :deep(.el-checkbox) { min-width: 0; margin-right: 0; }
.solution-export-field-options :deep(.el-checkbox__label) { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
@media (max-width: 680px) {
  .solution-export-field-options { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}
.solution-export-section-fields { display: grid; gap: 10px; padding-top: 2px; }
.solution-export-classrooms {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  max-height: 170px;
  gap: 7px 12px;
  overflow-y: auto;
  padding: 9px 10px;
  border: 1px solid #dbe3ee;
  border-radius: 6px;
  background: #fff;
}
.solution-export-classrooms :deep(.el-checkbox) { min-width: 0; margin-right: 0; }
.solution-export-classrooms :deep(.el-checkbox__label) { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.solution-export-note { margin: 0; color: #64748b; font-size: 11px; line-height: 1.6; }
.solution-preview-pane {
  position: sticky;
  top: 0;
  min-width: 0;
  max-height: calc(100vh - 96px);
  overflow: hidden;
  border: 1px solid #cfd9e6;
  border-radius: 8px;
  background: #f7f9fc;
}
.preview-pane-header {
  min-height: 58px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 14px;
  border-bottom: 1px solid #dce4ed;
  background: #fff;
}
.preview-pane-header strong, .preview-pane-header span { display: block; }
.preview-pane-header strong { color: #172033; font-size: 15px; }
.preview-pane-header span { margin-top: 3px; color: #7b8da3; font-size: 11px; }
.preview-pane-scroll { max-height: calc(100vh - 155px); overflow: auto; padding: 12px; }
.preview-section { overflow: hidden; border: 1px solid #dce5ef; border-radius: 8px; background: #fff; }
.preview-section + .preview-section { margin-top: 12px; }
.preview-section-title { min-height: 52px; display: flex; align-items: baseline; justify-content: space-between; gap: 12px; padding: 14px 16px; border-bottom: 1px solid #e5ecf3; }
.preview-section-title strong { color: #1e293b; font-size: 14px; }
.preview-section-title span { color: #7c8da3; font-size: 11px; }
.preview-section :deep(.product-summary) { padding: 12px; }
.preview-section :deep(.summary-metrics) { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.tab-item {
  position: relative;
  padding: 11px 16px 10px;
  color: #64748b;
  cursor: pointer;
  font-size: 14px;
  font-weight: 700;
  transition: color 0.18s ease, background-color 0.18s ease;
  user-select: none;
  white-space: nowrap;
}
.tab-item:hover { color: #1d4ed8; background: #f8fafc; }
.tab-item.on {
  color: #1d4ed8;
  font-weight: 800;
}
.tab-item.on::after {
  position: absolute;
  right: 16px;
  bottom: 0;
  left: 16px;
  height: 2px;
  border-radius: 2px 2px 0 0;
  background: #2563eb;
  content: '';
}

.logs-panel {
  background: #fff;
  border: 1px solid var(--accent-border);
  border-radius: 8px;
  padding: 18px;
  box-shadow: var(--card-shadow);
}

.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
  padding: 12px 16px;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  box-shadow: none;
}
.header-left {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}
.solution-document-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; min-width: 0; }
@media (max-width: 767px) {
  .header-left { flex-wrap: wrap; }
  .solution-document-actions { flex-basis: 100%; }
}

@media (min-width: 768px) {
  .header-left { flex-wrap: wrap; }
}

.header-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  flex-shrink: 0;
}

.header-opportunity-btn {
  min-height: 34px;
  padding-inline: 12px;
  border-color: #dbe4f0;
  color: #334155;
  font-weight: 750;
}

.header-opportunity-btn:hover,
.header-opportunity-btn:focus-visible {
  border-color: #93b4f5;
  color: var(--accent);
  background: var(--accent-soft);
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

.back-btn {
  font-size: 18px;
  color: var(--text-sub);
  background: #f8fafc;
  border: 1px solid #eef2f7;
  border-radius: 7px;
  transition: color var(--transition), transform var(--transition);
}
.back-btn:hover {
  color: var(--accent);
  border-color: var(--accent-border);
  background: var(--accent-soft);
  transform: translateX(-2px);
}
.header-info {
  min-width: 0;
}
.page-title {
  margin: 0;
  font-size: 19px;
  font-weight: 800;
  color: var(--text-main);
  display: flex;
  align-items: center;
  gap: 8px;
  line-height: 1.2;
}
.title-icon {
  color: var(--accent);
}

.title-edit-btn {
  width: 30px;
  height: 30px;
  color: var(--text-sub);
  border: 1px solid #e2e8f0;
  background: #fff;
}

.title-edit-btn:hover {
  color: var(--accent);
  border-color: var(--accent-border);
  background: var(--accent-soft);
}

.header-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 9px;
}

.header-meta span {
  padding: 6px 10px;
  border-radius: 999px;
  background: #f8fafc;
  border: 1px solid #eef2f7;
  color: var(--text-sub);
  font-size: 12px;
  font-weight: 800;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.header-meta .context-chain {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  max-width: min(720px, 100%);
  min-height: 28px;
  color: var(--accent-dark);
  background: #f8fafc;
  border-color: #dbeafe;
  box-shadow: 0 8px 18px rgba(19, 84, 122, 0.08);
  cursor: pointer;
}

.context-chain strong {
  min-width: 0;
  max-width: 220px;
  overflow: hidden;
  color: var(--text-main);
  font-size: 12px;
  font-weight: 900;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.context-chain .el-icon {
  color: var(--accent-dark);
  flex-shrink: 0;
  font-size: 12px;
}

.header-meta .context-chain:hover {
  border-color: #dbeafe;
  transform: translateY(-1px);
}

.header-meta .header-dirty {
  color: var(--accent-dark);
  background: var(--accent-soft);
  border-color: var(--accent-border);
}

/* ========== Summary Card ========== */
.empty-solution-workspace {
  min-height: 220px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-direction: column;
  gap: 22px;
  padding: 40px 24px;
  border: 1px solid var(--accent-border);
  border-radius: 8px;
  background: #fff;
  box-shadow: var(--card-shadow);
}

.empty-solution-main {
  display: flex;
  align-items: center;
  gap: 14px;
}

.empty-solution-main strong,
.empty-solution-main span {
  display: block;
}

.empty-solution-main strong {
  margin-bottom: 5px;
  color: var(--text-main);
  font-size: 18px;
  font-weight: 900;
}

.empty-solution-main span {
  color: var(--text-sub);
  font-size: 13px;
  font-weight: 700;
}

.empty-solution-icon {
  width: 50px;
  height: 50px;
  display: grid;
  place-items: center;
  border-radius: 8px;
  color: var(--accent);
  background: var(--accent-soft);
  font-size: 24px;
}

.empty-solution-actions {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  flex-wrap: wrap;
}

.empty-solution-actions .el-button {
  margin: 0;
  border-radius: 7px;
  font-weight: 800;
}

.quote-overview {
  display: grid;
  gap: 10px;
  margin-bottom: 12px;
  padding: 12px;
  border: 1px solid #dbe4ee;
  border-radius: 8px;
  background: #f8fafc;
}
.quote-overview.is-collapsed {
  padding-block: 10px;
}
.quote-overview.is-integration {
  gap: 5px;
  margin-bottom: 7px;
  padding: 7px;
}
.classroom-total-bubble {
  margin: 0 0 8px;
  border-color: #c8d8e8;
  background: #f6f9fc;
  box-shadow: 0 4px 14px rgba(31, 85, 145, .06);
}
.classroom-total-bubble.is-collapsed {
  margin-bottom: 8px;
}
.classroom-total-bubble-title {
  display: inline-flex;
  min-width: 0;
  align-items: baseline;
  gap: 8px;
}
.classroom-total-bubble-title strong {
  color: #244e78;
  font-size: 13px;
  font-weight: 900;
}
.classroom-total-bubble-title span {
  color: #7890a8;
  font-size: 11px;
  font-weight: 750;
}
.quote-overview.is-integration .quote-overview-toggle-row {
  min-height: 24px;
}
.quote-overview-toggle-row {
  display: flex;
  min-height: 30px;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.quote-overview-toggle-row strong {
  color: #334155;
  font-size: 13px;
  font-weight: 850;
}
.section-collapse-button {
  min-width: 76px;
  border-color: #bfcee0;
  border-radius: 7px;
  color: #475569;
  background: #fff;
  font-weight: 800;
}
.section-collapse-button:hover {
  border-color: #93c5fd;
  color: #1d4ed8;
  background: #eff6ff;
}
.section-collapse-button :deep(.el-button__text) {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
.quote-primary { display: grid; grid-template-columns: minmax(180px, .8fr) minmax(150px, .65fr) minmax(220px, 1fr); gap: 8px; }
.quote-input-card,
.quote-result-card { min-width: 0; min-height: 76px; display: flex; justify-content: center; flex-direction: column; padding: 10px 12px; border: 1px solid #dce5ef; border-radius: 7px; background: #fff; }
.quote-input-card > span,
.quote-result-card > span { margin-bottom: 6px; color: #64748b; font-size: 11px; font-weight: 750; }
.quote-input-card :deep(.el-input-number) { width: 100%; }
.quote-input-card :deep(.el-input__wrapper) { min-height: 34px; border-radius: 5px; box-shadow: 0 0 0 1px #cbd5e1 inset; }
.quote-input-card :deep(.el-input__inner) { color: #172033; font-weight: 800; text-align: right; font-variant-numeric: tabular-nums; }
.discount-input { display: flex; align-items: center; gap: 6px; }
.discount-input b { color: #64748b; font-size: 12px; }
.quote-result-card { border-color: #bfdbfe; background: #eff6ff; }
.quote-result-card strong { overflow: hidden; color: #155eef; font-size: 21px; font-weight: 900; text-overflow: ellipsis; white-space: nowrap; font-variant-numeric: tabular-nums; }
.quote-result-card small { margin-top: 3px; color: #6b7f99; font-size: 9px; }
.quote-profit-groups { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; }
.profit-group { min-width: 0; overflow: hidden; border: 1px solid #dce5ef; border-radius: 7px; background: #fff; }
.profit-group header { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; padding: 9px 10px; border-bottom: 1px solid #e5ebf2; background: #f8fafc; }
.profit-group header strong { color: #26354a; font-size: 12px; }
.profit-group header span { overflow: hidden; color: #7b8da3; font-size: 9px; text-overflow: ellipsis; white-space: nowrap; }
.profit-group.is-own header { background: #eef8f3; }
.profit-metrics { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); }
.profit-metrics.has-amount { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.profit-metrics.cost-only { grid-template-columns: 1fr; }
.profit-metrics > div { min-width: 0; padding: 9px 8px; border-left: 1px solid #e8edf3; }
.profit-metrics > div:first-child { border-left: 0; }
.profit-metrics span,
.profit-metrics b { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.profit-metrics span { color: #7b8da3; font-size: 9px; }
.profit-metrics b { margin-top: 4px; color: #334155; font-size: 11px; font-variant-numeric: tabular-nums; }
.profit-metrics b.negative { color: #c2413a; }

/* 统一报价总览：目标、实际和产品结构分区展示，产品业务与集成业务共用。 */
.integration-quote-overview {
  display: grid;
  grid-template-columns: minmax(0, 1.12fr) minmax(340px, .88fr);
  gap: 8px;
  padding: 0;
}
.integration-quote-column,
.integration-structure-column {
  min-width: 0;
  padding: 8px;
  border: 1px solid #d9e5f2;
  border-radius: 10px;
  background: #fff;
  box-shadow: 0 5px 16px rgba(31, 85, 145, .06);
}
.integration-quote-column {
  display: flex;
  flex-direction: column;
  justify-content: center;
}
.integration-structure-column {
  border-color: #cfe0f5;
  background: linear-gradient(180deg, #f8fbff 0%, #fff 58%);
}
.integration-section-heading {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 5px;
}
.integration-section-heading > div { min-width: 0; }
.integration-section-kicker {
  display: block;
  margin-bottom: 0;
  color: #2764a3;
  font-size: 13px;
  font-weight: 900;
  letter-spacing: .01em;
}
.integration-target-grid,
.integration-actual-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 7px;
}
.integration-target-grid { grid-template-columns: minmax(0, .95fr) minmax(0, .72fr) minmax(0, 1.16fr); }
.integration-input-card,
.integration-target-total,
.integration-actual-card,
.integration-difference-card {
  min-width: 0;
  min-height: 62px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  padding: 6px 8px;
  border: 1px solid #dce6f0;
  border-radius: 9px;
  background: #fbfdff;
}
.integration-input-card > span,
.integration-target-total > span,
.integration-actual-card > span,
.integration-difference-card > span {
  margin-bottom: 4px;
  color: #687d96;
  font-size: 11px;
  font-weight: 800;
}
.integration-input-card :deep(.el-input-number) { width: 100%; }
.integration-input-card :deep(.el-input__wrapper) {
  min-height: 32px;
  border-radius: 6px;
  box-shadow: 0 0 0 1px #cbd9e8 inset;
}
.integration-input-card :deep(.el-input__inner) {
  color: #17304f;
  font-size: 14px;
  font-weight: 850;
  text-align: right;
  font-variant-numeric: tabular-nums;
}
.integration-target-total {
  border-color: #a8c8ee;
  background: linear-gradient(135deg, #edf5ff 0%, #f8fbff 100%);
}
.integration-target-total strong,
.integration-actual-card strong,
.integration-difference-card strong {
  overflow: hidden;
  color: #1f5f9d;
  font-size: 18px;
  font-weight: 950;
  line-height: 1.15;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.integration-target-total small,
.integration-actual-card small,
.integration-difference-card small {
  margin-top: 2px;
  color: #8092a8;
  font-size: 10px;
}
.actual-heading { margin-top: 8px; }
.integration-actual-card {
  border-color: #b9d9d0;
  background: #f4fbf8;
}
.integration-actual-card strong { color: #14765e; }
.integration-difference-card.is-positive {
  border-color: #b9d9d0;
  background: #f3fbf7;
}
.integration-difference-card.is-positive strong { color: #14765e; }
.integration-difference-card.is-negative {
  border-color: #f0c5c0;
  background: #fff7f6;
}
.integration-difference-card.is-negative strong { color: #c2413a; }
.integration-target-profit-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 7px;
  margin-top: 7px;
}
.integration-target-profit-card {
  min-width: 0;
  overflow: hidden;
  border: 1px solid #d7e1ec;
  border-radius: 9px;
  background: #fbfdff;
}
.integration-target-profit-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 8px;
  border-bottom: 1px solid #e5ebf2;
  background: #f3f7fb;
}
.integration-target-profit-head strong {
  color: #365476;
  font-size: 11px;
  font-weight: 900;
}
.integration-target-profit-head span {
  color: #8092a8;
  font-size: 9px;
  white-space: nowrap;
}
.integration-target-profit-metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
}
.integration-target-profit-metrics > div {
  min-width: 0;
  padding: 6px 7px;
  border-left: 1px solid #e8edf3;
}
.integration-target-profit-metrics > div:first-child { border-left: 0; }
.integration-target-profit-metrics span,
.integration-target-profit-metrics b {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.integration-target-profit-metrics span {
  color: #7a8da4;
  font-size: 9px;
}
.integration-target-profit-metrics b {
  margin-top: 3px;
  color: #435f7d;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}
.integration-target-profit-metrics b.negative { color: #c2413a; }
.quote-target-groups {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px;
  margin-top: 6px;
}
.quote-target-group {
  min-width: 0;
  overflow: hidden;
  border: 1px solid #d5e0eb;
  border-radius: 8px;
  background: #fbfdff;
}
.quote-target-group-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  padding: 5px 7px;
  border-bottom: 1px solid #e5ebf2;
  background: #f2f6fa;
}
.quote-target-group-head strong { color: #355779; font-size: 11px; font-weight: 900; }
.quote-target-group-head span { color: #8a9aae; font-size: 9px; }
.quote-target-inputs,
.quote-target-actual { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); }
.quote-target-inputs { padding: 5px 6px; gap: 5px; }
.quote-target-inputs label { min-width: 0; }
.quote-target-inputs label > span,
.quote-target-actual-cell > span,
.quote-target-actual-title { display: block; overflow: hidden; color: #77899e; font-size: 9px; text-overflow: ellipsis; white-space: nowrap; }
.quote-target-inputs :deep(.el-input-number) { width: 100%; }
.quote-target-inputs :deep(.el-input__wrapper) { min-height: 27px; padding: 0 6px; border-radius: 5px; }
.quote-target-inputs :deep(.el-input__inner) { color: #24486a; font-size: 12px; font-weight: 800; text-align: right; }
.target-rate-input { display: flex; align-items: center; gap: 3px; }
.target-rate-input :deep(.el-input-number) { flex: 1; min-width: 0; }
.target-rate-input b { color: #71839a; font-size: 10px; }
.quote-target-actual { position: relative; gap: 0; padding: 5px 6px 6px; border-top: 1px solid #e6edf4; background: #f7fafd; }
.quote-target-actual-title { grid-column: 1 / -1; margin-bottom: 3px; color: #526d89; font-weight: 800; }
.quote-target-actual-cell { min-width: 0; padding-left: 6px; border-left: 1px solid #e1e9f1; }
.quote-target-actual-cell:first-of-type { padding-left: 0; border-left: 0; }
.quote-target-actual-cell b,
.quote-target-actual-cell em { display: block; overflow: hidden; margin-top: 2px; font-size: 10px; font-variant-numeric: tabular-nums; text-overflow: ellipsis; white-space: nowrap; }
.quote-target-actual-cell b { color: #2f587d; }
.quote-target-actual-cell em { color: #3e8a6d; font-style: normal; }
.quote-target-actual-cell em.negative { color: #c2413a; }

/* Keep the overview compact enough to sit immediately beside the list. */
.quote-overview.is-integration { padding: 5px; margin-bottom: 6px; }
.integration-quote-overview { gap: 6px; }
.integration-quote-column,
.integration-structure-column { padding: 6px; border-radius: 8px; }
.integration-section-kicker { font-size: 11px; }
.integration-target-grid,
.integration-actual-grid { gap: 5px; }
.integration-input-card,
.integration-target-total,
.integration-actual-card,
.integration-difference-card { min-height: 48px; padding: 5px 6px; border-radius: 7px; }
.integration-input-card > span,
.integration-target-total > span,
.integration-actual-card > span,
.integration-difference-card > span { margin-bottom: 2px; font-size: 9px; }
.integration-input-card :deep(.el-input__wrapper) { min-height: 27px; }
.integration-input-card :deep(.el-input__inner) { font-size: 12px; }
.integration-target-total strong,
.integration-actual-card strong,
.integration-difference-card strong { font-size: 14px; }
.integration-target-total small,
.integration-actual-card small,
.integration-difference-card small { font-size: 9px; }
.actual-heading { margin-top: 5px; }
.integration-structure-summary { padding: 5px 6px; border-radius: 7px; }
.integration-structure-groups { gap: 5px; margin-top: 5px; }
.structure-group { padding: 5px 6px; border-radius: 7px; }
.structure-group-title { padding-bottom: 3px; }
.structure-group-title span { font-size: 10px; }
.structure-group-metrics > div { padding: 4px 5px 0; }
.structure-group-metrics span { font-size: 9px; }
.structure-group-metrics strong { margin-top: 2px; font-size: 10px; }

/* Product sales keeps the overview between its toolbar and the table. */
.classrooms-section.is-product-business .classroom-toolbar { order: 1; }
.classrooms-section.is-product-business .product-quote-overview {
  order: 2;
  overflow-x: auto;
  scrollbar-width: thin;
  scrollbar-color: #b8c7d8 transparent;
}
.classrooms-section.is-product-business .product-quote-overview::-webkit-scrollbar { height: 4px; }
.classrooms-section.is-product-business .product-quote-overview::-webkit-scrollbar-thumb { border-radius: 999px; background: #b8c7d8; }
.classrooms-section.is-product-business .product-quote-overview .integration-quote-overview { min-width: 900px; }
.classrooms-section.is-product-business .product-quote-overview .integration-quote-column { justify-content: flex-start; }
.classrooms-section.is-product-business .classroom-detail-panel { order: 3; }

@media (max-width: 1100px) {
  .classrooms-section.is-product-business .product-quote-overview .integration-quote-overview {
    grid-template-columns: minmax(0, 1.12fr) minmax(340px, .88fr);
  }
}

.integration-sales-detail {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 34px;
  margin-top: 10px;
  padding: 7px 10px;
  border-radius: 8px;
  color: #71839a;
  background: #f6f9fc;
  font-size: 10px;
}
.integration-sales-detail strong {
  color: #334e6f;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}
.integration-sales-detail em {
  margin-left: auto;
  color: #15745d;
  font-size: 10px;
  font-style: normal;
  font-weight: 800;
  white-space: nowrap;
}
.integration-sales-detail em.negative { color: #c2413a; }
.integration-structure-summary {
  padding: 6px 8px;
  border: 1px solid #d8e6f5;
  border-radius: 9px;
  background: rgba(255, 255, 255, .78);
}
.structure-share-bar {
  display: flex;
  width: 100%;
  height: 7px;
  margin: 0 0 5px;
  overflow: hidden;
  border-radius: 999px;
  background: #e8eef5;
}
.structure-share-bar span { display: block; min-width: 0; transition: width .2s ease; }
.structure-share-bar .own,
.structure-share-legend i.own { background: #4f8fca; }
.structure-share-bar .cooperative,
.structure-share-legend i.cooperative { background: #9bb9d8; }
.structure-share-legend { display: flex; justify-content: space-between; gap: 10px; }
.structure-share-legend span { display: inline-flex; align-items: center; gap: 5px; color: #70839a; font-size: 10px; }
.structure-share-legend i { width: 8px; height: 8px; display: inline-block; border-radius: 50%; }
.structure-share-legend b { color: #3b5878; font-size: 11px; font-variant-numeric: tabular-nums; }
.integration-structure-groups { display: grid; grid-template-columns: 1fr; gap: 6px; margin-top: 6px; }
.structure-group {
  min-width: 0;
  padding: 7px;
  border: 1px solid #dce6f0;
  border-radius: 9px;
  background: #fff;
}
.structure-group.own { border-color: #c7dff4; background: #f5faff; }
.structure-group.cooperative { border-color: #d9e1ea; background: #fafbfd; }
.structure-group-title { padding-bottom: 5px; border-bottom: 1px solid #e8eef5; }
.structure-group-title span { color: #365476; font-size: 12px; font-weight: 900; }
.structure-group-metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); }
.structure-group-metrics > div { min-width: 0; padding: 5px 6px 1px; border-left: 1px solid #e8eef5; }
.structure-group-metrics > div:first-child { padding-left: 0; border-left: 0; }
.structure-group-metrics span,
.structure-group-metrics strong { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.structure-group-metrics span { color: #7a8da4; font-size: 10px; }
.structure-group-metrics strong { margin-top: 3px; color: #435f7d; font-size: 11px; font-variant-numeric: tabular-nums; }
.structure-group-metrics strong.negative { color: #c2413a; }

@media (max-width: 1100px) {
  .quote-profit-groups { grid-template-columns: 1fr; }
  .integration-quote-overview { grid-template-columns: 1fr; }
}
@media (max-width: 700px) {
  .quote-primary { grid-template-columns: 1fr; }
  .profit-metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .profit-metrics > div:nth-child(3) { border-top: 1px solid #e8edf3; border-left: 0; }
  .profit-metrics > div:nth-child(4) { border-top: 1px solid #e8edf3; }
  .integration-target-grid,
  .integration-actual-grid,
  .integration-target-profit-grid,
  .integration-structure-groups { grid-template-columns: 1fr; }
  .quote-target-groups { grid-template-columns: 1fr; }
  .structure-group-metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .integration-target-profit-metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .integration-target-profit-metrics > div:nth-child(3) { border-top: 1px solid #e8edf3; border-left: 0; }
  .integration-target-profit-metrics > div:nth-child(4) { border-top: 1px solid #e8edf3; }
  .structure-group-metrics > div:nth-child(3) { padding-left: 0; border-top: 1px solid #e8eef5; border-left: 0; }
  .structure-group-metrics > div:nth-child(4) { border-top: 1px solid #e8eef5; }
  .integration-section-heading { align-items: flex-start; flex-direction: column; gap: 3px; }
  .integration-section-note { white-space: normal; }
  .integration-sales-detail { align-items: flex-start; flex-wrap: wrap; }
  .integration-sales-detail em { margin-left: 0; }
}

.summary-card {
  box-sizing: border-box;
  width: 100%;
  max-width: 100%;
  margin-bottom: 12px;
  overflow-x: auto;
  border: 1px solid #dbe4f0;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 6px 18px rgba(30, 64, 175, 0.05);
  scrollbar-color: #bfcee0 transparent;
  scrollbar-width: thin;
}

.quote-matrix {
  min-width: 780px;
  display: grid;
  border: 1px solid #dbe5f1;
  border-radius: 12px 12px 0 0;
  overflow: hidden;
  grid-template-columns: repeat(4, minmax(195px, 1fr));
  grid-template-areas:
    "heading sales dealer-margin budget-margin"
    "a1 dealer bid budget";
}

.quote-cell {
  box-sizing: border-box;
  min-width: 0;
  min-height: 72px;
  padding: 13px 16px;
  border-right: 1px solid #e2e8f0;
  border-bottom: 1px solid #e2e8f0;
  background: #fff;
}

.quote-cell { border-right: 1px solid #dbe5f1; border-bottom: 1px solid #dbe5f1; }
.quote-heading-cell { grid-area: heading; }
.quote-heading-cell { grid-area: heading; }
.quote-a1 { grid-area: a1; }
.quote-dealer { grid-area: dealer; }
.quote-bid { grid-area: bid; }
.quote-budget { grid-area: budget; }
.quote-sales { grid-area: sales; }
.quote-dealer-margin { grid-area: dealer-margin; }
.quote-budget-margin { grid-area: budget-margin; }
.quote-cell { border-right: 1px solid #dbe5f1 !important; border-bottom: 1px solid #dbe5f1 !important; }
.quote-bid, .quote-budget, .quote-sales, .quote-dealer-margin, .quote-budget-margin { border-bottom: 0 !important; }
.quote-budget, .quote-budget-margin { border-right: 0 !important; }

.price-cell {
  display: flex;
  justify-content: center;
  flex-direction: column;
  gap: 7px;
}

.price-cell span,
.rate-cell > span {
  color: #64748b;
  font-size: 11px;
  font-weight: 750;
}

.price-cell strong {
  overflow: hidden;
  color: #172033;
  font-family: 'SF Mono', 'Cascadia Code', Consolas, monospace;
  font-size: 16px;
  font-weight: 900;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.price-cell.is-budget strong { color: #155eef; }

.quote-heading-cell {
  display: flex;
  justify-content: center;
  flex-direction: column;
  gap: 5px;
  background: #f8fafc;
}

.quote-heading-cell strong { color: #172033; font-size: 15px; font-weight: 900; }
.quote-heading-cell span { color: #7b8da3; font-size: 11px; font-weight: 650; }

.rate-cell {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  background: #fbfdff;
}

.rate-editor { min-width: 0; display: flex; align-items: center; gap: 5px; }
.rate-editor :deep(.el-input-number) { width: 108px; }
.rate-editor :deep(.el-input__wrapper) { min-height: 32px; border-radius: 6px; background: #fff; }
.rate-editor :deep(.el-input__inner) { font-size: 12px; font-weight: 750; }
.rate-editor em { color: #64748b; font-size: 11px; font-style: normal; font-weight: 750; }

.plain-price-input { width: 150px; }
.plain-price-input :deep(.el-input__wrapper) { border-radius: 9px; box-shadow: 0 0 0 1px #d8e1ee inset; }
.plain-price-input :deep(.el-input__inner) { font-weight: 800; color: #172033; }
.plain-price-input :deep(input) { appearance: textfield; -moz-appearance: textfield; }
.bid-allocation-strip {
  display: grid;
  grid-template-columns: minmax(210px, 1.2fr) minmax(390px, 2fr) auto;
  align-items: center;
  gap: 20px;
  margin: 0 16px 16px;
  padding: 14px 18px;
  border: 1px solid #d9e5f5;
  border-radius: 14px;
  background: linear-gradient(100deg, #f5f9ff, #fbfdff);
}
.allocation-heading { display: flex; align-items: baseline; flex-wrap: wrap; gap: 7px; }
.allocation-heading strong { color: #172033; font-size: 14px; }
.allocation-heading small { width: 100%; color: #7b8da3; font-size: 11px; }
.allocation-kicker { color: #2563eb; font-size: 12px; font-weight: 850; }
.allocation-metrics { display: grid; grid-template-columns: repeat(3, minmax(110px, 1fr)); gap: 12px; }
.allocation-metrics > div { padding-left: 14px; border-left: 1px solid #dce6f3; }
.allocation-metrics span { display: block; color: #7b8da3; font-size: 11px; }
.allocation-metrics strong { display: block; margin-top: 4px; color: #172033; font-family: 'SF Mono', Consolas, monospace; font-size: 15px; }
.allocation-status.is-balanced strong { color: #16805c; }
.allocation-status.is-unbalanced strong { color: #d97706; }
.allocation-refresh { border-color: #b9d0f5; color: #2563eb; background: #fff; }
.table-help-label small { margin-left: 3px; color: #94a3b8; font-size: 10px; font-weight: 500; }
.tail-adjust-cell .table-input :deep(.el-input__wrapper) { border-radius: 7px; }
.tail-adjust-cell .table-input :deep(.el-input__inner) { text-align: right; }

@media (max-width: 1050px) {
  .bid-allocation-strip { grid-template-columns: 1fr; gap: 12px; }
  .allocation-refresh { justify-self: start; }
}

@media (max-width: 1380px) {
  .solution-detail-workspace.has-preview { grid-template-columns: minmax(560px, 1fr) minmax(440px, 0.9fr); }
}

@media (max-width: 1120px) {
  .solution-detail-workspace.has-preview { display: block; }
  .solution-preview-pane { position: relative; max-height: none; margin-top: 12px; }
  .preview-pane-scroll { max-height: none; overflow: visible; }
}

/* ========== Action Buttons ========== */
.summary-actions {
  --summary-action-primary: #2563eb;
  --summary-action-primary-hover: #1d4ed8;
  --summary-action-primary-soft: #eff6ff;
  --summary-action-primary-border: #cbd5e1;
  --summary-action-min-height: 74px;
  --summary-action-block-padding: 14px;
  --summary-action-block-trim: 0px;
  box-sizing: border-box;
  position: absolute;
  left: auto;
  right: 0;
  bottom: 0;
  z-index: 3;
  display: flex;
  width: 100%;
  min-height: calc(var(--summary-action-min-height) - var(--summary-action-block-trim) * 2);
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  overflow-x: auto;
  padding: calc(var(--summary-action-block-padding) - var(--summary-action-block-trim)) 18px;
  border-top: 1px solid #cbd5e1;
  background: #fff;
  box-shadow: 0 -10px 28px rgba(15, 23, 42, 0.1);
  scrollbar-width: none;
}
.summary-actions::-webkit-scrollbar {
  display: none;
}
@media (min-width: 768px) {
  .summary-actions {
    /* Trim matching space above and below the buttons. */
    --summary-action-block-trim: 12px;
  }
}
.actions-left, .actions-right {
  position: relative;
  z-index: 1;
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  gap: 10px;
  flex-wrap: nowrap;
}
.actions-right {
  margin-left: auto;
}

.summary-actions .el-button {
  min-height: 36px;
  border-radius: 7px;
  font-weight: 800;
}

.summary-actions .el-button--primary.is-plain {
  color: var(--summary-action-primary);
  border-color: var(--summary-action-primary-border);
  background: var(--summary-action-primary-soft);
}

.summary-actions .el-button--primary.is-plain:hover {
  color: #fff;
  border-color: var(--summary-action-primary);
  background: var(--summary-action-primary);
}

.solution-import-warning {
  display: flex;
  margin-bottom: 16px;
  padding: 10px 12px;
  align-items: flex-start;
  flex-direction: column;
  gap: 3px;
  border-left: 3px solid #2563eb;
  border-radius: 0 7px 7px 0;
  background: #eff6ff;
}

.solution-import-dialog-body {
  position: relative;
}

.solution-import-warning strong {
  color: #1e3a8a;
  font-size: 13px;
  font-weight: 800;
}

.solution-import-warning span {
  color: #52657a;
  font-size: 12px;
  line-height: 1.5;
}

.conversion-panel {
  margin: 14px 0 0;
  padding: 14px 16px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  border: 1px solid rgba(245, 158, 11, 0.28);
  border-radius: 8px;
  background: #fffbeb;
  color: #92400e;
}

.conversion-panel strong {
  display: block;
  margin-bottom: 4px;
  color: #78350f;
}

.conversion-panel span {
  font-size: 13px;
}

/* ========== Save Button ========== */
.btn-save {
  font-weight: 800;
  border-radius: 7px;
  padding: 10px 18px;
  position: relative;
  background: var(--summary-action-primary);
  border-color: var(--summary-action-primary);
}

.btn-save:hover {
  background: var(--summary-action-primary-hover);
  border-color: var(--summary-action-primary-hover);
}

:global(.discard-edit-confirm) {
  border-radius: 8px;
}

.btn-add-room {
  border-radius: 7px;
  font-weight: 800;
  color: var(--accent);
  background: #fff;
  border-color: #93c5fd;
}

.btn-add-room:hover {
  color: #fff;
  background: var(--accent);
  border-color: var(--accent);
}
.copy-room-button { color: #475569; }
.copy-room-button:hover { color: var(--accent); background: var(--accent-soft); }
.dirty-dot {
  position: absolute;
  top: 4px;
  right: 6px;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #dbeafe;
}

/* ========== Classroom Workspace ========== */
.classrooms-section {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.classroom-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 14px;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  box-shadow: none;
}

.toolbar-left {
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.toolbar-title {
  color: var(--text-main);
  font-size: 16px;
  font-weight: 900;
}

.toolbar-count {
  padding: 4px 10px;
  border-radius: 999px;
  background: var(--accent-soft);
  border: 1px solid var(--accent-border);
  color: var(--accent-dark);
  font-size: 12px;
  font-weight: 800;
  white-space: nowrap;
}

.toolbar-fee {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: var(--text-main);
  font-size: 16px;
  font-weight: 900;
  line-height: 1.25;
}

.toolbar-fee > span {
  white-space: nowrap;
}

.toolbar-fee-input {
  width: 112px;
}

.toolbar-fee-input :deep(.el-input__wrapper) {
  border-radius: 999px;
}

.toolbar-fee.is-disabled {
  opacity: 0.7;
}

.toolbar-right {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  flex-wrap: wrap;
}

.quick-pricing-trigger {
  height: 30px;
  min-height: 30px;
  gap: 6px;
  padding: 0 10px;
  border-color: #dbe3ee;
  border-radius: 7px;
  color: #475569;
  background: #fff;
  font-size: 12px;
  font-weight: 800;
  line-height: 28px;
}
.quick-pricing-trigger:hover,
.quick-pricing-trigger:focus-visible {
  border-color: #93c5fd;
  color: #1d4ed8;
  background: #f8fbff;
}

.pricing-direction-switch {
  display: inline-flex;
  height: 30px;
  flex: 0 0 auto;
  align-items: center;
  gap: 3px;
  padding: 0;
  border: 0;
  background: transparent;
  vertical-align: middle;
}
.pricing-direction-switch :deep(.el-radio-button) {
  display: inline-flex;
  height: 30px;
  align-items: center;
}
.pricing-direction-switch :deep(.el-radio-button__inner) {
  display: inline-flex;
  min-width: 44px;
  height: 30px;
  min-height: 30px;
  align-items: center;
  justify-content: center;
  padding: 0 10px;
  border: 1px solid transparent !important;
  border-radius: 7px !important;
  color: #475569;
  background: transparent;
  font-size: 12px;
  font-weight: 800;
  line-height: 28px;
  box-shadow: none;
}
.pricing-direction-switch :deep(.el-radio-button:not(:first-child) .el-radio-button__inner) {
  margin-left: 0;
  border-left: 1px solid transparent !important;
}
.pricing-direction-switch :deep(.el-radio-button__inner:hover) {
  color: #1d4ed8;
  background: #eff6ff;
}
.pricing-direction-switch :deep(.el-radio-button__original-radio:checked + .el-radio-button__inner) {
  border-color: #2563eb;
  color: #fff;
  background: #2563eb;
  box-shadow: none;
}

.pricing-link-trigger {
  height: 30px;
  min-height: 30px;
  gap: 6px;
  padding: 0 9px;
  border-color: #cbd5e1;
  border-radius: 7px;
  color: #334155;
  background: #fff;
  font-size: 12px;
  font-weight: 850;
  line-height: 28px;
}
.pricing-link-trigger:hover,
.pricing-link-trigger:focus-visible {
  border-color: #93c5fd;
  color: #1d4ed8;
  background: #eff6ff;
}
.pricing-link-trigger em {
  display: inline-flex;
  min-width: 17px;
  height: 17px;
  align-items: center;
  justify-content: center;
  padding: 0 4px;
  border-radius: 999px;
  color: #1d4ed8;
  background: #dbeafe;
  font-size: 10px;
  font-style: normal;
  font-weight: 900;
  line-height: 17px;
}

:global(.pricing-link-popover) {
  padding: 0 !important;
  border-color: #cbd5e1;
  border-radius: 10px;
  box-shadow: 0 16px 34px rgba(15, 23, 42, 0.16);
}
.pricing-link-panel {
  display: grid;
  gap: 14px;
  padding: 14px;
}
.pricing-link-panel-head {
  display: inline-flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 10px;
  border-bottom: 1px solid #e2e8f0;
}
.pricing-link-panel-head strong {
  color: #172033;
  font-size: 13px;
  font-weight: 900;
}
.pricing-link-panel-head span {
  color: #1d4ed8;
  font-size: 11px;
  font-weight: 850;
}
.pricing-link-group {
  display: grid;
  gap: 8px;
}
.pricing-link-group > span {
  color: #475569;
  font-size: 11px;
  font-weight: 850;
}
.pricing-link-group :deep(.el-radio-group) {
  display: inline-flex;
  width: 100%;
}
.pricing-link-group :deep(.el-radio-button) {
  flex: 1 1 0;
}
.pricing-link-group :deep(.el-radio-button__inner) {
  display: inline-flex;
  width: 100%;
  min-height: 30px;
  align-items: center;
  justify-content: center;
  padding: 0 8px;
  border-color: #dbe3ee;
  color: #475569;
  background: #fff;
  font-size: 11px;
  font-weight: 800;
  line-height: 28px;
  box-shadow: none;
}
.pricing-link-group :deep(.el-radio-button__original-radio:checked + .el-radio-button__inner) {
  border-color: #2563eb;
  color: #fff;
  background: #2563eb;
  box-shadow: -1px 0 0 0 #2563eb;
}

.column-visibility-trigger {
  height: 30px;
  min-height: 30px;
  min-width: 0;
  max-width: min(330px, 34vw);
  gap: 6px;
  overflow: hidden;
  border-color: #dbe3ee;
  background: #fff;
  line-height: 28px;
}
.column-visibility-trigger:hover,
.column-visibility-trigger:focus-visible {
  border-color: #93c5fd;
  color: #1d4ed8;
  background: #f8fbff;
}

:global(.column-visibility-popover) {
  padding: 0 !important;
  border-color: #dbe3ee;
  border-radius: 9px;
  box-shadow: 0 12px 28px rgba(15, 23, 42, 0.14);
}
.column-visibility-panel {
  display: grid;
  gap: 10px;
  padding: 12px;
}
.column-visibility-panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-bottom: 8px;
  border-bottom: 1px solid #edf2f7;
}
.column-visibility-panel-head strong {
  color: #172033;
  font-size: 13px;
  font-weight: 900;
}
.column-visibility-panel-actions { display: inline-flex; align-items: center; gap: 2px; }
.column-visibility-panel-actions :deep(.el-button + .el-button) { margin-left: 0; }
.column-visibility-list {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 5px;
  max-height: 310px;
  overflow-y: auto;
  scrollbar-width: thin;
}
.column-visibility-option {
  display: flex;
  min-width: 0;
  align-items: center;
  justify-content: flex-start;
  gap: 6px;
  padding: 7px 8px;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  color: #334155;
  background: #fff;
  font: inherit;
  font-size: 12px;
  font-weight: 750;
  text-align: left;
  cursor: grab;
  user-select: none;
  transition: border-color .16s ease, color .16s ease, background-color .16s ease, box-shadow .16s ease;
}
.column-visibility-option:hover,
.column-visibility-option:focus-visible {
  border-color: #93c5fd;
  color: #1d4ed8;
  background: #f8fbff;
  outline: none;
}
.column-visibility-option.is-hidden {
  color: #94a3b8;
  background: #f8fafc;
}
.column-visibility-option:active { cursor: grabbing; }
.column-visibility-option.is-dragging { opacity: .2; border-color: #60a5fa; background: #eff6ff; box-shadow: inset 0 0 0 1px #60a5fa; }
.column-sort-move { transition: transform .16s cubic-bezier(.2, .8, .2, 1); }
.column-visibility-option svg { flex: 0 0 auto; color: #2563eb; }
.column-visibility-option.is-hidden svg { color: #94a3b8; }
.column-drag-handle { display: inline-flex; flex: 0 0 auto; align-items: center; justify-content: center; color: #94a3b8; cursor: grab; }
.column-drag-handle:active { cursor: grabbing; }
.column-drag-handle svg { color: currentColor; }
.column-visibility-option > :last-child { margin-left: auto; }
.column-visibility-note {
  padding: 8px 9px;
  border-radius: 6px;
  color: #92400e;
  background: #fffbeb;
  font-size: 11px;
  font-weight: 750;
  line-height: 1.5;
}

.classroom-toolbar .el-button {
  border-radius: 7px;
  font-weight: 800;
}

.classroom-chip-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  align-items: stretch;
  gap: 8px;
  max-height: 360px;
  overflow-x: hidden;
  overflow-y: auto;
  padding: 2px 2px 5px;
  scrollbar-color: #bfcee0 transparent;
  scrollbar-width: thin;
}
.classroom-chip-shell {
  display: flex;
  width: 100%;
  min-height: 64px;
  align-items: stretch;
  overflow: hidden;
  border: 1px solid #d8e2ed;
  border-radius: 10px;
  background: #fff;
  box-shadow: 0 2px 5px rgba(15, 23, 42, 0.035);
  transition: border-color 160ms ease, background-color 160ms ease, box-shadow 160ms ease;
}
.classroom-chip-shell:not(.active) {
  width: min(100%, 420px);
  min-height: 56px;
}
.classroom-chip-shell:not(.active) .classroom-chip-main-row {
  width: 100%;
  flex: 1 1 auto;
  height: 56px;
  align-items: center;
}
.classroom-chip-shell:not(.active) .classroom-name-field {
  justify-content: center;
  padding-top: 0;
}
.classroom-chip-shell.active {
  width: 100%;
  border-color: #2563eb;
  background: #eff6ff;
  box-shadow: 0 0 0 2px #dbeafe;
}
.classroom-chip-shell.active .classroom-chip-main {
  flex: 0 0 clamp(340px, 30vw, 420px);
  min-width: 340px;
  flex-direction: column;
  align-items: stretch;
  box-sizing: border-box;
  padding: 10px 0;
}
.classroom-chip-main {
  display: flex;
  min-width: 0;
  flex: 1 1 auto;
  align-items: center;
}
.classroom-chip-main-row {
  display: grid;
  min-width: 0;
  flex: 0 0 70px;
  height: 70px;
  grid-template-columns: minmax(150px, 1fr) 120px;
  align-items: stretch;
  gap: 8px;
}
.classroom-name-field {
  display: flex;
  min-width: 0;
  flex: 1 1 auto;
  flex-direction: column;
  gap: 4px;
  justify-content: flex-start;
  padding-top: 9px;
}
.chip-field-label {
  display: block;
  color: #7b8582;
  font-size: 10px;
  font-weight: 850;
  line-height: 1.2;
  text-align: center;
  white-space: nowrap;
}
.classroom-chip-shell.active .chip-field-label {
  position: relative;
  top: 8px;
}
.classroom-chip-main-row .classroom-chip {
  width: 100%;
  flex: 1 1 auto;
}
.classroom-info-heading {
  min-height: 36px;
  height: 36px;
  box-sizing: border-box;
  display: flex;
  align-items: center;
  justify-content: center;
  border: 1px solid #d6d8d4;
  border-radius: 7px;
  color: #66716f;
  background: #eef0ed;
  font-size: 12px;
  font-weight: 900;
  letter-spacing: .02em;
}

.classroom-chip {
  display: flex;
  width: 100%;
  min-width: 0;
  min-height: 62px;
  flex: 0 1 auto;
  align-items: center;
  justify-content: flex-start;
  gap: 10px;
  padding: 8px 12px;
  border: 0;
  border-radius: 9px;
  color: #475569;
  background: #fff;
  box-shadow: 0 2px 5px rgba(15, 23, 42, 0.035);
  cursor: pointer;
  transition: border-color 160ms ease, color 160ms ease, background-color 160ms ease, box-shadow 160ms ease;
}
.classroom-chip-shell:not(.active) .classroom-chip { min-height: 54px; }

.classroom-chip:hover {
  border-color: #93c5fd;
  color: #1d4ed8;
  background: #f8fbff;
}

.classroom-chip.active {
  position: relative;
  min-height: 42px;
  height: 42px;
  padding-block: 0;
  justify-content: center;
  color: #1d4ed8;
  background: transparent;
  box-shadow: none;
}

.chip-index {
  display: inline-grid;
  width: 32px;
  height: 32px;
  flex: 0 0 32px;
  place-items: center;
  border: 1px solid #93c5fd;
  border-radius: 9px;
  color: #1d4ed8;
  background: #eff6ff;
  font-size: 12px;
  font-weight: 900;
  line-height: 1;
}
.classroom-chip.active .chip-label-stack {
  width: 100%;
  justify-items: center;
}
.classroom-chip.active .chip-name { text-align: center; }
.classroom-chip.active .chip-index {
  position: absolute;
  left: 12px;
}
.classroom-chip.active .chip-index {
  border-color: #2563eb;
  color: #fff;
  background: #2563eb;
}
.chip-label-stack {
  display: grid;
  min-width: 0;
  max-width: 210px;
  gap: 3px;
  justify-items: start;
}
.chip-name {
  max-width: min(420px, 42vw);
  overflow: hidden;
  color: #172033;
  font-size: 15px;
  font-weight: 850;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.chip-room-count-control {
  display: inline-flex;
  flex: 0 0 auto;
  align-items: center;
  gap: 6px;
  padding: 0 8px 0 2px;
}
.classroom-chip-shell.active .chip-room-count-control {
  flex-direction: column;
  align-items: center;
  gap: 4px;
  justify-content: flex-start;
  padding: 9px 0 0;
  box-sizing: border-box;
}
.classroom-chip-shell.active .chip-room-count-control .chip-field-label { text-align: center; }
.classroom-chip-shell.active .chip-room-count-control :deep(.el-input-number) {
  transform: translateY(3px);
}
.chip-room-count-control > span {
  color: #64748b;
  font-size: 11px;
  font-weight: 800;
  white-space: nowrap;
}
.chip-room-count-control :deep(.el-input-number) { width: 78px; }
.classroom-chip-shell.active .chip-room-count-control :deep(.el-input-number) { width: 100px; }
.chip-room-count-control :deep(.el-input-number .el-input__wrapper) {
  min-height: 28px;
  padding: 0 7px;
  border-radius: 6px;
  box-shadow: 0 0 0 1px #cbdaf0 inset;
}

.classroom-chip small,
.classroom-chip em {
  color: #64748b;
  font-size: 11px;
  font-style: normal;
  font-weight: 700;
  white-space: nowrap;
}

.classroom-chip em {
  padding-left: 9px;
  border-left: 1px solid #dbe3ec;
}

.classroom-chip.active small,
.classroom-chip.active em { color: #315a88; }

.classroom-chip-details {
  display: flex;
  min-width: 0;
  min-height: 0;
  flex: 1 1 auto;
  align-items: stretch;
  justify-content: flex-start;
  gap: 10px;
  padding: 10px 12px 10px 14px;
}
.chip-quote-groups-scroll {
  min-width: 0;
  flex: 1 1 auto;
  overflow-x: auto;
  overflow-y: hidden;
  padding-bottom: 4px;
  scrollbar-color: #b9bbb5 transparent;
  scrollbar-width: thin;
}
.chip-quote-groups-scroll::-webkit-scrollbar { height: 4px; }
.chip-quote-groups-scroll::-webkit-scrollbar-track { border-radius: 999px; background: #eef0ed; }
.chip-quote-groups-scroll::-webkit-scrollbar-thumb { border-radius: 999px; background: #aeb4ae; }
.chip-quote-groups {
  display: grid;
  width: 100%;
  min-width: 1480px;
  grid-template-columns: minmax(720px, 2.25fr) minmax(410px, 1.45fr) minmax(330px, 1.2fr);
  gap: 7px;
}
.chip-quote-group {
  min-width: 0;
  overflow: hidden;
  padding: 0;
  border: 1px solid #d8d9d5;
  border-radius: 8px;
  background: #fafbf9;
}
.chip-quote-group.is-salesperson,
.chip-quote-group.is-dealer,
.chip-quote-group.is-budget {
  border-color: #d3d9d5;
  background: #f8faf8;
}
.chip-group-title {
  display: flex;
  min-height: 36px;
  height: 36px;
  box-sizing: border-box;
  align-items: center;
  justify-content: center;
  margin: 0;
  padding: 0 10px;
  border-bottom: 1px solid #dfe1de;
  color: #66716f;
  background: #eef0ed;
  font-size: 12px;
  font-weight: 900;
  text-align: center;
}
.chip-quote-group.is-dealer .chip-group-title,
.chip-quote-group.is-budget .chip-group-title {
  color: #66716f;
  background: #eef0ed;
}
.chip-group-values {
  display: grid;
  min-height: 70px;
  height: 70px;
  grid-template-columns: repeat(4, minmax(0, 1fr));
}
.chip-quote-group.is-salesperson .chip-group-values {
  grid-template-columns: repeat(7, minmax(0, 1fr));
}
.chip-quote-group.is-dealer .chip-group-values {
  grid-template-columns: repeat(4, minmax(0, 1fr));
}
.chip-quote-group.is-budget .chip-group-values {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}
.chip-quote-metric {
  display: flex;
  flex-direction: column;
  justify-content: center;
  min-width: 0;
  padding: 9px 8px;
  border-left: 1px solid #e2e3df;
  text-align: center;
}
.chip-quote-metric:first-child {
  border-left: 0;
}
.chip-quote-metric > span {
  overflow: hidden;
  color: #7a817f;
  font-size: 10px;
  font-weight: 800;
  line-height: 1.2;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.chip-quote-metric > strong {
  display: block;
  margin-top: 5px;
  color: #3f4a4a;
  font-family: 'SF Mono', 'Cascadia Code', 'Consolas', monospace;
  font-size: 12px;
  font-weight: 900;
  font-variant-numeric: tabular-nums;
  letter-spacing: -.02em;
  white-space: nowrap;
  text-align: center;
}
.chip-quote-metric.is-reference > strong { color: #66716f; }
.chip-quote-controls {
  display: inline-flex;
  flex: 0 0 auto;
  align-items: center;
  gap: 4px;
  align-self: stretch;
}
.chip-quote-actions {
  display: inline-flex;
  align-items: center;
  gap: 2px;
}
.chip-action {
  width: 30px;
  height: 30px;
  padding: 0;
  border: 1px solid transparent;
  border-radius: 6px;
  color: #64748b;
}
.chip-action:hover { color: var(--accent); background: var(--accent-soft); }
.chip-action.is-delete { color: #e11d48; }
.chip-action.is-delete:hover { color: #be123c; background: #fff1f2; }

.classroom-detail-panel {
  overflow: hidden;
  border: 1px solid #dbe5ef;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 7px 20px rgba(15, 47, 84, 0.05);
  animation: classroom-panel-in 180ms ease-out;
}

@keyframes classroom-panel-in {
  from { opacity: 0; transform: translateY(-7px); }
  to { opacity: 1; transform: translateY(0); }
}

.classroom-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 13px 16px;
  background: #f8fafc;
  border-bottom: 1px solid var(--accent-border);
  flex-wrap: wrap;
  gap: 12px;
}
.classroom-header-left {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
}
.classroom-header-right { display: none; }
.classroom-add-product {
  border-radius: 7px;
  font-weight: 800;
}
.classroom-table-tools {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px;
  margin-left: 4px;
  padding: 4px;
  border: 1px solid #dbe3ee;
  border-radius: 10px;
  background: #f8fafc;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, .9);
}
.classroom-icon-wrap {
  width: 36px;
  height: 36px;
  border-radius: 8px;
  background: var(--accent-soft);
  color: var(--accent);
  border: 1px solid var(--accent-border);
  display: flex;
  align-items: center;
  justify-content: center;
}
.classroom-title {
  font-size: 16px;
  font-weight: 900;
  color: var(--text-main);
}
.classroom-header-right {
  display: flex;
  align-items: center;
  gap: 16px;
}
.classroom-stat {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 2px;
}
.classroom-stat.accent .cs-value {
  color: var(--danger);
}
.classroom-stat.reference .cs-value {
  color: #64748b;
}
.cs-label {
  font-size: 11px;
  color: var(--text-sub);
  font-weight: 800;
  letter-spacing: 0;
}
.cs-value {
  font-size: 15px;
  font-weight: 900;
  color: var(--text-main);
  font-family: 'SF Mono', 'Cascadia Code', 'Consolas', monospace;
}
.room-count-input {
  width: 100px;
}
.room-count-input :deep(.el-input__wrapper) {
  border-radius: 6px;
  box-shadow: 0 0 0 1px var(--accent-border) inset;
}

.classroom-category-section {
  padding: 12px 16px 0;
  background: #fff;
}
.classroom-category-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  min-height: 38px;
  margin-bottom: 8px;
}
.classroom-category-heading > div:first-child {
  display: flex;
  align-items: baseline;
  gap: 10px;
  min-width: 0;
}
.classroom-category-heading > div:first-child strong {
  color: #1e293b;
  font-size: 14px;
  font-weight: 750;
}
.classroom-category-heading > div:first-child span {
  overflow: hidden;
  color: #7b8797;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.classroom-category-current {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  padding: 5px 9px;
  border-radius: 5px;
  background: #edf5ff;
  color: #1d4f91;
}
.classroom-category-current small { color: #6b7f99; font-size: 11px; }
.classroom-category-current strong {
  overflow: hidden;
  max-width: 280px;
  font-size: 12px;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.classroom-category-table {
  overflow-x: auto;
  border: 1px solid #dbe5ef;
  border-radius: 6px;
  background: #fff;
  scrollbar-width: thin;
  scrollbar-color: #a9bfd9 transparent;
}
.classroom-category-table-head,
.classroom-primary-category,
.classroom-secondary-category {
  display: grid;
  grid-template-columns: minmax(180px, .8fr) minmax(260px, 1.2fr) 150px 148px;
  align-items: center;
  min-width: 820px;
}
.classroom-category-table-head {
  min-height: 34px;
  border-bottom: 1px solid #dbe5ef;
  background: #f4f7fa;
  color: #657386;
  font-size: 11px;
  font-weight: 700;
}
.classroom-category-table-head > span { padding: 0 12px; }
.classroom-category-table-head > span:nth-child(n + 3) { text-align: center; }
.classroom-category-group + .classroom-category-group { border-top: 1px solid #dbe5ef; }
.classroom-primary-category {
  min-height: 42px;
  background: #f7faff;
  box-shadow: inset 3px 0 0 transparent;
  transition: background-color 120ms ease, box-shadow 120ms ease;
}
.classroom-primary-category.active {
  background: #eaf3ff;
  box-shadow: inset 3px 0 0 #3b82c4;
}
.classroom-secondary-category {
  min-height: 38px;
  border-top: 1px solid #edf1f5;
  background: #fff;
  box-shadow: inset 3px 0 0 transparent;
  transition: background-color 120ms ease, box-shadow 120ms ease;
}
.classroom-secondary-category:hover { background: #f8fbff; }
.classroom-secondary-category.active {
  background: #f0f6fd;
  box-shadow: inset 3px 0 0 #6d9fd0;
}
.classroom-category-select {
  width: 100%;
  min-width: 0;
  height: 100%;
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 0 12px;
  border: 0;
  background: transparent;
  color: #25364a;
  text-align: left;
  cursor: pointer;
}
.classroom-category-select:focus-visible {
  outline: 2px solid #4b8dc9;
  outline-offset: -2px;
}
.classroom-category-select.primary strong { font-size: 13px; font-weight: 750; }
.classroom-category-select.secondary strong {
  overflow: hidden;
  font-size: 12px;
  font-weight: 650;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.classroom-category-code {
  min-width: 30px;
  color: #5e7897;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}
.classroom-primary-category.active .classroom-category-select,
.classroom-secondary-category.active .classroom-category-select { color: #174f8a; }
.classroom-category-primary-summary,
.classroom-category-count,
.classroom-category-actions {
  padding: 0 12px;
  color: #738195;
  font-size: 11px;
}
.classroom-category-primary-summary { text-align: left; }
.classroom-category-count {
  text-align: center;
  white-space: nowrap;
}
.classroom-category-count strong { color: #27496e; font-size: 13px; }
.classroom-category-count span { color: #8b98a8; }
.classroom-category-actions {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
}
.classroom-category-actions :deep(.el-button) {
  min-height: 26px;
  margin-left: 0;
  padding: 4px 8px;
  border-radius: 5px;
  font-size: 11px;
}
.classroom-category-actions :deep(.el-button--danger) {
  width: 28px;
  padding: 4px;
}
.classroom-category-spacer { min-height: 1px; }
.classroom-category-empty {
  min-width: 820px;
  padding: 20px;
  color: #8a96a6;
  font-size: 12px;
  text-align: center;
}

.classroom-body {
  padding: 16px 16px 20px;
}
.classroom-table-category-caption {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-height: 32px;
  padding: 0 2px 7px;
  color: #657386;
  font-size: 11px;
}
.classroom-table-category-caption span { color: #315d8e; font-size: 12px; font-weight: 700; }
.classroom-table-category-caption strong { color: #738195; font-size: 11px; font-weight: 600; }

/* ========== Solution Table ========== */
.solution-table {
  border-radius: 8px;
  overflow: hidden;
  border: 1px solid #eef2f7;
}
.template-detail-table {
  --template-product-image-size: 64px;
  --template-row-hover: #bfdbfe;
  --el-table-row-hover-bg-color: var(--template-row-hover);
}
.template-detail-table .item-img,
.template-detail-table .item-img :deep(.el-image),
.template-detail-table .item-img-pl {
  width: var(--template-product-image-size);
  height: var(--template-product-image-size);
}
.template-detail-table :deep(.el-table__body tr:not(.solution-category-row):hover > td),
.template-detail-table :deep(.el-table__body tr:not(.solution-category-row).hover-row > td) {
  background: var(--template-row-hover) !important;
}
.solution-table :deep(.el-table__header th) {
  position: sticky;
  top: 0;
  z-index: 3;
  height: 48px;
  background: #f8fafc;
  color: #334155;
  font-weight: 700;
  font-size: 13px;
  border-bottom: 1px solid var(--border-color);
  vertical-align: middle;
}
.solution-table :deep(.el-table__header th.is-frozen-column-header) {
  z-index: 9 !important;
  background: #f8fafc !important;
}
.solution-table :deep(.el-table__header th .cell) {
  position: relative;
  min-height: 30px;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0 6px;
  text-align: center;
}
.solution-column-header {
  position: relative;
  width: 100%;
  min-height: 24px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  white-space: nowrap;
}
.solution-column-header > span {
  min-width: 0;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
}
.solution-column-header.has-freeze-toggle > span {
  max-width: calc(100% - 20px);
}
.solution-column-header.has-visibility-toggle > span {
  max-width: calc(100% - 20px);
}
.solution-column-header .column-freeze-toggle {
  position: absolute;
  top: 50%;
  right: 0;
  transform: translateY(-50%);
}
.solution-column-header .column-visibility-toggle {
  position: absolute;
  top: 50%;
  right: 0;
  transform: translateY(-50%);
}
.solution-product-column-header {
  position: relative;
  min-height: 30px;
  width: 100%;
  display: flex;
  align-items: center;
  padding-right: 26px;
  box-sizing: border-box;
}
.solution-product-column-header .column-freeze-toggle {
  position: absolute;
  top: 50%;
  right: 0;
  transform: translateY(-50%);
}
.solution-table :deep(.el-scrollbar__bar.is-horizontal) {
  position: absolute;
  right: 2px;
  bottom: 2px;
  left: 2px;
  z-index: 6;
  display: block;
  height: 5px;
  opacity: 1 !important;
}
.solution-table :deep(.el-scrollbar__bar.is-horizontal .el-scrollbar__thumb) {
  min-width: 64px;
  background: #94a3b8;
  border-radius: 3px;
}
.solution-table :deep(.el-table__header-wrapper) {
  order: 1;
  position: sticky;
  top: 0;
  z-index: 4;
}
.solution-table :deep(.el-table__footer-wrapper) {
  order: 0;
}
.solution-table :deep(.el-table__body-wrapper) {
  order: 2;
  min-height: 0;
}
.solution-table-pagination {
  display: flex;
  min-height: 32px;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
  padding: 4px 4px 0;
  color: #64748b;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}
.solution-table-pagination :deep(.el-pagination) {
  --el-pagination-button-width: 24px;
  --el-pagination-button-height: 24px;
}
.solution-column-filter { position: static; width: 100%; }
.solution-column-filter :deep(.el-input__wrapper) { min-height: 30px; border-radius: 5px; background: #fff; box-shadow: 0 0 0 1px #d8e0e9 inset; }
.solution-column-filter :deep(.el-input__inner) { font-size: 11px; font-weight: 500; text-align: left; }
.column-freeze-toggle {
  display: inline-grid;
  width: 18px;
  height: 18px;
  flex: 0 0 18px;
  place-items: center;
  padding: 0;
  border: 0;
  border-radius: 4px;
  color: #64748b;
  background: transparent;
  opacity: .55;
  cursor: pointer;
  transition: color .16s ease, background-color .16s ease, opacity .16s ease;
}
.solution-table :deep(.el-table__header th:hover) .column-freeze-toggle,
.column-freeze-toggle:hover,
.column-freeze-toggle:focus-visible,
.column-freeze-toggle.active {
  color: #1d4ed8;
  background: #eff6ff;
  opacity: 1;
  outline: none;
}
.column-visibility-toggle {
  display: inline-grid;
  width: 18px;
  height: 18px;
  flex: 0 0 18px;
  place-items: center;
  padding: 0;
  border: 0;
  border-radius: 4px;
  color: #64748b;
  background: transparent;
  opacity: .28;
  cursor: pointer;
  transition: color .16s ease, background-color .16s ease, opacity .16s ease;
}
.solution-table :deep(.el-table__header th:hover) .column-visibility-toggle,
.column-visibility-toggle:hover,
.column-visibility-toggle:focus-visible {
  color: #1d4ed8;
  background: #eff6ff;
  opacity: 1;
  outline: none;
}
.column-visibility-toggle.is-hidden {
  color: #94a3b8;
  background: #f8fafc;
}
.solution-table :deep(.el-table__body tr:hover > td) {
  background: #f8fafc;
}
.solution-table :deep(.el-table__body tr.solution-category-row > td) {
  height: 38px;
  background: #f4f8fc !important;
  border-top: 1px solid #dbe5ef;
  border-bottom: 1px solid #e5edf5;
}
.solution-table :deep(.el-table__body tr.solution-category-child > td) {
  height: 32px;
  background: #fbfcfe !important;
}
.solution-table :deep(.el-table__body tr.solution-category-row > td.solution-category-hidden-cell .cell) {
  min-height: 0;
  height: 0;
  padding: 0 !important;
  overflow: hidden;
  visibility: hidden;
}
.solution-table :deep(.el-table__body tr.solution-category-row > td.solution-category-span-cell),
.solution-table :deep(.el-table__body tr.solution-category-row > td.solution-category-actions-cell) {
  border-right: 0;
}
.solution-table :deep(.el-table__body tr.solution-category-row > td.solution-category-span-cell .cell),
.solution-table :deep(.el-table__body tr.solution-category-row > td.solution-category-actions-cell .cell) {
  width: 100%;
  padding: 4px 12px !important;
  overflow: visible;
}
.classroom-inline-category-row {
  display: flex;
  width: 100%;
  min-width: 0;
  align-items: center;
  gap: 8px;
  color: #334e6f;
  text-align: left;
}
.solution-category-group .classroom-inline-category-row {
  color: #1f4f81;
}
.classroom-inline-category-code {
  flex: 0 0 auto;
  min-width: 28px;
  color: #6d87a3;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}
.classroom-inline-category-row strong {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px;
  font-weight: 750;
}
.classroom-inline-category-count {
  flex: 0 0 auto;
  color: #8191a5;
  font-size: 11px;
  white-space: nowrap;
}
.classroom-inline-category-actions {
  display: flex;
  min-height: 24px;
  align-items: center;
  justify-content: flex-start;
  gap: 8px;
}
.classroom-inline-category-row :deep(.el-button),
.classroom-inline-category-actions :deep(.el-button) {
  min-height: 24px;
  margin-left: 0;
  padding: 3px 7px;
  border-radius: 4px;
  font-size: 11px;
}
.classroom-inline-category-row :deep(.el-button--danger),
.classroom-inline-category-actions :deep(.el-button--danger) {
  width: 26px;
  padding: 3px;
}
.solution-table :deep(.el-table__body td.el-table__cell .cell) {
  text-align: center !important;
}
.solution-table :deep(.el-table__body td.el-table__cell) {
  font-size: 12px;
}
.solution-table :deep(.el-table__body-footer),
.solution-table :deep(.el-table__footer-wrapper) {
  border-top: 0;
  border-bottom: 1px solid #dbeafe;
  box-shadow: 0 3px 10px rgba(15, 23, 42, 0.05);
}
.solution-table :deep(.el-table__body-footer) {
  height: 46px !important;
}
.solution-table :deep(.el-table__footer-wrapper table),
.solution-table :deep(.el-table__body-footer) {
  height: 46px !important;
}
.solution-table :deep(.el-table__footer-wrapper tr),
.solution-table :deep(.el-table__body-footer tr) {
  height: 46px !important;
}
.solution-table :deep(.el-table__footer-wrapper) {
  padding-bottom: 0;
  background: #fff;
  box-sizing: border-box;
}
.solution-table :deep(.el-table__footer-wrapper td.el-table__cell),
.solution-table :deep(.el-table__body-footer td.el-table__cell) {
  height: 42px !important;
  padding: 4px 0 !important;
  border-top: 0;
  background: #f8fbff !important;
  color: #334155;
  font-size: 12px;
  font-weight: 800;
  font-variant-numeric: tabular-nums;
  text-align: center !important;
}
.solution-table :deep(.el-table__footer-wrapper .cell),
.solution-table :deep(.el-table__body-footer .cell) {
  min-height: 26px;
  display: flex;
  align-items: center;
  justify-content: center !important;
  line-height: 18px;
  text-align: center !important;
  white-space: nowrap;
}
.solution-table :deep(.el-table__footer-wrapper td:first-child),
.solution-table :deep(.el-table__body-footer td:first-child) {
  color: #1d4ed8;
}
.solution-table :deep(.el-table__footer-wrapper td:first-child .cell),
.solution-table :deep(.el-table__body-footer td:first-child .cell) {
  display: flex;
  width: 100%;
  min-width: 0;
  min-height: 26px;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 0;
  background: transparent;
  padding: 0 4px;
  box-shadow: none;
  font-size: 12px;
  font-weight: 850;
}
.solution-table :deep(.el-table__footer-wrapper td.summary-money-column .cell),
.solution-table :deep(.el-table__body-footer td.summary-money-column .cell) {
  color: #155eef;
}
.solution-table :deep(.el-table__footer-wrapper td.summary-rate-column .cell),
.solution-table :deep(.el-table__body-footer td.summary-rate-column .cell) {
  color: #16805c;
}
.solution-table :deep(.el-table__footer-wrapper td.summary-quantity-column .cell),
.solution-table :deep(.el-table__body-footer td.summary-quantity-column .cell) {
  color: #243247;
}
.item-product {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}
.item-img,
.item-img :deep(.el-image),
.item-img-pl {
  width: 44px;
  height: 44px;
  flex-shrink: 0;
}
.item-img {
  overflow: hidden;
  border-radius: 8px;
  border: 1px solid var(--accent-border);
  background: #f8fafc;
}
.item-img :deep(.el-image) {
  display: block;
}
.item-img-pl {
  display: flex;
  align-items: center;
  justify-content: center;
  color: #94a3b8;
  background: #f8fafc;
}
.item-img-pl.is-custom-option {
  padding: 3px;
  color: #64748b;
  font-size: 9px;
  font-weight: 700;
  line-height: 1.15;
  text-align: center;
}
.item-main {
  width: 0;
  flex: 1 1 auto;
  min-width: 0;
  display: grid;
  gap: 3px;
  text-align: center;
}
.product-name-line {
  display: grid;
  width: 100%;
  min-width: 0;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 8px;
}
.product-name-content {
  display: flex;
  min-width: 0;
  align-items: center;
  justify-content: flex-start;
  flex-wrap: wrap;
  gap: 5px;
}
.product-link {
  font-weight: 800;
  color: var(--accent);
  min-width: 0;
  justify-content: flex-start;
  text-align: left;
  white-space: normal;
  word-break: break-word;
}
.row-replace-button.el-button {
  flex: 0 0 auto;
  justify-self: end;
  min-height: 22px;
  margin-left: 0;
  padding: 0 7px;
  border-color: #b9cff0;
  border-radius: 4px;
  color: #245f9e;
  background: #f5f9ff;
  font-size: 11px;
  font-weight: 700;
}
.row-replace-button.el-button:hover,
.row-replace-button.el-button:focus-visible {
  border-color: #78a7df;
  color: #174d85;
  background: #eaf3ff;
}
.solution-parameter-trigger {
  min-height: 28px;
  padding: 0 6px;
  font-size: 12px;
  font-weight: 750;
}
:global(.solution-parameter-popper.el-popover) {
  max-width: min(420px, calc(100vw - 28px));
  padding: 0;
  border-color: #dbe5ef;
  border-radius: 7px;
  box-shadow: 0 12px 28px rgba(15, 23, 42, .14);
}
:global(.solution-parameter-preview) {
  max-height: min(420px, 60vh);
  overflow-y: auto;
  padding: 12px 14px;
  overscroll-behavior: contain;
}
:global(.solution-parameter-preview header) {
  display: flex;
  min-height: 30px;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 9px;
  border-bottom: 1px solid #e7edf4;
}
:global(.solution-parameter-preview header strong) {
  min-width: 0;
  overflow: hidden;
  color: #243b53;
  font-size: 14px;
  font-weight: 800;
  text-overflow: ellipsis;
  white-space: nowrap;
}
:global(.solution-parameter-preview header .el-button) {
  flex: 0 0 auto;
  font-size: 13px;
  font-weight: 750;
}
:global(.solution-parameter-preview ol) {
  display: grid;
  gap: 8px;
  margin: 10px 0 0;
  padding: 0;
  list-style: none;
}
:global(.solution-parameter-preview li) {
  display: grid;
  grid-template-columns: 22px minmax(0, 1fr);
  align-items: start;
  gap: 7px;
}
:global(.solution-parameter-preview li > span) {
  display: inline-grid;
  width: 20px;
  height: 20px;
  place-items: center;
  border-radius: 50%;
  color: #52657a;
  background: #edf2f7;
  font-size: 10px;
  font-weight: 800;
}
:global(.solution-parameter-preview li > p) {
  margin: 0;
  color: #334155;
  font-size: 12px;
  line-height: 1.6;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}
:global(.solution-parameter-empty) {
  margin: 14px 0 4px;
  color: #94a3b8;
  font-size: 12px;
  text-align: center;
}
.temp-product-badge {
  flex: 0 0 auto;
  padding: 2px 6px;
  border: 1px solid #fed7aa;
  border-radius: 4px;
  background: #fff7ed;
  color: #c2410c;
  font-size: 11px;
  line-height: 18px;
}
.temp-product-badge.actionable {
  cursor: pointer;
}
.temp-product-badge.actionable:hover {
  border-color: #fb923c;
  background: #ffedd5;
}
.import-unmatched-badge {
  flex: 0 0 auto;
  min-height: 22px;
  padding: 1px 7px;
  border: 1px solid #f2c46d;
  border-radius: 999px;
  color: #a16207;
  background: #fff9e8;
  cursor: pointer;
  font: inherit;
  font-size: 11px;
  line-height: 18px;
  transition: border-color var(--transition), color var(--transition), background-color var(--transition), box-shadow var(--transition);
}
.import-unmatched-badge:hover,
.import-unmatched-badge:focus-visible {
  border-color: #d89b23;
  color: #854d0e;
  background: #fff3c4;
  box-shadow: 0 0 0 3px rgba(234, 179, 8, 0.14);
  outline: none;
}
.import-unmatched-badge.is-parameter {
  border-color: #a9c7ea;
  color: #245f9e;
  background: #eef6ff;
}
.import-unmatched-badge.is-parameter:hover,
.import-unmatched-badge.is-parameter:focus-visible {
  border-color: #5f97cf;
  color: #174d85;
  background: #deedfc;
  box-shadow: 0 0 0 3px rgba(59, 130, 246, .12);
}
.item-remark {
  font-size: 12px;
  color: var(--accent);
  margin-top: 3px;
  display: flex;
  align-items: center;
  gap: 4px;
}
.cell-text {
  color: #475569;
}
.cell-text.muted {
  color: #94a3b8;
}
.cell-price {
  font-weight: 900;
  color: var(--text-main);
  font-family: 'SF Mono', 'Cascadia Code', 'Consolas', monospace;
}
.cell-price.reference {
  color: #64748b;
}
.cell-price.quote {
  color: #1e293b;
}
.cell-price.quote.budget {
  color: var(--danger);
}
.unit-price-cell {
  display: grid;
  justify-items: end;
  gap: 3px;
  line-height: 1.2;
}
.unit-price-cell strong {
  color: var(--text-main);
  font-family: 'SF Mono', 'Cascadia Code', 'Consolas', monospace;
  font-size: 13px;
  font-weight: 900;
  letter-spacing: 0;
  word-break: break-word;
}
.unit-price-cell span {
  color: var(--text-sub);
  font-size: 11px;
  font-weight: 700;
  word-break: break-word;
}
.unit-price-cell.budget strong {
  color: var(--danger);
}
.table-input :deep(.el-input__wrapper) {
  border-radius: 6px;
  box-shadow: 0 0 0 1px #e2e8f0 inset;
}
.table-input {
  width: 100%;
  min-width: 0;
}
.solution-table .table-input :deep(.el-input__inner) { text-align: center; }
.pricing-number-input {
  width: 100%;
  min-width: 0;
  max-width: 112px;
}
.pricing-rate-input { width: 88px; vertical-align: middle; }
.pricing-column-header {
  position: relative;
  width: 100%;
  min-height: 24px;
  min-width: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  white-space: nowrap;
}
.pricing-column-header > span {
  min-width: 0;
  max-width: calc(100% - 44px);
  overflow: hidden;
  text-overflow: ellipsis;
}
.pricing-column-header .column-visibility-toggle {
  position: absolute;
  top: 50%;
  right: 0;
  transform: translateY(-50%);
}
.pricing-lock-button {
  position: absolute;
  top: 50%;
  left: 0;
  width: 18px;
  height: 18px;
  display: inline-grid;
  flex: 0 0 18px;
  place-items: center;
  padding: 0;
  transform: translateY(-50%);
  border: 0;
  border-radius: 4px;
  color: #64748b;
  background: transparent;
  cursor: pointer;
  transition: color .16s ease, background-color .16s ease;
}
.pricing-lock-button:hover:not(:disabled) {
  color: #1d4ed8;
  background: #eff6ff;
}
.pricing-lock-button.unlocked {
  color: #1d4ed8;
  background: #eaf2ff;
}
.pricing-lock-button:disabled {
  opacity: .45;
  cursor: not-allowed;
}
.pricing-number-input :deep(.el-input__wrapper),
.pricing-rate-input :deep(.el-input__wrapper) {
  border-radius: 5px;
  box-shadow: 0 0 0 1px #cbd5e1 inset;
}
.pricing-number-input :deep(.el-input__inner),
.pricing-rate-input :deep(.el-input__inner) { text-align: center; font-variant-numeric: tabular-nums; }
.input-suffix { margin-left: 3px; color: #64748b; font-size: 11px; }
.rate-value { color: #16794a; font-size: 12px; font-weight: 800; font-variant-numeric: tabular-nums; }
.total-quantity { color: #155eef; font-size: 12px; font-variant-numeric: tabular-nums; }
.cell-price.emphasized { color: #155eef; }

/* ========== Empty ========== */
.classrooms-empty {
  background: #fff;
  border: 1px solid var(--accent-border);
  border-radius: 8px;
  box-shadow: var(--card-shadow);
  padding: 48px 24px;
  text-align: center;
}

/* ========== Dialogs ========== */
.modern-dialog :deep(.el-dialog) {
  border-radius: 8px;
  overflow: hidden;
}
.modern-dialog :deep(.el-dialog__header) {
  padding: 20px 24px 16px;
  border-bottom: 1px solid var(--accent-border);
}
.modern-dialog :deep(.el-dialog__body) {
  padding: 24px;
}
.modern-dialog :deep(.el-dialog__footer) {
  padding: 16px 24px 20px;
  border-top: 1px solid var(--accent-border);
}
.item-parameter-editor {
  display: grid;
  gap: 10px;
}
.item-parameter-editor > p {
  margin: 0;
  color: #64748b;
  font-size: 12px;
  line-height: 1.55;
}
.item-parameter-dialog :deep(.el-textarea__inner) {
  min-height: 280px !important;
  color: #243b53;
  font-size: 13px;
  line-height: 1.7;
}
.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
}
:global(.import-parameter-match-dialog.el-dialog) {
  display: flex;
  width: min(900px, calc(100vw - 32px));
  height: min(78vh, 720px);
  max-width: calc(100vw - 32px);
  max-height: calc(100dvh - 32px);
  flex-direction: column;
  margin: max(16px, 6vh) auto 0;
}
:global(.import-parameter-match-dialog.el-dialog > .el-dialog__header),
:global(.import-parameter-match-dialog.el-dialog > .el-dialog__footer) {
  flex: 0 0 auto;
}
:global(.import-parameter-match-dialog.el-dialog > .el-dialog__body) {
  min-height: 0;
  flex: 1 1 auto;
  max-height: none;
  overflow: hidden;
  padding: 14px 20px 12px;
}
.import-parameter-match-body {
  display: flex;
  height: 100%;
  min-height: 0;
  flex-direction: column;
  gap: 10px;
}
.import-parameter-product {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 10px;
  min-height: 36px;
  padding: 7px 10px;
  border: 1px solid #dbe4ee;
  border-radius: 7px;
  background: #f8fafc;
}
.import-parameter-product > span {
  color: #64748b;
  font-size: 11px;
}
.import-parameter-product > strong {
  min-width: 0;
  overflow: hidden;
  color: #243b53;
  font-size: 13px;
  font-weight: 750;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.import-parameter-product > small {
  color: #7b8b9d;
  font-size: 11px;
}
.import-parameter-tabs {
  display: flex;
  width: fit-content;
  min-height: 32px;
  align-items: center;
  gap: 3px;
  padding: 3px;
  border-radius: 7px;
  background: #eef2f7;
}
.import-parameter-tabs > button {
  min-width: 92px;
  height: 28px;
  padding: 0 13px;
  border: 0;
  border-radius: 5px;
  color: #52657a;
  background: transparent;
  font-size: 13px;
  font-weight: 700;
  cursor: pointer;
  transition: color .15s ease, background-color .15s ease, box-shadow .15s ease;
}
.import-parameter-tabs > button:hover { color: #1d4ed8; background: #f8fafc; }
.import-parameter-tabs > button:focus-visible { outline: 2px solid #93c5fd; outline-offset: 1px; }
.import-parameter-tabs > button.active {
  color: #1d4ed8;
  background: #fff;
  box-shadow: 0 1px 2px rgba(15, 23, 42, .09);
}
.import-parameter-diff-toolbar {
  display: flex;
  min-height: 24px;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.import-parameter-diff-legend {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
}
.import-parameter-diff-legend > span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: #64748b;
  font-size: 11px;
}
.import-parameter-diff-legend i {
  width: 9px;
  height: 9px;
  border: 2px solid currentColor;
  border-radius: 3px;
  background: #fff;
}
.import-parameter-diff-legend .is-extra { color: #047857; }
.import-parameter-diff-legend .is-different { color: #b45309; }
.import-parameter-diff-legend .is-missing { color: #be123c; }
.import-parameter-diff-summary {
  flex: 0 0 auto;
  color: #52657a;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}
.import-parameter-selection-toolbar {
  display: flex;
  min-height: 30px;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.import-parameter-selection-toolbar > span {
  color: #52657a;
  font-size: 11px;
}
.import-parameter-selection-toolbar > div { display: flex; align-items: center; gap: 6px; }
.import-parameter-selection-toolbar button {
  min-height: 28px;
  padding: 0 9px;
  border: 1px solid #cbd8e6;
  border-radius: 6px;
  color: #40556d;
  background: #fff;
  font-size: 12px;
  font-weight: 700;
  cursor: pointer;
}
.import-parameter-selection-toolbar button:hover { border-color: #93c5fd; color: #1d4ed8; background: #eff6ff; }
.import-parameter-selection-toolbar button:focus-visible { outline: 2px solid #93c5fd; outline-offset: 1px; }
.import-parameter-compare-scroll {
  min-height: 0;
  flex: 1 1 auto;
  overflow: auto;
  border: 1px solid #dbe4ee;
  border-radius: 7px;
  background: #f8fafc;
  overscroll-behavior: contain;
}
.import-parameter-compare-scroll:focus-visible {
  outline: 2px solid #93c5fd;
  outline-offset: 1px;
}
.import-parameter-compare-table {
  width: 100%;
  min-width: 620px;
  border-spacing: 0;
  table-layout: fixed;
}
.import-parameter-compare-table th {
  position: sticky;
  z-index: 2;
  top: 0;
  padding: 0;
  border-bottom: 1px solid #dbe4ee;
  background: #f4f7fa;
  text-align: left;
}
.import-parameter-compare-table th + th,
.import-parameter-compare-table td + td { border-left: 1px solid #e2e8f0; }
.import-parameter-source-heading {
  display: flex;
  min-height: 48px;
  align-items: center;
  box-sizing: border-box;
  padding: 7px 12px;
}
.import-parameter-source-heading > span {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 1px;
}
.import-parameter-source-heading strong {
  color: #334155;
  font-size: 14px;
  font-weight: 800;
}
.import-parameter-source-heading small { color: #7b8b9d; font-size: 11px; font-weight: 500; }
.import-parameter-compare-table td {
  vertical-align: top;
  padding: 5px;
  border-bottom: 1px solid #e7edf4;
  background: #fff;
}
.import-parameter-compare-table tbody tr:last-child td { border-bottom: 0; }
.import-parameter-diff-item {
  position: relative;
  display: grid;
  min-height: 48px;
  grid-template-columns: 16px 21px minmax(0, 1fr);
  align-content: start;
  align-items: start;
  gap: 7px;
  box-sizing: border-box;
  padding: 8px 9px;
  border: 1px solid transparent;
  border-radius: 6px;
  background: #fff;
}
.import-parameter-diff-item.is-selectable {
  cursor: pointer;
  transition: border-color .15s ease, box-shadow .15s ease;
}
.import-parameter-diff-item.is-selectable:hover { box-shadow: inset 3px 0 0 #93c5fd; }
.import-parameter-diff-item.is-selectable.selected { box-shadow: inset 3px 0 0 #2563eb; }
.import-parameter-diff-item > input {
  width: 15px;
  height: 15px;
  margin: 3px 0 0;
  accent-color: #2563eb;
  cursor: pointer;
}
.import-parameter-item-index {
  display: inline-flex;
  width: 20px;
  height: 20px;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  color: #52657a;
  background: #edf2f7;
  font-size: 10px;
  font-weight: 800;
  font-variant-numeric: tabular-nums;
}
.import-parameter-diff-item > p {
  min-width: 0;
  margin: 0;
  padding-right: 72px;
  color: #243b53;
  font-size: 12px;
  line-height: 1.55;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}
.import-parameter-diff-item > p mark {
  padding: 0 1px;
  border: 1px solid #f59e0b;
  border-radius: 2px;
  color: #854d0e;
  background: #fde68a;
}
.import-parameter-diff-item > em {
  position: absolute;
  top: 7px;
  right: 8px;
  padding: 2px 5px;
  border-radius: 4px;
  font-size: 10px;
  font-style: normal;
  font-weight: 700;
}
.import-parameter-diff-item.empty {
  display: flex;
  align-items: center;
  background: #f8fafc;
}
.import-parameter-diff-item.empty > p { padding-right: 0; color: #94a3b8; }
.import-parameter-compare-table tr.has-excel-extra td:first-child .import-parameter-diff-item {
  border-color: #86d8b7;
  background: #f0fdf7;
}
.import-parameter-compare-table tr.has-excel-extra td:first-child .import-parameter-diff-item > em {
  color: #047857;
  background: #dff7eb;
}
.import-parameter-compare-table tr.is-different .import-parameter-diff-item {
  border-color: #f2c879;
  background: #fffbeb;
}
.import-parameter-compare-table tr.is-different td:first-child .import-parameter-diff-item > em {
  color: #9a5700;
  background: #fef0c7;
}
.import-parameter-compare-table tr.has-archive-missing td:last-child .import-parameter-diff-item {
  border-color: #f3a8b4;
  background: #fff1f2;
}
.import-parameter-compare-table tr.has-archive-missing td:last-child .import-parameter-diff-item > em {
  color: #be123c;
  background: #ffe4e6;
}
.import-parameter-choice-note {
  margin: 0;
  color: #52657a;
  font-size: 11px;
  text-align: right;
}
@media (max-width: 720px) {
  :global(.import-parameter-match-dialog.el-dialog) {
    width: calc(100vw - 24px);
    height: calc(100dvh - 24px);
    max-height: calc(100dvh - 24px);
    margin-top: 12px;
  }
  :global(.import-parameter-match-dialog.el-dialog > .el-dialog__body) { padding: 12px; }
  .import-parameter-product { grid-template-columns: auto minmax(0, 1fr); }
  .import-parameter-product > small { display: none; }
  .import-parameter-tabs { width: 100%; }
  .import-parameter-tabs > button { min-width: 0; flex: 1 1 0; padding: 0 6px; }
  .import-parameter-diff-toolbar { align-items: flex-start; flex-direction: column; gap: 5px; }
  .import-parameter-selection-toolbar { align-items: flex-start; flex-direction: column; }
  .import-parameter-selection-toolbar > div { width: 100%; flex-wrap: wrap; }
}
:global(.import-match-comparison-dialog.el-dialog) {
  display: flex;
  width: min(920px, calc(100vw - 32px));
  height: min(78vh, 720px);
  max-width: calc(100vw - 32px);
  max-height: calc(100dvh - 32px);
  flex-direction: column;
  margin: max(16px, 6vh) auto 0;
}
:global(.import-match-comparison-dialog.el-dialog > .el-dialog__body) {
  min-height: 0;
  flex: 1 1 auto;
  max-height: none;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding: 18px 22px;
}
:global(.import-match-comparison-dialog.el-dialog > .el-dialog__header),
:global(.import-match-comparison-dialog.el-dialog > .el-dialog__footer) {
  flex: 0 0 auto;
}
.import-match-comparison-intro {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 24px minmax(0, 1fr);
  align-items: center;
  gap: 12px;
  padding: 12px 14px;
  border: 1px solid #dbe6f1;
  border-radius: 7px;
  background: #f8fbfe;
}
.import-match-comparison-intro > div {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 3px;
}
.import-match-comparison-intro > div:last-child { text-align: right; }
.import-match-comparison-intro span { color: #718096; font-size: 11px; }
.import-match-comparison-intro strong {
  overflow: hidden;
  color: #243b53;
  font-size: 14px;
  font-weight: 750;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.import-match-comparison-intro > .el-icon { color: #4c78a8; }
.import-match-comparison-toolbar {
  display: flex;
  min-height: 42px;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.import-match-comparison-toolbar p { margin: 0; color: #64748b; font-size: 12px; }
.import-match-comparison-toolbar > div { display: flex; flex: 0 0 auto; gap: 7px; }
.import-match-comparison-toolbar :deep(.el-button) {
  min-height: 32px;
  font-size: 13px;
  font-weight: 700;
}
.import-match-parameter-section {
  display: flex;
  min-height: 0;
  flex-direction: column;
  gap: 8px;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid #e2e8f0;
}
.import-match-parameter-section-head {
  display: flex;
  min-height: 24px;
  align-items: center;
  gap: 10px;
}
.import-match-parameter-section-head > strong {
  color: #40556d;
  font-size: 13px;
  font-weight: 800;
}
.import-match-parameter-section-head > span {
  color: #718096;
  font-size: 11px;
}
.import-match-parameter-section .import-parameter-compare-scroll {
  flex: 0 1 auto;
  max-height: 310px;
}
.import-match-comparison-table {
  overflow: hidden;
  border: 1px solid #dbe4ee;
  border-radius: 7px;
  background: #fff;
}
.import-match-comparison-row {
  display: grid;
  grid-template-columns: 106px minmax(0, 1fr) minmax(0, 1fr);
  border-top: 1px solid #e7edf4;
}
.import-match-comparison-row:first-child { border-top: 0; }
.import-match-comparison-row > div {
  min-width: 0;
  border-left: 1px solid #e7edf4;
}
.import-match-comparison-row > div:first-child { border-left: 0; }
.import-match-comparison-row.is-header {
  min-height: 34px;
  align-items: center;
  background: #f4f7fa;
  color: #53657a;
  font-size: 13px;
  font-weight: 750;
  text-align: center;
}
.import-match-comparison-row.is-header > div { padding: 8px 10px; }
.import-match-field-name {
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 12px 8px;
  color: #40556d;
  background: #fafcfe;
  font-size: 13px;
  font-weight: 750;
  text-align: center;
}
.import-match-value-option {
  display: flex;
  min-height: 76px;
  box-sizing: border-box;
  align-items: flex-start;
  flex-direction: column;
  gap: 7px;
  padding: 10px 12px;
  background: #fff;
  cursor: pointer;
  transition: background-color .15s ease, box-shadow .15s ease;
}
.import-match-value-option:hover { background: #f8fbff; }
.import-match-value-option.selected {
  background: #eff6ff;
  box-shadow: inset 3px 0 0 #3b82f6;
}
.import-match-value-option :deep(.el-radio) { height: 20px; margin-right: 0; }
.import-match-value-option :deep(.el-radio__label) { color: #52657c; font-size: 13px; font-weight: 700; }
.import-match-value-text {
  max-width: 100%;
  overflow-wrap: anywhere;
  color: #243b53;
  font-size: 12px;
  line-height: 1.6;
  white-space: pre-line;
}
.import-match-value-text.empty,
.import-match-empty-value { color: #94a3b8; font-size: 12px; }
.import-match-image-preview {
  width: 100%;
  height: 88px;
  border: 1px solid #e5ebf2;
  border-radius: 5px;
  background: #fff;
}
.import-match-comparison-footer {
  display: flex;
  width: 100%;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
}
.import-match-comparison-footer > span { color: #7a6650; font-size: 11px; }
.import-match-comparison-footer > div { display: flex; gap: 8px; }
:global(.import-parameter-match-dialog.el-dialog > .el-dialog__footer .el-button),
:global(.import-match-comparison-dialog.el-dialog > .el-dialog__footer .el-button) {
  min-height: 34px;
  font-size: 13px;
  font-weight: 700;
}
@media (max-width: 720px) {
  :global(.import-match-comparison-dialog.el-dialog) {
    width: calc(100vw - 24px);
    height: calc(100dvh - 24px);
    max-height: calc(100dvh - 24px);
    margin-top: 12px;
  }
  :global(.import-match-comparison-dialog.el-dialog > .el-dialog__body) { padding: 14px; }
  .import-match-comparison-toolbar { align-items: stretch; flex-direction: column; padding: 10px 0; }
  .import-match-parameter-section-head { align-items: flex-start; flex-direction: column; gap: 2px; }
  .import-match-comparison-row { grid-template-columns: 76px minmax(150px, 1fr) minmax(150px, 1fr); }
  .import-match-comparison-table { overflow-x: auto; }
  .import-match-comparison-table > .import-match-comparison-row { min-width: 560px; }
}
.quick-pricing-dialog :deep(.el-dialog__body) {
  padding: 18px 22px 22px;
}
.quick-pricing-dialog :deep(.el-dialog) {
  max-width: calc(100vw - 32px);
}
.quick-pricing-scope {
  display: flex;
  min-height: 36px;
  align-items: center;
  gap: 8px;
  margin-bottom: 16px;
  padding: 0 10px;
  border-left: 3px solid #2563eb;
  color: #64748b;
  background: #f8fafc;
  font-size: 12px;
}
.quick-pricing-scope strong {
  min-width: 0;
  overflow: hidden;
  color: #172033;
  font-weight: 850;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.quick-pricing-scope em {
  margin-left: auto;
  color: #2563eb;
  font-style: normal;
  font-weight: 800;
  white-space: nowrap;
}
.quick-pricing-form {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}
.quick-pricing-form.is-product-business {
  grid-template-columns: minmax(0, 220px);
}
.quick-pricing-form :deep(.el-form-item) {
  min-width: 0;
  margin-bottom: 0;
}
.quick-pricing-form :deep(.el-form-item__label) {
  padding-bottom: 7px;
  color: #334155;
  font-size: 12px;
  font-weight: 800;
  line-height: 1.3;
}
.quick-rate-input {
  display: flex;
  width: 100%;
  min-width: 0;
  align-items: center;
  gap: 6px;
}
.quick-rate-input :deep(.el-input-number) {
  width: 100%;
  min-width: 0;
}
.quick-rate-input :deep(.el-input__wrapper) {
  border-radius: 6px;
  box-shadow: 0 0 0 1px #cbd5e1 inset;
}
.quick-rate-input :deep(.el-input__inner) {
  text-align: right;
  font-variant-numeric: tabular-nums;
}
.quick-rate-input > span {
  color: #64748b;
  font-size: 12px;
  font-weight: 750;
}
.quick-pricing-hint {
  grid-column: 1 / -1;
  margin: -2px 0 0;
  color: #64748b;
  font-size: 12px;
  line-height: 1.55;
}
.copy-classroom-hint {
  margin-top: -2px;
  padding: 10px 12px;
  border-left: 3px solid #2563eb;
  border-radius: 4px;
  color: #475569;
  background: #f8fbff;
  font-size: 12px;
  line-height: 1.6;
}
.classroom-template-error { display: flex; align-items: center; justify-content: space-between; color: #b91c1c; font-size: 12px; }

/* Search Bar */
.search-bar {
  display: flex;
  gap: 10px;
  margin-bottom: 16px;
}
.search-input {
  flex: 1;
}
.search-catalog-picker {
  width: 360px;
  flex-shrink: 0;
}
.search-table :deep(.el-table__body tr) {
  cursor: pointer;
}
.search-table :deep(.el-table__body tr:hover > td) {
  background: var(--accent-soft);
}

/* Temp Product */
:global(.temp-product-drawer) {
  --product-picker-tabs-height: 72px;
  --accent: #2563eb;
  --accent-dark: #1d4ed8;
  --accent-soft: #eff6ff;
  --accent-border: #e2e8f0;
  --text-main: #111827;
  --text-sub: #64748b;
  --danger: #e11d48;
  --transition: 0.2s cubic-bezier(0.4, 0, 0.2, 1);
  overflow: hidden;
  box-shadow: -18px 0 48px rgba(15, 23, 42, 0.16);
}
:global(.temp-product-drawer.is-second-level-product-drawer) {
  border-left: 1px solid #dbe4f0;
  box-shadow: -28px 0 64px rgba(15, 23, 42, 0.28);
}
:global(.temp-product-drawer .el-drawer__header) {
  flex-shrink: 0;
  margin: 0;
  min-height: 72px;
  padding: 14px 18px;
  border-bottom: 1px solid #e2e8f0;
}
:global(.temp-product-drawer .el-drawer__close-btn) {
  width: 34px;
  height: 34px;
  border-radius: 8px;
  transition: color var(--transition), background-color var(--transition);
}
:global(.temp-product-drawer .el-drawer__close-btn:hover) {
  color: var(--accent);
  background: var(--accent-soft);
}
:global(.temp-product-drawer .el-drawer__body) {
  min-height: 0;
  padding: 0 18px;
  overflow-y: auto;
  scrollbar-width: none;
}
:global(.temp-product-drawer .el-drawer__body::-webkit-scrollbar) {
  display: none;
}
:global(.solution-product-picker-mask) {
  background: rgba(15, 23, 42, 0.34);
}

.product-picker-heading {
  display: grid;
  grid-template-columns: 42px minmax(0, 1fr);
  align-items: center;
  gap: 12px;
  width: 100%;
  padding-right: 10px;
}
.product-picker-icon {
  display: grid;
  width: 42px;
  height: 42px;
  place-items: center;
  border-radius: 8px;
  color: #1d4ed8;
  background: #eff6ff;
}
.product-picker-title {
  min-width: 0;
}
.product-picker-title small {
  display: block;
  color: #64748b;
  font-size: 11px;
}
.product-picker-title h2 {
  margin: 3px 0 5px;
  color: #172033;
  font-size: 17px;
  line-height: 1.3;
}
.product-picker-context {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 10px;
  color: #64748b;
  font-size: 12px;
}
.product-picker-context strong {
  max-width: 45%;
  overflow: hidden;
  padding: 2px 8px;
  border-radius: 5px;
  color: #1d4ed8;
  background: #eff6ff;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.product-picker-context span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.product-picker-switcher {
  position: sticky;
  top: 0;
  z-index: 5;
  box-sizing: border-box;
  height: var(--product-picker-tabs-height);
  margin: 0 -18px;
  display: flex;
  align-items: center;
  padding: 0 20px;
  border-bottom: 1px solid #e2e8f0;
  background: #fff;
  box-shadow: 0 5px 14px rgba(15, 23, 42, 0.05);
}
.product-picker-switcher :deep(.el-segmented) {
  width: min(100%, 480px);
  --el-segmented-item-selected-bg-color: #2563eb;
  --el-segmented-item-selected-color: #fff;
}
.solution-product-picker-drawer :deep(.solution-mall-picker-panel .picker-toolbar),
.solution-product-picker-drawer :deep(.existing-toolbar),
.solution-product-picker-drawer :deep(.crm-picker-toolbar),
.temp-product-panel .temp-picker-toolbar {
  top: var(--product-picker-tabs-height) !important;
  z-index: 4;
  margin-top: 0;
}
.temp-product-panel {
  min-height: calc(100vh - var(--product-picker-tabs-height) - 140px);
}
:global(.temp-create-drawer.el-drawer) {
  max-width: 1120px;
  overflow: hidden;
  border-left: 1px solid #dbe4f0;
  background: #f1f5f9;
  box-shadow: -28px 0 64px rgba(15, 23, 42, 0.28);
}
:global(.temp-create-drawer .el-drawer__body) {
  overflow-y: auto;
  padding: 0;
}
:global(.temp-create-drawer-mask) {
  background: rgba(15, 23, 42, 0.24);
}

.temp-drawer-heading {
  display: grid;
  grid-template-columns: 42px minmax(0, 1fr);
  align-items: center;
  gap: 12px;
  width: 100%;
  padding-right: 10px;
}
.temp-drawer-icon {
  display: grid;
  width: 42px;
  height: 42px;
  place-items: center;
  border-radius: 8px;
  color: #1d4ed8;
  background: #eff6ff;
}
.temp-drawer-title {
  min-width: 0;
}
.temp-drawer-eyebrow,
.temp-drawer-context {
  display: flex;
  align-items: center;
  gap: 10px;
}
.temp-drawer-eyebrow {
  color: #64748b;
  font-size: 11px;
}
.temp-drawer-eyebrow i {
  padding-left: 10px;
  border-left: 1px solid #cbd5e1;
  color: #2563eb;
  font-style: normal;
  font-variant-numeric: tabular-nums;
}
.temp-drawer-title h2 {
  margin: 3px 0 5px;
  color: #172033;
  font-size: 17px;
  line-height: 1.3;
}
.temp-drawer-context {
  min-width: 0;
  color: #64748b;
  font-size: 12px;
}
.temp-drawer-context strong {
  max-width: 45%;
  overflow: hidden;
  padding: 2px 8px;
  border-radius: 5px;
  color: #1d4ed8;
  background: #eff6ff;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.temp-drawer-context span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.temp-picker-shell {
  min-height: 0;
  padding: 0 2px 88px;
}
.temp-picker-toolbar {
  position: sticky;
  top: 0;
  z-index: 3;
  display: grid;
  grid-template-columns: minmax(260px, 1fr) auto;
  align-items: end;
  gap: 12px;
  margin-bottom: 14px;
  padding: 11px 12px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #f8fafc;
  box-shadow: 0 4px 12px rgba(15, 23, 42, 0.035);
}
.temp-toolbar-field {
  display: grid;
  min-width: 0;
  gap: 6px;
}
.temp-toolbar-label {
  color: #475569;
  font-size: 11px;
  font-weight: 600;
}
.temp-product-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  grid-auto-rows: 158px;
  align-content: start;
  gap: 12px;
  min-height: 280px;
}
.temp-product-card {
  display: grid;
  grid-template-columns: 124px minmax(0, 1fr);
  height: 158px;
  overflow: hidden;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
  transition: border-color 180ms ease, box-shadow 180ms ease, transform 180ms ease;
}
.temp-product-card:hover {
  border-color: #bfdbfe;
  box-shadow: 0 10px 24px rgba(37, 99, 235, 0.09);
  transform: translateY(-2px);
}
.temp-product-card.selected {
  border-color: #2563eb;
  background: #f8fbff;
  box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.1);
}
.temp-picker-confirm-bar {
  position: sticky;
  bottom: 0;
  z-index: 4;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-top: 16px;
  padding: 12px 14px;
  border-top: 1px solid #dbe4f0;
  background: #fff;
  box-shadow: 0 -8px 20px rgba(15, 23, 42, 0.06);
}
.temp-picker-confirm-bar span { color: #475569; font-size: 13px; }
.temp-picker-confirm-bar strong { color: #1d4ed8; font-size: 18px; }
.temp-product-image {
  overflow: hidden;
  border-right: 1px solid #eef2f7;
  background: #f8fafc;
}
.temp-product-image :deep(.el-image),
.temp-image-placeholder {
  width: 100%;
  height: 100%;
}
.temp-image-placeholder {
  display: grid;
  place-items: center;
  color: #94a3b8;
  font-size: 30px;
  background: #f8fafc;
}
.temp-product-copy {
  display: flex;
  min-width: 0;
  padding: 13px 14px;
  flex-direction: column;
}
.temp-product-context {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  color: #64748b;
  font-size: 11px;
}
.temp-product-context span {
  max-width: calc(100% - 80px);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.temp-product-context em {
  flex: 0 0 auto;
  padding: 2px 6px;
  border-radius: 4px;
  color: #92400e;
  background: #fffbeb;
  font-style: normal;
}
.temp-product-context em.status-rejected {
  color: #b91c1c;
  background: #fef2f2;
}
.temp-product-context em.status-approved,
.temp-product-context em.status-converted {
  color: #0f766e;
  background: #ecfdf5;
}
.temp-product-copy h3 {
  display: -webkit-box;
  min-height: 40px;
  margin: 7px 0 3px;
  overflow: hidden;
  color: #172033;
  font-size: 14px;
  font-weight: 600;
  line-height: 1.45;
  -webkit-box-orient: vertical;
  line-clamp: 2;
  -webkit-line-clamp: 2;
}
.temp-product-copy p {
  margin: 0 0 10px;
  overflow: hidden;
  color: #64748b;
  font-size: 12px;
  line-height: 1.5;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.temp-product-footer {
  display: flex;
  align-items: end;
  justify-content: space-between;
  gap: 10px;
  margin-top: auto;
}
.temp-product-footer small,
.temp-product-footer strong {
  display: block;
}
.temp-product-footer small {
  color: #94a3b8;
  font-size: 10px;
}
.temp-product-footer strong {
  margin-top: 2px;
  color: #dc2626;
  font-size: 15px;
  font-variant-numeric: tabular-nums;
}
.temp-product-footer :deep(.el-button) {
  min-width: 72px;
}
.temp-product-actions {
  display: flex;
  flex: 0 0 auto;
  gap: 6px;
}
.temp-product-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}
.unified-picker-footer {
  position: sticky;
  bottom: 0;
  z-index: 8;
  display: flex;
  min-height: 68px;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  margin: 0 -18px;
  padding: 11px 18px;
  border-top: 1px solid #dbe4f0;
  background: #fff;
  box-shadow: 0 -10px 24px rgba(15, 23, 42, 0.08);
}
.unified-picker-summary {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 14px;
}
.unified-picker-summary > span {
  flex: 0 0 auto;
  color: #475569;
  font-size: 13px;
}
.unified-picker-summary > span strong {
  color: #1d4ed8;
  font-size: 19px;
}
.unified-picker-sources {
  display: flex;
  min-width: 0;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}
.unified-picker-sources em {
  padding: 3px 7px;
  border-radius: 4px;
  color: #475569;
  background: #f1f5f9;
  font-size: 11px;
  font-style: normal;
  white-space: nowrap;
}
.unified-picker-footer :deep(.el-button) {
  min-width: 190px;
  flex: 0 0 auto;
}
.solution-product-picker-drawer :deep(.solution-mall-picker-panel .picker-shell),
.solution-product-picker-drawer :deep(.cart-solution-panel),
.solution-product-picker-drawer :deep(.crm-picker-panel),
.solution-product-picker-drawer :deep(.existing-picker) {
  padding-bottom: 88px;
}
.temp-pick-empty {
  grid-column: 1 / -1;
  display: grid;
  min-height: 320px;
  place-items: center;
}

@media (max-width: 720px) {
  .unified-picker-footer {
    align-items: stretch;
    flex-direction: column;
    gap: 8px;
  }
  .unified-picker-summary {
    align-items: flex-start;
    flex-direction: column;
    gap: 5px;
  }
  .unified-picker-footer :deep(.el-button) {
    width: 100%;
  }
}
.temp-preview {
  display: flex;
  flex-direction: column;
  overflow-y: auto;
}
.temp-preview-img,
.temp-preview-img :deep(.el-image),
.temp-preview-pl {
  width: 100%;
  height: 170px;
}
.temp-preview-img {
  overflow: hidden;
  background: #f8fafc;
  border-bottom: 1px solid var(--accent-border);
}
.temp-preview-head {
  padding: 13px 14px 10px;
}
.temp-preview-head h3 {
  margin: 8px 0 6px;
  color: var(--text-main);
  font-size: 18px;
  line-height: 1.25;
  font-weight: 900;
}
.temp-preview-head p {
  margin: 0;
  color: var(--text-sub);
  font-size: 12px;
  line-height: 1.6;
}
.temp-preview-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
  padding: 0 14px 12px;
}
.temp-preview-grid div {
  min-width: 0;
  padding: 9px;
  border: 1px solid #edf2f7;
  border-radius: 8px;
  background: #f8fafc;
}
.temp-preview-grid span,
.temp-preview-grid strong {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.temp-preview-grid span {
  color: var(--text-sub);
  font-size: 11px;
  font-weight: 800;
}
.temp-preview-grid strong {
  margin-top: 4px;
  color: var(--text-main);
  font-size: 13px;
  font-weight: 900;
}
.temp-preview-note {
  display: grid;
  gap: 5px;
  padding: 0 14px 12px;
  color: var(--text-sub);
  font-size: 12px;
  line-height: 1.5;
}
.temp-preview-actions {
  display: grid;
  gap: 8px;
  margin: auto 14px 14px;
}
.temp-preview-actions .el-button {
  width: 100%;
  margin: 0;
  border-radius: 8px;
  font-weight: 900;
}
.temp-preview-add {
  border-radius: 8px;
  font-weight: 900;
  background: var(--accent);
  border-color: var(--accent);
}
.temp-preview-empty {
  min-height: 430px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 24px;
  text-align: center;
  color: var(--text-sub);
}
.temp-preview-empty .el-icon {
  color: var(--accent);
  font-size: 34px;
}
.temp-preview-empty strong {
  color: var(--text-main);
  font-size: 16px;
  font-weight: 900;
}
.temp-preview-empty span {
  font-size: 12px;
  line-height: 1.6;
}
.temp-create-head {
  margin-bottom: 14px;
  padding: 13px 15px;
  border: 1px solid var(--accent-border);
  border-radius: 8px;
  background: #f8fafc;
}
.temp-create-head strong,
.temp-create-head span {
  display: block;
}
.temp-create-head strong {
  color: var(--text-main);
  font-size: 15px;
  font-weight: 900;
}
.temp-create-head span {
  margin-top: 4px;
  color: var(--text-sub);
  font-size: 12px;
  font-weight: 700;
}
.temp-quick-form :deep(.el-form-item__label) {
  color: #334155;
  font-weight: 800;
}
.temp-quick-form :deep(.el-input__wrapper),
.temp-quick-form :deep(.el-textarea__inner),
.temp-quick-form :deep(.el-input-number .el-input__wrapper) {
  border-radius: 8px;
  box-shadow: 0 0 0 1px #e2e8f0 inset;
}
.temp-thumb {
  width: 42px;
  height: 42px;
  border-radius: 8px;
  object-fit: cover;
}
.temp-thumb-placeholder {
  width: 42px;
  height: 42px;
  border-radius: 8px;
  background: #f8fafc;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #94a3b8;
}
.temp-create-footer {
  text-align: right;
  margin-top: 16px;
  padding-top: 16px;
  border-top: 1px solid var(--accent-border);
}
.temp-unit-picks {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}
.temp-unit-picks button {
  height: 24px;
  min-width: 38px;
  padding: 0 9px;
  border: 1px solid #e2e8f0;
  border-radius: 999px;
  background: #fff;
  color: #64748b;
  font-size: 12px;
  font-weight: 800;
  cursor: pointer;
  transition: all var(--transition);
}
.temp-unit-picks button:hover,
.temp-unit-picks button.on {
  color: #fff;
  border-color: var(--accent);
  background: var(--accent);
}
.temp-more-toggle {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 14px;
  border: 1px dashed var(--accent-border);
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.82);
  color: var(--text-main);
  cursor: pointer;
  transition: all var(--transition);
}
.temp-more-toggle:hover,
.temp-more-toggle.open {
  border-color: #dbeafe;
  background: var(--accent-soft);
}
.temp-more-toggle span {
  display: grid;
  gap: 3px;
  text-align: left;
}
.temp-more-toggle strong {
  color: var(--accent-dark);
  font-size: 14px;
  font-weight: 900;
}
.temp-more-toggle small {
  color: var(--text-sub);
  font-size: 12px;
  font-weight: 700;
}
.temp-more-toggle em {
  flex-shrink: 0;
  padding: 5px 10px;
  border-radius: 999px;
  background: #fff;
  color: var(--accent);
  font-size: 12px;
  font-style: normal;
  font-weight: 900;
}
.temp-spec-editor {
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: 100%;
}
.temp-spec-line {
  display: grid;
  grid-template-columns: minmax(150px, 0.42fr) minmax(220px, 1fr) auto;
  gap: 8px;
  align-items: center;
}
.temp-add-spec {
  align-self: flex-start;
  border-radius: 7px;
  font-weight: 800;
}
.temp-attrs-editor {
  display: flex;
  flex-direction: column;
  gap: 10px;
  width: 100%;
}
.temp-attrs-hint {
  padding: 10px 12px;
  border: 1px solid var(--accent-border);
  border-radius: 8px;
  background: var(--accent-soft);
  color: var(--accent-dark);
  font-size: 12px;
  font-weight: 800;
}
.temp-attr-card {
  padding: 12px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #f8fafc;
}
.temp-attr-head {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 8px;
  margin-bottom: 10px;
}
.temp-attr-options {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.temp-attr-line {
  display: grid;
  grid-template-columns: 52px minmax(0, 1fr) auto;
  gap: 8px;
  align-items: center;
}
.temp-attr-line span {
  color: var(--text-sub);
  font-size: 12px;
  font-weight: 900;
}
.temp-img-row {
  display: flex;
  align-items: center;
  gap: 10px;
}
.temp-img-preview {
  width: 64px;
  height: 64px;
  border-radius: 10px;
  object-fit: cover;
  border: 1px solid var(--accent-border);
  flex-shrink: 0;
}

.customization-cell { display: flex; align-items: center; justify-content: center; gap: 4px; }
.customization-cell :deep(.el-button + .el-button) { margin-left: 0; }
.option-selection-detail { display: grid; gap: 12px; }
.option-selection-summary { padding: 10px 12px; border: 1px solid #bfdbfe; border-radius: 6px; color: #1e3a8a; background: #eff6ff; font-size: 13px; line-height: 1.6; }
.option-selection-groups { display: grid; gap: 8px; }
.option-selection-group { display: grid; grid-template-columns: 120px minmax(0, 1fr); align-items: center; gap: 8px; min-height: 36px; padding: 6px 10px; border-bottom: 1px solid #eef2f7; }
.option-selection-group strong { color: #64748b; font-size: 12px; }
.option-selection-group span { color: #1f2937; font-size: 13px; }
.option-selection-group em { margin-left: 8px; color: #ef4444; font-size: 11px; font-style: normal; }
.option-selection-empty { padding: 28px 12px; color: #94a3b8; text-align: center; }
.hidden-file-input { display: none; }
.upload-tip { margin-left: 10px; color: #64748b; font-size: 12px; }
.quote-customization-drop { min-height: 42px; justify-content: flex-start; padding: 0 12px; }
.quote-customization-drop :deep(strong) { color: #2563eb; font-size: 12px; font-weight: 800; }
.customization-files { width: 100%; display: grid; gap: 6px; margin-top: 10px; }
.customization-file { min-height: 56px; display: grid; grid-template-columns: 48px minmax(0, 1fr) auto auto; align-items: center; gap: 10px; padding: 5px 8px; border: 1px solid #e2e8f0; border-radius: 6px; background: #f8fafc; }
.customization-file-image { width: 48px; height: 44px; border: 1px solid #e2e8f0; border-radius: 5px; cursor: zoom-in; }
.customization-file-type { display: inline-flex; width: 40px; height: 40px; align-items: center; justify-content: center; border-radius: 5px; color: #64748b; background: #e2e8f0; font-size: 11px; }
.customization-files a { overflow: hidden; color: #2563eb; font-size: 13px; text-overflow: ellipsis; white-space: nowrap; }
.customization-files span { color: #64748b; font-size: 11px; }

/* ========== Responsive ========== */
@media (max-width: 1024px) {
  .temp-product-grid {
    grid-template-columns: 1fr;
  }

  .classroom-header {
    flex-direction: column;
    align-items: flex-start;
  }
  .classroom-header-right {
    width: 100%;
    justify-content: flex-start;
    flex-wrap: wrap;
  }
  .classroom-toolbar {
    align-items: stretch;
    flex-direction: column;
  }
  .toolbar-right {
    justify-content: flex-start;
  }
  .classroom-chip-shell {
    flex-wrap: wrap;
  }
  .classroom-chip-shell:not(.active) {
    width: 100%;
  }
  .classroom-chip-main {
    width: 100%;
  }
  .classroom-chip-shell.active .classroom-chip-main {
    width: 100%;
    min-width: 0;
    flex: 0 0 auto;
  }
  .classroom-chip-shell.active .classroom-chip-main-row {
    width: 100%;
  }
  .classroom-chip-shell.active .classroom-chip-details {
    width: 100%;
    min-height: 126px;
    flex: 1 1 auto;
  }
  .classroom-chip {
    width: 100%;
  }
  .classroom-chip-details {
    width: 100%;
    min-width: 0;
    flex-basis: auto;
    flex-wrap: wrap;
    justify-content: flex-start;
    border-top: 1px solid #bfdbfe;
    border-left: 0;
  }
  .chip-quote-groups-scroll {
    width: 100%;
    flex-basis: 100%;
  }
  .chip-quote-groups {
    width: max-content;
    min-width: 1480px;
    grid-template-columns: minmax(720px, 2.25fr) minmax(410px, 1.45fr) minmax(330px, 1.2fr);
  }
  .chip-quote-controls {
    width: 100%;
    justify-content: flex-end;
  }
  .temp-pick-shell {
    height: auto;
    min-height: 100%;
    grid-template-columns: 1fr;
  }

  .temp-preview {
    min-height: 0;
  }

  .temp-spec-line {
    grid-template-columns: 1fr;
  }

  .temp-attr-head,
  .temp-attr-line {
    grid-template-columns: 1fr;
  }

  .classroom-chip-shell.active .classroom-chip-main {
    padding-inline: 8px;
  }
}

@media (max-width: 767px) {
  .summary-actions {
    left: 0 !important;
    width: 100vw;
  }
}

@media (max-width: 640px) {
  :global(.temp-product-drawer) {
    width: 94vw !important;
    border-radius: 10px 0 0 10px;
  }

  :global(.temp-product-drawer .el-drawer__header) {
    padding: 15px 16px;
  }

  :global(.temp-product-drawer .el-drawer__body) {
    padding: 12px 14px 16px;
  }

  .page-header {
    align-items: flex-start;
  }

  .tabs-nav {
    width: 100%;
  }

  .tab-item {
    flex: 1;
    text-align: center;
  }

  .actions-left,
  .actions-right {
    width: auto;
  }

  .summary-actions { padding-inline: 12px; }

  .preview-selector { align-items: flex-start; flex-direction: column; }
  .preview-checkboxes { width: 100%; }
  .preview-checkboxes :deep(.el-checkbox) { flex: 1; justify-content: center; }

  .search-bar {
    flex-direction: column;
  }

  .search-catalog-picker {
    width: 100%;
  }
}

/* Quote overview layout: one compact horizontal strip with a shared bottom scrollbar. */
.integration-quote-overview {
  grid-template-columns: minmax(300px, 1.16fr) minmax(230px, .92fr) minmax(230px, .92fr) minmax(260px, .96fr);
  min-width: 1080px;
  align-items: stretch;
}
.quote-overview.is-integration { overflow-x: auto; scrollbar-width: thin; scrollbar-color: #aebfd2 transparent; }
.quote-overview.is-integration::-webkit-scrollbar { height: 4px; }
.quote-overview.is-integration::-webkit-scrollbar-thumb { border-radius: 999px; background: #aebfd2; }
.integration-quote-column { display: contents; }
.integration-quote-overview > .integration-quote-column > .integration-section-heading {
  grid-column: 1;
  grid-row: 1;
}
.integration-quote-overview > .integration-quote-column > .integration-target-grid {
  grid-column: 1;
  grid-row: 2;
}
.integration-quote-overview > .integration-quote-column > .integration-section-heading.actual-heading {
  grid-column: 1;
  grid-row: 3;
}
.integration-quote-overview > .integration-quote-column > .integration-actual-grid {
  grid-column: 1;
  grid-row: 4;
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
.integration-quote-overview > .integration-quote-column > .integration-actual-grid .integration-difference-card {
  grid-column: 1 / -1;
}
.quote-target-groups { display: contents; margin-top: 0; }
.quote-target-group {
  grid-row: 1 / span 4;
  display: flex;
  flex-direction: column;
  min-height: 100%;
}
.quote-target-group.is-dealer { grid-column: 2; }
.quote-target-group.is-salesperson { grid-column: 3; }
.quote-target-actual { margin-top: auto; }
.integration-quote-overview > .integration-structure-column {
  grid-column: 4;
  grid-row: 1 / span 4;
}
.product-quote-overview { overflow-x: auto; scrollbar-width: thin; scrollbar-color: #aebfd2 transparent; }
.product-quote-overview::-webkit-scrollbar { height: 4px; }
.product-quote-overview::-webkit-scrollbar-thumb { border-radius: 999px; background: #aebfd2; }
.product-quote-overview .integration-quote-overview {
  grid-template-columns: minmax(300px, 1.16fr) minmax(260px, 1fr) minmax(260px, .96fr);
  min-width: 900px;
}
.product-quote-overview .quote-target-group.is-salesperson { grid-column: 2; }
.product-quote-overview > .integration-quote-overview > .integration-structure-column { grid-column: 3; }

/* 方案报价总览采用表格式横向长条：列宽固定，内容不足时只在底部横向滚动。 */
.quote-overview.is-integration {
  overflow: hidden;
}
.quote-overview-scroll {
  width: 100%;
  min-width: 0;
  overflow-x: auto;
  overflow-y: hidden;
  scrollbar-width: thin;
  scrollbar-color: #9eb3c9 transparent;
}
.quote-overview-scroll::-webkit-scrollbar { height: 3px; }
.quote-overview-scroll::-webkit-scrollbar-track { background: transparent; }
.quote-overview-scroll::-webkit-scrollbar-thumb { border-radius: 999px; background: #9eb3c9; }
.quote-overview-table {
  --quote-line: #d9e4ef;
  --quote-head: #eaf3fb;
  --quote-blue: #255f91;
  width: max-content;
  min-width: 1260px;
  overflow: hidden;
  border: 1px solid var(--quote-line);
  border-radius: 6px;
  color: #40566e;
  background: #fff;
}
.quote-overview-table.is-product-business { min-width: 720px; }
.quote-table-row {
  display: grid;
  grid-template-columns: minmax(320px, 1.15fr) minmax(270px, .92fr) minmax(270px, .92fr) minmax(400px, 1.25fr);
  min-height: 54px;
  border-top: 1px solid var(--quote-line);
}
.quote-overview-table.is-product-business .quote-table-row {
  grid-template-columns: minmax(320px, 1.15fr) minmax(270px, .92fr);
}
.quote-table-row:first-child { border-top: 0; }
.quote-table-head {
  min-height: 29px;
  background: var(--quote-head);
}
.quote-table-stub,
.quote-table-heading,
.quote-table-cell {
  min-width: 0;
  border-left: 1px solid var(--quote-line);
}
.quote-table-row > :first-child { border-left: 0; }
.quote-table-stub { display: none; }
.quote-table-heading {
  display: flex;
  align-items: center;
  padding: 4px 9px;
  color: var(--quote-blue);
  font-size: 11px;
  font-weight: 900;
  white-space: nowrap;
}
.quote-table-cell {
  display: grid;
  align-items: center;
  gap: 7px;
  padding: 6px 9px;
  background: #fff;
}
.quote-table-cell:not(.quote-structure-cell):not(.quote-ratio-cell):not(.quote-difference-cell) {
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 9px;
}
.quote-cell-field,
.quote-value-field {
  display: flex;
  flex-direction: column;
  min-width: 0;
  align-items: stretch;
  gap: 2px;
}
.quote-cell-field > span,
.quote-value-field > span,
.quote-structure-metric > span,
.quote-difference-cell > span,
.quote-difference-item > span {
  min-width: 0;
  overflow: hidden;
  color: #71859b;
  font-size: 9px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.quote-cell-field :deep(.el-input-number) { width: 100%; min-width: 0; }
.quote-cell-field :deep(.el-input__wrapper) {
  min-height: 27px;
  padding: 0 6px;
  border-radius: 4px;
  box-shadow: 0 0 0 1px #c7d7e7 inset;
}
.quote-cell-field :deep(.el-input__inner) {
  color: #244d72;
  font-size: 12px;
  font-weight: 850;
  text-align: center;
  font-variant-numeric: tabular-nums;
}
.quote-value-field strong,
.quote-difference-cell strong,
.quote-difference-item strong,
.quote-structure-metric strong {
  min-width: 0;
  overflow: hidden;
  color: #2d5b82;
  font-size: 12px;
  font-weight: 900;
  text-overflow: ellipsis;
  white-space: nowrap;
  text-align: center;
  font-variant-numeric: tabular-nums;
}
.quote-value-field strong { color: #1f6e61; }
.quote-structure-cell {
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 0;
  padding-inline: 6px;
}
.quote-structure-cell.own { background: #fbfdff; }
.quote-structure-cell.cooperative { background: #fcfdfd; }
.quote-structure-metric {
  min-width: 0;
  padding: 0 7px;
  border-left: 1px solid #e5edf4;
}
.quote-structure-metric:first-child { padding-left: 2px; border-left: 0; }
.quote-structure-metric strong {
  display: block;
  margin-top: 3px;
}
.quote-structure-metric strong.negative,
.quote-difference-cell strong.negative,
.quote-difference-item strong.negative { color: #c2413a; }
.quote-table-difference-row { min-height: 43px; }
.quote-difference-cell {
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 9px;
  justify-items: center;
  background: #f8fbfe;
}
.quote-difference-cell > strong { color: #15745d; }
.quote-difference-item {
  display: flex;
  min-width: 0;
  align-items: center;
  justify-content: center;
  gap: 4px;
}
.quote-difference-item strong { color: #15745d; }
.quote-difference-item em {
  overflow: hidden;
  color: #99a8b7;
  font-size: 10px;
  font-style: normal;
  text-align: right;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.quote-ratio-cell {
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 5px;
  padding: 6px 10px;
  background: #f8fbfe;
}
.quote-ratio-cell .structure-share-bar { margin: 0; }
.quote-ratio-cell .structure-share-legend { width: 100%; }
.quote-ratio-cell .structure-share-legend span { font-size: 10px; }
.quote-ratio-cell .structure-share-legend b { font-size: 10px; }
.quote-overview-table .discount-input,
.quote-overview-table .target-rate-input { min-width: 0; }
.quote-overview-table .discount-input b,
.quote-overview-table .target-rate-input b { flex: 0 0 auto; font-size: 10px; }

/* 汇总和教室气泡的折叠态保持同一组紧凑尺寸，展开内容减少纵向占用。 */
.classroom-total-bubble.is-collapsed {
  width: min(100%, 526px);
  min-height: 56px;
  padding: 8px 10px;
}
.classroom-total-bubble.is-collapsed .quote-overview-toggle-row {
  min-height: 38px;
}
.classroom-chip-shell:not(.active) {
  width: min(100%, 526px);
  min-height: 70px;
}
.classroom-chip-shell:not(.active) .classroom-chip-main-row {
  height: 68px;
}
.classroom-chip-shell:not(.active) .classroom-chip {
  min-height: 66px;
}
.classroom-chip-actions {
  display: inline-flex;
  min-width: 0;
  flex: 0 0 auto;
  align-items: center;
  gap: 6px;
  padding-right: 7px;
}
.classroom-bubble-toggle {
  display: inline-flex;
  min-height: 26px;
  align-items: center;
  gap: 2px;
  padding: 0 5px;
  border-radius: 5px;
  color: #60758d;
  font-size: 10px;
  font-weight: 800;
}
.classroom-bubble-toggle:hover,
.classroom-bubble-toggle:focus-visible {
  color: #1d4ed8;
  background: #eff6ff;
}
.classroom-chip-shell.active .classroom-chip-actions {
  flex-direction: column;
  justify-content: center;
  gap: 1px;
  padding-right: 5px;
}
.classroom-chip-shell.active .chip-room-count-control {
  gap: 2px;
  padding: 0;
}
.classroom-chip-shell.active .chip-room-count-control :deep(.el-input-number) {
  transform: none;
}
.classroom-chip-shell.active .classroom-bubble-toggle {
  min-height: 22px;
  padding-inline: 4px;
}
.classroom-chip-shell.active .classroom-chip-main {
  padding-block: 6px;
}
.classroom-chip-shell.active .classroom-chip-main-row {
  flex-basis: 56px;
  height: 56px;
  grid-template-columns: minmax(170px, 1fr) 146px;
}
.classroom-chip-shell.active .classroom-info-heading {
  min-height: 28px;
  height: 28px;
  font-size: 11px;
}
.classroom-chip-shell.active .chip-field-label {
  position: relative;
  top: 0;
  z-index: 3;
  line-height: 16px;
}
.classroom-chip-shell.active .chip-room-count-control {
  min-width: 136px;
  padding: 1px 4px 0;
  gap: 3px;
  justify-content: center;
  position: relative;
  z-index: 2;
}
.classroom-chip-shell.active .chip-room-count-control :deep(.el-input-number) {
  width: 108px;
  margin-top: 0;
  transform: none;
}
.classroom-chip-shell.active .classroom-chip.active {
  min-height: 34px;
  height: 34px;
}
.classroom-chip-details {
  gap: 6px;
  padding: 6px 8px 6px 10px;
}
.chip-group-title {
  min-height: 28px;
  height: 28px;
  font-size: 11px;
}
.chip-group-values {
  min-height: 56px;
  height: 56px;
}
.chip-quote-metric {
  padding: 5px 6px;
}
.chip-quote-metric > strong {
  margin-top: 2px;
  font-size: 11px;
}
.chip-quote-controls { gap: 2px; }
.classroom-chip-shell.active .chip-quote-controls {
  flex-direction: column;
  align-items: center;
  justify-content: flex-start;
  gap: 4px;
  padding-top: 0;
}
.classroom-chip-shell.active .chip-quote-controls .classroom-bubble-toggle {
  flex: 0 0 auto;
  margin: 0;
}
.classroom-chip-shell.active .chip-quote-actions {
  flex: 0 0 auto;
}

/* 集成业务教室总览：目标、方案和每个教室统一成一张横向表。 */
.classroom-overview-panel {
  display: grid;
  margin: 0 0 8px;
  padding: 5px;
  border: 1px solid #c8d8e8;
  border-radius: 8px;
  background: #f6f9fc;
  box-shadow: 0 4px 14px rgba(31, 85, 145, .06);
}
.classroom-overview-scroll { min-width: 0; overflow-x: auto; overflow-y: hidden; scrollbar-width: thin; scrollbar-color: #9eb3c9 transparent; }
.classroom-overview-scroll::-webkit-scrollbar { width: 0; height: 2px; }
.classroom-overview-scroll::-webkit-scrollbar-track { background: transparent; }
.classroom-overview-scroll::-webkit-scrollbar-thumb { min-height: 2px; border-radius: 999px; background: #9eb3c9; }
.classroom-overview-table { --classroom-overview-info-width: 480px; --classroom-salesperson-width: 760px; --classroom-admin-cost-width: 0px; --classroom-auxiliary-width: 0px; width: max-content; min-width: calc(var(--classroom-overview-info-width) + var(--classroom-salesperson-width) + var(--classroom-admin-cost-width) + var(--classroom-auxiliary-width) + 920px); overflow: hidden; border: 1px solid #d3e0ec; border-radius: 6px; background: #fff; }
.classroom-overview-row { display: grid; grid-template-columns: var(--classroom-overview-info-width) calc(var(--classroom-salesperson-width) + var(--classroom-admin-cost-width) + var(--classroom-auxiliary-width)) 500px 420px; min-height: 48px; border-top: 1px solid #dbe5ef; }
.classroom-overview-table.has-admin-prices { --classroom-admin-cost-width: 220px; }
.classroom-overview-table.has-auxiliary-fees { --classroom-auxiliary-width: 110px; }
.classroom-overview-row:first-child { border-top: 0; }
.classroom-overview-target-row,
.classroom-overview-total-row,
.classroom-overview-room-row { min-height: 38px; }
.classroom-overview-header { min-height: 25px; background: #eaf3fb; }
.classroom-overview-metric-header { min-height: 27px; background: #f5f9fd; }
.classroom-overview-room, .classroom-overview-cell, .classroom-overview-group { min-width: 0; border-left: 1px solid #dbe5ef; }
.classroom-overview-row > :first-child { border-left: 0; }
.classroom-overview-room { display: flex; min-width: 0; align-items: center; gap: 5px; overflow: hidden; padding: 4px 7px; color: #536b83; background: #f7fafc; }
.classroom-overview-header .classroom-overview-room { justify-content: center; color: #285e8f; background: #eaf3fb; font-size: 11px; font-weight: 900; }
.classroom-overview-group { display: flex; align-items: center; justify-content: center; padding: 5px 8px; color: #285e8f; font-size: 11px; font-weight: 900; }
.classroom-overview-metric-header .classroom-overview-room { background: #f5f9fd; }
.classroom-overview-metric-header .classroom-room-group { background: #f5f9fd; }
.classroom-metric-header-label { min-width: 0; padding: 0 5px; color: #71859b; font-size: 9px; font-weight: 800; line-height: 1.2; text-align: center; white-space: normal; }
.classroom-overview-room strong { overflow: hidden; color: #294f73; font-size: 12px; font-weight: 900; text-overflow: ellipsis; white-space: nowrap; }
.classroom-overview-room small { display: block; margin-top: 2px; overflow: hidden; color: #8092a6; font-size: 9px; text-overflow: ellipsis; white-space: nowrap; }
.classroom-overview-target-row { background: #fbfdff; }
.classroom-overview-total-row { background: #f4fbf8; }
.classroom-overview-target-row .classroom-overview-room,
.classroom-overview-total-row .classroom-overview-room { flex-direction: column; align-items: center; justify-content: center; gap: 2px; text-align: center; }
.classroom-overview-target-row .classroom-overview-room strong,
.classroom-overview-total-row .classroom-overview-room strong { width: 100%; font-size: 13px; text-align: center; }
.classroom-overview-target-row .classroom-overview-room strong { color: #315d84; }
.classroom-overview-total-row .classroom-overview-room strong { color: #18765f; }
.classroom-overview-cell { display: grid; min-width: 0; align-items: center; gap: 4px; padding: 2px 4px; }
.classroom-overview-target-row .classroom-overview-cell,
.classroom-overview-total-row .classroom-overview-cell,
.classroom-overview-room-row .classroom-overview-cell { padding-top: 2px; padding-bottom: 2px; }
.classroom-target-metric-group { align-items: stretch; gap: 0; padding: 2px 1px; background: #fbfdff; }
.classroom-target-salesperson-group { grid-template-columns: repeat(var(--classroom-salesperson-metric-count), minmax(0, 1fr)); }
.classroom-target-dealer-group { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.classroom-target-budget-group { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.classroom-target-slot { display: flex; min-width: 0; align-items: center; justify-content: center; padding: 0 5px; border-left: 1px solid #e5edf4; }
.classroom-target-slot:first-child { border-left: 0; }
.classroom-target-slot :deep(.el-input-number) { width: 100%; min-width: 0; }
.classroom-target-slot :deep(.el-input__wrapper) { min-height: 21px; padding: 0 3px; border-radius: 4px; box-shadow: 0 0 0 1px #c7d7e7 inset; }
.classroom-target-slot :deep(.el-input__inner) { color: #244d72; font-size: 11px; font-weight: 850; text-align: center; font-variant-numeric: tabular-nums; }
.classroom-target-slot .target-rate-input { width: 100%; min-width: 0; }
.classroom-target-slot .target-rate-input b { flex: 0 0 auto; color: #71839a; font-size: 10px; }
.classroom-target-value,
.classroom-target-dash { display: block; overflow: hidden; color: #155eef; font-size: 11px; font-weight: 900; text-align: center; text-overflow: ellipsis; white-space: nowrap; font-variant-numeric: tabular-nums; }
.classroom-target-dash { color: #94a3b8; font-size: 14px; }
.classroom-overview-room-row { cursor: pointer; transition: background-color .16s ease; }
.classroom-overview-room-row:hover { background: #f5f9fd; }
.classroom-overview-room-row.active { background: #eff6ff; box-shadow: inset 3px 0 0 #2563eb; }
.classroom-overview-room-row .classroom-overview-room { position: relative; }
.classroom-overview-index { display: inline-grid; width: 21px; height: 21px; flex: 0 0 21px; place-items: center; border: 1px solid #93c5fd; border-radius: 5px; color: #1d4ed8; background: #eff6ff; font-size: 10px; font-weight: 900; }
.classroom-overview-room-row.active .classroom-overview-index { border-color: #2563eb; color: #fff; background: #2563eb; }
.classroom-overview-room-name { min-width: 0; flex: 1 1 auto; }
.classroom-overview-room-actions { display: inline-flex; min-width: 0; flex: 0 0 auto; margin-left: auto; align-items: center; gap: 4px; }
.classroom-row-actions { display: inline-flex; align-items: center; gap: 2px; }
.classroom-row-icon { width: 24px; height: 24px; padding: 0; color: #71859b; }
.classroom-row-copy { position: relative; left: 4px; margin-right: -4px; color: #2563eb; background: #eff6ff; }
.classroom-row-copy:hover, .classroom-row-copy:focus-visible { color: #1d4ed8; background: #dbeafe; }
.classroom-row-delete { color: #c2413a; background: #fff1f2; }
.classroom-row-delete:hover, .classroom-row-delete:focus-visible { color: #b42318; background: #ffe4e6; }
.classroom-row-actions :deep(.el-popconfirm__reference) { display: inline-flex; }
.classroom-overview-room-actions .chip-room-count-control { display: inline-flex; align-items: center; gap: 3px; padding: 0; }
.classroom-overview-room-actions .chip-room-count-control > span { color: #71859b; font-size: 9px; }
.classroom-overview-room-actions .chip-room-count-control :deep(.el-input-number) { width: 78px; }
.classroom-overview-room-actions .chip-room-count-control :deep(.el-input__wrapper) { min-height: 21px; padding: 0 3px; border-radius: 5px; }
.classroom-number-button { display: inline-flex; min-height: 22px; align-items: center; gap: 3px; padding: 0 5px; border: 1px solid #bfdbfe; border-radius: 5px; color: #315d84; background: #eff6ff; font-size: 10px; }
.classroom-number-button:hover, .classroom-number-button:focus-visible { border-color: #93c5fd; color: #1d4ed8; background: #dbeafe; }
.classroom-number-button b { min-width: 26px; color: #2563eb; font-size: 9px; font-weight: 800; text-align: center; font-variant-numeric: tabular-nums; }
.classroom-number-dialog :deep(.el-dialog) { display: flex; max-width: calc(100vw - 32px); max-height: min(76vh, 680px); flex-direction: column; }
.classroom-number-dialog :deep(.el-dialog__body) { min-height: 0; overflow-y: auto; padding-top: 16px; padding-bottom: 16px; }
.classroom-number-summary { display: grid; grid-template-columns: auto auto auto auto; align-items: center; justify-content: start; gap: 5px 12px; margin-bottom: 14px; padding: 9px 12px; border-radius: 6px; color: #64748b; background: #f4f8fc; font-size: 12px; }
.classroom-number-summary strong { color: #244d72; font-size: 13px; font-weight: 750; }
.classroom-number-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px 14px; }
.classroom-number-field { display: grid; grid-template-columns: 52px minmax(0, 1fr); align-items: center; gap: 8px; min-width: 0; }
.classroom-number-field > span { color: #64748b; font-size: 12px; text-align: right; }
.classroom-number-field :deep(.el-input__wrapper) { min-height: 34px; border-radius: 6px; box-shadow: 0 0 0 1px #cbd5e1 inset; }
.classroom-number-field :deep(.el-input__inner) { color: #1e3a5f; font-size: 13px; }
@media (max-width: 640px) {
  .classroom-number-grid { grid-template-columns: 1fr; }
  .classroom-number-summary { grid-template-columns: auto auto; }
}
.classroom-row-toggle { display: inline-flex; min-height: 20px; align-items: center; gap: 2px; padding: 0 3px; border-radius: 5px; color: #315d84; font-size: 10px; font-weight: 900; }
.classroom-row-toggle:hover, .classroom-row-toggle:focus-visible { color: #1f4f78; background: #dbeafe; }
.classroom-room-group { grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 0; padding: 5px 4px; background: #fff; }
.classroom-overview-target-row .classroom-target-metric-group,
.classroom-overview-total-row .classroom-room-group,
.classroom-overview-room-row .classroom-room-group { padding-top: 2px; padding-bottom: 2px; }
.classroom-overview-row > .classroom-room-group:nth-child(2) { grid-template-columns: repeat(var(--classroom-salesperson-metric-count), minmax(0, 1fr)); }
.classroom-room-group:last-child { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.classroom-room-metric { min-width: 0; padding: 0 3px; border-left: 1px solid #e5edf4; text-align: center; }
.classroom-room-metric:first-child { border-left: 0; }
.classroom-room-metric strong { display: block; overflow: hidden; color: #385f80; font-size: 11px; font-weight: 900; text-align: center; text-overflow: ellipsis; white-space: nowrap; font-variant-numeric: tabular-nums; }
.classroom-overview-room-row.active .classroom-room-metric strong { color: #245c8e; }
.project-create-mode { display: flex; width: 100%; }
.project-create-mode :deep(.el-radio-button) { flex: 1; }
.project-create-mode :deep(.el-radio-button__inner) { width: 100%; }
.project-template-hint { margin-top: 7px; color: #64748b; font-size: 12px; line-height: 1.5; }
.project-create-import-drop { min-height: 118px; flex-direction: column; }
.project-create-import-drop strong { max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.project-create-import-drop small { color: #64748b; font-size: 11px; }
.project-create-import-icon { display: inline-flex; align-items: center; justify-content: center; width: 34px; height: 26px; border-radius: 5px; background: #dcfce7; color: #15803d; font-size: 10px; font-weight: 800; letter-spacing: .3px; }
.project-create-file-meta { display: flex; align-items: center; justify-content: space-between; color: #64748b; font-size: 12px; }
.project-create-import-actions { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-top: 7px; color: #64748b; font-size: 11px; line-height: 1.5; }

.project-create-dialog-shell {
  position: relative;
}

.project-create-dialog-shell.is-file-dragging {
  outline: 2px solid #60a5fa;
  outline-offset: -8px;
  border-radius: 10px;
}

.project-create-label-row {
  display: flex;
  min-width: 0;
  flex: 1 1 auto;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.project-create-excel-item :deep(.el-form-item__label) {
  display: flex;
  width: 100%;
  align-items: center;
  gap: 0;
}

.project-create-excel-item :deep(.el-form-item__content) {
  display: block;
}

.project-create-template-button {
  min-height: 28px;
  margin-left: auto;
  padding: 0 10px;
  border-radius: 7px;
  font-size: 11px;
  font-weight: 750;
}

.project-create-import-drop {
  width: 100%;
  box-sizing: border-box;
  min-height: 104px;
  padding: 15px 16px;
  border: 1.5px dashed #93c5fd;
  border-radius: 11px;
  background: #f7fbff;
  box-shadow: inset 0 0 0 1px rgba(219, 234, 254, .55);
}

.project-create-import-drop:hover,
.project-create-import-drop:focus-visible,
.project-create-import-drop.is-dragging {
  border-color: #2563eb;
  background: #eff6ff;
  box-shadow: inset 0 0 0 1px rgba(147, 197, 253, .6), 0 5px 16px rgba(37, 99, 235, .08);
}

.project-create-import-icon {
  width: 46px;
  height: 36px;
  border: 1px solid #bbf7d0;
  border-radius: 9px;
  background: #dcfce7;
  color: #15803d;
  font-size: 11px;
}

.project-create-import-actions {
  display: block;
  margin-top: 8px;
  padding: 0;
  background: transparent;
  color: #718096;
  font-size: 11px;
}

.project-create-drag-overlay {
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

.project-create-drag-overlay strong { font-size: 15px; font-weight: 800; }
.project-create-drag-overlay small { color: #64748b; font-size: 11px; }
.project-create-import-drop { min-height: 118px; flex-direction: column; }
.project-create-import-drop strong { max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.project-create-import-drop small { color: #64748b; font-size: 11px; }
.project-create-import-icon { display: inline-flex; align-items: center; justify-content: center; width: 34px; height: 26px; border-radius: 5px; background: #dcfce7; color: #15803d; font-size: 10px; font-weight: 800; letter-spacing: .3px; }
.project-create-file-meta { display: flex; align-items: center; justify-content: space-between; color: #64748b; font-size: 12px; }
.project-create-import-actions { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-top: 7px; color: #64748b; font-size: 11px; line-height: 1.5; }

/* Keep the required marker and label content on one line. The dialog uses a
   custom label slot, so the default block-level label wrapper needs an
   explicit flex layout. */
.project-create-excel-item :deep(.el-form-item__label) {
  display: flex;
  width: 100%;
  align-items: center;
  gap: 0;
}

.project-create-excel-item :deep(.el-form-item__content) {
  display: block;
}

.project-create-label-row {
  min-width: 0;
  flex: 1 1 auto;
}

.project-create-import-drop {
  width: 100%;
  box-sizing: border-box;
  min-height: 104px;
  padding: 15px 16px;
  border: 1.5px dashed #93c5fd;
  border-radius: 11px;
  background: #f7fbff;
  box-shadow: inset 0 0 0 1px rgba(219, 234, 254, .55);
}

.project-create-import-drop:hover,
.project-create-import-drop:focus-visible,
.project-create-import-drop.is-dragging {
  border-color: #2563eb;
  background: #eff6ff;
  box-shadow: inset 0 0 0 1px rgba(147, 197, 253, .6), 0 5px 16px rgba(37, 99, 235, .08);
}

.project-create-import-icon {
  width: 46px;
  height: 36px;
  border: 1px solid #bbf7d0;
  border-radius: 9px;
  background: #dcfce7;
  color: #15803d;
  font-size: 11px;
}

.project-create-import-actions {
  display: block;
  margin-top: 8px;
  padding: 0;
  background: transparent;
  color: #718096;
  font-size: 11px;
}

.project-create-file-meta {
  width: 100%;
  box-sizing: border-box;
  min-height: 32px;
  margin-top: 7px;
  padding: 0 10px;
  border: 1px solid #e2e8f0;
  border-radius: 7px;
  background: #f8fafc;
}
</style>
