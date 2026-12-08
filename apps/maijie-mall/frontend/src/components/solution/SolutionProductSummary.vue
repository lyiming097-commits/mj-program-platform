<template>
  <section class="product-summary" :class="{ 'is-compact': compact }">
    <section class="summary-structure-panel" aria-label="产品结构">
      <header class="summary-structure-head">
        <strong>产品结构</strong>
        <span>按实际出厂价汇总</span>
      </header>
      <div class="summary-structure-grid">
        <article class="summary-structure-row own">
          <div class="summary-structure-label"><i></i><strong>自有产品</strong><b>{{ formatPercent(ownStructure.ratio) }}</b></div>
          <div class="summary-structure-metrics">
            <div><span>报价金额</span><strong>¥{{ formatMoney(ownStructure.bid) }}</strong></div>
            <div><span>成本金额</span><strong>¥{{ formatMoney(ownStructure.actual) }}</strong></div>
            <div><span>毛利润</span><strong :class="{ negative: ownStructure.profit < 0 }">¥{{ formatMoney(ownStructure.profit) }}</strong></div>
            <div><span>毛利率</span><strong :class="{ negative: ownStructure.margin < 0 }">{{ formatPercent(ownStructure.margin) }}</strong></div>
          </div>
        </article>
        <article class="summary-structure-row cooperative">
          <div class="summary-structure-label"><i></i><strong>合作产品</strong><b>{{ formatPercent(cooperativeStructure.ratio) }}</b></div>
          <div class="summary-structure-metrics">
            <div><span>报价金额</span><strong>¥{{ formatMoney(cooperativeStructure.bid) }}</strong></div>
            <div><span>成本金额</span><strong>¥{{ formatMoney(cooperativeStructure.actual) }}</strong></div>
            <div><span>毛利润</span><strong :class="{ negative: cooperativeStructure.profit < 0 }">¥{{ formatMoney(cooperativeStructure.profit) }}</strong></div>
            <div><span>毛利率</span><strong :class="{ negative: cooperativeStructure.margin < 0 }">{{ formatPercent(cooperativeStructure.margin) }}</strong></div>
          </div>
        </article>
      </div>
    </section>

    <div class="summary-panel">
      <header v-if="!compact" class="panel-header">
        <div>
          <strong>{{ productBusiness ? '产品汇总表' : '全教室产品汇总' }}</strong>
          <span>{{ productBusiness ? '相同产品、价格及定制要求一致时自动合并' : '相同产品、价格及定制要求一致时跨教室合并，数量已计入教室间数' }}</span>
        </div>
        <div class="panel-header-actions">
          <el-popover
            placement="bottom-end"
            trigger="click"
            :width="300"
            popper-class="summary-column-visibility-popover"
          >
            <template #reference>
              <el-button
                class="column-visibility-trigger"
                plain
                title="逐项设置字段显示"
                aria-label="逐项设置字段显示"
              >
                <EyeOff :size="15" />
                <span>字段设置</span>
              </el-button>
            </template>
            <div class="column-visibility-panel">
              <div class="column-visibility-panel-head">
                <strong>字段显示</strong>
                <div class="column-visibility-panel-actions">
                  <el-button text size="small" :disabled="isDefaultColumnOrder" @click="resetColumnOrder">还原排序</el-button>
                  <el-button text size="small" :disabled="!hiddenColumns.length" @click="showAllColumns">全部显示</el-button>
                </div>
              </div>
              <TransitionGroup name="column-sort" tag="div" class="column-visibility-list">
                <div
                  v-for="column in availableColumns"
                  :key="column.key"
                  class="column-visibility-option"
                  :class="{
                    'is-hidden': !isColumnVisible(column.key),
                    'is-dragging': draggingColumnKey === column.key,
                  }"
                  draggable="true"
                  @click="handleColumnCardClick(column.key)"
                  @dragstart="startColumnDrag(column.key, $event)"
                  @dragover.prevent="reorderColumnDuringDrag(column.key, $event)"
                  @drop.prevent="finishColumnDrag"
                  @dragend="finishColumnDrag"
                  role="button"
                  tabindex="0"
                  @keydown.enter="toggleColumn(column.key)"
                >
                  <span
                    class="column-drag-handle"
                    title="拖动调整字段顺序"
                    aria-label="拖动调整字段顺序"
                  ><GripVertical :size="15" /></span>
                  <span>{{ columnLabel(column.key) }}</span>
                  <component :is="isColumnVisible(column.key) ? Eye : EyeOff" :size="15" />
                </div>
              </TransitionGroup>
              <div v-if="hiddenColumns.length" class="column-visibility-note">已隐藏：{{ hiddenColumnLabels.join('、') }}</div>
            </div>
          </el-popover>
          <el-tag type="info" effect="plain">{{ visibleRows.length }} 项</el-tag>
        </div>
      </header>

      <div v-if="compact" class="compact-list">
        <article v-for="(row, index) in visibleRows" :key="row.key" class="compact-row">
          <header>
            <span class="row-index">{{ index + 1 }}</span>
            <div class="product-image">
              <el-image v-if="row.image" :src="row.image" fit="cover">
                <template #error><el-icon><PictureFilled /></el-icon></template>
              </el-image>
              <span v-else-if="row.customOptionProduct" class="custom-option-placeholder">需要定制</span>
              <el-icon v-else><PictureFilled /></el-icon>
            </div>
            <div class="product-copy">
              <strong>{{ row.name }}</strong>
              <span>{{ [row.model, row.brand].filter(Boolean).join(' / ') || '暂无型号品牌' }}</span>
            </div>
            <b v-if="productBusiness">{{ formatQuantity(row.quantity) }} {{ row.unit }}</b>
            <span v-else class="compact-quantities">
              <small>单间 {{ formatQuantity(row.singleQuantity) }}</small>
              <b>总计 {{ formatQuantity(row.quantity) }} {{ row.unit }}</b>
            </span>
          </header>
          <div class="attribute-line">
            <span>产品属性 <b>{{ productOwnership(row) }}</b></span>
            <span>定制属性 <b>{{ row.customized ? '是' : '否' }}</b></span>
          </div>
          <div class="compact-group product-sales-group">
            <div><span title="来自商品或产品档案的推荐出厂价，不参与本页公式联动。">推荐出厂价</span><b>¥{{ formatMoney(row.dealerUnit) }}</b></div>
            <div><span :title="productBusiness ? '业务员报价 = (A1 单价 + 我方承担辅助费用) / (1 - 业务员毛利率)。' : '实际出厂价 = A1 单价 / (1 - 业务员毛利率)。'">{{ productBusiness ? '业务员报价' : '实际出厂价' }}</span><b>{{ row.actualFactoryUnit == null ? '--' : `¥${formatMoney(row.actualFactoryUnit)}` }}</b></div>
            <div><span :title="productBusiness ? '业务员毛利率 = (业务员报价 - A1 单价 - 我方承担辅助费用) / 业务员报价 * 100%。' : '业务员毛利率 = (实际出厂价 - A1 单价) / 实际出厂价 * 100%。'">业务员毛利率</span><b>{{ row.actualFactoryUnit == null ? '--' : formatPercent(row.salesMargin) }}</b></div>
          </div>
          <div v-if="!productBusiness" class="compact-group project-sales-group">
            <div><span title="经销商毛利率 = (经销商拟中标价 - 实际出厂价) / 经销商拟中标价 * 100%。">经销商毛利率</span><b>{{ formatPercent(row.dealerMarginRate) }}</b></div>
            <div><span title="经销商拟中标价 = 实际出厂价 / (1 - 经销商毛利率)。">经销商拟中标价</span><b>¥{{ formatMoney(row.proposedBidUnit) }}</b></div>
            <div><span title="预算审计余量 = (拟预算价 - 经销商拟中标价) / 拟预算价 * 100%。">预算审计余量</span><b>{{ formatPercent(row.budgetAuditMarginRate) }}</b></div>
            <div><span title="拟预算价 = 经销商拟中标价 / (1 - 预算审计余量)。">拟预算价</span><b>¥{{ formatMoney(row.proposedBudgetUnit) }}</b></div>
          </div>
        </article>
        <el-empty v-if="!visibleRows.length" :image-size="56" description="暂无产品" />
      </div>

      <div v-else class="table-scroll">
        <el-table
          :key="columnLayoutRevision"
          ref="summaryTableRef"
          :data="visibleRows"
          row-key="key"
          border
          stripe
          table-layout="fixed"
          scrollbar-always-on
          show-overflow-tooltip
          size="small"
          :height="summaryTableHeight"
          class="summary-table"
          empty-text="暂无产品"
          show-summary
          :summary-method="tableSummary"
        >
          <template v-for="column in availableColumns" :key="column.key">
          <el-table-column v-if="column.key === 'index' && isColumnVisible('index')" type="index" column-key="index" label="序号" width="82" align="center" />
          <el-table-column v-if="column.key === 'product' && isColumnVisible('product')" column-key="product" label="产品名称+图片" min-width="300">
            <template #header>
              <div class="summary-product-column-header">
                <el-input v-model="keyword" clearable class="column-filter" placeholder="搜索产品、型号或品牌">
                  <template #prefix><el-icon><Search /></el-icon></template>
                </el-input>
              </div>
            </template>
            <template #default="{ row }">
              <div class="product-cell">
                <div class="product-image">
                  <el-image v-if="row.image" :src="row.image" fit="cover">
                    <template #error><el-icon><PictureFilled /></el-icon></template>
                  </el-image>
                  <span v-else-if="row.customOptionProduct" class="custom-option-placeholder">需要定制</span>
                  <el-icon v-else><PictureFilled /></el-icon>
                </div>
                <strong :title="row.name">{{ row.name }}</strong>
              </div>
            </template>
          </el-table-column>
          <el-table-column v-if="column.key === 'model' && isColumnVisible('model')" prop="model" column-key="model" label="型号" min-width="85" align="center" show-overflow-tooltip>
          </el-table-column>
          <el-table-column v-if="column.key === 'kingdeeCode' && isColumnVisible('kingdeeCode')" prop="kingdeeCode" column-key="kingdeeCode" label="金蝶代码" min-width="140" align="center" show-overflow-tooltip />
          <el-table-column v-if="column.key === 'brand' && isColumnVisible('brand')" prop="brand" column-key="brand" label="品牌" min-width="75" align="center" show-overflow-tooltip>
          </el-table-column>
          <el-table-column v-if="column.key === 'ownership' && isColumnVisible('ownership')" column-key="ownership" label="产品属性" min-width="90" align="center">
            <template #default="{ row }"><span class="ownership" :class="{ outsourced: productOwnership(row) === '外购' }">{{ productOwnership(row) }}</span></template>
          </el-table-column>
          <el-table-column v-if="column.key === 'customization' && isColumnVisible('customization')" column-key="customization" label="定制属性" min-width="120" align="center">
            <template #default="{ row }"><span class="customized" :class="{ active: row.customized }">{{ row.customized ? '是' : '否' }}</span></template>
          </el-table-column>
          <el-table-column v-if="column.key === 'quantity' && isColumnVisible('quantity')" prop="singleQuantity" column-key="quantity" class-name="summary-quantity-column" :label="productBusiness ? '数量' : '单间数量'" min-width="95" align="center">
            <template #default="{ row }"><strong>{{ formatQuantity(productBusiness ? row.quantity : row.singleQuantity) }}</strong></template>
          </el-table-column>
          <el-table-column v-if="column.key === 'totalQuantity' && !productBusiness && isColumnVisible('totalQuantity')" prop="quantity" column-key="totalQuantity" class-name="summary-quantity-column" label="总数量" min-width="90" align="center">
            <template #default="{ row }"><strong class="total-quantity">{{ formatQuantity(row.quantity) }}</strong></template>
          </el-table-column>
          <el-table-column v-if="column.key === 'unit' && isColumnVisible('unit')" prop="unit" column-key="unit" label="单位" min-width="72" align="center" />
          <el-table-column v-if="['a0', 'bom'].includes(column.key) && showAdminPrices && isColumnVisible(column.key)" :prop="`${column.key}Total`" :column-key="column.key" class-name="summary-money-column" :label="column.label" min-width="115" align="right">
            <template #header>
              <div class="summary-pricing-header">
                <span title="默认来自产品档案；修改仅对当前方案生效。">{{ column.label }}</span>
                <button type="button" class="summary-pricing-lock" :disabled="readonly"
                  :class="{ unlocked: pricingEditKey === `${column.key}Price` }"
                  :aria-label="`${pricingEditKey === `${column.key}Price` ? '锁定' : '解锁'} ${column.label}`"
                  :title="`解锁后可修改当前方案的${column.label}，不会回写产品档案`"
                  @click.stop="$emit('toggle-pricing', `${column.key}Price`)">
                  <component :is="pricingEditKey === `${column.key}Price` ? LockOpen : Lock" :size="14" />
                </button>
              </div>
            </template>
            <template #default="{ row }">
              <el-input-number v-if="pricingEditKey === `${column.key}Price` && !readonly"
                :model-value="row[`${column.key}Unit`]" :min="0" :precision="2" :step="100" :controls="false"
                size="small" class="summary-pricing-input" :aria-label="`${row.name}${column.label}`"
                @change="value => emitPriceChange(row, `${column.key}Price`, value)" />
              <span v-else>{{ row[`${column.key}Unit`] == null ? '--' : `¥${formatMoney(row[`${column.key}Unit`])}` }}</span>
            </template>
          </el-table-column>
          <el-table-column v-if="column.key === 'a1' && isColumnVisible('a1')" prop="a1Total" column-key="a1" class-name="summary-money-column" label="A1单价" min-width="105" align="right">
            <template #header>
              <div class="summary-pricing-header">
                <span :title="canEditA1 ? '解锁修改仅对当前方案生效，不会回写产品档案。' : '只读；由商城管理员或 A1 核价员维护。'">A1单价</span>
                <button
                  v-if="canEditA1"
                  type="button"
                  class="summary-pricing-lock"
                  :class="{ unlocked: pricingEditKey === 'a1Price' }"
                  :disabled="readonly"
                  :title="pricingEditKey === 'a1Price' ? '锁定 A1 单价' : '解锁后可修改当前方案的 A1 单价，不会回写产品档案'"
                  :aria-label="pricingEditKey === 'a1Price' ? '锁定 A1 单价' : '解锁 A1 单价进行编辑'"
                  @click.stop="$emit('toggle-pricing', 'a1Price')"
                ><component :is="pricingEditKey === 'a1Price' ? LockOpen : Lock" :size="14" /></button>
              </div>
            </template>
            <template #default="{ row }">
              <el-input-number
                v-if="canEditA1 && (row.manualPricing || pricingEditKey === 'a1Price') && !readonly"
                :model-value="row.a1Unit"
                :min="0"
                :precision="2"
                :step="100"
                :controls="false"
                size="small"
                class="summary-pricing-input"
                :aria-label="`${row.name} A1 单价`"
                @change="value => emitPriceChange(row, 'a1Price', value)"
              />
              <span v-else>{{ row.a1Unit == null ? '待核价' : `¥${formatMoney(row.a1Unit)}` }}</span>
            </template>
          </el-table-column>
          <el-table-column v-if="column.key === 'dealer' && isColumnVisible('dealer')" prop="dealerTotal" column-key="dealer" class-name="summary-money-column" label="推荐出厂价" min-width="115" align="right">
            <template #header><span title="来自商品或产品档案的推荐出厂价，不参与本页公式联动。">推荐出厂价</span></template>
            <template #default="{ row }">¥{{ formatMoney(row.dealerUnit) }}</template>
          </el-table-column>
          <el-table-column v-if="column.key === 'actualFactory' && isColumnVisible('actualFactory')" prop="actualTotal" column-key="actualFactory" class-name="summary-money-column" label="实际出厂价" min-width="135" align="right">
            <template #header>
              <div class="summary-pricing-header">
                <span :title="productBusiness ? '业务员报价 = (A1 单价 + 我方承担辅助费用) / (1 - 业务员毛利率)。' : '实际出厂价 = A1 单价 / (1 - 业务员毛利率)。'">{{ productBusiness ? '业务员报价' : '实际出厂价' }}</span>
                <button
                  type="button"
                  class="summary-pricing-lock"
                  :class="{ unlocked: pricingEditKey === 'actualFactoryPrice' }"
                  :disabled="readonly"
                  :title="pricingEditKey === 'actualFactoryPrice' ? '锁定实际出厂价' : '解锁实际出厂价进行编辑'"
                  :aria-label="pricingEditKey === 'actualFactoryPrice' ? '锁定实际出厂价' : '解锁实际出厂价进行编辑'"
                  @click.stop="$emit('toggle-pricing', 'actualFactoryPrice')"
                ><component :is="pricingEditKey === 'actualFactoryPrice' ? LockOpen : Lock" :size="14" /></button>
              </div>
            </template>
            <template #default="{ row }">
              <el-input-number
                v-if="pricingEditKey === 'actualFactoryPrice' && !readonly"
                :model-value="row.actualFactoryUnit"
                :min="0" :precision="2" :step="100" :controls="false"
                size="small" class="summary-pricing-input"
                @change="value => emitPriceChange(row, 'actualFactoryPrice', value)"
              />
              <strong v-else>{{ row.actualFactoryUnit == null ? '--' : `¥${formatMoney(row.actualFactoryUnit)}` }}</strong>
            </template>
          </el-table-column>
          <el-table-column v-if="column.key === 'salesMargin' && isColumnVisible('salesMargin')" prop="salesMargin" column-key="salesMargin" class-name="summary-rate-column" label="业务员毛利率" min-width="120" align="center">
            <template #header>
              <div class="summary-pricing-header">
                <span :title="productBusiness ? '业务员毛利率 = (业务员报价 - A1 单价 - 我方承担辅助费用) / 业务员报价 * 100%。' : '业务员毛利率 = (实际出厂价 - A1 单价) / 实际出厂价 * 100%。'">业务员毛利率</span>
                <button
                  type="button"
                  class="summary-pricing-lock"
                  :class="{ unlocked: pricingEditKey === 'salesMarginRate' }"
                  :disabled="readonly"
                  :title="pricingEditKey === 'salesMarginRate' ? '锁定业务员毛利率' : '解锁业务员毛利率进行编辑'"
                  :aria-label="pricingEditKey === 'salesMarginRate' ? '锁定业务员毛利率' : '解锁业务员毛利率进行编辑'"
                  @click.stop="$emit('toggle-pricing', 'salesMarginRate')"
                ><component :is="pricingEditKey === 'salesMarginRate' ? LockOpen : Lock" :size="14" /></button>
              </div>
            </template>
            <template #default="{ row }">
              <span v-if="pricingEditKey === 'salesMarginRate' && !readonly" class="summary-rate-editor">
                <el-input-number
                  :model-value="row.salesMargin"
                  :min="0" :max="99.99" :precision="2" :step="1" :controls="false"
                  size="small" class="summary-pricing-input"
                  @change="value => emitPriceChange(row, 'salesMarginRate', value)"
                /><em>%</em>
              </span>
              <span v-else class="rate">{{ row.actualFactoryUnit == null ? '--' : formatPercent(row.salesMargin) }}</span>
            </template>
          </el-table-column>
          <el-table-column v-if="column.key === 'dealerMargin' && !productBusiness && isColumnVisible('dealerMargin')" prop="dealerMarginRate" column-key="dealerMargin" class-name="summary-rate-column" label="经销商毛利率" min-width="130" align="center">
            <template #header>
              <div class="summary-pricing-header">
                <span title="经销商毛利率 = (经销商拟中标价 - 实际出厂价) / 经销商拟中标价 * 100%。">经销商毛利率</span>
                <button
                  type="button"
                  class="summary-pricing-lock"
                  :class="{ unlocked: pricingEditKey === 'dealerMarginRate' }"
                  :disabled="readonly"
                  :title="pricingEditKey === 'dealerMarginRate' ? '锁定经销商毛利率' : '解锁经销商毛利率进行编辑'"
                  :aria-label="pricingEditKey === 'dealerMarginRate' ? '锁定经销商毛利率' : '解锁经销商毛利率进行编辑'"
                  @click.stop="$emit('toggle-pricing', 'dealerMarginRate')"
                ><component :is="pricingEditKey === 'dealerMarginRate' ? LockOpen : Lock" :size="14" /></button>
              </div>
            </template>
            <template #default="{ row }">
              <span v-if="pricingEditKey === 'dealerMarginRate' && !readonly" class="summary-rate-editor">
                <el-input-number
                  :model-value="row.dealerMarginRate"
                  :min="0" :max="99.99" :precision="2" :step="1" :controls="false"
                  size="small" class="summary-pricing-input"
                  @change="value => emitPriceChange(row, 'dealerMarginRate', value)"
                /><em>%</em>
              </span>
              <span v-else>{{ formatPercent(row.dealerMarginRate) }}</span>
            </template>
          </el-table-column>
          <el-table-column v-if="column.key === 'proposedBid' && !productBusiness && isColumnVisible('proposedBid')" prop="bidTotal" column-key="proposedBid" class-name="summary-money-column" label="经销商拟中标价" min-width="135" align="right">
            <template #header>
              <div class="summary-pricing-header">
                <span title="经销商拟中标价 = 实际出厂价 / (1 - 经销商毛利率)。">经销商拟中标价</span>
                <button
                  type="button"
                  class="summary-pricing-lock"
                  :class="{ unlocked: pricingEditKey === 'proposedBidPrice' }"
                  :disabled="readonly"
                  :title="pricingEditKey === 'proposedBidPrice' ? '锁定经销商拟中标价' : '解锁经销商拟中标价进行编辑'"
                  :aria-label="pricingEditKey === 'proposedBidPrice' ? '锁定经销商拟中标价' : '解锁经销商拟中标价进行编辑'"
                  @click.stop="$emit('toggle-pricing', 'proposedBidPrice')"
                ><component :is="pricingEditKey === 'proposedBidPrice' ? LockOpen : Lock" :size="14" /></button>
              </div>
            </template>
            <template #default="{ row }">
              <el-input-number
                v-if="pricingEditKey === 'proposedBidPrice' && !readonly"
                :model-value="row.proposedBidUnit"
                :min="0" :precision="2" :step="100" :controls="false"
                size="small" class="summary-pricing-input"
                @change="value => emitPriceChange(row, 'proposedBidPrice', value)"
              />
              <strong v-else class="calculated">¥{{ formatMoney(row.proposedBidUnit) }}</strong>
            </template>
          </el-table-column>
          <el-table-column v-if="column.key === 'budgetAuditMargin' && !productBusiness && isColumnVisible('budgetAuditMargin')" prop="budgetAuditMarginRate" column-key="budgetAuditMargin" class-name="summary-rate-column" label="预算审计余量" min-width="130" align="center">
            <template #header>
              <div class="summary-pricing-header">
                <span title="预算审计余量 = (拟预算价 - 经销商拟中标价) / 拟预算价 * 100%。">预算审计余量</span>
                <button
                  type="button"
                  class="summary-pricing-lock"
                  :class="{ unlocked: pricingEditKey === 'budgetAuditMarginRate' }"
                  :disabled="readonly"
                  :title="pricingEditKey === 'budgetAuditMarginRate' ? '锁定预算审计余量' : '解锁预算审计余量进行编辑'"
                  :aria-label="pricingEditKey === 'budgetAuditMarginRate' ? '锁定预算审计余量' : '解锁预算审计余量进行编辑'"
                  @click.stop="$emit('toggle-pricing', 'budgetAuditMarginRate')"
                ><component :is="pricingEditKey === 'budgetAuditMarginRate' ? LockOpen : Lock" :size="14" /></button>
              </div>
            </template>
            <template #default="{ row }">
              <span v-if="pricingEditKey === 'budgetAuditMarginRate' && !readonly" class="summary-rate-editor">
                <el-input-number
                  :model-value="row.budgetAuditMarginRate"
                  :min="0" :max="99.99" :precision="2" :step="1" :controls="false"
                  size="small" class="summary-pricing-input"
                  @change="value => emitPriceChange(row, 'budgetAuditMarginRate', value)"
                /><em>%</em>
              </span>
              <span v-else>{{ formatPercent(row.budgetAuditMarginRate) }}</span>
            </template>
          </el-table-column>
          <el-table-column v-if="column.key === 'proposedBudget' && !productBusiness && isColumnVisible('proposedBudget')" prop="budgetTotal" column-key="proposedBudget" class-name="summary-money-column" label="拟预算价" min-width="125" align="right">
            <template #header>
              <div class="summary-pricing-header">
                <span title="拟预算价 = 经销商拟中标价 / (1 - 预算审计余量)。">拟预算价</span>
                <button
                  type="button"
                  class="summary-pricing-lock"
                  :class="{ unlocked: pricingEditKey === 'proposedBudgetPrice' }"
                  :disabled="readonly"
                  :title="pricingEditKey === 'proposedBudgetPrice' ? '锁定拟预算价' : '解锁拟预算价进行编辑'"
                  :aria-label="pricingEditKey === 'proposedBudgetPrice' ? '锁定拟预算价' : '解锁拟预算价进行编辑'"
                  @click.stop="$emit('toggle-pricing', 'proposedBudgetPrice')"
                ><component :is="pricingEditKey === 'proposedBudgetPrice' ? LockOpen : Lock" :size="14" /></button>
              </div>
            </template>
            <template #default="{ row }">
              <el-input-number
                v-if="pricingEditKey === 'proposedBudgetPrice' && !readonly"
                :model-value="row.proposedBudgetUnit"
                :min="0" :precision="2" :step="100" :controls="false"
                size="small" class="summary-pricing-input"
                @change="value => emitPriceChange(row, 'proposedBudgetPrice', value)"
              />
              <strong v-else class="calculated">¥{{ formatMoney(row.proposedBudgetUnit) }}</strong>
            </template>
          </el-table-column>
          <el-table-column v-if="column.key === 'remark' && isColumnVisible('remark')" prop="remark" column-key="remark" label="备注" width="140" align="center" show-overflow-tooltip>
            <template #default="{ row }"><span class="remark-text">{{ row.remark || '--' }}</span></template>
          </el-table-column>
          </template>
        </el-table>
      </div>

      <footer v-if="!compact" class="table-note">A1 单价由商城管理员或 A1 核价员维护，方案改价不回写产品档案；推荐出厂价取产品档案，其余价格按方案明细逐项计算。</footer>
    </div>

    <SolutionAuxiliaryFees
      v-if="productBusiness || showAuxiliaryFees"
      :model-value="auxiliaryFees"
      :items="items"
      :room-counts="roomCounts"
      :product-business="productBusiness"
      :final-total="finalTotal"
      readonly
    />
  </section>
