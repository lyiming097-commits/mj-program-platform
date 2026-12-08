<template>
  <div class="mall-wrap" :class="{ 'solution-mode': solutionPickMode }">
    <el-alert v-if="productsError || categoriesError || preferenceError" type="warning" :closable="false" show-icon :title="productsError || categoriesError || preferenceError">
      <el-button size="small" @click="retryCatalog">重新加载</el-button>
    </el-alert>
    <section class="market-shell" :class="{ 'solution-sticky-head': solutionPickMode }">
      <div v-if="solutionPickMode" class="solution-context-strip">
        <div class="context-path">
          <span v-for="(item, index) in contextPathItems" :key="item.label" class="context-chip">
            <small>{{ item.label }}</small>
            <strong>{{ item.value }}</strong>
            <el-icon v-if="index < contextPathItems.length - 1"><ArrowRight /></el-icon>
          </span>
        </div>
        <el-button plain class="return-solution-btn" @click="returnSolution">
          返回方案
        </el-button>
      </div>

      <!-- Header -->
      <div v-if="solutionPickMode" class="mall-top">
        <div class="mall-brand">
          <div class="brand-mark">
            <el-icon><Shop /></el-icon>
          </div>
          <div class="brand-copy">
            <span class="brand-name">{{ mallTitle }}</span>
            <span class="brand-sub">{{ mallSubtitle }}</span>
          </div>
        </div>

        <div class="mall-search">
          <el-input
            v-model="filters.keyword"
            placeholder="搜索商品名称、型号、品牌..."
            size="large"
            clearable
            @input="scheduleSearch"
            @keyup.enter="openFirstProduct"
            @clear="search"
            class="search-inp"
          >
            <template #prefix>
              <el-icon><Search /></el-icon>
            </template>
          </el-input>
        </div>

        <el-button
          plain
          class="solution-price-setting-button"
          aria-haspopup="dialog"
          data-ai-action="mall.price-preference.open"
          @click="pricePreferenceVisible = true"
        >
          <SlidersHorizontal :size="15" aria-hidden="true" />
          {{ activePriceLabel }}
        </el-button>

      </div>

      <div v-if="solutionPickMode" class="solution-control-panel">
        <div class="catalog-filter-panel">
          <div class="catalog-filter-head">
            <div class="catalog-filter-heading">
              <strong class="catalog-filter-title">商品分类</strong>
              <span>{{ topCategories.length }} 个一级分类</span>
            </div>
            <div class="catalog-current">
              <span>当前筛选</span>
              <strong>{{ selectedCatalogPath }}</strong>
              <button v-if="hasCatalogFilter" type="button" class="catalog-clear" @click="clearCatalogFilter">清除</button>
            </div>
          </div>

          <div class="catalog-filter-row catalog-primary-row">
            <div class="catalog-row-label">
              <strong>一级分类</strong>
              <span>商品目录</span>
            </div>
            <div class="sub-pills primary-pills">
                <button
                  v-for="cat in topCategories"
                  :key="cat.id"
                  type="button"
                  class="pill"
                  :data-category-id="cat.id"
                  :title="cat.name"
                  :aria-pressed="isTopCatalogActive(cat)"
                  :class="{ on: isTopCatalogActive(cat) }"
                  @click="selectCatalog(cat)"
                >
                  {{ cat.name }}
                </button>
            </div>
          </div>

          <div v-if="subCategories.length" class="catalog-filter-row catalog-secondary-row">
            <div class="catalog-row-label">
              <strong>二级分类</strong>
              <span>{{ activeTopCatalog?.name }}</span>
            </div>
            <div class="sub-pills">
              <button
                v-for="sub in subCategories"
                :key="sub.id"
                type="button"
                class="pill sub"
                :title="sub.name"
                :aria-pressed="isCatalogPathActive(sub)"
                :class="{ on: isCatalogPathActive(sub) }"
                @click="selectCatalog(sub)"
              >
                {{ sub.name }}
              </button>
            </div>
          </div>

          <div v-if="thirdCategories.length" class="catalog-filter-row catalog-tertiary-row">
            <div class="catalog-row-label">
              <strong>三级分类</strong>
              <span>{{ activeSecondCategory?.name }}</span>
            </div>
            <div class="sub-pills">
              <button
                v-for="third in thirdCategories"
                :key="third.id"
                type="button"
                class="pill sub"
                :title="third.name"
                :aria-pressed="isCatalogPathActive(third)"
                :class="{ on: isCatalogPathActive(third) }"
                @click="selectCatalog(third)"
              >
                <span class="third-pill-name">{{ third.name }}</span>
                <span class="third-pill-count">{{ Number(third.product_count) || 0 }}</span>
              </button>
            </div>
          </div>
          <div v-if="seriesDesktop && fourthCategories.length" class="catalog-filter-row catalog-tertiary-row">
            <div class="catalog-row-label">
              <strong>{{ activeThirdCategory?.name }}</strong>
            </div>
            <div class="sub-pills">
              <button
                v-for="fourth in fourthCategories"
                :key="fourth.id"
                type="button"
                class="pill sub"
                :title="fourth.name"
                :aria-pressed="isCatalogPathActive(fourth)"
                :class="{ on: isCatalogPathActive(fourth) }"
                @click="selectCatalog(fourth)"
              >
                <span class="third-pill-name">{{ fourth.name }}</span>
                <span class="third-pill-count">{{ Number(fourth.product_count) || 0 }}</span>
              </button>
            </div>
          </div>
        </div>

      </div>
    </section>

    <div class="product-shell">
      <main class="product-main">
        <div v-if="!solutionPickMode" class="catalog-filter-panel homepage-category-panel" :class="{ 'has-third-sidebar': sidebarSubCategories.length }">
          <div class="homepage-command-pill">
            <div class="homepage-primary-categories" aria-label="一级分类">
              <button
                v-for="cat in topCategories"
                :key="cat.id"
                type="button"
                class="pill"
                :data-category-id="cat.id"
                :title="cat.name"
                :aria-pressed="isTopCatalogActive(cat)"
                :class="{ on: isTopCatalogActive(cat) }"
                @click="selectCatalog(cat)"
              >
                {{ cat.name }}
              </button>
            </div>
            <div class="homepage-inline-search">
              <el-input
                v-model="filters.keyword"
                placeholder="搜索商品名称、型号、品牌..."
                size="large"
                clearable
                @input="scheduleSearch"
                @keyup.enter="openFirstProduct"
                @clear="search"
                class="search-inp"
              >
                <template #prefix>
                  <el-icon><Search /></el-icon>
                </template>
              </el-input>
            </div>
            <el-button plain class="cart-entry homepage-inline-cart" aria-label="打开购物车" @click="router.push('/cart')">
              <el-icon><ShoppingCart /></el-icon>
              <span>购物车</span>
              <strong v-if="cartCount">{{ cartCount > 99 ? '99+' : cartCount }}</strong>
            </el-button>
          </div>

        </div>

        <div v-if="!solutionPickMode" class="homepage-results-layout" :class="{ 'has-third-sidebar': sidebarSubCategories.length, 'filter-sidebar-collapsed': filterSidebarCollapsed }">
          <aside v-if="sidebarSubCategories.length" class="third-category-sidebar" :class="{ 'is-collapsed': filterSidebarCollapsed }" :aria-label="seriesDesktop ? '商品分类筛选' : '二级和三级分类筛选'">
            <div class="third-sidebar-heading">
              <div v-if="!filterSidebarCollapsed" class="third-sidebar-heading-copy">
                <strong>筛选</strong>
                <span>{{ sidebarSubCategories.length }}</span>
              </div>
              <button
                type="button"
                class="filter-sidebar-toggle is-mobile"
                :aria-label="filterSidebarCollapsed ? '展开筛选侧栏' : '收起筛选侧栏'"
                :title="filterSidebarCollapsed ? '展开筛选侧栏' : '收起筛选侧栏'"
                @click="filterSidebarCollapsed = !filterSidebarCollapsed"
              >
                <ChevronRight v-if="filterSidebarCollapsed" :size="16" aria-hidden="true" />
                <ChevronLeft v-else :size="16" aria-hidden="true" />
              </button>
            </div>
            <div v-if="!filterSidebarCollapsed" class="third-sidebar-options">
              <div v-for="sub in sidebarSubCategories" :key="sub.id" class="second-category-group">
                <button
                  type="button"
                  class="second-category-toggle"
                  :class="{ on: isCatalogPathActive(sub) }"
                  :aria-expanded="isCatalogPathActive(sub)"
                  @click="selectCatalog(sub)"
                >
                  <span class="second-category-name" :title="sub.name">{{ sub.name }}</span>
                  <span v-if="hideThirdCategoryLevel" class="third-option-count second-category-count">{{ Number(sub.product_count) || 0 }}</span>
                  <ChevronDown v-else :size="15" aria-hidden="true" />
                </button>
                <div v-if="!hideThirdCategoryLevel && isCatalogPathActive(sub) && sub.children?.length" class="third-sidebar-options">
                  <template v-for="third in sub.children" :key="third.id">
                    <button
                      type="button"
                      class="third-category-option"
                      :class="{ on: Number(third.id) === selectedCategoryId }"
                      :aria-expanded="seriesDesktop && third.children?.length ? isCatalogPathActive(third) : undefined"
                      :aria-pressed="Number(third.id) === selectedCategoryId"
                      @click="selectCatalog(third)"
                    >
                      <span class="third-option-name" :title="third.name">{{ third.name }}</span>
                      <span v-if="hasCategoryIntroductionVideo(third)" class="third-option-media" title="介绍视频" aria-label="介绍视频"><SquarePlay :size="14" aria-hidden="true" /></span>
                      <span class="third-option-count">{{ Number(third.product_count) || 0 }}</span>
                    </button>
                    <div v-if="seriesDesktop && third.children?.length && isCatalogPathActive(third)" class="third-sidebar-options fourth-category-options" role="group" :aria-label="third.name + '的子分类'">
                      <button v-for="fourth in third.children" :key="fourth.id" type="button" class="third-category-option"
                        :class="{ on: isCatalogPathActive(fourth) }" :aria-pressed="isCatalogPathActive(fourth)" @click="selectCatalog(fourth)">
                        <span class="third-option-name" :title="fourth.name">{{ fourth.name }}</span>
                        <span class="third-option-count">{{ Number(fourth.product_count) || 0 }}</span>
                      </button>
                    </div>
                  </template>
                </div>
              </div>
            </div>
            <div class="third-sidebar-footer">
              <button
                type="button"
                class="filter-sidebar-toggle is-desktop"
                :aria-label="filterSidebarCollapsed ? '展开筛选侧栏' : '收起筛选侧栏'"
                :title="filterSidebarCollapsed ? '展开筛选侧栏' : '收起筛选侧栏'"
                @click="filterSidebarCollapsed = !filterSidebarCollapsed"
              >
                <ChevronRight v-if="filterSidebarCollapsed" :size="16" aria-hidden="true" />
                <ChevronLeft v-else :size="16" aria-hidden="true" />
              </button>
            </div>
          </aside>

          <div class="homepage-results-main">
            <div class="homepage-results-toolbar" role="toolbar" aria-label="商品结果工具">
              <div class="homepage-results-overview">
                <div v-if="resultCategory" class="homepage-category-heading">
                  <h2 :title="resultCategory.name">{{ resultCategory.name }}</h2>
                  <button v-if="hasCategoryIntroductionVideo(introductionCategory)" type="button" class="homepage-category-media-button" title="查看介绍视频" aria-haspopup="dialog" @click="openCategoryVideo">
                    <SquarePlay :size="16" aria-hidden="true" />介绍视频
                  </button>
                  <div v-if="currentSeriesScope" class="prod-feedback-control series-feedback-control">
                    <button type="button" class="homepage-category-media-button series-feedback-button" aria-haspopup="dialog"
                      :aria-label="`对${proposalCategoryLabel}提议`" data-ai-action="mall.series.feedback.open"
                      @click="openSeriesFeedback('create')">我要提议</button>
                    <button v-if="seriesFeedbackOpenCount" type="button" class="prod-feedback-count"
                      :aria-label="`查看${proposalCategoryLabel}的 ${seriesFeedbackOpenCount} 个待接受或正在处理的提议`"
                      :title="`${seriesFeedbackOpenCount} 个待接受或正在处理的分类提议`"
                      @click="openSeriesFeedback('open')">{{ seriesFeedbackOpenCount }}</button>
                    <button v-if="seriesFeedbackError" type="button" class="series-feedback-retry" :title="seriesFeedbackError"
                      @click="refreshSeriesFeedback">数量加载失败，重试</button>
                  </div>
                </div>
                <div class="homepage-product-count" aria-live="polite">
                  <span>共</span>
                  <strong>{{ total.toLocaleString('zh-CN') }}</strong>
                  <span>款产品</span>
                </div>
              </div>
              <div class="homepage-result-actions">
                <button
                  type="button"
                  class="homepage-price-button"
                  aria-haspopup="dialog"
                  data-ai-action="mall.price-preference.open"
                  @click="pricePreferenceVisible = true"
                >
                  <SlidersHorizontal :size="15" aria-hidden="true" />
                  <span>{{ activePriceLabel }}</span>
                </button>
                <el-dropdown
                  trigger="click"
                  popper-class="mall-home-sort-dropdown"
                  @command="handlePriceSort"
                  @visible-change="sortMenuOpen = $event"
                >
                  <button
                    type="button"
                    class="homepage-sort-button"
                    :class="{ 'is-open': sortMenuOpen }"
                    aria-label="选择商品排序"
                  >
                    <ArrowDownUp :size="15" aria-hidden="true" />
                    <span>{{ priceSortLabel }}</span>
                    <ChevronDown :size="14" aria-hidden="true" />
                  </button>
                  <template #dropdown>
                    <el-dropdown-menu>
                      <el-dropdown-item command="default">默认排序</el-dropdown-item>
                      <el-dropdown-item command="price_asc">价格升序</el-dropdown-item>
                      <el-dropdown-item command="price_desc">价格降序</el-dropdown-item>
                    </el-dropdown-menu>
                  </template>
                </el-dropdown>
              </div>
            </div>
            <section v-if="isAccessoryCatalog" class="accessory-catalog-notice" role="note">
              <Info :size="18" aria-hidden="true" />
              <div>
                <strong>附件产品不能在商城单独购买</strong>
                <span>本页用于查看附件资料。</span>
              </div>
            </section>
            <!-- Product Grid -->
            <div class="mall-grid" v-loading="loading">
              <div class="grid" v-if="products.length">
              <div v-for="product in products" :key="product.id" class="prod-card" :class="{ 'has-screen-variants': isLecternDisplayProduct(product) }" @click="openProductCard(product)" :role="product.is_brand_series ? 'button' : undefined" :tabindex="product.is_brand_series ? 0 : undefined" @keydown.enter.self="openProductCard(product)" @keydown.space.self.prevent="openProductCard(product)">
                  <div class="prod-img" :class="{ 'is-classroom-board-carousel': isClassroomBoardCommodity(product) }">
                    <el-image v-if="cardImageUrl(product)" :src="cardImageUrl(product)" fit="contain">
                      <template #error>
                        <div class="prod-img-pl">
                          <el-icon :size="40"><PictureFilled /></el-icon>
                        </div>
                      </template>
                    </el-image>
                    <div v-else class="prod-img-pl">
                      <el-icon :size="40"><PictureFilled /></el-icon>
                    </div>
                    <div v-if="isDevelopingProduct(product) || cardProductTag(product)" class="prod-image-tags">
                      <span v-if="isDevelopingProduct(product)" class="prod-lifecycle-tag">开发中</span>
                      <button
                        v-if="cardProductTag(product) && canEditCommodityAttribute(product)"
                        type="button"
                        class="prod-product-tag prod-attribute-edit"
                        :class="`is-${cardProductTag(product).tone}`"
                        :style="{ color: cardProductTag(product).textColor, backgroundColor: cardProductTag(product).backgroundColor }"
                        :aria-label="`设置商品属性：${product.name}，${cardProductTag(product).label}`"
                        aria-haspopup="dialog"
                        data-ai-action="mall.commodity-attribute.edit"
                        @click.stop="openCommodityAttribute(product, $event)"
                      >{{ cardProductTag(product).label }}</button>
                      <span
                        v-else-if="cardProductTag(product)"
                        class="prod-product-tag"
                        :class="`is-${cardProductTag(product).tone}`"
                        :style="{ color: cardProductTag(product).textColor, backgroundColor: cardProductTag(product).backgroundColor }"
                      >{{ cardProductTag(product).label }}</span>
                    </div>
                    <template v-if="cardImageCount(product) > 1">
                      <button type="button" class="prod-image-arrow prod-image-arrow-left" aria-label="上一张图片" @click.stop="shiftCardImage(product, -1)">
                        <ChevronLeft :size="16" />
                      </button>
                      <button type="button" class="prod-image-arrow prod-image-arrow-right" aria-label="下一张图片" @click.stop="shiftCardImage(product, 1)">
                        <ChevronRight :size="16" />
                      </button>
                      <div class="prod-image-progress" aria-hidden="true">
                        <span v-for="indicatorIndex in cardImageIndicatorCount(product)" :key="indicatorIndex" :class="{ active: cardImageIndicatorActive(product, indicatorIndex - 1) }"></span>
                      </div>
                    </template>
                  </div>
                  <div class="prod-body">
                    <div class="prod-meta">
                      <span v-if="product.full_name">{{ product.full_name }}</span>
                      <span v-if="product.model && !product.is_commodity">{{ product.model }}</span>
                      <div v-if="!product.is_brand_series" class="prod-feedback-control">
                        <button
                          type="button"
                          class="prod-feedback-btn"
                          data-ai-action="mall.product.feedback.open"
                          title="我要提议"
                          :aria-label="`提议商品：${product.name || product.full_name || '未命名商品'}`"
                          @click.stop="openProductFeedback(product)"
                        >
                          <MessageSquareText aria-hidden="true" />
                          <span>我要提议</span>
                        </button>
                        <button
                          v-if="productFeedbackOpenCount(product)"
                          type="button"
                          class="prod-feedback-count"
                          :title="`查看 ${productFeedbackOpenCount(product)} 个待接受或正在处理的提议`"
                          :aria-label="`查看商品“${product.name || product.full_name || '未命名商品'}”的 ${productFeedbackOpenCount(product)} 个待接受或正在处理的提议`"
                          @click.stop="openProductFeedbackRecords(product)"
                        >{{ productFeedbackOpenCount(product) }}</button>
                      </div>
                    </div>
                    <div class="prod-name">{{ product.name }}</div>
                    <ScreenVariantList :product="product" action-label="选购" @select="openQuickAdd" />
                    <div v-if="!isLecternAccessoryProduct(product)" class="prod-bottom">
                      <div class="price-stack">
                        <span v-if="commodityDisplayPrice(product) !== null" class="price-label">{{ product.display_price_label || activePriceLabel }}</span>
                        <span v-if="commodityDisplayPrice(product) !== null" class="prod-price">¥{{ formatPrice(commodityDisplayPrice(product)) }}起</span>
                        <span v-else class="prod-price price-unavailable">暂无标价</span>
                      </div>
                    </div>
                    <div v-if="!isLecternAccessoryProduct(product)" class="prod-card-actions" @click.stop>
                      <button type="button" class="prod-add-btn" @click="openQuickAdd(product)">
                        <el-icon><ShoppingCart /></el-icon>加购
                      </button>
                    </div>
                    <button v-else type="button" class="accessory-detail-button" @click.stop="goDetail(product.id)">
                      <Eye :size="15" aria-hidden="true" />
                      查看附件资料
                    </button>
                  </div>
                </div>
              </div>
              <section v-if="!loading && !productsError && !products.length" class="catalog-empty">
                <div class="catalog-empty-icon"><el-icon><Box /></el-icon></div>
                <h3>{{ filters.status === 'active' ? '暂无上架商品' : '当前列表为空' }}</h3>
                <p>可以切换商品状态或调整上方分类，查看其他商品。</p>
              </section>
            </div>
            <div class="pager homepage-results-pager" v-if="total > pagination.page_size">
              <el-pagination
                v-model:current-page="pagination.page"
                :page-size="pagination.page_size"
                :total="total"
                layout="prev, pager, next"
                background
                @current-change="changePage"
              />
            </div>
          </div>
        </div>

        <div v-else class="mall-grid" v-loading="loading">
          <div class="grid" v-if="products.length">
            <div v-for="product in products" :key="product.id" class="prod-card" :class="{ 'has-screen-variants': isLecternDisplayProduct(product) }" @click="openProductCard(product)" :role="product.is_brand_series ? 'button' : undefined" :tabindex="product.is_brand_series ? 0 : undefined" @keydown.enter.self="openProductCard(product)" @keydown.space.self.prevent="openProductCard(product)">
              <div class="prod-img" :class="{ 'is-classroom-board-carousel': isClassroomBoardCommodity(product) }">
                <el-image v-if="cardImageUrl(product)" :src="cardImageUrl(product)" fit="contain">
                  <template #error>
                    <div class="prod-img-pl">
                      <el-icon :size="40"><PictureFilled /></el-icon>
                    </div>
                  </template>
                </el-image>
                <div v-else class="prod-img-pl">
                  <el-icon :size="40"><PictureFilled /></el-icon>
                </div>
                <div v-if="isDevelopingProduct(product) || cardProductTag(product)" class="prod-image-tags">
                  <span v-if="isDevelopingProduct(product)" class="prod-lifecycle-tag">开发中</span>
                  <button
                    v-if="cardProductTag(product) && canEditCommodityAttribute(product)"
                    type="button"
                    class="prod-product-tag prod-attribute-edit"
                    :class="`is-${cardProductTag(product).tone}`"
                    :style="{ color: cardProductTag(product).textColor, backgroundColor: cardProductTag(product).backgroundColor }"
                    :aria-label="`设置商品属性：${product.name}，${cardProductTag(product).label}`"
                    aria-haspopup="dialog"
                    data-ai-action="mall.commodity-attribute.edit"
                    @click.stop="openCommodityAttribute(product, $event)"
                  >{{ cardProductTag(product).label }}</button>
                  <span
                    v-else-if="cardProductTag(product)"
                    class="prod-product-tag"
                    :class="`is-${cardProductTag(product).tone}`"
                    :style="{ color: cardProductTag(product).textColor, backgroundColor: cardProductTag(product).backgroundColor }"
                  >{{ cardProductTag(product).label }}</span>
                </div>
                <template v-if="cardImageCount(product) > 1">
                  <button type="button" class="prod-image-arrow prod-image-arrow-left" aria-label="上一张图片" @click.stop="shiftCardImage(product, -1)">
                    <ChevronLeft :size="16" />
                  </button>
                  <button type="button" class="prod-image-arrow prod-image-arrow-right" aria-label="下一张图片" @click.stop="shiftCardImage(product, 1)">
                    <ChevronRight :size="16" />
                  </button>
                  <div class="prod-image-progress" aria-hidden="true">
                    <span v-for="indicatorIndex in cardImageIndicatorCount(product)" :key="indicatorIndex" :class="{ active: cardImageIndicatorActive(product, indicatorIndex - 1) }"></span>
                  </div>
                </template>
              </div>
              <div class="prod-body">
                <div class="prod-meta">
                  <span v-if="product.full_name">{{ product.full_name }}</span>
                  <span v-if="product.model && !product.is_commodity">{{ product.model }}</span>
                  <div v-if="!product.is_brand_series" class="prod-feedback-control">
                    <button
                      type="button"
                      class="prod-feedback-btn"
                      data-ai-action="mall.product.feedback.open"
                      title="我要提议"
                      :aria-label="`提议商品：${product.name || product.full_name || '未命名商品'}`"
                      @click.stop="openProductFeedback(product)"
                    >
                      <MessageSquareText aria-hidden="true" />
                      <span>我要提议</span>
                    </button>
                    <button
                      v-if="productFeedbackOpenCount(product)"
                      type="button"
                      class="prod-feedback-count"
                      :title="`查看 ${productFeedbackOpenCount(product)} 个待接受或正在处理的提议`"
                      :aria-label="`查看商品“${product.name || product.full_name || '未命名商品'}”的 ${productFeedbackOpenCount(product)} 个待接受或正在处理的提议`"
                      @click.stop="openProductFeedbackRecords(product)"
                    >{{ productFeedbackOpenCount(product) }}</button>
                  </div>
                </div>
                <div class="prod-name">{{ product.name }}</div>
                    <ScreenVariantList :product="product" action-label="选购" @select="openQuickAdd" />
                <div class="prod-bottom">
                  <div class="price-stack">
                    <span v-if="commodityDisplayPrice(product) !== null" class="price-label">{{ product.display_price_label || activePriceLabel }}</span>
                    <span v-if="commodityDisplayPrice(product) !== null" class="prod-price">¥{{ formatPrice(commodityDisplayPrice(product)) }}起</span>
                    <span v-else class="prod-price price-unavailable">暂无标价</span>
                  </div>
                </div>
                <div class="prod-card-actions" @click.stop>
                  <el-button size="small" type="primary" class="prod-add-btn" @click="openQuickAdd(product)">
                    <el-icon><ShoppingCart /></el-icon>{{ isProductBusiness ? '加入方案' : '加入教室' }}
                  </el-button>
                </div>
              </div>
            </div>
          </div>
          <section v-if="!loading && !productsError && !products.length" class="catalog-empty">
            <div class="catalog-empty-icon"><el-icon><Box /></el-icon></div>
            <h3>暂无匹配商品</h3>
            <p>可以切换商品分类或调整搜索条件，查看其他商品。</p>
          </section>
        </div>

        <!-- Pagination -->
        <div class="pager" v-if="solutionPickMode && total > pagination.page_size">
          <el-pagination
            v-model:current-page="pagination.page"
            :page-size="pagination.page_size"
            :total="total"
            layout="prev, pager, next"
            background
            @current-change="changePage"
          />
        </div>
      </main>

      <aside v-if="solutionPickMode" class="solution-cart-panel" v-loading="solutionLoading">
        <div class="cart-panel-head">
          <div>
            <span>{{ isProductBusiness ? '产品清单' : '当前教室' }}</span>
            <h3>{{ isProductBusiness ? solutionInfo?.name || '当前方案' : targetRoomLabel }}</h3>
          </div>
          <strong>{{ roomCartItems.length }}</strong>
        </div>
        <div class="cart-panel-total">
          <span>参考合计</span>
          <strong>¥{{ formatPrice(roomCartTotal) }}</strong>
        </div>
        <div v-if="roomCartItems.length" class="cart-panel-list">
          <article v-for="item in roomCartItems" :key="item.id" class="cart-panel-row">
            <div class="cart-row-img">
              <el-image v-if="itemImage(item)" :src="itemImage(item)" fit="contain">
                <template #error><div class="cart-row-img-pl"><el-icon><PictureFilled /></el-icon></div></template>
              </el-image>
              <div v-else class="cart-row-img-pl"><el-icon><PictureFilled /></el-icon></div>
            </div>
            <div class="cart-row-main">
              <strong>{{ item.snapshot_json?.name || '--' }}</strong>
              <em>x{{ item.quantity }} · ¥{{ formatPrice(item.subtotal) }}</em>
            </div>
          </article>
        </div>
        <el-empty v-else :description="isProductBusiness ? '产品清单还没有商品' : '当前教室还没有商品'" :image-size="54" />
        <el-button type="primary" class="cart-return-btn" @click="returnSolution">返回方案</el-button>
      </aside>
    </div>

    <BrandSeriesPicker
      v-if="activeBrandSeries" :key="activeBrandSeries.id" ref="brandSeriesPicker"
      :series="activeBrandSeries" :submit-product="submitBrandSeriesProduct"
      :submit-label="solutionPickMode ? (isProductBusiness ? '加入产品清单' : '加入当前教室') : '加入购物车'"
      @close="closeBrandSeries" @dirty-change="editorState.seriesDirty = $event" @busy-change="editorState.seriesBusy = $event"
    />

    <CategoryIntroductionVideoDialog v-model="categoryVideoVisible" :category="introductionCategory" />

    <el-dialog
      v-model="quickAddVisible"
      :title="quickProduct ? `加购 - ${quickProduct.name}` : '加购商品'"
      width="520px"
      class="quick-add-dialog"
      :close-on-click-modal="false"
      :before-close="beforeCloseQuickAdd"
    >
      <div v-if="quickProduct" class="quick-add-body">
        <div class="quick-product">
          <div class="quick-img">
            <el-image v-if="quickProductImage" :src="quickProductImage" fit="contain">
              <template #error><div class="quick-img-pl"><el-icon><PictureFilled /></el-icon></div></template>
            </el-image>
            <div v-else class="quick-img-pl"><el-icon><PictureFilled /></el-icon></div>
          </div>
          <div>
            <strong>{{ quickProduct.name }}</strong>
            <span>{{ [quickProduct.full_name, quickProduct.model, quickProduct.category_name].filter(Boolean).join(' / ') || '暂无产品信息' }}</span>
            <em v-if="quickComputedPrice !== null">¥{{ formatPrice(quickComputedPrice) }}</em>
            <em v-else class="price-unavailable">暂无标价</em>
          </div>
        </div>

        <div class="quick-add-bottom">
          <div>
            <span>{{ addTargetLabel }}</span>
          </div>
          <el-input-number v-model="quickQty" :min="1" :max="999" controls-position="right" />
        </div>

        <div class="quick-customization" :class="{ configured: quickQuoteCustomization?.enabled }">
          <div>
            <span>定制属性</span>
            <strong v-if="quickQuoteCustomization?.enabled">{{ quickQuoteCustomization.content }}</strong>
            <strong v-else>可在加入前填写定制要求和附件</strong>
            <em v-if="quickQuoteCustomization?.attachments?.length">{{ quickQuoteCustomization.attachments.length }} 个附件</em>
          </div>
          <el-button
            :type="quickQuoteCustomization?.enabled ? 'primary' : 'default'"
            plain
            @click="openQuickCustomization"
          >
            <el-icon><EditPen /></el-icon>{{ quickQuoteCustomization?.enabled ? '修改定制' : '填写定制' }}
          </el-button>
        </div>
      </div>
      <template #footer>
        <el-button @click="requestCloseQuickAdd">取消</el-button>
        <el-button plain @click="openQuickOptionPicker">选购</el-button>
        <el-button type="primary" :loading="quickAdding" @click="confirmQuickAdd">
          {{ quickQuoteCustomization?.enabled ? '定制并' : '' }}{{ solutionPickMode ? (isProductBusiness ? '加入产品清单' : '加入当前教室') : '加入购物车' }}
        </el-button>
      </template>
    </el-dialog>

    <QuoteCustomizationDialog
      v-model="quickCustomizationVisible"
      :product-name="quickProduct?.name || ''"
      :value="quickQuoteCustomization"
      @save="saveQuickCustomization"
      @clear="clearQuickCustomization"
      @update:model-value="onQuickCustomizationVisibilityChange"
    />

    <ProductFeedbackRecordsDialog
      ref="feedbackRecordsRef"
      v-model="productFeedbackRecordsVisible"
      :product="productFeedbackRecordsProduct"
      :series-scope="productFeedbackSeriesScope"
      :suspended="suspended"
      :initial-tab="productFeedbackInitialTab"
      @summary="handleFeedbackSummary"
      @dirty-change="editorState.feedbackDirty = $event"
      @busy-change="editorState.feedbackBusy = $event"
    />

    <MallPricePreferenceDrawer
      v-model="pricePreferenceVisible"
      @saved="handlePricePreferenceSaved"
    />

    <CommodityAttributeDialog
      ref="commodityAttributeDialog"
      :suspended="suspended"
      @saved="handleCommodityAttributeSaved"
      @dirty-change="editorState.attributeDirty = $event"
      @busy-change="editorState.attributeBusy = $event"
    />

    <RouteDrawer
      v-if="optionPickerVisible"
      :title="optionPickerProductName || '商品选购'"
      size="72%"
      :level="2"
      :closing="optionPickerClosing"
      @close="closeQuickOptionPicker"
      @closed="finishCloseQuickOptionPicker"
    >
      <ProductDetail
        v-if="optionPickerProductId"
        ref="optionPickerDetailRef"
        :product-id="optionPickerProductId"
        embedded
        @close="closeQuickOptionPicker"
      />
    </RouteDrawer>
  </div>