</template>

<script setup>
import { computed, nextTick, ref, shallowRef, reactive } from 'vue'
import { PictureFilled, Search } from '@element-plus/icons-vue'
import { Eye, EyeOff, GripVertical, Lock, LockOpen } from 'lucide-vue-next'
import SolutionAuxiliaryFees from './SolutionAuxiliaryFees.vue'
import {
  productOwnership,
  proposedBidUnitPrice,
  proposedBudgetUnitPrice,
  salesMarginRate,
} from '../../utils/solutionPricing'
import { auxiliaryFeeTotal } from '../../utils/auxiliaryFees'
import { sortSolutionItems } from '../../utils/solutionItemSorting'
import { matchesSearch } from '../../utils/search'
import { formatProductQuantity } from '../../utils/productQuantity'

const props = defineProps({
  items: { type: Array, default: () => [] },
  classrooms: { type: Array, default: () => [] },
  roomCounts: { type: Object, default: () => ({}) },
  productBusiness: Boolean,
  showAdminPrices: Boolean,
  canEditA1: Boolean,
  compact: Boolean,
  readonly: Boolean,
  pricingEditKey: { type: String, default: '' },
  auxiliaryFees: { type: Object, default: () => ({}) },
  showAuxiliaryFees: Boolean,
  auxiliaryFeeUnit: { type: Function, default: () => 0 },
  finalTotal: { type: Number, default: 0 },
})
const emit = defineEmits(['price-change', 'toggle-pricing'])

const keyword = shallowRef('')
const summaryTableHeight = 432
const summaryTableRef = ref(null)
const columnLayoutRevision = shallowRef(0)
const columnVisibility = reactive({
  index: true,
  product: true,
  model: true,
  kingdeeCode: true,
  brand: true,
  ownership: true,
  customization: true,
  quantity: true,
  totalQuantity: true,
  unit: true,
  a0: true,
  bom: true,
  a1: true,
  dealer: true,
  actualFactory: true,
  salesMargin: true,
  dealerMargin: true,
  proposedBid: true,
  budgetAuditMargin: true,
  proposedBudget: true,
  remark: true,
})

const columnDefinitions = [
  { key: 'index', label: '序号' },
  { key: 'product', label: '产品' },
  { key: 'model', label: '型号' },
  { key: 'kingdeeCode', label: '金蝶代码' },
  { key: 'brand', label: '品牌' },
  { key: 'ownership', label: '产品属性' },
  { key: 'customization', label: '定制属性' },
  { key: 'quantity', label: '数量' },
  { key: 'totalQuantity', label: '总数量', integrationOnly: true },
  { key: 'unit', label: '单位' },
  { key: 'bom', label: 'BOM价', adminOnly: true },
  { key: 'a0', label: 'A0单价', adminOnly: true },
  { key: 'a1', label: 'A1单价' },
  { key: 'dealer', label: '推荐出厂价' },
  { key: 'actualFactory', label: '实际出厂价' },
  { key: 'salesMargin', label: '业务员毛利率' },
  { key: 'dealerMargin', label: '经销商毛利率', integrationOnly: true },
  { key: 'proposedBid', label: '经销商拟中标价', integrationOnly: true },
  { key: 'budgetAuditMargin', label: '预算审计余量', integrationOnly: true },
  { key: 'proposedBudget', label: '拟预算价', integrationOnly: true },
  { key: 'remark', label: '备注' },
]