</template>

<script setup>
import { ref, reactive, computed, nextTick, onBeforeUnmount, onMounted, shallowRef, watch } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ArrowDownUp, ChevronDown, ChevronLeft, ChevronRight, Eye, Info, MessageSquareText, SlidersHorizontal, SquarePlay } from 'lucide-vue-next'
import api, { apiGet } from '../api'
import { confirmDiscardChanges, stableSnapshot } from '../utils/unsavedChanges'
import { useAuthStore } from '../stores/auth'
import { readListCache, writeListCache } from '../utils/listCache'
import { boardCardCoverUrls, CARD_COVER_CHANGED, isClassroomBoardCommodity } from '../utils/productCardCovers'
import { isProductOrderType } from '../utils/orderType'
import { archiveMeasurementSnapshot as buildArchiveMeasurementSnapshot, loadProductArchiveGallery } from '../utils/productArchiveGallery'
import { productAttributeTag } from '../utils/productAttributeTag'
import { hasCategoryIntroductionVideo } from '../utils/introductionMediaVisibility'
import {
  isLecternAccessoryCategory,
  isLecternAccessoryProduct,
  moveLecternAccessoryCategoryLast,
} from '../utils/mallAccessoryProducts'
import {
  mallProductFeedbackSourceId,
} from '../utils/productFeedback'
import { useProductFeedbackSummaries } from '../utils/productFeedbackSummaries'
import { mallSeriesProposalScope } from '../utils/productSeriesFeedback'
import { useProductSeriesFeedbackSummary } from '../utils/productSeriesFeedbackSummary'
import ProductFeedbackRecordsDialog from '../components/ProductFeedbackRecordsDialog.vue'
import MallPricePreferenceDrawer from '../components/MallPricePreferenceDrawer.vue'
import CategoryIntroductionVideoDialog from '../components/CategoryIntroductionVideoDialog.vue'
import CommodityAttributeDialog from '../components/CommodityAttributeDialog.vue'
import QuoteCustomizationDialog from '../components/solution/QuoteCustomizationDialog.vue'
import RouteDrawer from '../components/RouteDrawer.vue'
import ProductDetail from './ProductDetail.vue'
import ScreenVariantList from '../components/ScreenVariantList.vue'
import { hideCableSeries, storefrontCategoryTree } from '../utils/categoryDesktop'
import { isLecternDisplayProduct } from '../utils/screenVariants'
import { commodityDisplayPrice, productDisplayPrice } from '../utils/priceDisplay'
import { loadBrandSeriesListing } from '../utils/brandSeries'
import BrandSeriesPicker from '../components/BrandSeriesPicker.vue'

const router = useRouter()
const route = useRoute()
defineProps({ suspended: Boolean })
const emit = defineEmits(['dirty-change', 'busy-change'])
const feedbackRecordsRef = ref(null)
const commodityAttributeDialog = ref(null)
const editorState = reactive({ feedbackDirty: false, feedbackBusy: false, attributeDirty: false, attributeBusy: false, seriesDirty: false, seriesBusy: false })
watch(() => editorState.feedbackDirty || editorState.attributeDirty || editorState.seriesDirty, value => emit('dirty-change', value))
watch(() => editorState.feedbackBusy || editorState.attributeBusy || editorState.seriesBusy, value => emit('busy-change', value))
defineExpose({ discard: () => {
  feedbackRecordsRef.value?.discard()
  commodityAttributeDialog.value?.discard()
  brandSeriesPicker.value?.discard()
} })
const authStore = useAuthStore()
const isAdmin = computed(() => authStore.hasPermission('product.admin'))

const loading = ref(false)
const productsError = ref('')
const categoriesError = ref('')
const preferenceError = ref('')
let listingInitialized = false
const products = ref([])
const activeBrandSeries = shallowRef(null)
const brandSeriesPicker = ref(null)
const {
  openCountFor: productFeedbackOpenCount,
  setOpenCount: setProductFeedbackOpenCount,
} = useProductFeedbackSummaries(products)
const total = ref(0)
const archiveCategories = ref([])
const catalogLoaded = ref(false)
const categories = computed(() => seriesDesktop.value ? storefrontCategoryTree(archiveCategories.value) : archiveCategories.value)
const defaultCategoryEnabled = ref(true)
const categoryPillsRef = ref(null)
const categoryRailState = reactive({ canLeft: false, canRight: false })
const solutionLoading = ref(false)
const solutionInfo = ref(null)
const quickAddVisible = ref(false)
const quickProduct = ref(null)
const quickProductDetail = ref(null)
const quickArchiveProduct = ref(null)
const quickQty = ref(1)
const quickAdding = ref(false)
const quickCustomizationVisible = ref(false)
const quickAddResumeAfterCustomization = ref(false)
const quickQuoteCustomization = ref(null)
const quickAddInitialSnapshot = ref('')
const optionPickerVisible = shallowRef(false)
const optionPickerDetailRef = ref(null)
const optionPickerClosing = shallowRef(false)
const optionPickerProductId = shallowRef(null)
const optionPickerProductName = ref('')
const cartCount = shallowRef(0)
const cardImageIndexes = reactive({})
const productLifecycleRequests = new Map()
const filterSidebarCollapsed = ref(false)
const categoryVideoVisible = ref(false)
const productFeedbackRecordsVisible = ref(false)
const productFeedbackRecordsProduct = ref(null)
const productFeedbackSeriesScope = ref(null)
const productFeedbackInitialTab = ref('create')
const pricePreferenceVisible = ref(false)
const activePriceLabel = ref('媒体价格')
const pricePreferenceCacheKey = ref('market_reference:default')

const filters = reactive({ keyword: String(route.query.keyword || '').slice(0, 200), status: 'active' })
const priceSort = ref(['asc', 'desc'].includes(route.query.price_order) ? route.query.price_order : '')
const sortMenuOpen = ref(false)
const validPage = value => Math.min(100000, Math.max(1, Math.trunc(Number(value)) || 1))
const pagination = reactive({ page: validPage(route.query.page), page_size: 25 })
const productsRequestId = ref(0)
const MALL_CACHE_MAX_AGE = 30 * 60 * 1000
const PRODUCT_SYNC_POLL_DELAYS = [700, 1400, 2500, 4500, 8000, 12000, 18000]
let productSyncTimer = null
let productSearchTimer = null
let pricePreferenceExpiryTimer = null
let categoryRailResizeObserver = null
let refreshCatalogOnNextLoad = true
const mallTitle = '迈杰商城'
const mallSubtitle = '商品选型商城'
const mallHeading = '商品精选'
const DISCOUNT_CATEGORY_ID = 'discount-products'
const CUSTOM_CATEGORY_ID = 'custom-products'
const seriesDesktopMedia = window.matchMedia('(min-width: 768px)')
const seriesDesktop = ref(seriesDesktopMedia.matches)
const ZERO_COUNT_FILTERED_TOP_CATEGORIES = new Set(['自制设备', '自制家具', '合作设备', '合作家具'])
const discountCategory = Object.freeze({ id: DISCOUNT_CATEGORY_ID, name: '折扣商品', children: [] })
const customCategory = Object.freeze({ id: CUSTOM_CATEGORY_ID, name: '定制商品', children: [] })
const topCategories = computed(() => [...categories.value, discountCategory, customCategory])

const priceSortLabel = computed(() => {
  if (priceSort.value === 'asc') return '价格升序'
  if (priceSort.value === 'desc') return '价格降序'
  return '排序'
})

function visibleCategoryTree(nodes) {
  const visible = (Array.isArray(nodes) ? nodes : [])
    .filter(category => String(category?.name || '').trim() !== '未分类')
    .map(category => ({
      ...category,
      children: visibleCategoryTree(category.children),
    }))
  return moveLecternAccessoryCategoryLast(visible)
}

const isDiscountCategory = computed(() => String(route.query.discount || '') === '1')
const isCustomCategory = computed(() => String(route.query.custom || '') === '1')
const isSpecialProductCategory = computed(() => isDiscountCategory.value || isCustomCategory.value)

// Old bookmarks can point at an empty or placeholder child. Resolve the
// closest visible parent using the full archive tree before querying products.
const hiddenSelection = computed(() => {
  if (!seriesDesktop.value || isSpecialProductCategory.value || !route.query.category_id) return null
  const requested = Number(route.query.category_id)
  if (findCategoryPathById(categories.value, requested).length) return null
  const path = findCategoryPathById(archiveCategories.value, requested)
  if (!path.length) return null
  const parent = path.slice(0, -1).reverse().find(node => findCategoryPathById(categories.value, node.id).length)
  return { parentId: parent?.id }
})

watch(() => catalogLoaded.value && hiddenSelection.value, hidden => {
  if (!hidden) return
  router.replace({ path: route.path, query: { ...route.query, category_id: hidden.parentId, page: undefined } })
})

const selectedCategoryId = computed(() => {
  if (isSpecialProductCategory.value) return null
  if (hiddenSelection.value?.parentId) return Number(hiddenSelection.value.parentId)
  if (route.query.category_id && !hiddenSelection.value) return Number(route.query.category_id)
  if (!defaultCategoryEnabled.value) return null
  const defaultCategory = categories.value.find(category => String(category.name || '').trim() === '自制设备')
  return defaultCategory ? Number(defaultCategory.id) : null
})
const hasCatalogFilter = computed(() => Boolean(selectedCategoryId.value) || isSpecialProductCategory.value)
const solutionPickMode = computed(() => route.path.startsWith('/solution-mall') && Boolean(route.query.solution_id))
const solutionId = computed(() => Number(route.query.solution_id) || null)
const isProductBusiness = computed(() => isProductOrderType(solutionInfo.value?.opportunity_order_type))
const opportunityId = computed(() => Number(route.query.opportunity_id || solutionInfo.value?.opportunity_id) || null)
const targetRoom = computed(() => String(route.query.room || '未分组'))
const targetRoomLabel = computed(() => targetRoom.value || '未分组')
const contextPathItems = computed(() => [
  { label: '客户', value: solutionInfo.value?.customer_name || '--' },
  { label: '商机', value: solutionInfo.value?.opportunity_name || '--' },
  { label: '方案', value: solutionInfo.value?.name || '--' },
  ...(isProductBusiness.value ? [] : [{ label: '教室', value: targetRoomLabel.value }]),
])
const roomCartItems = computed(() => {
  if (isProductBusiness.value) return solutionInfo.value?.items || []
  const room = targetRoom.value || '未分组'
  return (solutionInfo.value?.items || []).filter(item => (item.classroom_type || '未分组') === room)
})
const roomCartTotal = computed(() => roomCartItems.value.reduce((sum, item) => sum + (Number(item.subtotal) || 0), 0))
const addTargetLabel = computed(() => solutionPickMode.value
  ? (isProductBusiness.value ? '加入产品清单' : `加入 ${targetRoomLabel.value}`)
  : '加入购物车')

function findCategoryPathById(nodes, categoryId, path = []) {
  for (const node of nodes || []) {
    const nextPath = [...path, node]
    if (Number(node.id) === Number(categoryId)) return nextPath
    const childPath = findCategoryPathById(node.children || [], categoryId, nextPath)
    if (childPath.length) return childPath
  }
  return []
}

const selectedCategoryPath = computed(() => (
  isDiscountCategory.value
    ? [discountCategory]
    : isCustomCategory.value
    ? [customCategory]
    : selectedCategoryId.value
    ? findCategoryPathById(categories.value, selectedCategoryId.value)
    : []
))

const activeTopCatalog = computed(() => isSpecialProductCategory.value ? null : selectedCategoryPath.value[0] || null)
const activeSecondCategory = computed(() => selectedCategoryPath.value[1] || null)
const hideThirdCategoryLevel = computed(() => hideCableSeries(activeTopCatalog.value, seriesDesktop.value))
const activeThirdCategory = computed(() => hideThirdCategoryLevel.value ? null : selectedCategoryPath.value[2] || null)
const activeFourthCategory = computed(() => activeThirdCategory.value && selectedCategoryPath.value[3])
const resultCategory = computed(() => seriesDesktop.value && !isSpecialProductCategory.value
  ? selectedCategoryPath.value.at(-1) : activeFourthCategory.value || activeThirdCategory.value)
const introductionCategory = computed(() => seriesDesktop.value
  ? isSpecialProductCategory.value ? null : selectedCategoryPath.value.at(-1) || null
  : activeThirdCategory.value)
const fourthCategories = computed(() => activeThirdCategory.value?.children || [])
const updateSeriesDesktop = event => { seriesDesktop.value = event.matches }
const currentSeriesScope = computed(() => !solutionPickMode.value && seriesDesktop.value && !isSpecialProductCategory.value
  ? mallSeriesProposalScope(selectedCategoryPath.value) : null)
const proposalCategoryLabel = computed(() => currentSeriesScope.value?.productScopeLevel === 'categoryB'
  ? `产品系列“${resultCategory.value?.name || ''}”`
  : `“${resultCategory.value?.name || ''}”`)
const {
  openCount: seriesFeedbackOpenCount,
  error: seriesFeedbackError,
  refresh: refreshSeriesFeedback,
  setSummary: setSeriesFeedbackSummary,
} = useProductSeriesFeedbackSummary(currentSeriesScope)
onMounted(() => seriesDesktopMedia.addEventListener('change', updateSeriesDesktop))
onBeforeUnmount(() => seriesDesktopMedia.removeEventListener('change', updateSeriesDesktop))

function openSeriesFeedback(tab) {
  if (!currentSeriesScope.value) return
  productFeedbackRecordsProduct.value = null
  productFeedbackSeriesScope.value = { ...currentSeriesScope.value }
  productFeedbackInitialTab.value = tab
  productFeedbackRecordsVisible.value = true
}

function handleFeedbackSummary(summary) {
  if (summary.seriesScope) setSeriesFeedbackSummary(summary)
  else setProductFeedbackOpenCount(summary)
}

function openCategoryVideo() {
  categoryVideoVisible.value = true
}

const subCategories = computed(() => {
  return activeTopCatalog.value?.children || []
})

function hasVisibleProductCount(category) {
  const productCount = Number(category?.product_count)
  return !Number.isFinite(productCount) || productCount !== 0
}

const sidebarSubCategories = computed(() => {
  const children = activeTopCatalog.value?.children || []
  const topCategoryName = String(activeTopCatalog.value?.name || '').trim()
  if (!ZERO_COUNT_FILTERED_TOP_CATEGORIES.has(topCategoryName)) return children
  return children
    .filter(hasVisibleProductCount)
    .map(category => ({
      ...category,
      children: (category.children || []).filter(hasVisibleProductCount),
    }))
})

const thirdCategories = computed(() => {
  if (hideThirdCategoryLevel.value) return []
  return activeSecondCategory.value?.children || []
})
const isAccessoryCatalog = computed(() => selectedCategoryPath.value.some(isLecternAccessoryCategory))

function mallViewerCacheKey() {
  const user = authStore.user || {}
  const viewerId = user.id || user.auth_user_id || authStore.session?.user_id || authStore.session?.auth_user_id || 'current'
  const access = user.canUseSystemAdmin ? 'admin' : 'user'
  return `${viewerId}:${access}`
}

function stableParams(params) {
  return Object.keys(params)
    .sort()
    .map(key => `${key}=${String(params[key] ?? '')}`)
    .join('&')
}

const selectedCatalogPath = computed(() => {
  if (!hasCatalogFilter.value) return '全部商品'
  if (!selectedCategoryPath.value.length) return '当前分类'
  return selectedCategoryPath.value.map(item => item.name).join(' / ')
})