const defaultColumnOrder = columnDefinitions.map(column => column.key)
const columnOrder = ref([...defaultColumnOrder])
const draggingColumnKey = shallowRef('')
const columnDragMoved = shallowRef(false)
const suppressColumnClick = shallowRef(false)
const isDefaultColumnOrder = computed(() => (
  columnOrder.value.length === defaultColumnOrder.length
  && columnOrder.value.every((key, index) => key === defaultColumnOrder[index])
))
const availableColumns = computed(() => {
  const rank = new Map(columnOrder.value.map((key, index) => [key, index]))
  return columnDefinitions
    .filter(column => (!column.integrationOnly || !props.productBusiness) && (!column.adminOnly || props.showAdminPrices))
    .slice()
    .sort((left, right) => (rank.get(left.key) ?? Number.MAX_SAFE_INTEGER) - (rank.get(right.key) ?? Number.MAX_SAFE_INTEGER))
})
const hiddenColumns = computed(() => availableColumns.value.filter(column => !columnVisibility[column.key]))
const hiddenColumnLabels = computed(() => hiddenColumns.value.map(column => columnLabel(column.key)))

function columnLabel(key) {
  if (key === 'quantity') return props.productBusiness ? '数量' : '单间数量'
  return columnDefinitions.find(column => column.key === key)?.label || key
}

function isColumnVisible(key) {
  return columnVisibility[key] !== false
}

function toggleColumn(key) {
  columnVisibility[key] = !isColumnVisible(key)
}

function showAllColumns() {
  availableColumns.value.forEach(column => {
    columnVisibility[column.key] = true
  })
}

function resetColumnOrder() {
  if (isDefaultColumnOrder.value) return
  draggingColumnKey.value = ''
  columnDragMoved.value = false
  columnOrder.value = [...defaultColumnOrder]
  columnLayoutRevision.value += 1
  nextTick(() => summaryTableRef.value?.doLayout?.())
}

function startColumnDrag(key, event) {
  draggingColumnKey.value = key
  columnDragMoved.value = false
  suppressColumnClick.value = false
  event.dataTransfer.effectAllowed = 'move'
  event.dataTransfer.setData('text/plain', key)
  const rect = event.currentTarget.getBoundingClientRect()
  event.dataTransfer.setDragImage(
    event.currentTarget,
    Math.max(0, Math.min(event.clientX - rect.left, rect.width)),
    Math.max(0, Math.min(event.clientY - rect.top, rect.height)),
  )
}

function reorderColumnDuringDrag(targetKey, event) {
  const sourceKey = draggingColumnKey.value
  if (!sourceKey || sourceKey === targetKey) return
  const rect = event.currentTarget.getBoundingClientRect()
  const position = event.clientY < rect.top + rect.height / 2 ? 'before' : 'after'
  if (event.dataTransfer) event.dataTransfer.dropEffect = 'move'
  const sourceIndex = columnOrder.value.indexOf(sourceKey)
  const currentTargetIndex = columnOrder.value.indexOf(targetKey)
  if (sourceIndex < 0 || currentTargetIndex < 0) return
  if (position === 'before' && sourceIndex === currentTargetIndex - 1) return
  if (position === 'after' && sourceIndex === currentTargetIndex + 1) return
  const next = columnOrder.value.filter(key => key !== sourceKey)
  const targetIndex = next.indexOf(targetKey)
  if (targetIndex < 0) return
  next.splice(targetIndex + (position === 'after' ? 1 : 0), 0, sourceKey)
  columnOrder.value = next
  columnDragMoved.value = true
}

function finishColumnDrag() {
  const moved = columnDragMoved.value
  if (moved) {
    columnLayoutRevision.value += 1
    suppressColumnClick.value = true
    nextTick(() => summaryTableRef.value?.doLayout?.())
    window.setTimeout(() => { suppressColumnClick.value = false }, 0)
  }
  draggingColumnKey.value = ''
  columnDragMoved.value = false
}

function handleColumnCardClick(key) {
  if (suppressColumnClick.value) return
  toggleColumn(key)
}

function number(value) {
  const result = Number(value)
  return Number.isFinite(result) ? result : 0
}

function text(value) {
  return String(value ?? '').trim()
}

function imageOf(snapshot) {
  if (snapshot.image_url) return snapshot.image_url
  const first = Array.isArray(snapshot.images) ? snapshot.images[0] : null
  return typeof first === 'string' ? first : first?.url || ''
}

function retainedSnapshotIdentity(snapshot = {}) {
  const retained = snapshot.manual_match_resolution?.retained_fields
  const parameterResolution = snapshot.import_parameter_resolution
  if ((!Array.isArray(retained) || !retained.length) && !parameterResolution) return 'archive-values'
  return JSON.stringify({
    retained: Array.isArray(retained) ? [...retained].sort() : [],
    name: snapshot.name,
    model: snapshot.model,
    brand: snapshot.brand,
    unit: snapshot.unit,
    ownership: snapshot.manual_product_ownership,
    image: snapshot.image_urls || snapshot.image_url,
    parameters: snapshot.archive_parameters || snapshot.archiveParameters || snapshot.specs,
    parameterResolution,
  })
}

function actualFactoryPriceOf(item) {
  const raw = item?.actual_factory_unit_price
  if (raw !== null && raw !== undefined && raw !== '') return number(raw)
  const snapshot = item?.snapshot_json || {}
  const imported = snapshot.import_source === 'excel' || snapshot.manual_match_resolution
  return props.productBusiness && imported ? null : number(item?.dealer_unit_price)
}

function identityOf(item) {
  const snapshot = item.snapshot_json || {}
  const product = item.product_id ? `product:${item.product_id}` : `snapshot:${text(snapshot.name)}:${text(snapshot.model)}`
  const normalizedItem = {
    ...item,
    actual_factory_unit_price: actualFactoryPriceOf(item),
  }
  return [
    product,
    number(item.a1_unit_price ?? item.cost_price).toFixed(2),
    ...(props.showAdminPrices ? [item.a0_unit_price ?? 'missing', item.bom_unit_price ?? 'missing'] : []),
    number(item.dealer_unit_price).toFixed(2),
    number(normalizedItem.actual_factory_unit_price).toFixed(2),
    number(item.dealer_margin_rate).toFixed(4),
    number(item.budget_audit_margin_rate).toFixed(4),
    number(proposedBidUnitPrice(normalizedItem)).toFixed(2),
    number(proposedBudgetUnitPrice(normalizedItem)).toFixed(2),
    customizationIdentity(snapshot.quote_customization),
    retainedSnapshotIdentity(snapshot),
  ].join('|')
}

function customizationIdentity(value) {
  if (!value?.enabled) return 'standard'
  const attachments = Array.isArray(value.attachments)
    ? value.attachments.map(file => (
      text(file?.sha256)
        ? `sha256:${text(file.sha256).toLowerCase()}`
        : `${text(file?.name)}:${text(file?.url)}`
    )).sort()
    : []
  return JSON.stringify({ content: text(value.content), attachments })
}