const quickComputedPrice = computed(() => productDisplayPrice(
  quickProductDetail.value || quickProduct.value,
))
const quickProductImage = computed(() => {
  const mediaImage = quickProductDetail.value?.media?.find?.(m => m.type === 'image')?.url
  return mediaImage || quickProduct.value?.image_url || null
})

function cardImageUrls(product) {
  if (isClassroomBoardCommodity(product)) return boardCardCoverUrls(product)
  const urls = Array.isArray(product?.image_urls)
    ? product.image_urls.filter(Boolean).slice(0, 4)
    : []
  if (urls.length) return urls
  return product?.image_url ? [product.image_url] : []
}

const savedCardCovers = new Map()
let cardCoverRevision = 0
function applySavedCardCovers(items, afterRevision = -1) {
  for (const product of items) {
    const ownCover = savedCardCovers.get(Number(product.id))
    if (ownCover && ownCover.revision > afterRevision) Object.assign(product, ownCover.fields)
    for (const member of product.commodity_products || []) {
      const cover = savedCardCovers.get(Number(member.id))
      if (cover && cover.revision > afterRevision) Object.assign(member, cover.fields)
    }
  }
  return items
}
function handleCardCoverChange(event) {
  const updated = event.detail
  savedCardCovers.set(Number(updated.id), { fields: updated, revision: ++cardCoverRevision })
  applySavedCardCovers(products.value)
  for (const product of products.value) {
    if (Number(product.id) === Number(updated.id) || product.commodity_products?.some(item => Number(item.id) === Number(updated.id))) cardImageIndexes[product.id] = 0
  }
}

function cardImageCount(product) {
  return cardImageUrls(product).length
}

function cardImageIndex(product) {
  const maxIndex = Math.max(cardImageCount(product) - 1, 0)
  return Math.min(Number(cardImageIndexes[product?.id] || 0), maxIndex)
}

function cardImageIndicatorCount(product) {
  return Math.min(cardImageCount(product), 4)
}

function cardImageIndicatorActive(product, indicatorIndex) {
  const indicatorCount = cardImageIndicatorCount(product)
  if (!indicatorCount) return false
  const activeIndicator = Math.min(
    Math.floor(cardImageIndex(product) * indicatorCount / cardImageCount(product)),
    indicatorCount - 1,
  )
  return activeIndicator === indicatorIndex
}

function cardImageUrl(product) {
  return cardImageUrls(product)[cardImageIndex(product)] || null
}

function cardProductTag(product) {
  const commodity = commodityAttributes.value.get(commodityId(product)) || product?.commodity || product?.commodity_info || {}
  const attribute = String(
    commodity.commodityAttribute
      ?? commodity.commodity_attribute
      ?? product?.commodityAttribute
      ?? product?.commodity_attribute
      ?? '',
  ).trim()
  const attributeTextColor = commodity.commodityAttributeTextColor
    ?? commodity.commodity_attribute_text_color
    ?? product?.commodityAttributeTextColor
    ?? product?.commodity_attribute_text_color
    ?? commodity.commodityAttributeColor
    ?? commodity.commodity_attribute_color
    ?? product?.commodityAttributeColor
    ?? product?.commodity_attribute_color
    ?? ''
  const attributeBackgroundColor = commodity.commodityAttributeBackgroundColor
    ?? commodity.commodity_attribute_background_color
    ?? product?.commodityAttributeBackgroundColor
    ?? product?.commodity_attribute_background_color
    ?? ''
  const tag = productAttributeTag(attribute, attributeTextColor, attributeBackgroundColor)
  if (tag || attribute !== '普通商品' || !canEditCommodityAttribute(product)) return tag
  // Keep ordinary commodities editable after changing or clearing a featured tag.
  return {
    label: '普通商品',
    tone: 'ordinary',
    textColor: 'var(--el-text-color-secondary)',
    backgroundColor: 'var(--el-fill-color-light)',
  }
}

const canManageCommodityAttributes = ref(false)
const commodityAttributes = ref(new Map())
const commodityAttributeRequests = new Map()
const commodityAttributeRevisions = new Map()
function commodityId(product) {
  return Number(product?.commodity?.id || product?.commodity_info?.id) || 0
}
function canEditCommodityAttribute(product) {
  return seriesDesktop.value && canManageCommodityAttributes.value && commodityAttributes.value.has(commodityId(product))
}
function openCommodityAttribute(product, event) {
  commodityAttributeDialog.value?.open(commodityId(product), event.currentTarget)
}
function handleCommodityAttributeSaved(item) {
  commodityAttributeRevisions.set(Number(item.id), (commodityAttributeRevisions.get(Number(item.id)) || 0) + 1)
  commodityAttributes.value.set(Number(item.id), item)
}
async function loadCommodityAttributePermission() {
  if (!seriesDesktop.value) return
  try {
    const response = await apiGet('/api/product-archive/product-field-permissions/')
    canManageCommodityAttributes.value = response.canManage === true || response.effective?.commodityInfo === 'edit'
    void hydrateCommodityAttributes(products.value)
  } catch { canManageCommodityAttributes.value = false }
}
async function hydrateCommodityAttributes(items) {
  if (!seriesDesktop.value || !canManageCommodityAttributes.value) return
  const ids = [...new Set(items.map(commodityId).filter(Boolean))]
  // The mall catalog is a periodically refreshed snapshot. Read the archive
  // for visible editable cards so saved labels survive a page reload, and
  // only expose the shortcut for commodities within the user's archive scope.
  async function worker() {
    while (ids.length) {
      const id = ids.shift()
      if (commodityAttributeRequests.has(id)) continue
      const revision = commodityAttributeRevisions.get(id) || 0
      const request = apiGet(`/api/product-archive/commodities/${id}/`)
      commodityAttributeRequests.set(id, request)
      try {
        const response = await request
        if (revision === (commodityAttributeRevisions.get(id) || 0) && response.item?.revision) commodityAttributes.value.set(id, response.item)
      } catch (error) {
        if (error.status === 403 || error.status === 404) commodityAttributes.value.delete(id)
      } finally { commodityAttributeRequests.delete(id) }
    }
  }
  await Promise.allSettled(Array.from({ length: Math.min(ids.length, 4) }, worker))
}
watch(seriesDesktop, desktop => {
  if (desktop) void loadCommodityAttributePermission()
  if (listingInitialized) void loadProducts()
})

function isDevelopingProduct(product) {
  return String(product?.lifecycle || '').trim() === '待开发'
}

async function hydrateProductLifecycle(product) {
  if (product?.is_brand_series || !product?.id || Object.prototype.hasOwnProperty.call(product, 'lifecycle')) return
  let request = productLifecycleRequests.get(product.id)
  if (!request) {
    // Supports preview and rolling deployments while an older list API omits lifecycle.
    request = api.get(`/products/${product.id}`)
      .then(response => String(response.data?.lifecycle || '').trim())
      .catch(() => null)
      .finally(() => productLifecycleRequests.delete(product.id))
    productLifecycleRequests.set(product.id, request)
  }
  const lifecycle = await request
  if (lifecycle !== null) product.lifecycle = lifecycle
}

function hydrateProductLifecycles(rows) {
  return Promise.all((Array.isArray(rows) ? rows : []).map(hydrateProductLifecycle))
}

function shiftCardImage(product, direction) {
  const urls = cardImageUrls(product)
  if (urls.length < 2) return
  const current = cardImageIndex(product)
  cardImageIndexes[product.id] = (current + direction + urls.length) % urls.length
}

async function loadCategories() {
  const cacheKey = `categories:v9:${mallViewerCacheKey()}`
  const cachedCategories = readListCache(cacheKey, MALL_CACHE_MAX_AGE)
  if (Array.isArray(cachedCategories)) archiveCategories.value = visibleCategoryTree(cachedCategories)
  try {
    const res = await api.get('/categories', { params: { local_only: true } })
    const categoryTree = visibleCategoryTree(res.data)
    archiveCategories.value = categoryTree
    catalogLoaded.value = true
    writeListCache(cacheKey, categoryTree)
    categoriesError.value = ''
  } catch (error) {
    categoriesError.value = '商品分类加载失败，请重试'
  }
}

async function loadProducts({ syncAttempt = 0 } = {}) {
  if (productSyncTimer) {
    window.clearTimeout(productSyncTimer)
    productSyncTimer = null
  }
  const params = { page: pagination.page, page_size: pagination.page_size, mall_visible: true, view: 'summary' }
  if (isDiscountCategory.value) params.discount = '1'
  if (isCustomCategory.value) params.custom = '1'
  if (filters.status) params.status = filters.status
  if (filters.keyword) params.keyword = filters.keyword
  if (priceSort.value) params.price_order = priceSort.value
  if (route.query.product_scope) params.product_scope = route.query.product_scope
  if (route.query.product_owner) params.product_owner = route.query.product_owner
  if (route.query.product_type) params.product_type = route.query.product_type
  if (route.query.mall_catalog_id) params.mall_catalog_id = route.query.mall_catalog_id
  // 自制设备 storefront 只展示已归入商品的商品卡。未归商品产品仍由
  // 讲台详情页的附件选配请求单独读取，不受这个入口筛选影响。
  if (selectedCategoryPath.value[0]?.name === '自制设备') params.commodity_only = '1'
  if (!isSpecialProductCategory.value && selectedCategoryId.value) params.category_id = selectedCategoryId.value
  if (refreshCatalogOnNextLoad && !isSpecialProductCategory.value) {
    params.refresh_catalog = '1'
    refreshCatalogOnNextLoad = false
  }

  // Bump the listing cache namespace when storefront grouping/filter logic
  // changes. This prevents an older commodity-only response from hiding
  // standalone products until the previous TTL expires.
  const cacheKey = `products:v16:${seriesDesktop.value ? "desktop-series" : "original"}:${mallViewerCacheKey()}:${pricePreferenceCacheKey.value}:${stableParams(params)}`
  const cachedResult = readListCache(cacheKey, MALL_CACHE_MAX_AGE)
  const hasCachedItems = Array.isArray(cachedResult?.items) && cachedResult.items.length > 0
  if (hasCachedItems) {
    products.value = applySavedCardCovers(cachedResult.items)
    void hydrateCommodityAttributes(cachedResult.items)
    void hydrateProductLifecycles(cachedResult.items)
    total.value = Number(cachedResult.total) || 0
    loading.value = false
  } else {
    loading.value = true
  }
  const requestId = ++productsRequestId.value
  const coverRevisionAtRequest = cardCoverRevision
  productsError.value = ''
  try {
    const res = await loadBrandSeriesListing(api, params, { enabled: seriesDesktop.value, categories: archiveCategories.value, isCurrent: () => requestId === productsRequestId.value })
    if (requestId !== productsRequestId.value) return
    // The API returns the canonical mall order (二级分类、三级分类、正式名称、
    // A1 价格、型号). Preserve it here so cached and freshly loaded pages use
    // exactly the same sequence.
    // A list request started before a successful cover save can finish later.
    // Keep the confirmed preference when accepting that older response.
    const items = applySavedCardCovers(res.data.items || [], coverRevisionAtRequest)
    products.value = items
    void hydrateCommodityAttributes(items)
    void hydrateProductLifecycles(items)
    total.value = res.data.total || 0
    if (preferenceError.value) activePriceLabel.value = items[0]?.display_price_label || '价格'
    writeListCache(cacheKey, { items, total: total.value })
    if (res.data.syncing && syncAttempt < PRODUCT_SYNC_POLL_DELAYS.length) {
      const delay = PRODUCT_SYNC_POLL_DELAYS[syncAttempt]
      productSyncTimer = window.setTimeout(() => {
        productSyncTimer = null
        if (requestId === productsRequestId.value) loadProducts({ syncAttempt: syncAttempt + 1 })
      }, delay)
    } else if (syncAttempt > 0 && !res.data.syncing) {
      await loadCategories()
    }
    return requestId === productsRequestId.value ? items : null
  } catch (error) {
    if (requestId === productsRequestId.value) productsError.value = '商品加载失败，请重试'
    return null
  } finally {
    if (requestId === productsRequestId.value) loading.value = false
  }
}

async function loadPricePreference() {
  try {
    const response = await api.get('/mall-price-preference', { params: { summary: 1 } })
    activePriceLabel.value = response.data?.price_label || '媒体价格'
    pricePreferenceCacheKey.value = `${response.data?.price_type || 'market_reference'}:${response.data?.updated_at || 'default'}`
    preferenceError.value = ''
    schedulePricePreferenceExpiry(response.data)
  } catch {
    preferenceError.value = '价格偏好读取失败，商品价格以当前查询结果为准'
    activePriceLabel.value = '价格'
    pricePreferenceCacheKey.value = `unavailable:${Date.now()}`
  }
}

async function retryCatalog() {
  await Promise.allSettled([loadPricePreference(), loadCategories()])
  await loadProducts()
}

async function syncListingQuery() {
  const query = { ...route.query }
  for (const key of ['keyword', 'price_order', 'page']) delete query[key]
  if (filters.keyword) query.keyword = filters.keyword
  if (priceSort.value) query.price_order = priceSort.value
  if (pagination.page > 1) query.page = String(pagination.page)
  await router.replace({ query })
}

async function changePage() { await syncListingQuery(); return loadProducts() }

async function handlePricePreferenceSaved(preference) {
  activePriceLabel.value = preference?.price_label || '媒体价格'
  pricePreferenceCacheKey.value = `${preference?.price_type || 'market_reference'}:${preference?.updated_at || Date.now()}`
  schedulePricePreferenceExpiry(preference)
  pagination.page = 1
  await Promise.all([loadProducts(), loadCartSummary()])
}

function schedulePricePreferenceExpiry(preference = {}) {
  if (pricePreferenceExpiryTimer) window.clearTimeout(pricePreferenceExpiryTimer)
  pricePreferenceExpiryTimer = null
  const expiresAt = Date.parse(preference.display_expires_at || '')
  if (!Number.isFinite(expiresAt)) return
  const delay = Math.max(expiresAt - Date.now() + 250, 0)
  pricePreferenceExpiryTimer = window.setTimeout(async () => {
    pricePreferenceExpiryTimer = null
    await loadPricePreference()
    pagination.page = 1
    await Promise.all([loadProducts(), loadCartSummary()])
    ElMessage.info('价格显示时间已结束，已恢复为媒体价格')
  }, delay)
}

async function loadSolutionContext() {
  if (!solutionPickMode.value || !solutionId.value) {
    solutionInfo.value = null
    return
  }
  solutionLoading.value = true
  try {
    const res = await api.get(`/solutions/${solutionId.value}`)
    solutionInfo.value = res.data
  } finally {
    solutionLoading.value = false
  }
}

async function search() {
  if (productSearchTimer) {
    window.clearTimeout(productSearchTimer)
    productSearchTimer = null
  }
  pagination.page = 1
  await syncListingQuery()
  return loadProducts()
}

function scheduleSearch() {
  if (productSearchTimer) window.clearTimeout(productSearchTimer)
  productSearchTimer = window.setTimeout(() => {
    productSearchTimer = null
    search()
  }, 220)
}

async function openFirstProduct() {
  const keyword = filters.keyword
  const result = await search()
  if (keyword !== filters.keyword) return
  const firstProduct = result?.[0]
  if (firstProduct) openQuickAdd(firstProduct)
}

async function handlePriceSort(command) {
  priceSort.value = command === 'price_asc' ? 'asc' : command === 'price_desc' ? 'desc' : ''
  pagination.page = 1
  await syncListingQuery()
  return loadProducts()
}

function catalogQuery(cat) {
  return cat?.id ? { category_id: cat.id } : {}
}

function isCatalogActive(cat) {
  return Boolean(cat && !isSpecialProductCategory.value && selectedCategoryId.value && Number(cat.id) === selectedCategoryId.value)
}

function isCatalogPathActive(cat) {
  return Boolean(cat && selectedCategoryPath.value.some(item => Number(item.id) === Number(cat.id)))
}

function isTopCatalogActive(cat) {
  if (cat?.id === DISCOUNT_CATEGORY_ID) return isDiscountCategory.value
  if (cat?.id === CUSTOM_CATEGORY_ID) return isCustomCategory.value
  if (isSpecialProductCategory.value) return false
  return Number(selectedCategoryPath.value[0]?.id) === Number(cat?.id)
}

function selectCatalog(cat) {
  defaultCategoryEnabled.value = false
  if (!cat) {
    clearCatalogFilter()
    return
  }
  if (cat.id === DISCOUNT_CATEGORY_ID) {
    router.push({ path: mallPath.value, query: withCatalogQuery({ discount: '1' }) })
    return
  }
  if (cat.id === CUSTOM_CATEGORY_ID) {
    router.push({ path: mallPath.value, query: withCatalogQuery({ custom: '1' }) })
    return
  }
  if (isCatalogActive(cat)) {
    const parent = selectedCategoryPath.value.at(-2)
    if (!parent) {
      clearCatalogFilter()
      return
    }
    const query = withCatalogQuery({ category_id: parent.id })
    router.push({ path: mallPath.value, query })
    return
  }
  const query = withCatalogQuery(catalogQuery(cat))
  router.push({ path: mallPath.value, query })
}

function updateCategoryRailState() {
  const rail = categoryPillsRef.value
  if (!rail) {
    categoryRailState.canLeft = false
    categoryRailState.canRight = false
    return
  }
  categoryRailState.canLeft = rail.scrollLeft > 3
  categoryRailState.canRight = rail.scrollLeft + rail.clientWidth < rail.scrollWidth - 3
}

function revealActiveTopCategory() {
  const rail = categoryPillsRef.value
  const activeButton = rail?.querySelector('.pill.on')
  activeButton?.scrollIntoView({ behavior: 'smooth', block: 'nearest', inline: 'center' })
  window.requestAnimationFrame(updateCategoryRailState)
}

function connectCategoryRail() {
  categoryRailResizeObserver?.disconnect()
  nextTick(() => {
    const rail = categoryPillsRef.value
    if (!rail) return
    updateCategoryRailState()
    revealActiveTopCategory()
    if (typeof ResizeObserver !== 'undefined') {
      categoryRailResizeObserver = new ResizeObserver(updateCategoryRailState)
      categoryRailResizeObserver.observe(rail)
    }
  })
}

function scrollCategoryPills(direction) {
  const rail = categoryPillsRef.value
  if (!rail) return
  rail.scrollBy({
    left: direction * Math.max(Math.floor(rail.clientWidth * 0.72), 240),
    behavior: 'smooth',
  })
}

const mallPath = computed(() => solutionPickMode.value ? '/solution-mall' : '/mall')

function withCatalogQuery(nextCatalogQuery) {
  const query = { ...route.query }
  delete query.product_scope
  delete query.product_type
  delete query.product_owner
  delete query.mall_catalog_id
  delete query.category_id
  delete query.discount
  delete query.custom
  return { ...query, ...nextCatalogQuery }
}

function clearCatalogFilter() {
  defaultCategoryEnabled.value = false
  const query = { ...route.query }
  delete query.product_scope
  delete query.product_type
  delete query.product_owner
  delete query.mall_catalog_id
  delete query.category_id
  delete query.discount
  delete query.custom
  router.push({ path: mallPath.value, query })
}

function openProductCard(product) {
  if (product.is_brand_series) { activeBrandSeries.value = product; return }
  goDetail(product.id)
}

async function submitBrandSeriesProduct(row) {
  const product = row.product
  const detail = (await api.get(`/products/${product.id}`, { params: { mall_price_context: true } })).data
  const snapshot = { ...row.snapshot, ...detail, brand_series: row.snapshot.brand_series }
  if (product.product_archive_id) {
    const gallery = await loadProductArchiveGallery(product.product_archive_id)
    Object.assign(snapshot, buildArchiveMeasurementSnapshot(gallery.archiveProduct))
  }
  await api.post(solutionPickMode.value ? '/solution-items' : '/cart-items', {
    ...(solutionPickMode.value ? { solution_id: solutionId.value, mall_price_context: true,
      classroom_type: isProductBusiness.value ? null : targetClassroomPayload(), discount: 1 } : {}),
    product_id: product.id, quantity: 1, unit_price: Number(detail.guide_price || 0),
    snapshot_json: snapshot,
  })
}

async function closeBrandSeries() {
  activeBrandSeries.value = null
  if (solutionPickMode.value) await loadSolutionContext()
  else await loadCartSummary()
}

function goDetail(id) {
  router.push({
    path: `/product/${id}`,
    query: {
      ...route.query,
      ...(solutionPickMode.value ? {
        solution_id: solutionId.value,
        opportunity_id: opportunityId.value,
        room: targetRoom.value,
        project_scope: route.query.project_scope || 'presales',
        from_solution_mall: '1',
      } : {}),
    },
  })
}

function openProductFeedback(product) {
  productFeedbackSeriesScope.value = null
  if (!mallProductFeedbackSourceId(product)) {
    ElMessage.warning('当前商品缺少有效标识，暂时无法提交提议')
    return
  }
  productFeedbackRecordsProduct.value = product
  productFeedbackInitialTab.value = 'create'
  productFeedbackRecordsVisible.value = true
}

function openProductFeedbackRecords(product) {
  productFeedbackSeriesScope.value = null
  productFeedbackRecordsProduct.value = product
  productFeedbackInitialTab.value = 'open'
  productFeedbackRecordsVisible.value = true
}

function returnSolution() {
  const oppId = opportunityId.value || solutionInfo.value?.opportunity_id
  if (!solutionId.value || !oppId) {
    ElMessage.warning('方案信息加载中，请稍后再试')
    return
  }
  router.push({
    path: `/opportunity/${oppId}/solution/${solutionId.value}`,
    query: { project_scope: route.query.project_scope || 'presales' },
  })
}

function itemImage(item) {
  const snap = item?.snapshot_json || {}
  return snap.image_url || (Array.isArray(snap.images) ? snap.images[0]?.url : null)
}

function targetClassroomPayload() {
  return targetRoom.value === '未分组' ? null : targetRoom.value
}

async function openQuickAdd(product) {
  if (product?.is_brand_series) { activeBrandSeries.value = product; return }
  if (!solutionPickMode.value && isLecternAccessoryProduct(product)) {
    goDetail(product.id)
    return
  }
  if (product?.is_commodity) {
    optionPickerProductId.value = product.id
    optionPickerProductName.value = product.name || product.full_name || '商品选购'
    optionPickerClosing.value = false
    optionPickerVisible.value = true
    return
  }
  quickProduct.value = product
  quickProductDetail.value = null
  quickArchiveProduct.value = null
  quickQty.value = 1
  quickQuoteCustomization.value = null
  quickAddResumeAfterCustomization.value = false
  quickCustomizationVisible.value = false
  quickAddInitialSnapshot.value = quickAddSnapshot()
  quickAddVisible.value = true
  try {
    const [res, gallery] = await Promise.all([
      api.get(`/products/${product.id}`),
      loadProductArchiveGallery(product.product_archive_id),
    ])
    quickProductDetail.value = res.data
    quickArchiveProduct.value = gallery.archiveProduct
  } catch {
    quickAddVisible.value = false
  }
}

function quickAddSnapshot() {
  return stableSnapshot({
    quantity: quickQty.value,
    customization: quickQuoteCustomization.value,
  })
}

function hasUnsavedQuickAdd() {
  return quickAddSnapshot() !== quickAddInitialSnapshot.value
}

async function requestCloseQuickAdd() {
  if (quickAdding.value) return
  if (hasUnsavedQuickAdd() && !(await confirmDiscardChanges({
    message: '当前加购数量或定制内容尚未提交，退出后将不会保留。',
  }))) return
  quickAddVisible.value = false
}

async function beforeCloseQuickAdd(done) {
  if (quickAdding.value) return
  if (hasUnsavedQuickAdd() && !(await confirmDiscardChanges({
    message: '当前加购数量或定制内容尚未提交，退出后将不会保留。',
  }))) return
  done()
}

function openQuickCustomization() {
  // Do not stack two Element Plus dialogs. The parent add dialog's overlay can
  // otherwise cover the customization dialog on smaller viewports.
  quickAddResumeAfterCustomization.value = quickAddVisible.value
  quickAddVisible.value = false
  quickCustomizationVisible.value = true
}