const summaryRows = computed(() => {
  const grouped = new Map()
  for (const item of sortSolutionItems(props.items)) {
    const snapshot = item.snapshot_json || {}
    const roomCount = props.productBusiness
      ? 1
      : Math.max(number(props.roomCounts[item.classroom_type || '未分组']) || 1, 1)
    const quantity = number(item.quantity) * roomCount
    const key = identityOf(item)
    let row = grouped.get(key)
    if (!row) {
      row = {
        key,
        snapshot_json: snapshot,
        name: text(snapshot.name) || item.product_name || '未命名产品',
        model: text(snapshot.model) || '--',
        kingdeeCode: text(snapshot.kingdee_code) || '--',
        brand: text(snapshot.brand) || '--',
        unit: text(snapshot.unit) || '件',
        image: imageOf(snapshot),
        customOptionProduct: Boolean(snapshot.custom_option_product),
        customized: Boolean(snapshot.quote_customization?.enabled),
        remarks: [],
        remark: '',
        singleQuantity: 0,
        quantity: 0,
        a1Unit: item.a1_unit_price == null && item.cost_price == null ? null : number(item.a1_unit_price ?? item.cost_price),
        a0Unit: item.a0_unit_price == null ? null : number(item.a0_unit_price),
        bomUnit: item.bom_unit_price == null ? null : number(item.bom_unit_price),
        dealerUnit: number(item.dealer_unit_price),
        actualFactoryUnit: actualFactoryPriceOf(item),
        dealerMarginRate: number(item.dealer_margin_rate),
        budgetAuditMarginRate: number(item.budget_audit_margin_rate),
        a1Total: 0,
        a0Total: 0,
        bomTotal: 0,
        dealerTotal: 0,
        actualTotal: 0,
        bidTotal: 0,
        budgetTotal: 0,
        sourceItems: [],
      }
      const pricingItem = {
        ...item,
        actual_factory_unit_price: row.actualFactoryUnit,
        dealer_margin_rate: row.dealerMarginRate,
        budget_audit_margin_rate: row.budgetAuditMarginRate,
      }
      row.salesMargin = salesMarginRate(pricingItem)
      row.proposedBidUnit = proposedBidUnitPrice(pricingItem)
      row.proposedBudgetUnit = proposedBudgetUnitPrice(pricingItem)
      grouped.set(key, row)
    }
    row.singleQuantity += number(item.quantity)
    row.quantity += quantity
    row.sourceItems.push(item)
    row.manualPricing = row.sourceItems.every(source => Boolean(source.snapshot_json?.manual_pricing))
    row.a1Total += row.a1Unit * quantity
    row.a0Total += number(row.a0Unit) * quantity
    row.bomTotal += number(row.bomUnit) * quantity
    row.dealerTotal += row.dealerUnit * quantity
    row.actualTotal += row.actualFactoryUnit * quantity
    row.bidTotal += row.proposedBidUnit * quantity
    row.budgetTotal += row.proposedBudgetUnit * quantity
    const remark = text(item.remark)
    if (remark && !row.remarks.includes(remark)) row.remarks.push(remark)
    row.remark = row.remarks.join('；')
  }
  return [...grouped.values()].map(row => {
    const quantity = number(row.quantity)
    const auxiliaryTotal = row.sourceItems.reduce((total, item) => (
      total + Math.max(number(props.auxiliaryFeeUnit(item)), 0) * Math.max(number(item.quantity), 0)
    ), 0)
    const auxiliaryUnit = quantity > 0 ? auxiliaryTotal / quantity : 0
    const pricingItem = {
      ...row.sourceItems[0],
      actual_factory_unit_price: row.actualFactoryUnit,
      a1_unit_price: row.a1Unit,
      dealer_margin_rate: row.dealerMarginRate,
      budget_audit_margin_rate: row.budgetAuditMarginRate,
    }
    row.auxiliaryUnit = auxiliaryUnit
    row.salesMargin = props.productBusiness
      ? (row.actualFactoryUnit > 0
        ? (row.actualFactoryUnit - row.a1Unit - auxiliaryUnit) / row.actualFactoryUnit * 100
        : 0)
      : salesMarginRate(pricingItem)
    row.proposedBidUnit = proposedBidUnitPrice(pricingItem)
    row.proposedBudgetUnit = proposedBudgetUnitPrice(pricingItem)
    return row
  })
})

function emitPriceChange(row, field, value) {
  // Prices and rates are part of the grouping key. Commit on change so an
  // unfinished input cannot merge/reorder rows or replace its own editor.
  emit('price-change', {
    field,
    value,
    items: [...row.sourceItems],
  })
}

const visibleRows = computed(() => {
  return summaryRows.value.filter(row => matchesSearch(keyword.value, [row.name, row.model, row.brand]))
})

const totalQuantity = computed(() => summaryRows.value.reduce((sum, row) => sum + row.quantity, 0))
const uniqueProductCount = computed(() => new Set(props.items.map(item => {
  const snapshot = item.snapshot_json || {}
  return item.product_id ? `product:${item.product_id}` : `snapshot:${text(snapshot.name)}:${text(snapshot.model)}`
})).size)
const totalActual = computed(() => summaryRows.value.reduce((sum, row) => sum + row.actualTotal, 0))
const totalBid = computed(() => summaryRows.value.reduce((sum, row) => sum + row.bidTotal, 0))
const totalBudget = computed(() => summaryRows.value.reduce((sum, row) => sum + row.budgetTotal, 0))
const auxiliarySolutionTotal = computed(() => (
  auxiliaryFeeTotal(props.auxiliaryFees, 'solution')
))

function structureOf(kind) {
  const rows = summaryRows.value.filter(row => productOwnership(row) === kind)
  const actual = rows.reduce((sum, row) => sum + number(row.actualTotal), 0)
  const bid = rows.reduce((sum, row) => sum + number(row.bidTotal), 0)
  const total = totalActual.value
  const profit = bid - actual
  return {
    actual,
    bid,
    profit,
    ratio: total > 0 ? actual / total * 100 : 0,
    margin: bid > 0 ? profit / bid * 100 : 0,
  }
}

const ownStructure = computed(() => structureOf('自有'))
const cooperativeStructure = computed(() => structureOf('外购'))

function tableSummary({ columns, data }) {
  const sum = key => data.reduce((total, row) => total + number(row[key]), 0)
  const totals = {
    singleQuantity: sum('singleQuantity'),
    quantity: sum('quantity'),
    a1: sum('a1Total'),
    a0: sum('a0Total'),
    bom: sum('bomTotal'),
    dealer: sum('dealerTotal'),
    actual: sum('actualTotal'),
    bid: sum('bidTotal'),
    budget: sum('budgetTotal'),
  }
  const rate = (cost, amount) => amount > 0 ? formatPercent((amount - cost) / amount * 100) : '0.00%'
  const money = value => `¥${formatMoney(value)}`
  const firstVisibleColumnIndex = columns.findIndex(column => column.columnKey === 'index') >= 0
    ? columns.findIndex(column => column.columnKey === 'index')
    : 0

  return columns.map((column, index) => {
    if (index === firstVisibleColumnIndex) return '合计'
    switch (column.columnKey) {
      case 'quantity': return formatQuantity(props.productBusiness ? totals.quantity : totals.singleQuantity)
      case 'totalQuantity': return formatQuantity(totals.quantity)
      case 'a1': return money(totals.a1)
      case 'a0': return money(totals.a0)
      case 'bom': return money(totals.bom)
      case 'dealer': return money(totals.dealer)
      case 'actualFactory': return money(totals.actual)
      // Keep the displayed actual-factory total unchanged. Our own auxiliary
      // Fees borne by us reduce the effective factory-price base used for the
      // salesperson margin; the displayed actual-factory total stays intact.
      case 'salesMargin': return props.productBusiness && totals.actual <= 0
        ? '--'
        : rate(
          totals.a1 + auxiliarySolutionTotal.value,
          totals.actual,
        )
      case 'dealerMargin': return rate(totals.actual, totals.bid)
      case 'proposedBid': return money(totals.bid)
      case 'budgetAuditMargin': return rate(totals.bid, totals.budget)
      case 'proposedBudget': return money(totals.budget)
      default: return ''
    }
  })
}

function formatMoney(value) {
  return number(value).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

function formatQuantity(value) {
  return formatProductQuantity(value)
}

function formatPercent(value) {
  return `${number(value).toFixed(2)}%`
}
</script>

<style scoped>
.product-summary { padding: 16px 18px 24px; }
.summary-metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; margin-bottom: 12px; }
.summary-metrics.product-business-metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.summary-metrics article { min-height: 82px; display: flex; justify-content: center; flex-direction: column; padding: 12px 15px; border: 1px solid #dfe7f0; border-radius: 7px; background: #fff; }
.summary-metrics span { color: #718096; font-size: 11px; }
.summary-metrics strong { margin-top: 6px; color: #172033; font-size: 20px; font-variant-numeric: tabular-nums; }
.summary-metrics small { margin-left: 6px; color: #718096; font-size: 11px; }
.summary-structure-panel { margin-bottom: 12px; overflow: hidden; border: 1px solid #dce5ef; border-radius: 7px; background: #fff; }
.summary-structure-head { display: flex; align-items: center; justify-content: space-between; min-height: 34px; padding: 0 12px; border-bottom: 1px solid #e5ecf3; background: #f7fafc; }
.summary-structure-head strong { color: #334155; font-size: 12px; font-weight: 900; }
.summary-structure-head span { color: #8191a5; font-size: 10px; }
.summary-structure-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); }
.summary-structure-row { min-width: 0; padding: 7px 9px; }
.summary-structure-row + .summary-structure-row { border-left: 1px solid #e5ecf3; }
.summary-structure-row.own { background: #fbfdff; }
.summary-structure-row.cooperative { background: #fcfdfd; }
.summary-structure-label { display: flex; align-items: center; gap: 6px; margin-bottom: 5px; color: #55708c; font-size: 10px; }
.summary-structure-label i { width: 7px; height: 7px; flex: 0 0 7px; border-radius: 50%; background: #4f8fca; }
.summary-structure-row.cooperative .summary-structure-label i { background: #9bb9d8; }
.summary-structure-label strong { font-size: 11px; font-weight: 900; }
.summary-structure-label b { margin-left: 0; color: #365f85; font-size: 11px; font-variant-numeric: tabular-nums; }
.summary-structure-metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); }
.summary-structure-metrics > div { min-width: 0; padding: 0 7px; border-left: 1px solid #e5edf4; }
.summary-structure-metrics > div:first-child { padding-left: 0; border-left: 0; }
.summary-structure-metrics span, .summary-structure-metrics strong { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.summary-structure-metrics span { color: #7b8da3; font-size: 9px; }
.summary-structure-metrics strong { margin-top: 2px; color: #385e80; font-size: 11px; font-variant-numeric: tabular-nums; }
.summary-structure-metrics strong.negative { color: #c2413a; }
.summary-panel { overflow: hidden; border: 1px solid #dce5ef; border-radius: 7px; background: #fff; }
.panel-header { min-height: 60px; display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 10px 14px; border-bottom: 1px solid #e5ecf3; }
.panel-header div { display: flex; flex-direction: column; gap: 3px; }
.panel-header strong { color: #1e293b; font-size: 15px; }
.panel-header span { color: #7c8da3; font-size: 11px; }
.panel-header-actions { display: flex !important; flex-direction: row !important; align-items: center; gap: 8px; }
.column-visibility-trigger { min-width: 0; max-width: min(330px, 34vw); gap: 6px; overflow: hidden; border-color: #dbe3ee; background: #fff; }
.column-visibility-trigger:hover, .column-visibility-trigger:focus-visible { border-color: #93c5fd; color: #1d4ed8; background: #f8fbff; }
:global(.summary-column-visibility-popover) { padding: 0 !important; border-color: #dbe3ee; border-radius: 9px; box-shadow: 0 12px 28px rgba(15, 23, 42, .14); }
.column-visibility-panel { display: grid; gap: 10px; padding: 12px; }
.column-visibility-panel-head { display: flex; align-items: center; justify-content: space-between; padding-bottom: 8px; border-bottom: 1px solid #edf2f7; }
.column-visibility-panel-head strong { color: #172033; font-size: 13px; font-weight: 900; }
.column-visibility-panel-actions { display: inline-flex; align-items: center; gap: 2px; }
.column-visibility-panel-actions :deep(.el-button + .el-button) { margin-left: 0; }
.column-visibility-list { display: grid; grid-template-columns: minmax(0, 1fr); gap: 5px; max-height: 310px; overflow-y: auto; scrollbar-width: thin; }
.column-visibility-option { display: flex; min-width: 0; align-items: center; justify-content: flex-start; gap: 6px; padding: 7px 8px; border: 1px solid #e2e8f0; border-radius: 6px; color: #334155; background: #fff; font: inherit; font-size: 12px; font-weight: 750; text-align: left; cursor: grab; user-select: none; transition: border-color .16s ease, color .16s ease, background-color .16s ease, box-shadow .16s ease; }
.column-visibility-option:hover, .column-visibility-option:focus-visible { border-color: #93c5fd; color: #1d4ed8; background: #f8fbff; outline: none; }
.column-visibility-option.is-hidden { color: #94a3b8; background: #f8fafc; }
.column-visibility-option:active { cursor: grabbing; }
.column-visibility-option.is-dragging { opacity: .2; border-color: #60a5fa; background: #eff6ff; box-shadow: inset 0 0 0 1px #60a5fa; }
.column-sort-move { transition: transform .16s cubic-bezier(.2, .8, .2, 1); }
.column-visibility-option svg { flex: 0 0 auto; color: #2563eb; }
.column-visibility-option.is-hidden svg { color: #94a3b8; }
.column-drag-handle { display: inline-flex; flex: 0 0 auto; align-items: center; justify-content: center; color: #94a3b8; cursor: grab; }
.column-drag-handle:active { cursor: grabbing; }
.column-drag-handle svg { color: currentColor; }
.column-visibility-option > :last-child { margin-left: auto; }
.column-visibility-note { padding: 8px 9px; border-radius: 6px; color: #92400e; background: #fffbeb; font-size: 11px; font-weight: 750; line-height: 1.5; }
.table-scroll { width: 100%; overflow: hidden; }
.summary-table { width: 100%; --el-table-header-bg-color: #f6f8fb; --el-table-header-text-color: #45566c; --el-table-border-color: #dfe6ee; }
.summary-table :deep(.el-table__header th.el-table__cell) { height: 44px; }
.summary-table :deep(.el-table__header th.el-table__cell .cell) { text-align: center; }
.summary-table :deep(.el-table__body tr),
.summary-table :deep(.el-table__body td.el-table__cell) { height: 54px; }
.summary-table :deep(.el-table__body td.el-table__cell) { padding-block: 5px; }
.summary-table :deep(.el-table__body td.el-table__cell .cell) { text-align: center !important; }
.summary-table :deep(.el-table__header th:first-child .cell), .summary-table :deep(.el-table__body td .cell) { letter-spacing: 0; }
.summary-table :deep(.el-table__header th:nth-child(2) .cell) { padding-top: 1px; padding-bottom: 1px; }
.summary-table :deep(.el-table__footer-wrapper) { order: 0; }
.summary-table :deep(.el-table__header-wrapper) { order: 1; }
.summary-table :deep(.el-table__body-wrapper) { order: 2; min-height: 0; }
.summary-table :deep(.el-scrollbar__bar.is-horizontal) {
  position: absolute;
  right: 2px;
  bottom: 2px;
  left: 2px;
  z-index: 6;
  display: block;
  height: 3px;
  opacity: 1 !important;
}
.summary-table :deep(.el-scrollbar__bar.is-horizontal .el-scrollbar__thumb) {
  min-width: 64px;
  border-radius: 2px;
  background: #94a3b8;
}
.summary-table :deep(.el-table__footer-wrapper) {
  padding-bottom: 0;
  border-top: 0;
  border-bottom: 1px solid #dbeafe;
  background: #fff;
  box-shadow: 0 3px 10px rgba(15, 23, 42, .05);
}
.summary-table :deep(.el-table__footer-wrapper tr) { height: 54px !important; }
.summary-table :deep(.el-table__footer-wrapper td.el-table__cell) {
  height: 54px !important;
  padding: 5px 0 !important;
  border-top: 0;
  color: #334155;
  background: #f8fbff !important;
  font-size: 13px;
  font-weight: 800;
  font-variant-numeric: tabular-nums;
  text-align: center !important;
}
.summary-table :deep(.el-table__footer-wrapper .cell) {
  min-height: 0;
  display: flex;
  align-items: center;
  justify-content: center !important;
  white-space: nowrap;
}
.summary-table :deep(.el-table__footer-wrapper td:first-child) { color: #1d4ed8; }
.summary-table :deep(.el-table__footer-wrapper td.summary-money-column .cell) { color: #155eef; }
.summary-table :deep(.el-table__footer-wrapper td.summary-rate-column .cell) { color: #16805c; }
.summary-table :deep(.el-table__footer-wrapper td.summary-quantity-column .cell) { color: #243247; }
.summary-product-column-header { min-height: 30px; width: 100%; }
.column-filter { width: 100%; }
.column-filter :deep(.el-input__wrapper) { min-height: 25px; border-radius: 4px; background: #fff; }
.product-cell { min-width: 0; display: flex; align-items: center; justify-content: flex-start; gap: 9px; text-align: left; }
.product-cell > strong { overflow: hidden; color: #243247; font-size: 12px; text-align: left; text-overflow: ellipsis; white-space: nowrap; }
.product-image { width: 40px; height: 40px; display: grid; flex: 0 0 40px; place-items: center; overflow: hidden; border: 1px solid #e2e8f0; border-radius: 5px; color: #9aa9ba; background: #f4f7fa; }
.product-image :deep(.el-image) { width: 100%; height: 100%; }
.custom-option-placeholder { padding: 3px; color: #64748b; font-size: 9px; font-weight: 700; line-height: 1.15; text-align: center; }
.ownership { display: inline-flex; padding: 3px 7px; border-radius: 4px; color: #16794a; background: #eaf8f1; font-size: 11px; font-weight: 700; }
.ownership.outsourced { color: #9a5b13; background: #fff4df; }
.customized { display: inline-flex; padding: 3px 8px; border-radius: 4px; color: #64748b; background: #f1f5f9; font-size: 11px; font-weight: 700; }
.customized.active { color: #1d4ed8; background: #eff6ff; }
.rate { color: #16794a; font-weight: 750; }
.calculated { color: #155eef; font-variant-numeric: tabular-nums; }
.summary-pricing-header { position: relative; width: 100%; min-height: 24px; display: flex; align-items: center; justify-content: center; padding-right: 20px; box-sizing: border-box; }
.summary-pricing-header > span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.summary-pricing-lock { position: absolute; top: 50%; right: 0; width: 19px; height: 19px; display: grid; place-items: center; padding: 0; transform: translateY(-50%); border: 0; border-radius: 4px; color: #94a3b8; background: transparent; cursor: pointer; }
.summary-pricing-lock:hover:not(:disabled), .summary-pricing-lock.unlocked { color: #155eef; background: #eaf2ff; }
.summary-pricing-lock:disabled { cursor: not-allowed; opacity: .45; }
.summary-pricing-input { width: 108px; max-width: 100%; }
.summary-pricing-input :deep(.el-input__wrapper) { min-height: 28px; padding: 0 7px; border-radius: 4px; }
.summary-pricing-input :deep(.el-input__inner) { text-align: center; font-size: 12px; font-variant-numeric: tabular-nums; }
.summary-rate-editor { display: inline-flex; max-width: 100%; align-items: center; justify-content: center; gap: 3px; }
.summary-rate-editor .summary-pricing-input { width: 86px; }
.summary-rate-editor em { color: #64748b; font-size: 11px; font-style: normal; }
.remark-text { display: block; overflow: hidden; color: #64748b; text-overflow: ellipsis; white-space: nowrap; }
.table-note { min-height: 40px; display: flex; align-items: center; padding: 0 14px; border-top: 1px solid #e6edf4; color: #718096; background: #fbfcfd; font-size: 11px; }
.is-compact { padding: 0; }
.is-compact .summary-metrics { margin: 0 0 10px; }
.is-compact .summary-metrics.compact-metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.is-compact .summary-metrics article { min-height: 68px; padding: 10px 12px; }
.is-compact .summary-metrics strong { font-size: 16px; }
.is-compact .summary-structure-panel { margin-bottom: 10px; }
.is-compact .summary-structure-head { min-height: 30px; }
.is-compact .summary-structure-row { padding: 6px 8px; }
.is-compact .summary-structure-label { margin-bottom: 4px; }
.is-compact .summary-panel { border: 0; border-radius: 0; }
.compact-row { padding: 13px; border-bottom: 1px solid #e4ebf2; }
.compact-row:last-child { border-bottom: 0; }
.compact-row header { display: grid; grid-template-columns: 24px 40px minmax(0, 1fr) auto; align-items: center; gap: 8px; }
.row-index { color: #8796a8; font-size: 11px; text-align: center; }
.product-copy { min-width: 0; }
.product-copy strong, .product-copy span { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.product-copy strong { color: #243247; font-size: 12px; }
.product-copy span { margin-top: 2px; color: #7b8da3; font-size: 10px; }
.compact-row header > b { color: #155eef; font-size: 11px; white-space: nowrap; }
.compact-quantities { display: grid; justify-items: end; gap: 2px; white-space: nowrap; }
.compact-quantities small { color: #7b8da3; font-size: 9px; }
.compact-quantities b, .total-quantity { color: #155eef; font-size: 11px; font-variant-numeric: tabular-nums; }
.attribute-line { display: flex; gap: 18px; margin: 9px 0 0 72px; color: #7b8da3; font-size: 10px; }
.attribute-line b { margin-left: 4px; color: #334155; }
.compact-group { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); margin: 10px 0 0 72px; overflow: hidden; border: 1px solid #e1e8f0; border-radius: 5px; }
.compact-group > div { min-width: 0; padding: 7px 8px; }
.compact-group > div:nth-of-type(even) { border-left: 1px solid #e1e8f0; }
.compact-group > div:nth-of-type(n + 3) { border-top: 1px solid #e1e8f0; }
.compact-group span, .compact-group b { display: block; }
.compact-group span { color: #7b8da3; font-size: 9px; }
.compact-group b { margin-top: 3px; overflow: hidden; color: #334155; font-size: 11px; text-overflow: ellipsis; white-space: nowrap; }
@media (max-width: 900px) { .summary-metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 680px) { .product-summary { padding: 12px; } .is-compact { padding: 0; } .compact-group, .attribute-line { margin-left: 0; } }
@media (max-width: 680px) { .summary-structure-grid { grid-template-columns: 1fr; } .summary-structure-row + .summary-structure-row { border-top: 1px solid #e5ecf3; border-left: 0; } }
</style>