function openQuickOptionPicker() {
  const product = quickProductDetail.value || quickProduct.value
  if (!product?.id) return
  optionPickerProductId.value = product.id
  optionPickerProductName.value = product.name || ''
  optionPickerClosing.value = false
  quickAddVisible.value = false
  optionPickerVisible.value = true
}

function closeQuickOptionPicker() {
  if (optionPickerDetailRef.value?.cardCoverSaving) return
  optionPickerClosing.value = true
}

function finishCloseQuickOptionPicker() {
  optionPickerVisible.value = false
  optionPickerClosing.value = false
  optionPickerProductId.value = null
  optionPickerProductName.value = ''
}

function onQuickCustomizationVisibilityChange(visible) {
  quickCustomizationVisible.value = visible
  if (!visible && quickAddResumeAfterCustomization.value) {
    quickAddResumeAfterCustomization.value = false
    quickAddVisible.value = true
  }
}

function saveQuickCustomization(value) {
  quickQuoteCustomization.value = { ...value }
  quickCustomizationVisible.value = false
  quickAddResumeAfterCustomization.value = false
  quickAddVisible.value = true
}

function clearQuickCustomization() {
  quickQuoteCustomization.value = null
}

async function confirmQuickAdd() {
  const product = quickProductDetail.value || quickProduct.value
  if (!product) return
  if (!solutionPickMode.value && isLecternAccessoryProduct(product)) {
    ElMessage.info('附件产品不能在商城单独购买')
    quickAddVisible.value = false
    return
  }
  if (product.status !== 'active') {
    ElMessage.warning('当前商品暂不可加购')
    return
  }
  quickAdding.value = true
  try {
    if (solutionPickMode.value) {
      await api.post('/solution-items', {
        solution_id: solutionId.value,
        product_id: product.id,
        quantity: quickQty.value,
        unit_price: Number(product.guide_price || 0),
        mall_price_context: true,
        discount: 1.0,
        cost_price: product.cost_price,
        classroom_type: isProductBusiness.value ? null : targetClassroomPayload(),
        snapshot_json: {
          image_url: quickProductImage.value,
          product_archive_id: product.product_archive_id || null,
          kingdeeCode: product.kingdee_code || '',
          ...buildArchiveMeasurementSnapshot(quickArchiveProduct.value),
          quote_customization: quickQuoteCustomization.value || undefined,
        },
      })
      ElMessage.success(isProductBusiness.value ? '已加入产品清单' : '已加入当前教室')
      await loadSolutionContext()
    } else {
      await api.post('/cart-items', {
        product_id: product.id,
        quantity: quickQty.value,
        unit_price: Number(product.guide_price || 0),
        snapshot_json: {
          image_url: quickProductImage.value,
          product_archive_id: product.product_archive_id || null,
          kingdeeCode: product.kingdee_code || '',
          ...buildArchiveMeasurementSnapshot(quickArchiveProduct.value),
          quote_customization: quickQuoteCustomization.value || undefined,
        },
      })
      ElMessage.success(quickQuoteCustomization.value?.enabled ? '定制商品已加入购物车' : '已加入购物车')
      await loadCartSummary()
    }
    quickAddVisible.value = false
  } finally {
    quickAdding.value = false
  }
}

async function loadCartSummary() {
  if (solutionPickMode.value) return
  const res = await api.get('/cart-items')
  cartCount.value = Number(res.data?.total_count || 0)
}

function formatPrice(v) {
  if (v == null) return '0.00'
  return Number(v).toLocaleString('zh-CN', { minimumFractionDigits: 2 })
}

watch(
  () => [
    route.query.category_id,
    route.query.product_scope,
    route.query.product_owner,
    route.query.product_type,
    route.query.mall_catalog_id,
    route.query.discount,
    route.query.custom,
  ],
  async (next, previous) => {
    if (!listingInitialized || next.every((value, index) => value === previous?.[index])) return
    pagination.page = 1
    await syncListingQuery()
    loadProducts()
  },
  { flush: 'post' },
)

watch(
  () => [categories.value.length, selectedCategoryId.value, isSpecialProductCategory.value, solutionPickMode.value],
  connectCategoryRail,
  { flush: 'post' },
)

watch(() => introductionCategory.value?.id, () => {
  categoryVideoVisible.value = false
})

watch(
  () => [route.path, route.query.solution_id, route.query.room],
  () => loadSolutionContext(),
)

watch(() => [route.query.keyword, route.query.price_order, route.query.page], () => {
  const keyword = String(route.query.keyword || '').slice(0, 200)
  const sort = ['asc', 'desc'].includes(route.query.price_order) ? route.query.price_order : ''
  const page = validPage(route.query.page)
  if (keyword === filters.keyword && sort === priceSort.value && page === pagination.page) return
  filters.keyword = keyword
  priceSort.value = sort
  pagination.page = page
  if (listingInitialized) loadProducts()
})

onMounted(async () => {
  window.addEventListener(CARD_COVER_CHANGED, handleCardCoverChange)
  void loadCommodityAttributePermission()
  await Promise.allSettled([loadPricePreference(), loadCategories()])
  listingInitialized = true
  loadProducts()
  connectCategoryRail()
  loadSolutionContext()
  loadCartSummary()
})

onBeforeUnmount(() => {
  window.removeEventListener(CARD_COVER_CHANGED, handleCardCoverChange)
  if (productSyncTimer) window.clearTimeout(productSyncTimer)
  if (productSearchTimer) window.clearTimeout(productSearchTimer)
  if (pricePreferenceExpiryTimer) window.clearTimeout(pricePreferenceExpiryTimer)
  categoryRailResizeObserver?.disconnect()
})
</script>

<style scoped>
.mall-wrap {
  width: 100%;
  max-width: 1400px;
  box-sizing: border-box;
  margin: 0 auto;
  padding: 0 4px 32px;
  color: #1f2937;
}

.mall-wrap.solution-mode {
  max-width: 1500px;
  padding-right: 328px;
  flex: none;
  min-height: auto;
}

.market-shell {
  margin-bottom: 18px;
}

.solution-sticky-head {
  position: sticky;
  top: 0;
  z-index: 30;
  margin: 0 -4px 18px;
  padding: 0 4px 12px;
  background: #f8fafc;
  border-bottom: 1px solid #dbe5ef;
  box-shadow: 0 16px 30px rgba(15, 23, 42, 0.12);
}

.solution-context-strip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  margin-bottom: 14px;
  padding: 12px 14px;
  border: 1px solid #475569;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 10px 28px rgba(15, 23, 42, 0.05);
}

.solution-sticky-head .solution-context-strip {
  margin-bottom: 10px;
  box-shadow: none;
}

.context-path {
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.context-chip {
  min-width: 0;
  display: inline-flex;
  align-items: center;
  gap: 7px;
  color: #64748b;
}

.context-chip small {
  color: #94a3b8;
  font-size: 11px;
  font-weight: 800;
}

.context-chip strong {
  max-width: 180px;
  overflow: hidden;
  color: #111827;
  font-size: 13px;
  font-weight: 900;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.context-chip .el-icon {
  color: #cbd5e1;
}

.return-solution-btn {
  flex-shrink: 0;
  border-radius: 7px;
  font-weight: 800;
  color: #2563eb;
  border-color: #475569;
}

.mall-top {
  display: grid;
  grid-template-columns: minmax(230px, 300px) minmax(360px, 1fr) auto;
  align-items: start;
  gap: 22px;
  margin-bottom: 16px;
}

.solution-mode .mall-top {
  grid-template-columns: minmax(220px, 280px) minmax(420px, 1fr) auto;
  align-items: center;
  margin-bottom: 10px;
}

.solution-price-setting-button {
  min-height: 40px;
  align-self: center;
  gap: 6px;
  color: #1d4ed8;
  border-color: #bfdbfe;
  background: #eff6ff;
}

.solution-mode .mall-search {
  align-self: center;
}

.mall-brand {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.brand-mark {
  width: 46px;
  height: 46px;
  border-radius: 8px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  color: #fff;
  background: #f8fafc;
  box-shadow: 0 12px 24px rgba(19, 84, 122, 0.18);
}

.brand-copy {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
  max-width: 100%;
}

.brand-name {
  display: block;
  font-size: 26px;
  font-weight: 900;
  line-height: 1.1;
  color: #111827;
  background: #f8fafc;
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
  background-clip: text;
  letter-spacing: 1px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.brand-sub {
  font-size: 13px;
  color: #64748b;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.mall-search {
  min-width: 0;
}

.search-inp :deep(.el-input__wrapper) {
  min-height: 46px;
  background: #fff;
  border: 2px solid #2563eb;
  border-radius: 24px;
  box-shadow: 0 8px 22px rgba(19, 84, 122, 0.12);
  transition: border-color 0.2s, box-shadow 0.2s;
}

.search-inp :deep(.el-input__wrapper:hover),
.search-inp :deep(.el-input__wrapper.is-focus) {
  border-color: #2563eb;
  box-shadow: 0 10px 26px rgba(19, 84, 122, 0.18);
}

.top-actions {
  display: flex;
  align-items: center;
  gap: 10px;
}

.cart-entry {
  min-width: 108px;
  font-weight: 750;
}

.cart-entry :deep(.el-icon) {
  font-size: 17px;
}

.cart-entry strong {
  display: inline-flex;
  min-width: 20px;
  height: 20px;
  align-items: center;
  justify-content: center;
  border-radius: 999px;
  background: #2563eb;
  padding: 0 6px;
  color: #fff;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}

.admin-entry {
  border-radius: 999px;
  min-height: 40px;
  padding: 0 16px;
  font-weight: 700;
}

.admin-entry {
  border-color: #2563eb;
  background: #2563eb;
}

.hero-grid {
  --mall-panel-height: 366px;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 14px;
  align-items: stretch;
}

.series-panel {
  background: #fff;
  border: 1px solid #475569;
  border-radius: 8px;
  box-shadow: 0 10px 28px rgba(15, 23, 42, 0.05);
  height: var(--mall-panel-height);
  min-height: var(--mall-panel-height);
  box-sizing: border-box;
}

.catalog-filter-panel {
  min-width: 0;
  color: #334155;
}

.catalog-filter-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  min-height: 56px;
  box-sizing: border-box;
  padding: 10px 16px;
  border-bottom: 1px solid #e8edf3;
  background: #f8fafc;
}

.catalog-filter-heading,
.catalog-current {
  min-width: 0;
  display: flex;
  align-items: baseline;
  gap: 9px;
}

.catalog-filter-heading > span,
.catalog-current > span {
  color: #94a3b8;
  font-size: 11px;
  font-weight: 650;
}

.catalog-filter-title {
  color: #0f172a;
  font-size: 16px;
  font-weight: 850;
  white-space: nowrap;
}

.catalog-current {
  justify-content: flex-end;
  overflow: hidden;
}

.catalog-current strong {
  min-width: 0;
  overflow: hidden;
  color: #1d4ed8;
  font-size: 12px;
  font-weight: 800;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.catalog-clear {
  flex-shrink: 0;
  padding: 0;
  border: 0;
  color: #64748b;
  background: transparent;
  cursor: pointer;
  font: inherit;
  font-size: 12px;
}

.catalog-clear:hover {
  color: #2563eb;
}

.catalog-filter-row {
  display: grid;
  grid-template-columns: 92px minmax(0, 1fr);
  gap: 14px;
  align-items: start;
  padding: 12px 16px;
}

.catalog-filter-row + .catalog-filter-row {
  border-top: 1px solid #eef2f7;
}

.catalog-secondary-row {
  background: #fbfcfe;
}

.catalog-row-label {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding-top: 6px;
}

.catalog-row-label strong {
  color: #334155;
  font-size: 12px;
  font-weight: 800;
  white-space: nowrap;
}

.catalog-row-label span {
  max-width: 92px;
  overflow: hidden;
  color: #94a3b8;
  font-size: 10px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.cat-pills,
.sub-pills {
  min-width: 0;
  display: flex;
  gap: 6px;
  margin: 0;
}

.catalog-pill-browser {
  min-width: 0;
  display: grid;
  grid-template-columns: 32px minmax(0, 1fr) 32px;
  align-items: center;
  gap: 6px;
}

.catalog-pill-browser.without-scroll-controls {
  grid-template-columns: minmax(0, 1fr);
}

.cat-pills {
  overflow-x: auto;
  flex-wrap: nowrap;
  padding: 1px;
  scroll-behavior: smooth;
  scrollbar-width: none;
}

.cat-pills::-webkit-scrollbar {
  display: none;
}

.cat-pills .pill {
  flex: 0 0 auto;
}

.sub-pills {
  flex-wrap: wrap;
}

.catalog-scroll-button {
  width: 32px;
  height: 32px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 1px solid #dbe3ed;
  border-radius: 6px;
  color: #475569;
  background: #fff;
  cursor: pointer;
  transition: border-color 0.16s ease, color 0.16s ease, background 0.16s ease;
}

.catalog-scroll-button:hover:not(:disabled) {
  border-color: #93c5fd;
  color: #1d4ed8;
  background: #eff6ff;
}

.catalog-scroll-button:disabled {
  color: #cbd5e1;
  background: #f8fafc;
  cursor: default;
}

.catalog-scroll-button:focus-visible {
  outline: 2px solid #93c5fd;
  outline-offset: 2px;
}

.pill {
  width: auto;
  max-width: 220px;
  min-height: 32px;
  box-sizing: border-box;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 6px 12px;
  border: 1px solid transparent;
  border-radius: 6px;
  color: #475569;
  background: #f1f5f9;
  cursor: pointer;
  font: inherit;
  font-size: 12px;
  font-weight: 650;
  line-height: 1.2;
  transition: color 0.18s, background 0.18s, border-color 0.18s, box-shadow 0.18s;
  user-select: none;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.pill:hover {
  border-color: #bfdbfe;
  color: #1d4ed8;
  background: #eff6ff;
}

.pill.on {
  border-color: #2563eb;
  color: #fff;
  background: #2563eb;
  box-shadow: 0 3px 8px rgba(37, 99, 235, 0.18);
  font-weight: 800;
}

.pill:focus-visible,
.catalog-clear:focus-visible {
  outline: 2px solid #93c5fd;
  outline-offset: 2px;
}

.pill.sub {
  min-height: 29px;
  padding: 5px 10px;
  border-color: #dbe3ed;
  color: #64748b;
  background: #fff;
  font-size: 11px;
  font-weight: 600;
}

.pill.sub:hover {
  border-color: #93c5fd;
  background: #eff6ff;
}

.pill.sub.on {
  border-color: #60a5fa;
  color: #1d4ed8;
  background: #eff6ff;
  box-shadow: none;
  font-weight: 800;
}

.solution-control-panel {
  padding: 0;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
  box-shadow: none;
  overflow: hidden;
}

.solution-control-panel .toolbar {
  margin: 0;
  padding: 10px 14px;
  border-top: 1px solid #eef2f7;
  }

.solution-control-panel .toolbar h2 {
  font-size: 19px;
}

.product-shell {
  min-width: 0;
}

.product-main {
  min-width: 0;
}

.solution-mode .product-main {
  padding-top: 2px;
}

.series-panels {
  display: grid;
  grid-template-columns: 1fr;
  gap: 0;
  margin: 0;
  min-width: 0;
  height: var(--mall-panel-height);
}

.series-panel {
  min-width: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.series-carousel {
  flex: 1;
  min-height: 0;
  height: 340px;
}

.series-carousel :deep(.el-carousel__container) {
  height: 340px;
}

.series-carousel :deep(.el-carousel__item) {
  padding: 0;
}

.series-carousel :deep(.el-carousel__indicators--outside) {
  margin-top: 6px;
  line-height: 1;
}

.series-carousel :deep(.el-carousel__button) {
  width: 22px;
  height: 4px;
  border-radius: 999px;
  background: #2563eb;
  opacity: 0.22;
}

.series-carousel :deep(.el-carousel__indicator.is-active .el-carousel__button) {
  opacity: 1;
  width: 38px;
}

.series-carousel :deep(.el-carousel__arrow) {
  width: 38px;
  height: 38px;
  border: 1px solid rgba(255, 255, 255, 0.72);
  background: rgba(15, 23, 42, 0.48);
  box-shadow: 0 10px 22px rgba(15, 23, 42, 0.2);
}

.series-slide {
  position: relative;
  display: grid;
  grid-template-columns: minmax(0, 0.95fr) minmax(340px, 0.82fr);
  gap: 18px;
  height: 340px;
  min-height: 340px;
  box-sizing: border-box;
  padding: 26px 34px;
  overflow: hidden;
  background:
    #f8fafc;
}

.series-slide::before {
  content: "";
  position: absolute;
  inset: 0 auto 0 0;
  width: 6px;
  background: var(--series-accent);
}

.series-copy {
  position: relative;
  z-index: 1;
  display: flex;
  flex-direction: column;
  justify-content: center;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
}

.series-copy > span {
  color: var(--series-accent);
  font-size: 12px;
  font-weight: 900;
  letter-spacing: 1px;
}

.series-copy h2 {
  margin: 9px 0 0;
  color: #0f172a;
  font-size: 34px;
  line-height: 1.08;
  font-weight: 900;
  letter-spacing: 0;
}

.series-copy p {
  max-width: 520px;
  margin: 12px 0 0;
  color: #475569;
  font-size: 15px;
  line-height: 1.7;
}

.series-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 16px;
}

.series-tags em {
  padding: 5px 10px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.86);
  border: 1px solid rgba(19, 84, 122, 0.12);
  color: #334155;
  font-size: 12px;
  font-style: normal;
  font-weight: 800;
}

.series-copy button {
  align-self: flex-start;
  margin-top: 22px;
  min-height: 38px;
  padding: 0 18px;
  border: none;
  border-radius: 999px;
  background: var(--series-accent);
  color: #fff;
  font-size: 13px;
  font-weight: 900;
  cursor: pointer;
  box-shadow: 0 12px 22px color-mix(in srgb, var(--series-accent) 24%, transparent);
}

.series-visual {
  position: relative;
  z-index: 1;
  min-width: 0;
  align-self: center;
  height: 238px;
  overflow: hidden;
  border-radius: 8px;
  background:
    #f8fafc;
  border: 1px solid rgba(255, 255, 255, 0.76);
  box-shadow: 0 18px 36px rgba(15, 23, 42, 0.18);
  cursor: pointer;
}

.series-image-stage {
  position: absolute;
  inset: 18px 20px 38px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 8px;
  background:
    #f8fafc;
  border: 1px solid rgba(226, 232, 240, 0.9);
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.78);
}

.series-image-stage::after {
  content: "";
  position: absolute;
  left: 16%;
  right: 16%;
  bottom: 12px;
  height: 12px;
  border-radius: 999px;
  background: rgba(15, 23, 42, 0.08);
  filter: blur(6px);
}

.series-visual :deep(.el-image),
.series-visual-fallback {
  width: 100%;
  height: 100%;
}

.series-visual :deep(.el-image__inner) {
  position: relative;
  z-index: 1;
  max-width: 92%;
  max-height: 88%;
  object-fit: contain;
  transition: transform 0.32s ease;
}

.series-visual:hover :deep(.el-image__inner) {
  transform: scale(1.04);
}

.series-visual-fallback {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  background:
    #f8fafc;
  box-sizing: border-box;
  padding: 0 10px 82px;
}

.series-visual-fallback span {
  position: absolute;
  width: 52%;
  aspect-ratio: 4 / 3;
  border-radius: 8px;
  border: 1px solid color-mix(in srgb, var(--series-accent) 24%, #ffffff);
  background: rgba(255, 255, 255, 0.76);
  box-shadow: 0 18px 34px rgba(15, 23, 42, 0.08);
}

.series-visual-fallback strong {
  position: relative;
  color: var(--series-accent);
  font-size: 26px;
  font-weight: 900;
}

.series-card-mini {
  position: absolute;
  right: 14px;
  bottom: 14px;
  max-width: 230px;
  padding: 10px 12px;
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.9);
  box-shadow: 0 12px 24px rgba(15, 23, 42, 0.14);
}

.series-card-mini small,
.series-card-mini strong {
  display: block;
}

.series-card-mini small {
  color: #64748b;
  font-size: 11px;
  font-weight: 800;
}

.series-card-mini strong {
  margin-top: 3px;
  color: #0f172a;
  font-size: 14px;
  font-weight: 900;
  line-height: 1.3;
  overflow: hidden;
  text-overflow: ellipsis;
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.toolbar {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  margin: 18px 0 18px;
  padding-top: 10px;
}

.toolbar-heading {
  min-width: 0;
}

.toolbar-kicker {
  display: block;
  color: #2563eb;
  font-size: 12px;
  font-weight: 900;
  letter-spacing: 1px;
  margin-bottom: 4px;
}

.toolbar h2 {
  margin: 0;
  color: #111827;
  font-size: 22px;
  line-height: 1.2;
  font-weight: 900;
}

.toolbar-right {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  justify-content: flex-end;
}

.toolbar-count {
  font-size: 13px;
  color: #64748b;
}

.status-tabs {
  display: flex;
  gap: 0;
}

.stab {
  padding: 8px 15px;
  font-size: 12px;
  color: #64748b;
  border: 1px solid #e2e8f0;
  cursor: pointer;
  user-select: none;
  transition: color 0.2s, background 0.2s, border-color 0.2s;
  background: #fff;
}

.stab:first-child { border-radius: 999px 0 0 999px; }
.stab:last-child { border-radius: 0 999px 999px 0; }
.stab + .stab { border-left: none; }
.stab:hover { color: #2563eb; }
.stab.on { background: #111827; color: #fff; border-color: #111827; }

.mall-grid {
  min-height: 400px;
}

.grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 16px;
}

.prod-card {
  background: #fff;
  border: 1px solid #f1f5f9;
  border-radius: 8px;
  overflow: hidden;
  cursor: pointer;
  transition: transform 0.22s, box-shadow 0.22s, border-color 0.22s;
  position: relative;
}

.prod-card:hover {
  border-color: #dbeafe;
  box-shadow: 0 12px 28px rgba(19, 84, 122, 0.14);
  transform: translateY(-3px);
}

.prod-img {
  position: relative;
  aspect-ratio: 1 / 1;
  overflow: hidden;
  background: #f8fafc;
}

.prod-img :deep(.el-image) {
  width: 100%;
  height: 100%;
  box-sizing: border-box;
  padding: 8px;
}

.prod-img :deep(.el-image__inner) {
  object-fit: contain;
}

.prod-img-pl {
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #f1f5f9;
  color: #cbd5e1;
}

.prod-image-tags {
  position: absolute;
  top: 10px;
  left: 10px;
  z-index: 3;
  display: flex;
  align-items: flex-start;
  flex-direction: column;
  gap: 6px;
  pointer-events: none;
}

.prod-product-tag,
.prod-lifecycle-tag {
  display: inline-flex;
  min-height: 25px;
  align-items: center;
  padding: 0 10px;
  border-radius: 5px;
  color: #fff;
  font-size: 12px;
  font-weight: 700;
  line-height: 1;
  white-space: nowrap;
}

.prod-attribute-edit {
  pointer-events: auto;
  border: 0;
  font-family: inherit;
  cursor: pointer;
}
.prod-attribute-edit:hover { box-shadow: 0 0 0 1px currentColor; }
.prod-attribute-edit:focus-visible { outline: 2px solid #2563eb; outline-offset: 3px; }

.prod-lifecycle-tag {
  display: none;
  border: 1px solid #fdba74;
  color: #9a3412;
  background: #fff7ed;
}

.prod-product-tag.is-recommended { background: #2563eb; }
.prod-product-tag.is-economy { background: #0f766e; }
.prod-product-tag.is-traffic { background: #00a653; }
.prod-product-tag.is-star { background: #e8320c; }

.prod-image-arrow {
  position: absolute;
  top: 50%;
  z-index: 2;
  display: inline-flex;
  width: 26px;
  height: 26px;
  align-items: center;
  justify-content: center;
  padding: 0;
  border: 1px solid rgba(226, 232, 240, 0.92);
  border-radius: 50%;
  color: #334155;
  background: rgba(255, 255, 255, 0.94);
  box-shadow: 0 3px 8px rgba(15, 23, 42, 0.14);
  cursor: pointer;
  opacity: 0;
  transform: translateY(-50%);
  transition: opacity 160ms ease, color 160ms ease, border-color 160ms ease;
}

.prod-image-arrow:hover {
  border-color: #93c5fd;
  color: #2563eb;
}

.prod-image-arrow-left {
  left: 10px;
}

.prod-image-arrow-right {
  right: 10px;
}

.prod-img:hover .prod-image-arrow {
  opacity: 1;
}

.prod-img.is-classroom-board-carousel .prod-image-arrow {
  opacity: 1;
}

.prod-image-arrow:focus-visible {
  opacity: 1;
  outline: 2px solid #93c5fd;
  outline-offset: 2px;
}

.prod-image-progress {
  position: absolute;
  right: 0;
  bottom: 8px;
  left: 0;
  z-index: 2;
  display: flex;
  justify-content: center;
  gap: 4px;
  pointer-events: none;
}

.prod-image-progress span {
  display: block;
  width: 22px;
  height: 3px;
  border-radius: 999px;
  background: #cbd5e1;
  opacity: 0.9;
  transition: width 160ms ease, background 160ms ease;
}

.prod-image-progress span.active {
  width: 34px;
  background: #334155;
}

.prod-body {
  padding: 13px 14px 14px;
}

.prod-name {
  min-height: 42px;
  margin-bottom: 9px;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  color: #111827;
  font-size: 15px;
  font-weight: 600;
  line-height: 1.4;
}

.prod-meta {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 6px;
  height: 46px;
  margin-bottom: 10px;
  overflow: hidden;
}

.prod-meta span {
  box-sizing: border-box;
  flex: 0 0 20px;
  max-width: 100%;
  padding: 3px 7px;
  border-radius: 999px;
  background: #f8fafc;
  color: #64748b;
  font-size: 11px;
  line-height: 1.2;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.prod-bottom {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 10px;
  min-height: 42px;
  min-width: 0;
}

.price-stack {
  flex: 1 1 auto;
  min-width: 0;
}

.price-label {
  display: block;
  margin-bottom: 2px;
  color: #94a3b8;
  font-size: 11px;
}

.prod-price {
  color: #e11d48;
  font-size: 20px;
  font-weight: 900;
  font-family: 'Inter', 'SF Mono', 'Consolas', monospace;
  line-height: 1.1;
  white-space: nowrap;
}

.price-unavailable {
  color: #94a3b8;
  font-family: inherit;
  font-size: 14px;
}

.prod-cat {
  box-sizing: border-box;
  flex: 0 1 42%;
  max-width: 45%;
  min-width: 0;
  padding: 4px 8px;
  border-radius: 999px;
  background: #f8fafc;
  color: #2563eb;
  font-size: 12px;
  font-weight: 700;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.prod-action {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid #f8fafc;
  color: #2563eb;
  font-size: 12px;
  font-weight: 800;
  opacity: 0;
  transform: translateY(4px);
  transition: opacity 0.2s, transform 0.2s;
}

.prod-card-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 12px;
}

.accessory-catalog-notice {
  display: flex;
  min-height: 48px;
  align-items: center;
  gap: 10px;
  margin: 0 0 14px;
  border: 1px solid #fecaca;
  border-radius: 7px;
  background: #fff7f7;
  padding: 9px 12px;
  color: #b42318;
}

.accessory-catalog-notice > svg {
  flex: 0 0 auto;
}

.accessory-catalog-notice div {
  display: flex;
  min-width: 0;
  align-items: baseline;
  gap: 8px;
  flex-wrap: wrap;
}

.accessory-catalog-notice strong {
  font-size: 13px;
  font-weight: 700;
}

.accessory-catalog-notice span {
  color: #7f1d1d;
  font-size: 12px;
}

.accessory-detail-button {
  display: inline-flex;
  width: 100%;
  min-height: 32px;
  align-items: center;
  justify-content: center;
  gap: 6px;
  margin-top: 12px;
  border: 1px solid #bfdbfe;
  border-radius: 6px;
  background: #eff6ff;
  color: #1d4ed8;
  cursor: pointer;
  font: inherit;
  font-size: 12px;
  font-weight: 650;
  transition: border-color 160ms ease, background-color 160ms ease;
}

.accessory-detail-button:hover,
.accessory-detail-button:focus-visible {
  border-color: #93c5fd;
  background: #dbeafe;
  outline: 0;
}

.prod-feedback-control {
  display: inline-flex;
  flex: 0 0 auto;
  align-items: center;
  gap: 4px;
  margin-left: auto;
}

.prod-feedback-btn {
  display: inline-flex;
  min-height: 32px;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  gap: 5px;
  padding: 0 11px;
  border: 1px solid #bfdbfe;
  border-radius: 7px;
  color: #2563eb;
  background: #eff6ff;
  cursor: pointer;
  font: inherit;
  font-size: 12px;
  font-weight: 650;
  line-height: 1;
  white-space: nowrap;
  transition: border-color 160ms ease, color 160ms ease, background 160ms ease;
}

.prod-feedback-btn svg {
  width: 14px;
  height: 14px;
  flex: 0 0 auto;
}

.prod-feedback-btn:hover,
.prod-feedback-btn:focus-visible {
  border-color: #93c5fd;
  color: #1d4ed8;
  background: #dbeafe;
  outline: 0;
}

.prod-feedback-count {
  display: inline-flex;
  min-width: 18px;
  height: 18px;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  padding: 0 4px;
  border: 2px solid #fff;
  border-radius: 999px;
  color: #fff;
  background: #ef4444;
  box-shadow: 0 1px 4px rgba(153, 27, 27, 0.24);
  cursor: pointer;
  font: inherit;
  font-size: 10px;
  font-weight: 700;
  line-height: 1;
  font-variant-numeric: tabular-nums;
}

.prod-feedback-count:hover,
.prod-feedback-count:focus-visible {
  background: #dc2626;
  outline: 2px solid #fecaca;
  outline-offset: 1px;
}

.prod-add-btn {
  width: auto;
  min-width: 0;
  flex: 1 1 auto;
  border-radius: 7px;
  font-weight: 900;
  background: #2563eb;
  border-color: #2563eb;
}

.prod-add-btn:hover {
  background: #1d4ed8;
  border-color: #1d4ed8;
}

.prod-card:hover .prod-action {
  opacity: 1;
  transform: translateY(0);
}

.prod-admin {
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px solid #f1f5f9;
  display: flex;
  gap: 4px;
  justify-content: flex-end;
}

.pager {
  margin-top: 36px;
  display: flex;
  justify-content: center;
}

.solution-cart-panel {
  position: fixed;
  top: 86px;
  right: 22px;
  z-index: 12;
  width: 300px;
  max-height: calc(100vh - 112px);
  display: flex;
  flex-direction: column;
  padding: 14px;
  border: 1px solid #475569;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 18px 44px rgba(15, 23, 42, 0.14);
}

.cart-panel-head {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 12px;
  border-bottom: 1px solid #e2e8f0;
}

.cart-panel-head span,
.cart-panel-total span {
  display: block;
  color: #64748b;
  font-size: 12px;
  font-weight: 800;
}

.cart-panel-head h3 {
  margin: 4px 0 0;
  max-width: 190px;
  overflow: hidden;
  color: #111827;
  font-size: 17px;
  font-weight: 900;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.cart-panel-head strong {
  width: 34px;
  height: 34px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 999px;
  color: #2563eb;
  background: #f8fafc;
  border: 1px solid #475569;
}

.cart-panel-total {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 0;
}

.cart-panel-total strong {
  color: #e11d48;
  font-family: 'Inter', 'SF Mono', Consolas, monospace;
  font-size: 16px;
  font-weight: 900;
}

.cart-panel-list {
  min-height: 0;
  overflow-y: auto;
  display: grid;
  gap: 10px;
  padding-right: 2px;
}

.cart-panel-row {
  min-width: 0;
  display: grid;
  grid-template-columns: 48px minmax(0, 1fr);
  gap: 10px;
  padding: 9px;
  border: 1px solid #eef2f7;
  border-radius: 8px;
  background: #f8fafc;
}

.cart-row-img,
.cart-row-img :deep(.el-image),
.cart-row-img-pl {
  width: 48px;
  height: 48px;
  border-radius: 7px;
}

.cart-row-img {
  overflow: hidden;
  background: #fff;
  border: 1px solid #e2e8f0;
}

.cart-row-img-pl {
  display: flex;
  align-items: center;
  justify-content: center;
  color: #94a3b8;
}

.cart-row-main {
  min-width: 0;
  display: grid;
  gap: 3px;
}

.cart-row-main strong,
.cart-row-main span,
.cart-row-main em {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.cart-row-main strong {
  color: #111827;
  font-size: 13px;
  font-weight: 900;
}

.cart-row-main span {
  color: #64748b;
  font-size: 12px;
}

.cart-row-main em {
  color: #2563eb;
  font-size: 12px;
  font-style: normal;
  font-weight: 800;
}

.cart-return-btn {
  width: 100%;
  margin-top: 12px;
  border-radius: 7px;
  font-weight: 900;
  background: #2563eb;
  border-color: #2563eb;
}

.quick-add-dialog :deep(.el-dialog) {
  border-radius: 8px;
  overflow: hidden;
}

.quick-add-body {
  display: grid;
  gap: 14px;
}

.quick-product {
  display: grid;
  grid-template-columns: 72px minmax(0, 1fr);
  gap: 12px;
  padding: 12px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #f8fafc;
}

.quick-img,
.quick-img :deep(.el-image),
.quick-img-pl {
  width: 72px;
  height: 72px;
  border-radius: 8px;
}

.quick-img {
  overflow: hidden;
  background: #fff;
  border: 1px solid #e2e8f0;
}

.quick-img-pl {
  display: flex;
  align-items: center;
  justify-content: center;
  color: #94a3b8;
}

.quick-product strong,
.quick-product span,
.quick-product em {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
}

.quick-product strong {
  color: #111827;
  font-size: 16px;
  font-weight: 900;
}

.quick-product span {
  margin-top: 6px;
  color: #64748b;
  font-size: 12px;
  white-space: nowrap;
}

.quick-product em {
  margin-top: 8px;
  color: #e11d48;
  font-style: normal;
  font-size: 18px;
  font-weight: 900;
}

.quick-attrs {
  display: grid;
  gap: 12px;
}

.quick-attr-row > span {
  display: block;
  margin-bottom: 8px;
  color: #64748b;
  font-size: 12px;
  font-weight: 800;
}

.quick-attr-row > div {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.quick-attr-row button {
  min-height: 32px;
  padding: 6px 12px;
  border: 1px solid #475569;
  border-radius: 999px;
  color: #475569;
  background: #fff;
  cursor: pointer;
  font-weight: 800;
}

.quick-attr-row button.on {
  color: #fff;
  background: #2563eb;
  border-color: #2563eb;
}

.quick-no-attrs {
  padding: 12px;
  color: #64748b;
  background: #f8fafc;
  border: 1px dashed #475569;
  border-radius: 8px;
  font-size: 13px;
}

.quick-add-bottom {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px;
  border-radius: 8px;
  background: #f8fafc;
  border: 1px solid #475569;
}

.quick-add-bottom span {
  display: block;
  color: #64748b;
  font-size: 12px;
  font-weight: 800;
}

.quick-add-bottom strong {
  display: block;
  max-width: 280px;
  margin-top: 4px;
  overflow: hidden;
  color: #111827;
  font-size: 13px;
  white-space: pre-line;
}

.quick-customization {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding: 12px;
  border: 1px solid #dbe4f0;
  border-radius: 8px;
  background: #fff;
}

.quick-customization.configured {
  border-color: #93c5fd;
  background: #eff6ff;
}

.quick-customization > div { min-width: 0; }
.quick-customization span,
.quick-customization strong,
.quick-customization em { display: block; }
.quick-customization span { color: #475569; font-size: 12px; font-weight: 800; }
.quick-customization strong { max-width: 330px; margin-top: 4px; overflow: hidden; color: #64748b; font-size: 12px; font-weight: 600; text-overflow: ellipsis; white-space: nowrap; }
.quick-customization em { margin-top: 4px; color: #2563eb; font-size: 11px; font-style: normal; }
.quick-customization :deep(.el-button) { flex: 0 0 auto; }

@media (max-width: 1280px) {
  .mall-wrap.solution-mode {
    padding-right: 0;
  }

  .solution-cart-panel {
    position: static;
    width: auto;
    max-height: none;
    margin-top: 16px;
  }

  .mall-top {
    grid-template-columns: 1fr;
  }

  .solution-mode .mall-top {
    grid-template-columns: 1fr;
  }

  .solution-price-setting-button {
    justify-self: start;
  }

  .top-actions {
    justify-content: flex-start;
  }

  .hero-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .series-panels {
    grid-column: 1;
    grid-row: 1;
  }

  .grid {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }

}

@media (max-width: 980px) {
  .hero-grid {
    grid-template-columns: 1fr;
    --mall-panel-height: auto;
  }

  .series-panels {
    grid-template-columns: 1fr;
    grid-column: auto;
    grid-row: auto;
    height: auto;
  }

  .series-panel {
    height: auto;
    min-height: 0;
  }

  .series-carousel :deep(.el-carousel__container),
  .series-slide {
    height: 360px;
  }

  .series-slide {
    grid-template-columns: 1fr minmax(240px, 0.72fr);
    padding: 22px 26px;
  }

  .series-copy h2 {
    font-size: 28px;
  }

  .series-visual {
    height: 250px;
  }

  .grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

}

@media (max-width: 720px) {
  .mall-wrap {
    padding-bottom: 24px;
  }

  .brand-name {
    font-size: 22px;
  }

  .toolbar {
    align-items: flex-start;
    flex-direction: column;
  }

  .toolbar-right {
    justify-content: flex-start;
  }

  .solution-context-strip {
    align-items: flex-start;
    flex-direction: column;
  }

  .return-solution-btn {
    width: 100%;
  }

  .solution-control-panel .toolbar {
    align-items: flex-start;
    flex-direction: column;
  }

  .catalog-filter-head {
    align-items: flex-start;
    flex-direction: column;
    gap: 8px;
    padding: 12px;
  }

  .catalog-current {
    width: 100%;
    justify-content: flex-start;
  }

  .catalog-current strong {
    white-space: normal;
  }

  .catalog-filter-row {
    grid-template-columns: 1fr;
    gap: 7px;
    padding: 10px 12px;
  }

  .catalog-row-label {
    flex-direction: row;
    align-items: baseline;
    gap: 7px;
    padding-top: 0;
  }

  .catalog-row-label span {
    max-width: none;
  }

  .catalog-filter-panel .cat-pills {
    flex-wrap: nowrap;
    overflow-x: auto;
    scrollbar-width: none;
  }

  .catalog-filter-panel .cat-pills::-webkit-scrollbar {
    display: none;
  }

  .catalog-filter-panel .cat-pills .pill {
    flex: 0 0 auto;
  }

  .catalog-filter-panel .sub-pills {
    flex-wrap: wrap;
  }

  .series-carousel :deep(.el-carousel__container),
  .series-slide {
    height: 380px;
  }

  .series-slide {
    grid-template-columns: 1fr;
    padding: 24px 22px;
  }

  .series-copy h2 {
    font-size: 27px;
  }

  .series-copy p {
    font-size: 14px;
  }

  .series-visual {
    display: none;
  }

  .grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 12px;
  }

  .prod-price {
    font-size: 17px;
  }
}

@media (max-width: 460px) {
  .mall-brand {
    align-items: flex-start;
  }

  .brand-sub {
    white-space: normal;
  }

  .search-inp :deep(.el-input__wrapper) {
    border-radius: 18px;
  }

  .grid {
    grid-template-columns: 1fr;
  }

}

/* Refined storefront: compact command bar, immersive category scene and quiet catalog workspace. */
.mall-wrap:not(.solution-mode) {
  max-width: none;
  padding: 0;
  color: #0f172a;
}

.mall-wrap:not(.solution-mode) .market-shell {
  margin: 0;
}

.mall-wrap:not(.solution-mode) .mall-top {
  min-height: 64px;
  box-sizing: border-box;
  grid-template-columns: minmax(190px, 240px) minmax(320px, 1fr) auto;
  align-items: center;
  gap: 18px;
  margin: 0;
  padding: 10px 18px;
  border: 1px solid #e2e8f0;
  border-bottom: 0;
  border-radius: 8px 8px 0 0;
  background: #fff;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
}

.mall-wrap:not(.solution-mode) .mall-brand {
  gap: 10px;
}

.mall-wrap:not(.solution-mode) .brand-mark {
  width: 40px;
  height: 40px;
  border-radius: 10px;
  color: #fff;
  background: #2563eb;
  box-shadow: 0 8px 18px rgba(37, 99, 235, 0.2);
}

.mall-wrap:not(.solution-mode) .brand-mark :deep(.el-icon) {
  font-size: 20px;
}

.mall-wrap:not(.solution-mode) .brand-copy {
  gap: 1px;
}

.mall-wrap:not(.solution-mode) .brand-name {
  color: #0f172a;
  background: none;
  -webkit-background-clip: initial;
  -webkit-text-fill-color: currentColor;
  background-clip: initial;
  font-size: 17px;
  font-weight: 800;
  letter-spacing: 0;
}

.mall-wrap:not(.solution-mode) .brand-sub {
  color: #64748b;
  font-size: 11px;
  font-weight: 600;
}

.mall-wrap:not(.solution-mode) .search-inp :deep(.el-input__wrapper) {
  min-height: 40px;
  padding-inline: 14px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  background: #f8fafc;
  box-shadow: none;
}

.mall-wrap:not(.solution-mode) .search-inp :deep(.el-input__wrapper:hover) {
  border-color: #94a3b8;
  background: #fff;
  box-shadow: none;
}

.mall-wrap:not(.solution-mode) .search-inp :deep(.el-input__wrapper.is-focus) {
  border-color: #2563eb;
  background: #fff;
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.1);
}

.mall-wrap:not(.solution-mode) .admin-entry {
  min-height: 38px;
  padding: 0 14px;
  border-radius: 7px;
  font-size: 12px;
  font-weight: 750;
}

.mall-wrap:not(.solution-mode) .hero-grid {
  --mall-panel-height: 286px;
  padding: 14px 0 0;
}

.mall-wrap:not(.solution-mode) .series-panel {
  border: 0;
  border-radius: 8px;
  background: #f8fafc;
  box-shadow: none;
}

.mall-wrap:not(.solution-mode) .series-carousel :deep(.el-carousel__container),
.mall-wrap:not(.solution-mode) .series-slide {
  height: 274px;
}

.mall-wrap:not(.solution-mode) .series-slide {
  grid-template-columns: minmax(0, 0.88fr) minmax(360px, 0.72fr);
  gap: 30px;
  padding: 30px 52px;
  border: 1px solid color-mix(in srgb, var(--series-accent) 15%, #e2e8f0);
  border-radius: 8px;
  background: color-mix(in srgb, var(--series-accent) 7%, #f8fafc);
}

.mall-wrap:not(.solution-mode) .series-slide::before {
  inset: 22px auto 22px 22px;
  width: 4px;
  border-radius: 999px;
}

.mall-wrap:not(.solution-mode) .series-copy > span {
  font-size: 11px;
  font-weight: 750;
  letter-spacing: 0;
}

.mall-wrap:not(.solution-mode) .series-copy h2 {
  margin-top: 6px;
  font-size: 30px;
  font-weight: 850;
}

.mall-wrap:not(.solution-mode) .series-copy p {
  max-width: 560px;
  margin-top: 9px;
  color: #475569;
  font-size: 13px;
  line-height: 1.65;
}

.mall-wrap:not(.solution-mode) .series-tags {
  gap: 6px;
  margin-top: 12px;
}

.mall-wrap:not(.solution-mode) .series-tags em {
  padding: 4px 8px;
  border-color: color-mix(in srgb, var(--series-accent) 14%, #e2e8f0);
  border-radius: 6px;
  color: #475569;
  background: rgba(255, 255, 255, 0.7);
  font-size: 11px;
  font-weight: 650;
}

.mall-wrap:not(.solution-mode) .series-copy button {
  min-height: 34px;
  margin-top: 16px;
  padding: 0 14px;
  border-radius: 7px;
  font-size: 12px;
  font-weight: 750;
  box-shadow: 0 8px 16px color-mix(in srgb, var(--series-accent) 18%, transparent);
  transition: transform 0.2s ease, box-shadow 0.2s ease;
}

.mall-wrap:not(.solution-mode) .series-copy button:hover {
  box-shadow: 0 10px 20px color-mix(in srgb, var(--series-accent) 24%, transparent);
  transform: translateY(-1px);
}

.mall-wrap:not(.solution-mode) .series-copy button:active {
  transform: translateY(1px);
}

.mall-wrap:not(.solution-mode) .series-visual {
  height: 260px;
  border: 1px solid rgba(255, 255, 255, 0.92);
  border-radius: 16px;
  background: rgba(255, 255, 255, 0.56);
  box-shadow: 0 18px 40px color-mix(in srgb, var(--series-accent) 13%, rgba(15, 23, 42, 0.08));
}

.mall-wrap:not(.solution-mode) .series-image-stage {
  inset: 14px 18px 88px;
  border: 0;
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.68);
  box-shadow: none;
}

.mall-wrap:not(.solution-mode) .series-visual-fallback {
  overflow: hidden;
  background: color-mix(in srgb, var(--series-accent) 6%, #fff);
}

.mall-wrap:not(.solution-mode) .series-visual-fallback::before,
.mall-wrap:not(.solution-mode) .series-visual-fallback::after {
  position: absolute;
  border: 1px solid color-mix(in srgb, var(--series-accent) 12%, #e2e8f0);
  content: '';
}

.mall-wrap:not(.solution-mode) .series-visual-fallback::before {
  width: 170px;
  height: 170px;
  right: -54px;
  top: -76px;
  border-radius: 50%;
}

.mall-wrap:not(.solution-mode) .series-visual-fallback::after {
  width: 120px;
  height: 120px;
  left: -48px;
  bottom: -68px;
  border-radius: 50%;
}

.mall-wrap:not(.solution-mode) .device-console {
  position: relative;
  z-index: 1;
  width: min(58%, 220px);
  transform: perspective(700px) rotateY(-5deg) rotateX(2deg);
}

.mall-wrap:not(.solution-mode) .device-screen {
  position: relative;
  height: 112px;
  display: flex;
  align-items: center;
  justify-content: center;
  border: 7px solid #fff;
  border-radius: 12px;
  color: var(--series-accent);
  background: color-mix(in srgb, var(--series-accent) 8%, #fff);
  box-shadow: 0 18px 28px rgba(15, 23, 42, 0.12);
}

.mall-wrap:not(.solution-mode) .device-screen :deep(.el-icon) {
  font-size: 42px;
}

.mall-wrap:not(.solution-mode) .device-screen span {
  position: absolute;
  left: 50%;
  bottom: -18px;
  width: 34px;
  height: 20px;
  border-radius: 0 0 6px 6px;
  background: #fff;
  transform: translateX(-50%);
}

.mall-wrap:not(.solution-mode) .device-deck {
  height: 28px;
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 5px;
  margin: 24px auto 0;
  padding: 0 10px;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 10px 18px rgba(15, 23, 42, 0.1);
}

.mall-wrap:not(.solution-mode) .device-deck i {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--series-accent);
}

.mall-wrap:not(.solution-mode) .series-visual-fallback > strong {
  position: absolute;
  z-index: 2;
  left: 16px;
  top: 14px;
  bottom: auto;
  max-width: calc(100% - 32px);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  padding: 5px 8px;
  border-radius: 6px;
  color: var(--series-accent);
  background: rgba(255, 255, 255, 0.82);
  font-size: 12px;
  font-weight: 800;
}

.mall-wrap:not(.solution-mode) .series-card-mini {
  right: 12px;
  bottom: 12px;
  width: min(230px, calc(100% - 24px));
  max-width: calc(100% - 24px);
  min-height: 68px;
  box-sizing: border-box;
  padding: 8px 10px;
  border: 1px solid rgba(226, 232, 240, 0.9);
  border-radius: 8px;
  box-shadow: 0 8px 18px rgba(15, 23, 42, 0.1);
}

.mall-wrap:not(.solution-mode) .series-carousel :deep(.el-carousel__arrow) {
  width: 32px;
  height: 32px;
  top: 16px;
  margin: 0;
  border: 1px solid rgba(203, 213, 225, 0.82);
  border-radius: 6px;
  color: #334155;
  background: rgba(255, 255, 255, 0.94);
  box-shadow: 0 4px 12px rgba(15, 23, 42, 0.1);
  backdrop-filter: blur(8px);
  transform: none;
  transition: border-color 160ms ease, color 160ms ease, background 160ms ease, transform 160ms ease;
}

.mall-wrap:not(.solution-mode) .series-carousel :deep(.el-carousel__arrow--left) {
  left: auto;
  right: 52px;
}

.mall-wrap:not(.solution-mode) .series-carousel :deep(.el-carousel__arrow--right) {
  right: 14px;
}

.mall-wrap:not(.solution-mode) .series-carousel :deep(.el-carousel__arrow:hover) {
  border-color: #93c5fd;
  color: #2563eb;
  background: #fff;
}

.mall-wrap:not(.solution-mode) .series-carousel :deep(.el-carousel__arrow:hover) {
  transform: translateY(-1px);
}

.mall-wrap:not(.solution-mode) .series-carousel :deep(.el-carousel__button) {
  width: 18px;
  height: 3px;
}

.mall-wrap:not(.solution-mode) .series-carousel :deep(.el-carousel__indicator.is-active .el-carousel__button) {
  width: 28px;
}

.mall-wrap:not(.solution-mode) .product-shell {
  margin-top: 0;
  padding: 0;
}

.mall-wrap:not(.solution-mode) .product-main {
  min-height: 420px;
  overflow: hidden;
  border: 1px solid #e2e8f0;
  border-top: 0;
  border-radius: 0 0 8px 8px;
  background: #fff;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
}

.mall-wrap:not(.solution-mode) .catalog-filter-panel {
  background: #fff;
}

.mall-wrap:not(.solution-mode) .catalog-filter-head {
  padding-inline: 18px;
}

.mall-wrap:not(.solution-mode) .catalog-filter-row {
  grid-template-columns: 96px minmax(0, 1fr);
  padding-inline: 18px;
}

.mall-wrap:not(.solution-mode) .pill {
  max-width: 220px;
  border-radius: 6px;
}

.mall-wrap:not(.solution-mode) .pill.on {
  color: #fff;
  background: #2563eb;
  border-color: #2563eb;
  box-shadow: 0 3px 8px rgba(37, 99, 235, 0.18);
}

.mall-wrap:not(.solution-mode) .pill.sub.on {
  color: #1d4ed8;
  background: #eff6ff;
  border-color: #60a5fa;
  box-shadow: none;
}

.mall-wrap:not(.solution-mode) .toolbar {
  min-height: 60px;
  box-sizing: border-box;
  align-items: center;
  margin: 0;
  padding: 10px 16px;
  border-top: 1px solid #edf1f6;
  border-bottom: 1px solid #edf1f6;
  background: #fff !important;
}

.mall-wrap:not(.solution-mode) .toolbar-kicker {
  margin-bottom: 1px;
  color: #64748b;
  font-size: 10px;
  font-weight: 650;
  letter-spacing: 0;
}

.mall-wrap:not(.solution-mode) .toolbar h2 {
  font-size: 17px;
  font-weight: 800;
}

.mall-wrap:not(.solution-mode) .toolbar-count {
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.mall-wrap:not(.solution-mode) .status-tabs {
  overflow: hidden;
  border: 1px solid #e2e8f0;
  border-radius: 7px;
}

.mall-wrap:not(.solution-mode) .stab {
  min-width: 58px;
  padding: 7px 12px;
  border: 0;
  color: #64748b;
  background: #fff;
  text-align: center;
}

.mall-wrap:not(.solution-mode) .stab:first-child,
.mall-wrap:not(.solution-mode) .stab:last-child {
  border-radius: 0;
}

.mall-wrap:not(.solution-mode) .stab + .stab {
  border-left: 1px solid #e2e8f0;
}

.mall-wrap:not(.solution-mode) .stab.on {
  color: #1d4ed8;
  background: #eff6ff;
}

.mall-wrap:not(.solution-mode) .mall-grid {
  min-height: 340px;
  padding: 16px;
}

.mall-wrap:not(.solution-mode) .grid {
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 14px;
}

.mall-wrap:not(.solution-mode) .prod-card {
  border-color: #e2e8f0;
  display: flex;
  height: 600px;
  min-height: 600px;
  flex-direction: column;
  box-sizing: border-box;
  border-radius: 6px;
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.04);
}

.mall-wrap:not(.solution-mode) .prod-card:hover {
  border-color: #bfdbfe;
  box-shadow: 0 10px 24px rgba(30, 64, 175, 0.1);
  transform: translateY(-2px);
}

.mall-wrap:not(.solution-mode) .prod-img {
  /* 卡片以 320 × 600 为基准，图片区保持 320 × 329 的比例。 */
  height: 329px;
  aspect-ratio: auto;
  flex: 0 0 auto;
  background: #f8fafc;
}

.mall-wrap:not(.solution-mode) .prod-body {
  display: flex;
  min-height: 0;
  flex: 1 1 auto;
  flex-direction: column;
  padding: 16px;
}

.mall-wrap:not(.solution-mode) .prod-name {
  min-height: 48px;
  margin-bottom: 16px;
  font-size: 20px;
  font-weight: 800;
  line-height: 1.35;
}

.mall-wrap:not(.solution-mode) .prod-meta span,
.mall-wrap:not(.solution-mode) .prod-cat {
  border-radius: 5px;
}

.mall-wrap:not(.solution-mode) .prod-meta {
  flex-direction: row;
  align-items: center;
  gap: 10px;
  height: 20px;
  margin-bottom: 4px;
}

.mall-wrap:not(.solution-mode) .prod-meta span {
  flex: 0 1 auto;
  min-width: 0;
  max-width: 50%;
  padding: 0;
  border-radius: 0;
  color: #64748b;
  background: transparent;
  font-size: 16px;
  line-height: 20px;
}

.mall-wrap:not(.solution-mode) .price-label {
  margin-bottom: 4px;
  font-size: 16px;
  line-height: 20px;
}

.mall-wrap:not(.solution-mode) .prod-price {
  color: #dc2626;
  font-size: 40px;
  font-variant-numeric: tabular-nums;
  line-height: 1.15;
}

.mall-wrap:not(.solution-mode) .prod-card-actions {
  width: 100%;
  margin-top: auto;
  padding-top: 20px;
  text-align: center;
}

.mall-wrap:not(.solution-mode) .prod-add-btn {
  width: min(260px, 100%);
  min-height: 48px;
  padding: 0 14px;
  border-radius: 9999px !important;
  font-size: 16px;
  font-weight: 800;
  letter-spacing: 0;
  box-shadow: none;
}

.mall-wrap:not(.solution-mode) .prod-add-btn :deep(.el-icon) {
  margin-right: 5px;
  font-size: 14px;
}

.catalog-empty {
  min-height: 300px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 36px 20px 48px;
  text-align: center;
}

.catalog-empty-icon {
  width: 54px;
  height: 54px;
  display: flex;
  align-items: center;
  justify-content: center;
  border: 1px solid #dbeafe;
  border-radius: 16px;
  color: #2563eb;
  background: #eff6ff;
}

.catalog-empty-icon :deep(.el-icon) {
  font-size: 25px;
}

.catalog-empty h3 {
  margin: 14px 0 0;
  color: #0f172a;
  font-size: 15px;
  font-weight: 800;
}

.catalog-empty p {
  margin: 6px 0 14px;
  color: #64748b;
  font-size: 12px;
  line-height: 1.6;
}

.catalog-empty :deep(.el-button) {
  border-radius: 7px;
  font-size: 12px;
}

@media (max-width: 1280px) {
  .mall-wrap:not(.solution-mode) .mall-top {
    grid-template-columns: minmax(180px, 220px) minmax(280px, 1fr) auto;
  }

  .mall-wrap:not(.solution-mode) .grid {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
}

@media (max-width: 900px) {
  .mall-wrap:not(.solution-mode) .mall-top {
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 10px;
    padding: 10px 12px 12px;
  }

  .mall-wrap:not(.solution-mode) .mall-search {
    grid-column: 1 / -1;
    grid-row: 2;
  }

  .mall-wrap:not(.solution-mode) .top-actions {
    grid-column: 2;
    grid-row: 1;
  }

  .mall-wrap:not(.solution-mode) .hero-grid {
    padding-top: 10px;
  }

  .mall-wrap:not(.solution-mode) .series-slide {
    grid-template-columns: minmax(0, 1fr) minmax(250px, 0.65fr);
    gap: 18px;
    padding: 26px 34px;
  }

  .mall-wrap:not(.solution-mode) .grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}

@media (max-width: 720px) {
  .mall-wrap:not(.solution-mode) .mall-top {
    border-radius: 8px 8px 0 0;
  }

  .mall-wrap:not(.solution-mode) .brand-name {
    font-size: 16px;
  }

  .mall-wrap:not(.solution-mode) .admin-entry {
    padding: 0 10px;
  }

  .mall-wrap:not(.solution-mode) .hero-grid {
    --mall-panel-height: 304px;
  }

  .mall-wrap:not(.solution-mode) .series-carousel :deep(.el-carousel__container),
  .mall-wrap:not(.solution-mode) .series-slide {
    height: 292px;
    min-height: 292px;
  }

  .mall-wrap:not(.solution-mode) .series-slide {
    grid-template-columns: 1fr;
    padding: 26px 26px 24px 34px;
  }

  .mall-wrap:not(.solution-mode) .series-copy h2 {
    font-size: 27px;
  }

  .mall-wrap:not(.solution-mode) .series-copy p {
    font-size: 12px;
  }

  .mall-wrap:not(.solution-mode) .series-visual {
    display: none;
  }

  .mall-wrap:not(.solution-mode) .series-carousel :deep(.el-carousel__arrow) {
    display: none;
  }

  .mall-wrap:not(.solution-mode) .product-shell {
    margin-top: 10px;
  }

  .mall-wrap:not(.solution-mode) .cat-pills {
    flex-wrap: nowrap;
    overflow-x: auto;
    scroll-snap-type: x proximity;
    scrollbar-width: none;
  }

  .mall-wrap:not(.solution-mode) .cat-pills::-webkit-scrollbar {
    display: none;
  }

  .mall-wrap:not(.solution-mode) .cat-pills .pill {
    flex: 0 0 auto;
    scroll-snap-align: start;
  }

  .mall-wrap:not(.solution-mode) .toolbar {
    min-height: auto;
    align-items: stretch;
    flex-direction: column;
    gap: 10px;
    padding: 10px 12px;
  }

  .mall-wrap:not(.solution-mode) .toolbar-right {
    justify-content: space-between;
  }

  .mall-wrap:not(.solution-mode) .mall-grid {
    padding: 12px;
  }

  .mall-wrap:not(.solution-mode) .grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 10px;
  }

  .catalog-empty {
    min-height: 280px;
  }
}

@media (max-width: 460px) {
  .mall-wrap:not(.solution-mode) .mall-top {
    grid-template-columns: minmax(0, 1fr) auto;
  }

  .mall-wrap:not(.solution-mode) .brand-mark {
    width: 36px;
    height: 36px;
  }

  .mall-wrap:not(.solution-mode) .brand-sub {
    font-size: 10px;
  }

  .mall-wrap:not(.solution-mode) .top-actions .el-button {
    min-width: 38px;
    padding: 0 9px;
  }

  .mall-wrap:not(.solution-mode) .grid {
    grid-template-columns: 1fr;
  }
}

/* Homepage category browser: level one stays in the compact top rail;
   level two and level three form an expandable side filter beside results. */
.mall-wrap:not(.solution-mode) .homepage-category-panel {
  border-bottom: 0;
  background: #fff;
}

.mall-wrap:not(.solution-mode) .homepage-category-panel .catalog-filter-head {
  display: none;
}

.mall-wrap:not(.solution-mode) .homepage-category-panel .catalog-filter-row {
  display: block;
  padding: 8px 18px;
  border-top: 0;
}

.mall-wrap:not(.solution-mode) .homepage-category-panel .catalog-filter-row:first-of-type {
  border-top: 0;
}

.mall-wrap:not(.solution-mode) .homepage-category-panel .catalog-row-label {
  display: none;
}

.mall-wrap:not(.solution-mode) .homepage-category-panel .sub-pills {
  display: flex;
  flex-wrap: nowrap;
  gap: 8px;
  overflow-x: auto;
  scrollbar-width: none;
}

.mall-wrap:not(.solution-mode) .homepage-category-panel .primary-pills {
  align-items: center;
  gap: 3px;
  padding: 4px;
  border: 1px solid #e2e8f0;
  border-radius: 999px;
  background: #ffffff;
  box-shadow: inset 0 1px 2px rgba(15, 23, 42, 0.04);
}

.mall-wrap:not(.solution-mode) .homepage-category-panel .sub-pills::-webkit-scrollbar {
  display: none;
}

.mall-wrap:not(.solution-mode) .homepage-category-panel .pill {
  flex: 0 0 auto;
  min-height: 32px;
  padding: 5px 14px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 700;
}

/* The requested visual hierarchy is opposite to the old category rows. */
.mall-wrap:not(.solution-mode) .homepage-category-panel .primary-pills .pill {
  border-color: transparent;
  box-shadow: none;
  color: #475569;
  background: transparent;
}

.mall-wrap:not(.solution-mode) .homepage-category-panel .primary-pills .pill:hover,
.mall-wrap:not(.solution-mode) .homepage-category-panel .primary-pills .pill.on {
  border-color: #2563eb;
  color: #fff;
  background: #2563eb;
  box-shadow: 0 3px 8px rgba(37, 99, 235, 0.18);
}

.mall-wrap:not(.solution-mode) .homepage-category-panel .catalog-secondary-row {
  background: #f8fafc;
}

.mall-wrap:not(.solution-mode) .homepage-category-panel .catalog-secondary-row .pill.sub {
  border-color: #dbe3ed;
  color: #64748b;
  background: #fff;
}

.mall-wrap:not(.solution-mode) .homepage-category-panel .catalog-secondary-row .pill.sub:hover,
.mall-wrap:not(.solution-mode) .homepage-category-panel .catalog-secondary-row .pill.sub.on {
  border-color: #2563eb;
  color: #fff;
  background: #2563eb;
  box-shadow: 0 3px 8px rgba(37, 99, 235, 0.18);
}

.mall-wrap:not(.solution-mode) .homepage-results-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  min-width: 0;
  gap: 0;
  padding: 16px;
}

.mall-wrap:not(.solution-mode) .homepage-results-layout.has-third-sidebar {
  grid-template-columns: 220px minmax(0, 1fr);
  gap: 18px;
}

.mall-wrap:not(.solution-mode) .third-category-sidebar {
  display: flex;
  min-height: 0;
  flex-direction: column;
  min-width: 0;
  padding: 3px 16px 12px 2px;
  border-right: 1px solid #e8edf3;
}

.mall-wrap:not(.solution-mode) .third-sidebar-heading {
  display: flex;
  align-items: center;
  gap: 7px;
  margin-bottom: 22px;
}

.mall-wrap:not(.solution-mode) .third-sidebar-heading strong {
  color: #111827;
  font-size: 18px;
  font-weight: 850;
}

.mall-wrap:not(.solution-mode) .third-sidebar-heading span {
  display: inline-flex;
  min-width: 20px;
  height: 20px;
  align-items: center;
  justify-content: center;
  border-radius: 999px;
  color: #64748b;
  background: #f1f5f9;
  font-size: 11px;
  font-weight: 800;
}

.mall-wrap:not(.solution-mode) .third-sidebar-title {
  margin-bottom: 9px;
  color: #334155;
  font-size: 13px;
  font-weight: 850;
}

.mall-wrap:not(.solution-mode) .third-sidebar-options {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

@media (min-width: 768px) {
  .mall-wrap:not(.solution-mode) .third-category-sidebar > .third-sidebar-options {
    min-height: 0;
    overflow-y: auto;
  }
}

.mall-wrap:not(.solution-mode) .second-category-group {
  min-width: 0;
}

.mall-wrap:not(.solution-mode) .second-category-toggle {
  display: flex;
  width: 100%;
  min-height: 38px;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 7px 14px;
  border: 0;
  border-radius: 9999px;
  color: #334155;
  background: transparent;
  cursor: pointer;
  text-align: left;
  font: inherit;
  transition: color 160ms ease, background 160ms ease;
}

.mall-wrap:not(.solution-mode) .second-category-toggle:hover,
.mall-wrap:not(.solution-mode) .second-category-toggle.on {
  color: #1d4ed8;
  background: #eff6ff;
  border-radius: 9999px;
}

.mall-wrap:not(.solution-mode) .second-category-toggle :deep(svg) {
  flex: 0 0 auto;
  transition: transform 160ms ease;
}

.mall-wrap:not(.solution-mode) .second-category-toggle.on :deep(svg) {
  transform: rotate(180deg);
}

.mall-wrap:not(.solution-mode) .second-category-toggle.on .second-category-count {
  color: #fff;
  background: #2563eb;
}

.mall-wrap:not(.solution-mode) .second-category-name {
  min-width: 0;
  overflow: hidden;
  padding-left: 0;
  font-size: 13px;
  font-weight: 800;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.mall-wrap:not(.solution-mode) .second-category-group > .third-sidebar-options {
  margin: 3px 0 9px 5px;
  padding-left: 4px;
  border-left: 1px solid #dbeafe;
}

.mall-wrap:not(.solution-mode) .third-category-option {
  display: flex;
  width: 100%;
  min-width: 0;
  align-items: center;
  gap: 0;
  min-height: 36px;
  padding: 7px 8px;
  border: 0;
  border-radius: 9999px;
  color: #64748b;
  background: transparent;
  cursor: pointer;
  text-align: left;
  font: inherit;
  transition: color 160ms ease, background 160ms ease;
}

.mall-wrap:not(.solution-mode) .third-category-option:hover {
  color: #1d4ed8;
  background: #dbeafe;
  border-radius: 9999px;
}

.mall-wrap:not(.solution-mode) .third-category-option.on {
  color: #fff;
  background: #2563eb;
  border-radius: 9999px;
}

.mall-wrap:not(.solution-mode) .third-option-name {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  font-size: 12px;
  font-weight: 650;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.mall-wrap:not(.solution-mode) .third-option-media {
  display: inline-flex;
  flex: 0 0 14px;
  align-items: center;
  justify-content: center;
  margin-left: 5px;
  color: #64748b;
}

.mall-wrap:not(.solution-mode) .third-category-option.on .third-option-media {
  color: #fff;
}

.mall-wrap:not(.solution-mode) .third-category-option .third-option-count {
  margin-left: 6px;
}

.third-option-count,
.third-pill-count {
  display: inline-flex;
  min-width: 18px;
  height: 18px;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  margin-left: 7px;
  border-radius: 999px;
  color: #64748b;
  background: #e2e8f0;
  font-size: 10px;
  font-variant-numeric: tabular-nums;
  font-weight: 750;
  line-height: 1;
}

.third-pill-name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.third-pill-count {
  height: 16px;
  min-width: 16px;
  margin-left: 5px;
  color: #64748b;
  background: #f1f5f9;
}

.pill.sub.on .third-pill-count {
  color: #2563eb;
  background: #fff;
}

.mall-wrap:not(.solution-mode) .third-category-option.on .third-option-count {
  color: #2563eb;
  background: #fff;
}

/* 首页分类区与商品区使用无缝白底，避免隐藏的旧行或边框产生细线。 */
.mall-wrap:not(.solution-mode) .mall-top,
.mall-wrap:not(.solution-mode) .product-main,
.mall-wrap:not(.solution-mode) .homepage-category-panel,
.mall-wrap:not(.solution-mode) .homepage-category-panel .catalog-filter-row,
.mall-wrap:not(.solution-mode) .homepage-results-main .toolbar {
  border-top: 0 !important;
  border-bottom: 0 !important;
  box-shadow: none !important;
}

.mall-wrap:not(.solution-mode) .product-main {
  /* 与顶部命令栏复用同一条左右边界，避免上下两段边缘错位。 */
  border-left: 1px solid #e2e8f0 !important;
  border-right: 1px solid #e2e8f0 !important;
}

/* The global shell already provides the商城 identity in the left navigation. */
.mall-wrap:not(.solution-mode) .mall-top {
  grid-template-columns: minmax(320px, 1fr) auto;
}

.mall-wrap:not(.solution-mode) .mall-top .mall-brand {
  display: none;
}

.mall-wrap:not(.solution-mode) .homepage-results-main {
  min-width: 0;
}

.mall-wrap:not(.solution-mode) .homepage-results-main .toolbar {
  padding: 0 0 12px;
  border-top: 0;
  border-bottom: 0;
}

.mall-wrap:not(.solution-mode) .homepage-results-main .mall-grid {
  padding: 16px 0 0;
}

.mall-wrap:not(.solution-mode) .homepage-results-layout.has-third-sidebar .grid {
  grid-template-columns: repeat(5, minmax(0, 1fr));
  justify-content: stretch;
}

@media (max-width: 900px) {
  .mall-wrap:not(.solution-mode) .homepage-results-layout.has-third-sidebar {
    grid-template-columns: 188px minmax(0, 1fr);
    gap: 12px;
  }

  .mall-wrap:not(.solution-mode) .third-category-sidebar {
    padding-right: 10px;
  }

.mall-wrap:not(.solution-mode) .homepage-results-layout.has-third-sidebar .grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

/* 商品卡片按设计稿 320 × 600 的比例缩放，而不是固定尺寸。 */
.mall-wrap:not(.solution-mode) .prod-card {
  container-type: inline-size;
  height: auto;
  min-height: 0;
  aspect-ratio: 320 / 600;
  border-radius: 6px;
}

.mall-wrap:not(.solution-mode) .prod-img {
  /* 设计基准：卡片宽 320px 时，图片区域高 346px。 */
  height: 108.125cqw;
  aspect-ratio: auto;
  background: #fbfbfb;
}

.mall-wrap:not(.solution-mode) .prod-img :deep(.el-image) {
  padding: 5cqw;
}

.mall-wrap:not(.solution-mode) .prod-body {
  /* 顶部、左侧和底部按设计稿缩放；右侧交给字段内容自然适配。 */
  padding: 7.5cqw 0 4.375cqw 7.5cqw;
  background: #ffffff;
}

.mall-wrap:not(.solution-mode) .prod-img-pl {
  background: #fbfbfb;
}

.mall-wrap:not(.solution-mode) .prod-product-tag {
  top: 0;
  left: 0;
  border-radius: 0 0 4px 0;
  min-height: 8.75cqw;
  padding-inline: 4.375cqw;
  font-size: clamp(10px, 3.75cqw, 11px);
  font-weight: 500;
}

.mall-wrap:not(.solution-mode) .prod-meta {
  height: 5cqw;
  margin-bottom: 0;
  gap: 2.5cqw;
}

.mall-wrap:not(.solution-mode) .prod-meta span {
  font-size: 5cqw;
  line-height: 5cqw;
}

.mall-wrap:not(.solution-mode) .prod-name {
  min-height: 7.5cqw;
  margin-bottom: 4.6875cqw;
  font-size: 6.25cqw;
  line-height: 7.5cqw;
}

.mall-wrap:not(.solution-mode) .price-label {
  margin-bottom: 0;
  font-size: 5cqw;
  line-height: 7.5cqw;
}

.mall-wrap:not(.solution-mode) .prod-price {
  font-size: 12.5cqw;
  line-height: 14.375cqw;
}

.mall-wrap:not(.solution-mode) .prod-card-actions {
  margin-top: auto;
  padding-top: 0;
  text-align: left;
}

.mall-wrap:not(.solution-mode) .prod-add-btn {
  width: 81.25cqw;
  min-height: 15cqw;
  padding-inline: 4.375cqw;
  font-size: 5cqw;
  margin-left: 2.8125cqw;
}

.mall-wrap:not(.solution-mode) .prod-image-arrow {
  width: 8.125cqw;
  height: 8.125cqw;
  border-radius: 50%;
}

.mall-wrap:not(.solution-mode) .prod-image-arrow-left { left: 3.125cqw; }
.mall-wrap:not(.solution-mode) .prod-image-arrow-right { right: 3.125cqw; }

.mall-wrap:not(.solution-mode) .prod-image-progress {
  bottom: 2.5cqw;
  gap: 1.25cqw;
}

.mall-wrap:not(.solution-mode) .prod-image-progress span {
  width: 6.875cqw;
  height: 0.9375cqw;
}

.mall-wrap:not(.solution-mode) .prod-image-progress span.active {
  width: 10.625cqw;
}

/* 商城首页外层与平台工作区同色，去掉大容器的白底和边界，让页面自然融入底色。 */
.mall-wrap:not(.solution-mode),
.mall-wrap:not(.solution-mode) .market-shell,
.mall-wrap:not(.solution-mode) .product-shell,
.mall-wrap:not(.solution-mode) .mall-top,
.mall-wrap:not(.solution-mode) .product-main,
.mall-wrap:not(.solution-mode) .homepage-category-panel,
.mall-wrap:not(.solution-mode) .homepage-results-layout,
.mall-wrap:not(.solution-mode) .homepage-results-main {
  background: #f1f5f9 !important;
  border: 0 !important;
  border-radius: 0 !important;
  box-shadow: none !important;
}

@media (max-width: 620px) {
  .mall-wrap:not(.solution-mode) .homepage-results-layout.has-third-sidebar {
    display: block;
  }

  .mall-wrap:not(.solution-mode) .third-category-sidebar {
    display: block;
    margin-bottom: 12px;
    padding: 0 0 12px;
    border-right: 0;
    border-bottom: 1px solid #e8edf3;
  }

  .mall-wrap:not(.solution-mode) .third-sidebar-heading {
    margin-bottom: 9px;
  }

  .mall-wrap:not(.solution-mode) .third-sidebar-options {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 2px 8px;
  }

  .mall-wrap:not(.solution-mode) .second-category-group > .third-sidebar-options {
    display: flex;
    grid-template-columns: none;
  }
}

/* 首页分类与结果区共享同一条内容基线：有侧栏时，一级分类从商品列开始。 */
.mall-wrap:not(.solution-mode) .homepage-category-panel .catalog-primary-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 0;
  padding: 6px 16px 5px;
}

.mall-wrap:not(.solution-mode) .homepage-category-panel.has-third-sidebar .catalog-primary-row {
  grid-template-columns: minmax(0, 1fr);
  column-gap: 0;
}

.mall-wrap:not(.solution-mode) .homepage-category-panel .primary-pills {
  grid-column: 1;
  min-width: 0;
}

.mall-wrap:not(.solution-mode) .homepage-category-panel.has-third-sidebar .primary-pills {
  grid-column: 1;
}

.mall-wrap:not(.solution-mode) .homepage-results-layout {
  padding: 5px 16px 16px;
}

.mall-wrap:not(.solution-mode) .homepage-results-toolbar {
  display: flex;
  min-height: 38px;
  align-items: flex-end;
  justify-content: space-between;
  gap: 12px;
  margin: 0 0 8px;
  padding: 0 2px;
}

.mall-wrap:not(.solution-mode) .homepage-results-overview {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 9px;
}

.mall-wrap:not(.solution-mode) .homepage-category-heading {
  display: flex;
  min-width: 0;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.mall-wrap:not(.solution-mode) .homepage-category-heading h2 {
  max-width: 100%;
  min-width: 0;
  margin: 0 8px 0 0;
  overflow: hidden;
  color: #1d1d1f;
  font-size: 18px;
  font-weight: 700;
  line-height: 1.5;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.mall-wrap:not(.solution-mode) .homepage-category-media-button {
  display: inline-flex;
  min-height: 34px;
  align-items: center;
  justify-content: center;
  gap: 7px;
  padding: 4px 15px;
  border: 1px solid #64748b;
  border-radius: 999px;
  color: #334155;
  background: transparent;
  cursor: pointer;
  font: inherit;
  font-size: 13px;
  font-weight: 500;
  line-height: 1;
  white-space: nowrap;
}

.mall-wrap:not(.solution-mode) .homepage-category-media-button:hover,
.mall-wrap:not(.solution-mode) .homepage-category-media-button:focus-visible {
  border-color: #2563eb;
  color: #1d4ed8;
  background: #eff6ff;
  outline: 0;
}

.mall-wrap:not(.solution-mode) .series-feedback-button {
  border-color: var(--el-color-primary-light-5);
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
}

.series-feedback-retry {
  border: 0;
  padding: 0;
  color: var(--el-color-danger);
  background: transparent;
  font: inherit;
  font-size: var(--el-font-size-extra-small);
  cursor: pointer;
}

.mall-wrap:not(.solution-mode) .homepage-product-count {
  display: inline-flex;
  align-items: baseline;
  gap: 3px;
  min-width: 0;
  color: #64748b;
  font-size: 13px;
  line-height: 1;
  white-space: nowrap;
}

.mall-wrap:not(.solution-mode) .homepage-product-count strong {
  color: #1e293b;
  font-size: 16px;
  font-weight: 850;
  font-variant-numeric: tabular-nums;
}

.mall-wrap:not(.solution-mode) .homepage-result-actions {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.mall-wrap:not(.solution-mode) .homepage-sort-button,
.mall-wrap:not(.solution-mode) .homepage-price-button {
  display: inline-flex;
  min-height: 32px;
  align-items: center;
  gap: 6px;
  padding: 0 10px;
  border: 1px solid #dbe3ed;
  border-radius: 9999px;
  color: #475569;
  background: #fff;
  cursor: pointer;
  font: inherit;
  font-size: 12px;
  font-weight: 750;
  transition: border-color 160ms ease, color 160ms ease, box-shadow 160ms ease;
}

.mall-wrap:not(.solution-mode) .cart-entry {
  border-radius: 9999px !important;
}

.mall-wrap:not(.solution-mode) .search-inp :deep(.el-input__wrapper) {
  border-radius: 9999px !important;
}

.mall-wrap:not(.solution-mode) .homepage-sort-button:hover,
.mall-wrap:not(.solution-mode) .homepage-sort-button:focus-visible,
.mall-wrap:not(.solution-mode) .homepage-price-button:hover,
.mall-wrap:not(.solution-mode) .homepage-price-button:focus-visible {
  border-color: #93c5fd;
  color: #1d4ed8;
  outline: 0;
  box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.12);
}

.mall-wrap:not(.solution-mode) .homepage-price-button {
  color: #1d4ed8;
  border-color: #bfdbfe;
  background: #eff6ff;
}

.mall-wrap:not(.solution-mode) .homepage-results-main .mall-grid {
  padding: 0;
}

@media (max-width: 900px) {
  .mall-wrap:not(.solution-mode) .homepage-results-toolbar {
    flex-wrap: wrap;
  }

  .mall-wrap:not(.solution-mode) .homepage-result-actions {
    margin-left: auto;
  }

  .mall-wrap:not(.solution-mode) .homepage-category-panel.has-third-sidebar .catalog-primary-row {
    grid-template-columns: minmax(0, 1fr);
    column-gap: 0;
  }
}

@media (max-width: 620px) {
  .mall-wrap:not(.solution-mode) .homepage-category-panel.has-third-sidebar .catalog-primary-row {
    grid-template-columns: minmax(0, 1fr);
  }

  .mall-wrap:not(.solution-mode) .homepage-category-panel.has-third-sidebar .primary-pills {
    grid-column: 1;
  }

  .mall-wrap:not(.solution-mode) .homepage-results-toolbar {
    margin-bottom: 6px;
  }
}

/* 商城首页结果区独立滚动：上方控制区域固定，分页随商品内容位于列表底部。 */
@media (min-width: 621px) {
  .mall-wrap:not(.solution-mode) {
    display: flex;
    height: 100%;
    min-height: 0;
    flex-direction: column;
    overflow: hidden;
  }

  .mall-wrap:not(.solution-mode) .market-shell {
    flex: 0 0 auto;
  }

  .mall-wrap:not(.solution-mode) .product-shell {
    min-height: 0;
    flex: 1 1 auto;
    overflow: hidden;
  }

  .mall-wrap:not(.solution-mode) .product-main {
    display: flex;
    height: 100%;
    min-height: 0;
    flex-direction: column;
    overflow: hidden;
  }

  .mall-wrap:not(.solution-mode) .homepage-category-panel {
    flex: 0 0 auto;
  }

  .mall-wrap:not(.solution-mode) .homepage-results-layout {
    min-height: 0;
    flex: 1 1 auto;
    overflow: visible;
    /* 商品滚动区必须延伸到主内容底部，不能被布局自身的底部留白提前截断。 */
    padding-bottom: 0;
  }

  .mall-wrap:not(.solution-mode) .homepage-results-main {
    display: flex;
    min-height: 0;
    flex-direction: column;
    overflow-x: hidden;
    overflow-y: auto;
    overscroll-behavior: contain;
  }

  .mall-wrap:not(.solution-mode) .homepage-results-main::after {
    /* 真实的末尾占位会计入 scrollHeight，保证最后一排能完全避开底部遮挡。 */
    content: "";
    display: block;
    flex: 0 0 56px;
    height: 56px;
  }

  .mall-wrap:not(.solution-mode) .homepage-results-main .homepage-results-toolbar {
    position: sticky;
    top: 0;
    z-index: 4;
    flex: 0 0 auto;
    background: #f1f5f9;
  }

  .mall-wrap:not(.solution-mode) .homepage-results-main .mall-grid {
    min-height: 0;
    flex: 0 0 auto;
    overflow: visible;
  }

  .mall-wrap:not(.solution-mode) .homepage-results-pager {
    flex: 0 0 auto;
    margin-top: 8px;
    padding-bottom: 8px;
  }
}

/* Homepage-only palette and alignment refinements. */
.mall-wrap:not(.solution-mode),
.mall-wrap:not(.solution-mode) .market-shell,
.mall-wrap:not(.solution-mode) .product-shell,
.mall-wrap:not(.solution-mode) .mall-top,
.mall-wrap:not(.solution-mode) .product-main,
.mall-wrap:not(.solution-mode) .homepage-category-panel,
.mall-wrap:not(.solution-mode) .homepage-results-layout,
.mall-wrap:not(.solution-mode) .homepage-results-main,
.mall-wrap:not(.solution-mode) .homepage-results-main .homepage-results-toolbar {
  background: #F0F1F2 !important;
}

.mall-wrap:not(.solution-mode) .homepage-category-panel .primary-pills .pill:hover,
.mall-wrap:not(.solution-mode) .homepage-category-panel .primary-pills .pill.on,
.mall-wrap:not(.solution-mode) .homepage-category-panel .catalog-secondary-row .pill.sub.on,
.mall-wrap:not(.solution-mode) .second-category-toggle.on,
.mall-wrap:not(.solution-mode) .third-category-option.on {
  border-color: #1D1D1F;
  color: #fff;
  background: #1D1D1F;
  box-shadow: none;
}

.mall-wrap:not(.solution-mode) .prod-add-btn {
  border-color: #1D1D1F !important;
  color: #fff !important;
  background: #1D1D1F !important;
}

.mall-wrap:not(.solution-mode) .prod-add-btn:hover,
.mall-wrap:not(.solution-mode) .prod-add-btn:focus-visible {
  border-color: #1D1D1F !important;
  background: #1D1D1F !important;
  box-shadow: 0 5px 12px rgba(29, 29, 31, 0.18);
}

.mall-wrap:not(.solution-mode) .prod-price {
  color: #269AB0;
}

.mall-wrap:not(.solution-mode) .homepage-product-count {
  gap: 2px;
  color: #64748b;
  font-size: 11px;
  font-weight: 500;
}

.mall-wrap:not(.solution-mode) .homepage-product-count strong {
  color: #64748b;
  font-size: 11px;
  font-weight: 500;
}

/* Keep every cover at the same visual weight. The fixed card frame is intentional;
   cover may crop outer edges of source images with inconsistent aspect ratios. */
.mall-wrap:not(.solution-mode) .prod-img :deep(.el-image) {
  padding: 0;
}

.mall-wrap:not(.solution-mode) .prod-img :deep(.el-image__inner) {
  width: 100%;
  height: 100%;
  object-fit: cover;
  object-position: center;
}

.mall-wrap:not(.solution-mode) .search-inp :deep(.el-input__wrapper.is-focus) {
  --el-input-focus-border-color: #9ca3af;
  border-color: #9ca3af !important;
  box-shadow: 0 0 0 1px #9ca3af inset, 0 0 0 3px rgba(107, 114, 128, 0.14) !important;
}

.mall-wrap:not(.solution-mode) .cart-entry:hover,
.mall-wrap:not(.solution-mode) .cart-entry:focus,
.mall-wrap:not(.solution-mode) .cart-entry:focus-visible {
  border-color: #9ca3af !important;
  color: #4b5563 !important;
  background: #f3f4f6 !important;
  box-shadow: none !important;
  outline: 0;
}

.mall-wrap:not(.solution-mode) .cart-entry strong {
  background: #1D1D1F;
}

.mall-wrap:not(.solution-mode) .homepage-sort-button:hover,
.mall-wrap:not(.solution-mode) .homepage-sort-button:focus-visible {
  border-color: #d1d5db;
  color: #4b5563;
  background: #d1d5db;
  box-shadow: 0 0 0 3px rgba(107, 114, 128, 0.12);
}

.mall-wrap:not(.solution-mode) .homepage-sort-button {
  border-color: #e5e7eb;
  color: #4b5563;
  background: #e5e7eb;
}

.mall-wrap:not(.solution-mode) .prod-card:hover {
  border-color: #d1d5db;
  box-shadow: 0 10px 24px rgba(15, 23, 42, 0.1);
}

.mall-wrap:not(.solution-mode) .prod-image-arrow:hover,
.mall-wrap:not(.solution-mode) .prod-image-arrow:focus-visible,
.mall-wrap:not(.solution-mode) .series-carousel :deep(.el-carousel__arrow:hover) {
  border-color: #9ca3af;
  color: #4b5563;
  background: #f3f4f6;
  outline: 0;
}

.mall-wrap:not(.solution-mode) .homepage-category-panel .primary-pills .pill:hover:not(.on),
.mall-wrap:not(.solution-mode) .homepage-category-panel .catalog-secondary-row .pill.sub:hover:not(.on),
.mall-wrap:not(.solution-mode) .second-category-toggle:hover:not(.on),
.mall-wrap:not(.solution-mode) .third-category-option:hover:not(.on) {
  border-color: #d1d5db;
  color: #4b5563;
  background: #e5e7eb;
  box-shadow: none;
}

.mall-wrap:not(.solution-mode) .second-category-toggle.on {
  border-color: #e5e7eb;
  color: #1D1D1F;
  background: #e5e7eb;
  box-shadow: none;
}

.mall-wrap:not(.solution-mode) .third-category-option.on {
  border-color: #4b5563;
  color: #fff;
  background: #4b5563;
  box-shadow: none;
}

/* The page shell owns the outer gutter. Match it only while this homepage is mounted. */
:global(.platform-app-content:has(.mall-wrap:not(.solution-mode))),
:global(.route-content:has(> .mall-wrap:not(.solution-mode))) {
  background: #F0F1F2 !important;
}

:global(.mall-home-sort-dropdown.el-popper) {
  border-color: #e5e7eb;
}

:global(.mall-home-sort-dropdown .el-dropdown-menu__item) {
  color: #4b5563 !important;
  background: transparent !important;
}

:global(.mall-home-sort-dropdown .el-dropdown-menu__item:not(.is-disabled):hover),
:global(.mall-home-sort-dropdown .el-dropdown-menu__item:not(.is-disabled):focus) {
  color: #1D1D1F !important;
  background: #e5e7eb !important;
}

/* Add columns on wide homepage viewports while keeping the compact layout at five. */
@media (min-width: 1800px) {
  .mall-wrap:not(.solution-mode) .homepage-results-layout .homepage-results-main .grid {
    grid-template-columns: repeat(6, minmax(0, 1fr));
  }
}

@media (min-width: 2200px) {
  .mall-wrap:not(.solution-mode) .homepage-results-layout .homepage-results-main .grid {
    grid-template-columns: repeat(7, minmax(0, 1fr));
  }
}

@media (min-width: 2600px) {
  .mall-wrap:not(.solution-mode) .homepage-results-layout .homepage-results-main .grid {
    grid-template-columns: repeat(8, minmax(0, 1fr));
  }
}

/* Homepage pagination follows the neutral black/gray interaction palette. */
.mall-wrap:not(.solution-mode) .homepage-results-pager :deep(.el-pagination.is-background .el-pager li.is-active),
.mall-wrap:not(.solution-mode) .homepage-results-pager :deep(.el-pagination.is-background .btn-prev.is-active),
.mall-wrap:not(.solution-mode) .homepage-results-pager :deep(.el-pagination.is-background .btn-next.is-active) {
  background: #1D1D1F !important;
  color: #fff !important;
}

.mall-wrap:not(.solution-mode) .homepage-results-pager :deep(.el-pagination.is-background .el-pager li:not(.is-disabled):not(.is-active):hover),
.mall-wrap:not(.solution-mode) .homepage-results-pager :deep(.el-pagination.is-background .btn-prev:not(.is-disabled):hover),
.mall-wrap:not(.solution-mode) .homepage-results-pager :deep(.el-pagination.is-background .btn-next:not(.is-disabled):hover),
.mall-wrap:not(.solution-mode) .homepage-results-pager :deep(.el-pagination.is-background .el-pager li.is-active:hover) {
  background: #e5e7eb !important;
  color: #4b5563 !important;
}

.mall-wrap:not(.solution-mode) .homepage-results-pager :deep(.el-pagination.is-background .btn-prev:focus-visible),
.mall-wrap:not(.solution-mode) .homepage-results-pager :deep(.el-pagination.is-background .btn-next:focus-visible),
.mall-wrap:not(.solution-mode) .homepage-results-pager :deep(.el-pagination.is-background .el-pager li:focus-visible) {
  outline: 1px solid #9ca3af;
  outline-offset: -1px;
}

/* Restore the homepage's original blue interaction palette. */
.mall-wrap:not(.solution-mode) .homepage-category-panel .primary-pills .pill:hover,
.mall-wrap:not(.solution-mode) .homepage-category-panel .primary-pills .pill.on,
.mall-wrap:not(.solution-mode) .homepage-category-panel .catalog-secondary-row .pill.sub:hover,
.mall-wrap:not(.solution-mode) .homepage-category-panel .catalog-secondary-row .pill.sub.on,
.mall-wrap:not(.solution-mode) .third-category-option.on {
  border-color: #2563eb !important;
  color: #fff !important;
  background: #2563eb !important;
  box-shadow: 0 3px 8px rgba(37, 99, 235, 0.18);
}

.mall-wrap:not(.solution-mode) .second-category-toggle.on {
  border-color: #bfdbfe !important;
  color: #1d4ed8 !important;
  background: #eff6ff !important;
  box-shadow: none;
}

.mall-wrap:not(.solution-mode) .homepage-category-panel .primary-pills .pill:hover:not(.on),
.mall-wrap:not(.solution-mode) .homepage-category-panel .catalog-secondary-row .pill.sub:hover:not(.on) {
  border-color: #2563eb !important;
  color: #fff !important;
  background: #2563eb !important;
}

.mall-wrap:not(.solution-mode) .second-category-toggle:hover:not(.on) {
  border-color: #bfdbfe;
  color: #1d4ed8;
  background: #eff6ff;
}

.mall-wrap:not(.solution-mode) .third-category-option:hover:not(.on) {
  border-color: #bfdbfe;
  color: #1d4ed8;
  background: #dbeafe;
}

.mall-wrap:not(.solution-mode) .prod-add-btn {
  border-color: #2563eb !important;
  background: #2563eb !important;
}

.mall-wrap:not(.solution-mode) .prod-add-btn:hover,
.mall-wrap:not(.solution-mode) .prod-add-btn:focus-visible {
  border-color: #1d4ed8 !important;
  background: #1d4ed8 !important;
  box-shadow: 0 5px 12px rgba(37, 99, 235, 0.18);
}

.mall-wrap:not(.solution-mode) .cart-entry {
  border-color: #bfdbfe !important;
  color: #1d4ed8 !important;
  background: #eff6ff !important;
}

.mall-wrap:not(.solution-mode) .cart-entry strong {
  background: #2563eb;
}

.mall-wrap:not(.solution-mode) .cart-entry:hover,
.mall-wrap:not(.solution-mode) .cart-entry:focus,
.mall-wrap:not(.solution-mode) .cart-entry:focus-visible {
  border-color: #93c5fd !important;
  color: #1d4ed8 !important;
  background: #dbeafe !important;
  box-shadow: none !important;
}

.mall-wrap:not(.solution-mode) .homepage-sort-button {
  border-color: #bfdbfe;
  color: #1d4ed8;
  background: #eff6ff;
}

.mall-wrap:not(.solution-mode) .homepage-sort-button:hover,
.mall-wrap:not(.solution-mode) .homepage-sort-button:focus-visible {
  border-color: #93c5fd;
  color: #1d4ed8;
  background: #dbeafe;
  box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.12);
}

.mall-wrap:not(.solution-mode) .search-inp :deep(.el-input__wrapper.is-focus) {
  --el-input-focus-border-color: #2563eb;
  border-color: #2563eb !important;
  box-shadow: 0 0 0 1px #2563eb inset, 0 0 0 3px rgba(37, 99, 235, 0.12) !important;
}

.mall-wrap:not(.solution-mode) .prod-card:hover {
  border-color: #bfdbfe;
  box-shadow: 0 10px 24px rgba(30, 64, 175, 0.1);
}

.mall-wrap:not(.solution-mode) .prod-image-arrow:hover,
.mall-wrap:not(.solution-mode) .prod-image-arrow:focus-visible,
.mall-wrap:not(.solution-mode) .series-carousel :deep(.el-carousel__arrow:hover) {
  border-color: #93c5fd;
  color: #1d4ed8;
  background: #eff6ff;
  outline-color: #93c5fd;
}

:global(.mall-home-sort-dropdown.el-popper) {
  border-color: #bfdbfe;
}

:global(.mall-home-sort-dropdown .el-dropdown-menu__item) {
  color: #1d4ed8 !important;
  background: transparent !important;
}

:global(.mall-home-sort-dropdown .el-dropdown-menu__item:not(.is-disabled):hover),
:global(.mall-home-sort-dropdown .el-dropdown-menu__item:not(.is-disabled):focus) {
  color: #2563eb !important;
  background: #eff6ff !important;
}

.mall-wrap:not(.solution-mode) .homepage-results-pager :deep(.el-pagination.is-background .el-pager li.is-active),
.mall-wrap:not(.solution-mode) .homepage-results-pager :deep(.el-pagination.is-background .btn-prev.is-active),
.mall-wrap:not(.solution-mode) .homepage-results-pager :deep(.el-pagination.is-background .btn-next.is-active) {
  background: #2563eb !important;
  color: #fff !important;
}

.mall-wrap:not(.solution-mode) .homepage-results-pager :deep(.el-pagination.is-background .el-pager li:not(.is-disabled):not(.is-active):hover),
.mall-wrap:not(.solution-mode) .homepage-results-pager :deep(.el-pagination.is-background .btn-prev:not(.is-disabled):hover),
.mall-wrap:not(.solution-mode) .homepage-results-pager :deep(.el-pagination.is-background .btn-next:not(.is-disabled):hover),
.mall-wrap:not(.solution-mode) .homepage-results-pager :deep(.el-pagination.is-background .el-pager li.is-active:hover) {
  background: #eff6ff !important;
  color: #1d4ed8 !important;
}

.mall-wrap:not(.solution-mode) .homepage-results-pager :deep(.el-pagination.is-background .btn-prev:focus-visible),
.mall-wrap:not(.solution-mode) .homepage-results-pager :deep(.el-pagination.is-background .btn-next:focus-visible),
.mall-wrap:not(.solution-mode) .homepage-results-pager :deep(.el-pagination.is-background .el-pager li:focus-visible) {
  outline-color: #93c5fd;
}

.mall-wrap:not(.solution-mode) .prod-name {
  display: block;
  height: 10cqw;
  min-height: 10cqw;
  margin-top: 2cqw;
  margin-bottom: 1.25cqw;
  overflow: hidden;
  font-size: 8.75cqw;
  line-height: 10cqw;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.mall-wrap:not(.solution-mode) .prod-price {
  font-size: 8.75cqw;
  line-height: 10cqw;
}

/* The cart and sort controls stay neutral while category states remain blue. */
.mall-wrap:not(.solution-mode) .cart-entry {
  border-color: #d1d5db !important;
  color: #1D1D1F !important;
  background: #fff !important;
}

.mall-wrap:not(.solution-mode) .cart-entry:hover,
.mall-wrap:not(.solution-mode) .cart-entry:focus,
.mall-wrap:not(.solution-mode) .cart-entry:focus-visible {
  border-color: #9ca3af !important;
  color: #1D1D1F !important;
  background: #f3f4f6 !important;
  box-shadow: none !important;
}

.mall-wrap:not(.solution-mode) .homepage-sort-button {
  border-color: #d1d5db !important;
  color: #1D1D1F !important;
  background: #fff !important;
}

.mall-wrap:not(.solution-mode) .homepage-sort-button:hover,
.mall-wrap:not(.solution-mode) .homepage-sort-button:focus-visible {
  border-color: #9ca3af !important;
  color: #1D1D1F !important;
  background: #f3f4f6 !important;
  box-shadow: none !important;
}

:global(.mall-home-sort-dropdown.el-popper) {
  border-color: #d1d5db;
  background: #fff;
}

:global(.mall-home-sort-dropdown .el-dropdown-menu__item) {
  color: #1D1D1F !important;
  background: transparent !important;
}

:global(.mall-home-sort-dropdown .el-dropdown-menu__item:not(.is-disabled):hover),
:global(.mall-home-sort-dropdown .el-dropdown-menu__item:not(.is-disabled):focus) {
  color: #1D1D1F !important;
  background: #f3f4f6 !important;
}

.mall-wrap:not(.solution-mode) .third-category-option.on {
  border-color: #3b82f6 !important;
  color: #fff !important;
  background: #3b82f6 !important;
  box-shadow: 0 3px 8px rgba(59, 130, 246, 0.18);
}

/* Keep the neutral resting state, but restore the blue interaction feedback. */
.mall-wrap:not(.solution-mode) .cart-entry:hover,
.mall-wrap:not(.solution-mode) .cart-entry:focus,
.mall-wrap:not(.solution-mode) .cart-entry:focus-visible,
.mall-wrap:not(.solution-mode) .cart-entry:active {
  border-color: #93c5fd !important;
  color: #1d4ed8 !important;
  background: #dbeafe !important;
  box-shadow: none !important;
  outline: 0;
}

.mall-wrap:not(.solution-mode) .homepage-sort-button:hover,
.mall-wrap:not(.solution-mode) .homepage-sort-button:focus,
.mall-wrap:not(.solution-mode) .homepage-sort-button:focus-visible,
.mall-wrap:not(.solution-mode) .homepage-sort-button:active,
.mall-wrap:not(.solution-mode) .homepage-sort-button.is-open {
  border-color: #93c5fd !important;
  color: #1d4ed8 !important;
  background: #dbeafe !important;
  box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.12) !important;
  outline: 0;
}

/* Closing the dropdown must also clear the pressed-looking focus state. */
.mall-wrap:not(.solution-mode) .homepage-sort-button:not(.is-open):focus,
.mall-wrap:not(.solution-mode) .homepage-sort-button:not(.is-open):focus-visible,
.mall-wrap:not(.solution-mode) .homepage-sort-button:not(.is-open):active {
  border-color: #d1d5db !important;
  color: #1d1d1f !important;
  background: #fff !important;
  box-shadow: none !important;
  outline: 0;
}

:global(.mall-home-sort-dropdown .el-dropdown-menu__item:not(.is-disabled):hover),
:global(.mall-home-sort-dropdown .el-dropdown-menu__item:not(.is-disabled):focus) {
  color: #1d4ed8 !important;
  background: #eff6ff !important;
}

/* Leave room for the platform edge/floating controls below the last product row. */
@media (min-width: 621px) {
  .mall-wrap:not(.solution-mode) .homepage-results-main {
    scroll-padding-top: 46px;
    scroll-padding-bottom: 96px;
  }

  .mall-wrap:not(.solution-mode) .homepage-results-main::after {
    flex-basis: 96px;
    height: 96px;
  }
}

@media (max-width: 620px) {
  .mall-wrap:not(.solution-mode) {
    height: auto;
    min-height: 0;
    overflow: visible;
    padding-bottom: 96px;
  }

  .mall-wrap:not(.solution-mode) .product-shell,
  .mall-wrap:not(.solution-mode) .product-main {
    overflow: visible;
  }
}

/* Keep card content readable at every card width. The card height follows its
   image and content instead of clipping a flex body into a fixed aspect ratio. */
.mall-wrap:not(.solution-mode) .prod-card {
  height: auto;
  min-height: 0;
  aspect-ratio: auto;
}

.mall-wrap:not(.solution-mode) .prod-body {
  flex: 0 0 auto;
  min-height: 0;
}

.mall-wrap:not(.solution-mode) .prod-meta {
  height: clamp(14px, 5cqw, 20px);
  min-height: clamp(14px, 5cqw, 20px);
  overflow: hidden;
}

.mall-wrap:not(.solution-mode) .prod-meta span {
  font-size: clamp(10px, 5cqw, 14px);
  line-height: 1.25;
}

.mall-wrap:not(.solution-mode) .prod-name {
  height: clamp(20px, 10cqw, 32px);
  min-height: clamp(20px, 10cqw, 32px);
  margin-top: clamp(2px, 2cqw, 6px);
  margin-bottom: clamp(2px, 1.25cqw, 4px);
  font-size: clamp(14px, 8.75cqw, 24px);
  line-height: 1.2;
}

.mall-wrap:not(.solution-mode) .prod-bottom {
  min-height: 0;
  justify-content: flex-end;
}

.mall-wrap:not(.solution-mode) .price-stack {
  width: auto;
  flex: 0 0 auto;
  min-width: 0;
  margin-right: clamp(8px, 4cqw, 16px);
  padding-right: 0;
  text-align: left;
}

.mall-wrap:not(.solution-mode) .price-label,
.mall-wrap:not(.solution-mode) .prod-price {
  font-size: clamp(10px, 5cqw, 14px);
  line-height: 1.3;
}

.mall-wrap:not(.solution-mode) .prod-price {
  display: block;
  font-weight: 800;
  text-align: right;
}

.mall-wrap:not(.solution-mode) .prod-card-actions {
  flex: 0 0 auto;
  margin-top: clamp(6px, 2cqw, 10px);
  padding-top: 0;
}

.mall-wrap:not(.solution-mode) .prod-add-btn {
  min-height: clamp(28px, 15cqw, 48px);
  font-size: clamp(10px, 5cqw, 14px);
}

/* Homepage command bar: category, search, and cart share one compact capsule. */
.mall-wrap:not(.solution-mode) .homepage-category-panel {
  padding: 0 16px 8px;
}

.mall-wrap:not(.solution-mode) .homepage-command-pill {
  display: flex;
  min-width: 0;
  min-height: 52px;
  align-items: center;
  gap: 6px;
  padding: 6px 8px;
  overflow: hidden;
  border: 1px solid #dbe5ef;
  border-radius: 999px;
  background: #fff;
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.05);
}

.mall-wrap:not(.solution-mode) .homepage-primary-categories {
  display: flex;
  min-width: 0;
  flex: 1 1 auto;
  align-items: center;
  gap: 0;
  overflow-x: auto;
  scrollbar-width: none;
}

.mall-wrap:not(.solution-mode) .homepage-primary-categories::-webkit-scrollbar {
  display: none;
}

.mall-wrap:not(.solution-mode) .homepage-primary-categories .pill {
  flex: 0 0 auto;
  min-height: 36px;
  padding: 0 9px;
  border: 1px solid transparent;
  border-radius: 999px;
  color: #475569;
  background: transparent;
  cursor: pointer;
  font: inherit;
  font-size: 12px;
  font-weight: 750;
  white-space: nowrap;
  transition: color 160ms ease, background 160ms ease, border-color 160ms ease;
}

.mall-wrap:not(.solution-mode) .homepage-primary-categories .pill:hover:not(.on) {
  color: #1d4ed8;
  background: #eff6ff;
}

.mall-wrap:not(.solution-mode) .homepage-primary-categories .pill.on {
  border-color: #2563eb;
  color: #fff;
  background: #2563eb;
  box-shadow: 0 3px 8px rgba(37, 99, 235, 0.18);
}

.mall-wrap:not(.solution-mode) .homepage-inline-search {
  flex: 0 1 290px;
  min-width: 190px;
}

.mall-wrap:not(.solution-mode) .homepage-inline-search .search-inp {
  width: 100%;
}

.mall-wrap:not(.solution-mode) .homepage-inline-search .search-inp :deep(.el-input__wrapper) {
  min-height: 38px;
  border: 1px solid #dbe5ef;
  border-radius: 999px;
  box-shadow: none;
}

.mall-wrap:not(.solution-mode) .homepage-inline-cart {
  flex: 0 0 auto;
  min-height: 38px;
  padding-inline: 14px;
}

/* The filter rail can collapse to a narrow icon strip without disturbing the grid. */
.mall-wrap:not(.solution-mode) .homepage-results-layout.has-third-sidebar.filter-sidebar-collapsed {
  grid-template-columns: 32px minmax(0, 1fr);
  gap: 12px;
}

.mall-wrap:not(.solution-mode) .third-category-sidebar.is-collapsed {
  padding-right: 0;
  padding-left: 0;
}

.mall-wrap:not(.solution-mode) .third-sidebar-footer {
  display: flex;
  flex-shrink: 0;
  justify-content: center;
  margin-top: auto;
  padding-top: 12px;
}

@media (min-width: 768px) {
  .mall-wrap:not(.solution-mode) .third-category-sidebar {
    padding-bottom: 0;
  }
}

.mall-wrap:not(.solution-mode) .filter-sidebar-toggle.is-mobile {
  display: none;
}

@media (max-width: 767px) {
  .mall-wrap:not(.solution-mode) .third-sidebar-footer {
    display: none;
  }

  .mall-wrap:not(.solution-mode) .filter-sidebar-toggle.is-mobile {
    display: inline-flex;
  }
}

.mall-wrap:not(.solution-mode) .third-sidebar-heading-copy {
  display: inline-flex;
  min-width: 0;
  align-items: center;
  gap: 7px;
}

.mall-wrap:not(.solution-mode) .third-category-sidebar.is-collapsed .third-sidebar-heading {
  justify-content: flex-start;
  padding: 0;
}

@media (min-width: 768px) {
  .mall-wrap:not(.solution-mode) .third-category-sidebar.is-collapsed .third-sidebar-heading {
    display: none;
  }
}

.mall-wrap:not(.solution-mode) .third-category-sidebar:not(.is-collapsed) .third-sidebar-heading {
  padding-right: 14px;
}

.mall-wrap:not(.solution-mode) .third-category-sidebar:not(.is-collapsed) .filter-sidebar-toggle.is-mobile {
  margin-left: auto;
}

.mall-wrap:not(.solution-mode) .filter-sidebar-toggle {
  display: inline-flex;
  width: 28px;
  height: 28px;
  flex: 0 0 28px;
  align-items: center;
  justify-content: center;
  padding: 0;
  border: 1px solid #dbe5ef;
  border-radius: 999px;
  color: #64748b;
  background: #fff;
  cursor: pointer;
  transition: color 160ms ease, border-color 160ms ease, background 160ms ease;
}

.mall-wrap:not(.solution-mode) .filter-sidebar-toggle:hover,
.mall-wrap:not(.solution-mode) .filter-sidebar-toggle:focus-visible {
  border-color: #93c5fd;
  color: #1d4ed8;
  background: #eff6ff;
  outline: 0;
}

/* Price label and amount sit on one left-aligned baseline. */
.mall-wrap:not(.solution-mode) .prod-bottom {
  align-items: baseline;
  justify-content: flex-start;
}

.mall-wrap:not(.solution-mode) .price-stack {
  display: flex;
  width: auto;
  min-width: 0;
  flex: 0 0 auto;
  align-items: baseline;
  justify-content: flex-start;
  gap: 5px;
  margin: 0 !important;
  padding: 0 !important;
  text-align: left;
}

.mall-wrap:not(.solution-mode) .price-stack .price-label,
.mall-wrap:not(.solution-mode) .price-stack .prod-price {
  display: inline;
  min-width: 0;
  margin: 0;
  line-height: 1.25;
  text-align: left;
  white-space: nowrap;
}

@media (max-width: 900px) {
  .mall-wrap:not(.solution-mode) .homepage-command-pill {
    gap: 7px;
    border-radius: 18px;
  }

  .mall-wrap:not(.solution-mode) .homepage-primary-categories {
    flex: 1 1 auto;
  }

  .mall-wrap:not(.solution-mode) .homepage-inline-search {
    flex: 1 1 auto;
    min-width: 0;
  }
}

@media (max-width: 620px) {
  .mall-wrap:not(.solution-mode) .homepage-category-panel {
    padding-inline: 10px;
  }

  .mall-wrap:not(.solution-mode) .homepage-command-pill {
    flex-wrap: wrap;
    padding: 6px;
  }

  .mall-wrap:not(.solution-mode) .homepage-primary-categories {
    width: 100%;
    flex-basis: 100%;
  }

  .mall-wrap:not(.solution-mode) .homepage-inline-search {
    flex: 1 1 auto;
  }

  .mall-wrap:not(.solution-mode) .homepage-results-layout.has-third-sidebar.filter-sidebar-collapsed {
    grid-template-columns: 1fr;
  }

  .mall-wrap:not(.solution-mode) .third-category-sidebar.is-collapsed {
    min-height: 34px;
    margin-bottom: 8px;
    padding-bottom: 4px;
  }
}

/* 商品卡片以参考稿 320 x 562 为基准，所有尺寸随卡片宽度等比缩放。 */
.mall-wrap:not(.solution-mode) .prod-card {
  container-type: inline-size;
  aspect-ratio: 320 / 562;
  height: auto;
  min-height: 0;
  display: flex;
  flex-direction: column;
  box-sizing: border-box;
  border-radius: 6px;
}

.mall-wrap:not(.solution-mode) .prod-img {
  height: 102.8125cqw;
  flex: 0 0 auto;
  aspect-ratio: auto;
}

.mall-wrap:not(.solution-mode) .prod-body {
  display: flex;
  min-height: 0;
  flex: 1 1 auto;
  flex-direction: column;
  box-sizing: border-box;
  padding: 5.3125cqw 5cqw 8.125cqw 7.5cqw;
}

.mall-wrap:not(.solution-mode) .prod-product-tag {
  top: 0;
  left: 0;
  width: 30cqw;
  min-width: 30cqw;
  height: 8.75cqw;
  min-height: 8.75cqw;
  box-sizing: border-box;
  justify-content: center;
  padding: 0 5cqw;
  border-radius: 1.875cqw;
  font-size: 5cqw;
  font-weight: 500;
  line-height: 1;
}

.mall-wrap:not(.solution-mode) .prod-meta {
  height: 5cqw;
  min-height: 5cqw;
  margin: 0;
  gap: 2.5cqw;
  overflow: hidden;
}

.mall-wrap:not(.solution-mode) .prod-meta span {
  max-width: 50%;
  padding: 0;
  border-radius: 0;
  font-size: 5cqw;
  line-height: 5cqw;
  font-weight: 500;
}

.mall-wrap:not(.solution-mode) .prod-name {
  height: 11.25cqw;
  min-height: 11.25cqw;
  margin: 4.0625cqw 0 0;
  font-size: 11.25cqw;
  line-height: 11.25cqw;
  color: #101010;
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.mall-wrap:not(.solution-mode) .prod-bottom {
  width: 100%;
  height: 8.125cqw;
  min-height: 8.125cqw;
  margin: 6.25cqw 0 0;
  align-items: baseline;
  justify-content: flex-start;
}

.mall-wrap:not(.solution-mode) .price-stack {
  display: flex;
  width: 100%;
  min-width: 0;
  flex: 0 0 auto;
  align-items: baseline;
  justify-content: space-between;
  gap: 0;
  margin: 0 !important;
  padding: 0 !important;
}

.mall-wrap:not(.solution-mode) .price-stack .price-label,
.mall-wrap:not(.solution-mode) .price-stack .prod-price {
  display: inline;
  margin: 0;
  line-height: 8.125cqw;
  white-space: nowrap;
}

.mall-wrap:not(.solution-mode) .price-stack .price-label {
  font-size: 5cqw;
  font-weight: 500;
}

.mall-wrap:not(.solution-mode) .price-stack .prod-price {
  font-size: 8.125cqw;
  font-family: inherit;
  font-weight: 500;
  font-variant-numeric: proportional-nums;
  text-align: right;
}

.mall-wrap:not(.solution-mode) .prod-card-actions {
  display: grid;
  grid-template-columns: 28cqw minmax(0, 1fr);
  align-items: center;
  gap: 2.5cqw;
  width: 100%;
  flex: 0 0 auto;
  min-height: 15cqw;
  margin-top: 9.6875cqw;
  padding-top: 0;
  text-align: center;
}

.mall-wrap:not(.solution-mode) .prod-feedback-btn {
  width: 100%;
  height: 15cqw;
  min-height: 0;
  box-sizing: border-box;
  gap: 1.25cqw;
  padding: 0 1.25cqw;
  border-radius: 9999px;
  font-size: clamp(10px, 4.375cqw, 14px);
  font-weight: 500;
}

.mall-wrap:not(.solution-mode) .prod-feedback-btn svg {
  width: clamp(11px, 4.375cqw, 14px);
  height: clamp(11px, 4.375cqw, 14px);
}

.mall-wrap:not(.solution-mode) .prod-meta {
  align-items: center;
  flex-direction: row;
  height: 8.75cqw;
  min-height: 8.75cqw;
  gap: 2.5cqw;
  overflow: visible;
}

.mall-wrap:not(.solution-mode) .prod-meta .prod-feedback-control {
  width: auto;
  height: 7.5cqw;
  gap: 1.25cqw;
}

.mall-wrap:not(.solution-mode) .prod-meta .prod-feedback-btn {
  display: inline-flex;
  height: 7.5cqw;
  min-height: 0;
  width: 34cqw;
  max-width: 34cqw;
  box-sizing: border-box;
  flex: 0 0 auto;
  gap: 1cqw;
  margin-left: 0;
  padding: 0 2.5cqw;
  border-radius: 9999px;
  font-size: clamp(9px, 3.125cqw, 12px);
  font-weight: 500;
}

.mall-wrap:not(.solution-mode) .prod-meta .prod-feedback-count {
  min-width: clamp(15px, 5cqw, 18px);
  height: clamp(15px, 5cqw, 18px);
  padding: 0 clamp(3px, 1.25cqw, 4px);
  border-width: 1.5px;
  font-size: clamp(8px, 2.8125cqw, 10px);
}

.mall-wrap:not(.solution-mode) .prod-meta .prod-feedback-btn > span {
  display: inline;
  max-width: none;
  flex: 0 0 auto;
  padding: 0;
  overflow: visible;
  color: inherit;
  background: transparent;
  line-height: 1;
  text-overflow: clip;
  white-space: nowrap;
}

.mall-wrap:not(.solution-mode) .prod-meta .prod-feedback-btn svg {
  width: clamp(10px, 3.75cqw, 13px);
  height: clamp(10px, 3.75cqw, 13px);
}

.mall-wrap.solution-mode .prod-meta {
  flex-direction: row;
  align-items: center;
  gap: 8px;
}

.mall-wrap.solution-mode .prod-meta span {
  max-width: 40%;
}

.mall-wrap.solution-mode .prod-meta .prod-feedback-btn {
  width: auto;
  min-height: 24px;
  margin-left: 0;
}

.mall-wrap:not(.solution-mode) .prod-card-actions {
  display: flex;
  grid-template-columns: none;
}

.mall-wrap:not(.solution-mode) .prod-card-actions .prod-add-btn {
  width: 100%;
  flex: 1 1 auto;
}

.mall-wrap:not(.solution-mode) .prod-add-btn {
  appearance: none;
  display: inline-flex;
  width: 100%;
  height: 15cqw;
  min-height: 0;
  max-height: none;
  box-sizing: border-box;
  align-items: center;
  justify-content: center;
  gap: 1.5cqw;
  margin: 0;
  padding: 0 4.375cqw;
  border: 1px solid #2563eb;
  border-radius: 9999px !important;
  color: #fff;
  background: #2563eb;
  cursor: pointer;
  font-family: inherit;
  font-size: 5cqw;
  font-weight: 500;
  line-height: 1;
}

@container (min-width: 166px) and (max-width: 220px) {
  .mall-wrap:not(.solution-mode) .prod-feedback-btn svg {
    display: none;
  }
}

@container (max-width: 165px) {
  .mall-wrap:not(.solution-mode) .prod-feedback-btn span {
    display: none;
  }
}

.mall-wrap:not(.solution-mode) .prod-add-btn:hover,
.mall-wrap:not(.solution-mode) .prod-add-btn:focus-visible {
  border-color: #1d4ed8;
  background: #1d4ed8;
}

.mall-wrap:not(.solution-mode) .prod-add-btn:focus-visible {
  outline: 2px solid #93c5fd;
  outline-offset: 2px;
}

.mall-wrap:not(.solution-mode) .prod-add-btn .el-icon {
  width: 5cqw;
  height: 5cqw;
  margin: 0;
  font-size: 5cqw;
}

.mall-wrap:not(.solution-mode) .prod-image-progress {
  bottom: 5cqw;
  gap: 1.25cqw;
}

.mall-wrap:not(.solution-mode) .prod-image-progress span {
  height: 1.25cqw;
}

.mall-wrap:not(.solution-mode) .prod-image-progress span.active {
  width: 10cqw;
}
@media (min-width: 768px) {
  .prod-lifecycle-tag { display: inline-flex; }
  /* Screen cards show every concrete model and grow with the variant list. */
  .mall-wrap:not(.solution-mode) .prod-card.has-screen-variants { aspect-ratio: auto; }
  .mall-wrap:not(.solution-mode) .prod-card.has-screen-variants .prod-body { flex: 1 0 auto; }
  .prod-card.has-screen-variants .prod-bottom,
  .prod-card.has-screen-variants .prod-card-actions { display: none; }
}
.mall-wrap .fourth-category-options { margin-inline-start: 12px; padding-inline-start: 6px; border-inline-start: 1px solid var(--el-border-color-light); }
</style>
