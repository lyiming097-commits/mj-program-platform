<template>
  <div ref="detailPageRef" class="detail-page">
    <Teleport v-if="quickNavTarget" :to="quickNavTarget">
      <nav v-if="product && !isCustomProductSelection && !lecternLengthBlocked" class="product-quick-nav" aria-label="商品详情快捷入口">
        <button
          v-for="item in quickNavItems"
          :key="item.key"
          type="button"
          :title="item.label"
          @click="scrollToSection(item.key)"
        >
          <component :is="item.icon" :size="15" />
          <span>{{ item.label }}</span>
        </button>
      </nav>
    </Teleport>
    <div class="detail-content">
    <div v-if="solutionPickMode" class="solution-context-strip">
      <div class="context-path">
        <span v-for="(item, index) in contextPathItems" :key="item.label" class="context-chip">
          <small>{{ item.label }}</small>
          <strong>{{ item.value }}</strong>
          <el-icon v-if="index < contextPathItems.length - 1"><ArrowRight /></el-icon>
        </span>
      </div>
      <div class="context-actions">
        <el-button plain @click="goSolutionMall">继续选品</el-button>
        <el-button type="primary" @click="returnSolution">返回方案</el-button>
      </div>
    </div>

    <div
      v-if="product"
      ref="overviewSection"
      class="detail-main"
      :class="{ 'is-view-only': viewOnly }"
      :style="detailMainStyle"
    >
      <!-- Left: Image -->
      <div class="detail-gallery-pane">
        <div ref="detailGalleryRef" class="detail-gallery">
        <div class="gallery-main" :class="{ 'is-custom-product': isCustomProductSelection }">
          <div v-if="lecternLengthBlocked" class="custom-product-placeholder" role="status">
            <strong>请选择支持的长度</strong>
            <span>{{ lecternLengthMessage }}</span>
          </div>
          <div v-else-if="isCustomProductSelection" class="custom-product-placeholder" role="img" aria-label="需要定制，暂无产品图片">
            <el-icon :size="52"><PictureFilled /></el-icon>
            <strong>需要定制</strong>
            <span>当前参数组合暂无对应产品</span>
          </div>
          <template v-else-if="galleryView === 'video'">
            <video
              v-if="introductionVideoUrl && !videoError"
              :key="`${product.id}-${introductionVideoUrl}`"
              ref="introductionVideoRef"
              class="gallery-video"
              :src="introductionVideoUrl"
              aria-label="产品介绍视频"
              controls
              playsinline
              preload="metadata"
              @error="videoError = true"
            ></video>
            <div v-else class="gallery-video-empty" role="status">
              <Video :size="34" aria-hidden="true" />
              <span>{{ loading ? '正在加载产品介绍…' : videoError ? '视频暂时无法播放' : '暂无产品介绍视频' }}</span>
              <button v-if="videoError" type="button" @click="retryIntroductionVideo">重试</button>
            </div>
          </template>
          <el-image
            v-else
            :src="currentImg || ''" fit="contain"
            :preview-src-list="[]"
            class="gallery-img"
            @click="openImageGallery(currentImgIndex)"
          >
            <template #error>
              <div class="gallery-pl"><el-icon :size="56"><PictureFilled /></el-icon></div>
            </template>
          </el-image>
          <span
            v-if="!isCustomProductSelection && !lecternLengthBlocked && galleryView === 'image' && currentProductAttributeTag"
            class="detail-product-attribute-tag"
            :class="`is-${currentProductAttributeTag.tone}`"
            :style="{ color: currentProductAttributeTag.textColor, backgroundColor: currentProductAttributeTag.backgroundColor }"
          >{{ currentProductAttributeTag.label }}</span>
          <p v-if="!isCustomProductSelection && !lecternLengthBlocked && galleryView === 'image'" class="gallery-image-disclaimer">所有图片均为示意图，仅供参考，实际产品以实物为准</p>
          <button
            v-if="!isCustomProductSelection && !lecternLengthBlocked && galleryView === 'image' && imageUrls.length > 1"
            type="button"
            class="gallery-main-arrow is-left"
            aria-label="上一张图片"
            title="上一张图片"
            @click.stop="selectCurrentImage(currentImgIndex - 1)"
          >
            <ChevronLeft :size="24" />
          </button>
          <button
            v-if="!isCustomProductSelection && !lecternLengthBlocked && galleryView === 'image' && imageUrls.length > 1"
            type="button"
            class="gallery-main-arrow is-right"
            aria-label="下一张图片"
            title="下一张图片"
            @click.stop="selectCurrentImage(currentImgIndex + 1)"
          >
            <ChevronRight :size="24" />
          </button>
        </div>
        <div class="gallery-thumbs" v-if="!isCustomProductSelection && !lecternLengthBlocked && galleryView === 'image' && imageUrls.length > 1">
          <div
            v-for="(url, idx) in galleryVisibleUrls" :key="`gallery-${idx}`"
            class="gallery-thumb" :class="{ on: currentImgIndex === idx }"
            @click="openImageGallery(idx)"
          >
            <el-image :src="url" fit="contain" class="gallery-thumb-image" />
          </div>
          <button
            v-if="galleryOtherCount > 0"
            type="button"
            class="gallery-thumb gallery-more"
            :class="{ on: imageGalleryOpen }"
            :title="`查看其余 ${galleryOtherCount} 张图片`"
            @click="openImageGallery(4)"
          >
            <el-image v-if="galleryOtherCover" :src="galleryOtherCover" fit="contain" />
            <span>+{{ galleryOtherCount }}</span>
          </button>
        </div>
        <div v-if="!isCustomProductSelection && !lecternLengthBlocked && showGalleryMediaSwitch" class="gallery-view-switch" role="group" aria-label="商品媒体">
          <button type="button" :aria-pressed="galleryView === 'image'" :class="{ active: galleryView === 'image' }" @click="setGalleryView('image')"><ImageIcon :size="18" aria-hidden="true" />图片</button>
          <button type="button" :aria-pressed="galleryView === 'video'" :class="{ active: galleryView === 'video' }" @click="setGalleryView('video')"><SquarePlay :size="18" aria-hidden="true" />产品介绍</button>
        </div>
        <CardCoverActions
          v-if="showCardCoverActions && galleryView === 'image'"
          :current="isCardCoverImage(imageUrls[currentImgIndex])"
          :manual="product.card_cover_slot === cardCoverSlot(imageUrls[currentImgIndex], product.product_archive_id)"
          :editable="canSetCardCover" :supported="product.card_cover_supported === true"
          :saving="cardCoverSaving" :selected="Boolean(product.card_cover_slot)"
          :selectable="Boolean(cardCoverSlot(imageUrls[currentImgIndex], product.product_archive_id))"
          @set-cover="saveCardCover(imageUrls[currentImgIndex])" @reset-cover="saveCardCover(null)"
        />

        <section v-if="product && !isCustomProductSelection && !lecternLengthBlocked" ref="basicsSection" class="gallery-basics" data-product-drawer-section="base">
          <header class="archive-section-head">
            <div class="archive-section-title"><h2>基础资料</h2></div>
          </header>
          <p class="gallery-basics-category">{{ categoryPathLabel }}</p>
          <dl class="gallery-basics-grid">
            <div v-for="field in archiveBaseFields" :key="field.key" :class="{ wide: field.wide, 'is-package-size': field.key === 'packageSize' }">
              <dt>{{ field.label }}</dt>
              <dd :title="field.value || '--'">{{ field.value || '--' }}</dd>
            </div>
          </dl>
        </section>

        <div v-if="product && !isCustomProductSelection && !lecternLengthBlocked" class="mall-archive-sections">
          <section ref="parametersSection" class="mall-archive-section" data-product-drawer-section="parameters">
            <header class="mall-archive-section-head">
              <div class="mall-archive-section-title"><span></span><ListTree :size="17" /><h2>产品参数</h2></div>
            </header>
            <div v-if="parameterRows.length || selectedAccessoryParameterProducts.length" ref="parameterTableRef" class="archive-parameter-table" @scroll="syncParameterScroll">
              <div class="archive-parameter-columns">
                <strong v-for="column in parameterColumns" :key="column.key">
                  <span>{{ column.label }}</span>
                  <button
                    type="button"
                    class="parameter-copy-button"
                    :disabled="Boolean(accessoryParameterCopyBlockedReason)"
                    :title="accessoryParameterCopyBlockedReason || `复制${column.label}${selectedAccessoryParameterProducts.length ? '（含已选配件）' : ''}`"
                    :aria-label="`复制${column.label}`"
                    @click.stop="copyParameterColumn(column)"
                  >复制</button>
                </strong>
              </div>
              <section v-for="block in parameterBlocks" :key="block.key" class="archive-parameter-block" :aria-label="block.title || '主产品参数'" :aria-busy="block.loading">
                <h3 v-if="block.isAccessory" class="accessory-parameter-heading">{{ block.title }}</h3>
                <div v-if="block.loading" class="accessory-parameter-message" role="status">正在读取配件参数…</div>
                <div v-else-if="block.error" class="accessory-parameter-message is-error" role="alert">
                  {{ block.error }}
                  <button type="button" class="parameter-copy-button" :aria-label="`重新加载${block.label}的参数`" @click="loadAccessoryParameters(block)">重新加载</button>
                </div>
                <template v-else>
                  <article v-for="row in block.rows" :key="row.id" class="archive-parameter-row">
                    <div v-for="column in parameterColumns" :key="column.key"><ol v-if="splitParameterItems(row[column.key]).length" class="parameter-list" :class="`is-${column.key}`"><li v-for="(item, index) in splitParameterItems(row[column.key])" :key="`${column.key}-${row.id}-${index}`">{{ item }}</li></ol></div>
                  </article>
                  <div v-if="!block.rows.length" class="accessory-parameter-message">{{ block.isAccessory ? '产品档案暂未填写该配件的参数' : '暂无产品参数' }}</div>
                </template>
              </section>
            </div>
            <div v-else class="mall-archive-empty">暂无产品参数</div>
          </section>

          <section ref="documentsSection" class="mall-archive-section" data-product-drawer-section="documents">
            <header class="mall-archive-section-head"><div class="mall-archive-section-title"><span></span><FileText :size="17" /><h2>产品资料</h2></div></header>
            <div class="mall-archive-link-grid"><article v-for="field in productDocumentFields" :key="field.key" class="mall-archive-link-field">
              <div class="mall-archive-link-desktop">
                <span>{{ field.label }}</span>
                <button v-if="field.assetRequestPath" type="button" :disabled="openingArchiveAsset === field.assetRequestPath" :aria-label="`打开${field.label}`" @click="openArchiveAsset(field.url, field.label)">{{ openingArchiveAsset === field.assetRequestPath ? '打开中' : '打开' }}</button>
                <a v-else-if="field.navigation" :href="field.navigation.href" :target="field.navigation.target" :rel="field.navigation.rel" :aria-label="`打开${field.label}`">打开</a>
                <span v-else class="mall-archive-link-unavailable">--</span>
              </div>
              <div class="mall-archive-link-mobile"><div><span>{{ field.label }}</span><div v-if="field.url" class="mall-archive-link-actions"><button v-if="field.assetRequestPath" type="button" :disabled="openingArchiveAsset === field.assetRequestPath" @click="openArchiveAsset(field.url, field.label)">{{ openingArchiveAsset === field.assetRequestPath ? '打开中' : '打开文件' }}</button><template v-else><button type="button" @click="copyArchiveUrl(field.url)">复制网址</button><a v-if="field.navigation" :href="field.navigation.href" :target="field.navigation.target" :rel="field.navigation.rel">打开网站</a></template></div></div><input :value="field.url || ''" readonly :placeholder="field.url ? '' : '--'" /></div>
            </article></div>
          </section>

          <section ref="instructionsSection" class="mall-archive-section" data-product-drawer-section="instructions">
            <header class="mall-archive-section-head"><div class="mall-archive-section-title"><span></span><FileText :size="17" /><h2>说明书</h2></div></header>
            <div class="mall-archive-link-grid"><article v-for="field in productInstructionFields" :key="field.key" class="mall-archive-link-field">
              <div class="mall-archive-link-desktop">
                <span>{{ field.label }}</span>
                <button v-if="field.assetRequestPath" type="button" :disabled="openingArchiveAsset === field.assetRequestPath" :aria-label="`打开${field.label}`" @click="openArchiveAsset(field.url, field.label)">{{ openingArchiveAsset === field.assetRequestPath ? '打开中' : '打开' }}</button>
                <a v-else-if="field.navigation" :href="field.navigation.href" :target="field.navigation.target" :rel="field.navigation.rel" :aria-label="`打开${field.label}`">打开</a>
                <span v-else class="mall-archive-link-unavailable">--</span>
              </div>
              <div class="mall-archive-link-mobile"><div><span>{{ field.label }}</span><div v-if="field.url" class="mall-archive-link-actions"><button v-if="field.assetRequestPath" type="button" :disabled="openingArchiveAsset === field.assetRequestPath" @click="openArchiveAsset(field.url, field.label)">{{ openingArchiveAsset === field.assetRequestPath ? '打开中' : '打开文件' }}</button><template v-else><button type="button" @click="copyArchiveUrl(field.url)">复制网址</button><a v-if="field.navigation" :href="field.navigation.href" :target="field.navigation.target" :rel="field.navigation.rel">打开网站</a></template></div></div><input :value="field.url || ''" readonly :placeholder="field.url ? '' : '--'" /></div>
            </article></div>
          </section>

          <section ref="certificatesSection" class="mall-archive-section" data-product-drawer-section="certificates">
            <header class="mall-archive-section-head"><div class="mall-archive-section-title"><span></span><FileBadge :size="17" /><h2>相关证书</h2></div></header>
            <div class="mall-certificate-table-wrap">
              <table class="mall-certificate-table"><thead><tr><th>序号</th><th>证书名称</th><th>证书编号</th><th>证书类型</th><th>过期时间</th><th>附件</th></tr></thead><tbody><tr v-for="(certificate, index) in productCertificates" :key="certificate.id || index"><td>{{ index + 1 }}</td><td>{{ certificate.name || '--' }}</td><td>{{ certificate.id || '--' }}</td><td>{{ certificate.type || '--' }}</td><td>{{ certificate.expireDate || '--' }}</td><td><button v-if="certificate.assetRequestPath" type="button" :disabled="openingArchiveAsset === certificate.assetRequestPath" :aria-label="`打开${certificate.name || certificate.previewFileName || '证书附件'}`" @click="openArchiveAsset(certificate.previewUrl, certificate.previewFileName || certificate.name || '证书附件')">{{ openingArchiveAsset === certificate.assetRequestPath ? '打开中' : '打开' }}</button><a v-else-if="certificate.navigation" :href="certificate.navigation.href" :target="certificate.navigation.target" :rel="certificate.navigation.rel" :aria-label="`打开${certificate.name || certificate.previewFileName || '证书附件'}`">打开</a><span v-else>--</span></td></tr><tr v-if="!productCertificates.length"><td colspan="6" class="mall-certificate-empty">暂无绑定证书</td></tr></tbody></table>
            </div>
          </section>
        </div>

        </div>
        <div
          v-if="!isCustomProductSelection && !lecternLengthBlocked && (parameterRows.length || selectedAccessoryParameterProducts.length)"
          ref="parameterScrollbarRef"
          class="archive-parameter-scrollbar"
          :class="{ 'is-visible': parameterScrollVisible }"
          aria-label="参数表横向滚动条"
          @scroll="syncParameterScroll"
        >
          <div
            class="archive-parameter-scrollbar-spacer"
            :style="{ width: `${parameterScrollbarContentWidth}px` }"
          ></div>
        </div>
      </div>

      <!-- Right: future product options. The groups are deliberately data-driven so
           product-archive option fields can replace the prototype values later. -->
      <div v-if="!viewOnly" class="detail-info">
        <header class="detail-info-header">
          <div class="detail-info-summary">
            <h1 class="info-name">{{ displayProduct.name }}</h1>
            <p v-if="embedded && displayProduct.full_name && displayProduct.full_name !== displayProduct.name" class="info-full-name">
              {{ displayProduct.full_name }}
            </p>
            <div class="info-meta">
              <span v-if="displayProduct.brand" class="meta-tag">{{ displayProduct.brand }}</span>
              <span v-if="displayProduct.model" class="meta-tag">{{ displayProduct.model }}</span>
              <span v-if="displayProduct.category_name" class="meta-tag muted">{{ displayProduct.category_name }}</span>
              <span v-if="embedded && displayProduct.unit" class="meta-tag muted">{{ displayProduct.unit }}</span>
            </div>
          </div>
          <div v-if="!directPurchaseBlocked" class="detail-info-top-price">
            <strong v-if="configurationComplete && hasVisiblePrice">¥{{ formatPrice(computedPrice) }}</strong>
            <strong v-else class="price-unavailable">{{ detailPriceStatus }}</strong>
            <el-tag v-if="isCustomProductSelection" type="warning">参考价格 · 待核价</el-tag>
          </div>
        </header>

        <div class="detail-info-scroll">
          <section v-if="directPurchaseBlocked" class="accessory-detail-notice" role="note">
            <Info :size="22" aria-hidden="true" />
            <div>
              <strong>附件产品不能在商城单独购买</strong>
              <p>此页面可查看附件资料和选配信息。</p>
            </div>
          </section>
          <div v-if="visibleOptionSections.length" class="option-panel" aria-label="商品选项">
            <section v-for="section in visibleOptionSections" :key="section.key" class="option-group" :class="{ 'is-accessory-group': section.isAccessory }">
              <div class="option-group-head">
                <h2>{{ section.label }}</h2>
                <span v-if="section.hint">{{ section.hint }}</span>
              </div>
              <div
                v-for="{ group, options, customDimension } in section.groups"
                :key="group.key"
                class="option-group-content"
                :role="customDimension ? 'group' : undefined"
                :aria-label="customDimension ? group.label : undefined"
              >
                <div v-if="group.type === 'swatch'" class="option-swatch-list">
                  <button
                    v-for="option in options"
                    :key="option.key"
                    type="button"
                    class="option-swatch"
                    :class="{ selected: selectedOptions[group.key] === option.key }"
                    :style="{ '--swatch-color': option.color || '#cbd5e1' }"
                    :aria-label="option.label"
                    :title="option.label"
                    @click="selectOption(group, option)"
                  >
                    <span></span>
                  </button>
                </div>
                <div v-else-if="group.type === 'multiple'" class="option-multiple-list">
                  <button
                    v-for="option in options"
                    :key="option.key"
                    type="button"
                    class="option-multiple"
                    :class="{ selected: selectedOptions[group.key]?.includes(option.key) }"
                    :disabled="isUnavailablePriceSelection(group, option)"
                    :aria-pressed="selectedOptions[group.key]?.includes(option.key)"
                    @click="toggleOption(group, option)"
                  >
                    <span
                      class="option-selection-box"
                      :class="{ checked: selectedOptions[group.key]?.includes(option.key) }"
                      aria-hidden="true"
                    ><Check :size="11" :stroke-width="3" /></span>
                    <span
                      v-if="option.image || option.product_id"
                      class="option-product-media"
                      :class="{ 'is-clickable': option.product_id }"
                      @click.stop="handleOptionMediaClick(group, option)"
                    >
                      <img v-if="option.image" :src="option.image" :alt="option.label" loading="lazy" />
                    </span>
                    <strong>{{ option.label }}<small v-if="option.quantityLabel"> ×{{ option.quantityLabel }}</small></strong>
                    <em v-if="option.priceUnavailable">待核价</em>
                    <em v-else-if="!directPurchaseBlocked && optionDisplayDelta(option) !== 0">{{ optionDeltaLabel(option) }}</em>
                  </button>
                </div>
                <div v-else class="option-choice-list">
                  <template v-for="option in options" :key="option.key">
                    <div v-if="lecternLengthOptionStatus(group, option) === 'unsupported'" class="lectern-length-choice">
                      <button
                        type="button"
                        class="option-choice is-lectern-length-unsupported"
                        :class="{ selected: selectedOptions[group.key] === option.key }"
                        disabled
                        :aria-pressed="selectedOptions[group.key] === option.key"
                      >
                        <span class="option-choice-label">
                          {{ option.label }}
                        </span>
                      </button>
                      <el-tooltip
                        ref="lecternLengthInfoTooltips"
                        @before-show="openLecternLengthInfo.add(option.key)"
                        @before-hide="openLecternLengthInfo.delete(option.key)"
                        :content="LECTERN_LENGTH_UNSUPPORTED"
                        :trigger="isDesktopOptions ? ['hover', 'focus'] : 'click'"
                        effect="light"
                        placement="top"
                        :show-after="0"
                        :popper-style="{ maxWidth: 'min(280px, calc(100vw - 32px))', lineHeight: '1.6' }"
                      >
                        <button type="button" class="lectern-length-info" :aria-label="`查看${option.label}不支持原因`">
                          <Info :size="16" aria-hidden="true" />
                        </button>
                      </el-tooltip>
                    </div>
                    <button
                      v-else
                      type="button"
                      class="option-choice"
                      :class="{ selected: selectedOptions[group.key] === option.key, disabled: isOptionDisabled(group, option), 'is-lectern-length-unavailable': ['unsupported', 'unknown'].includes(lecternLengthOptionStatus(group, option)) }"
                      :disabled="isOptionDisabled(group, option)"
                      :aria-disabled="isOptionDisabled(group, option)"
                      :aria-pressed="selectedOptions[group.key] === option.key"
                      @click="selectOption(group, option)"
                    >
                      <span
                        class="option-selection-box"
                        :class="{ checked: selectedOptions[group.key] === option.key }"
                        aria-hidden="true"
                      ><Check :size="11" :stroke-width="3" /></span>
                      <span
                        v-if="option.image || option.product_id"
                        class="option-product-media"
                        :class="{ 'is-clickable': option.product_id }"
                        @click.stop="handleOptionMediaClick(group, option)"
                      >
                        <img v-if="option.image" :src="option.image" :alt="option.label" loading="lazy" />
                      </span>
                      <span class="option-choice-label">{{ option.label }}<small class="lectern-length-note" v-if="lecternLengthOptionStatus(group, option) === 'unknown'">（待确认）</small><small v-if="isRecommendedLecternSizeOption(group, option)" class="recommended-size-note">（推荐尺寸）</small><small v-if="option.quantityLabel"> ×{{ option.quantityLabel }}</small><small v-if="group.key === 'commodity-style' && isLecternDisplayProduct(product) && option.model" class="screen-option-model">{{ option.model }}</small></span>
                      <span
                        v-if="group.key === 'commodity-style' && option.productTag"
                        class="option-product-attribute-tag"
                        :class="`is-${option.productTag.tone}`"
                        :style="{ color: option.productTag.textColor, backgroundColor: option.productTag.backgroundColor }"
                      >{{ option.productTag.label }}</span>
                      <em v-if="option.priceUnavailable">待核价</em>
                      <em v-else-if="!directPurchaseBlocked && optionDisplayDelta(option) !== 0">{{ optionDeltaLabel(option) }}</em>
                    </button>
                  </template>
                  <button
                    v-if="group.key === 'commodity-style' && isCustomProductSelection"
                    type="button"
                    class="option-choice custom-product-choice selected"
                    aria-pressed="true"
                    aria-label="没有对应产品，需要定制"
                  >
                    <span class="custom-product-choice-dot" aria-hidden="true"></span>
                    <span class="option-choice-label">没有对应产品，需要定制</span>
                  </button>
                </div>
                <div
                  v-if="group.key === lecternLengths.field?.key && (lecternLengthBlocked || lecternLengths.unavailable)"
                  class="lectern-length-status"
                  role="status"
                >
                  <Info :size="16" aria-hidden="true" />
                  <span>{{ lecternLengthBlocked ? lecternLengthMessage : LECTERN_LENGTH_UNAVAILABLE }}</span>
                  <el-button v-if="lecternLengths.unavailable" link type="primary" :loading="loading" @click="retryLecternLengths">重新读取长度</el-button>
                </div>
                <div
                  v-if="customDimension && isCustomDimensionSelected(group)"
                  class="custom-option-input"
                  role="group"
                  :aria-label="`输入${group.label}的定制尺寸`"
                >
                  <span class="custom-option-input-label">定制尺寸</span>
                  <div class="custom-dimension-inputs">
                    <label v-for="field in customDimensionFields" :key="field.key" class="custom-dimension-field">
                      <span>{{ field.label }}</span>
                      <el-input
                        :model-value="customDimensionValue(group.key, field.key)"
                        maxlength="12"
                        inputmode="decimal"
                        :aria-label="`${group.label}${field.label}，单位毫米`"
                        @update:model-value="value => setCustomDimensionValue(group.key, field.key, value)"
                      >
                        <template #suffix><span class="custom-dimension-unit">mm</span></template>
                      </el-input>
                      <b v-if="field.key !== 'thickness'" aria-hidden="true">×</b>
                    </label>
                  </div>
                  <small class="custom-dimension-hint">厚度默认15mm</small>
                </div>
              </div>
            </section>
          </div>

          <div v-if="!optionsReady && !visibleOptionSections.length" class="option-loading-state" role="status" aria-live="polite">
            <span class="option-loading-spinner" aria-hidden="true"></span>
            <span>正在准备可选配置...</span>
          </div>

          <div v-else-if="configurationComplete && !optionGroups.length" class="option-empty-state" role="status">
            <span>暂无可选配置</span>
          </div>

          <div v-if="optionsReady && !lecternLengths.field && lecternLengths.unavailable" class="lectern-length-status" :role="archiveDetailFailed ? 'alert' : 'status'">
            <Info :size="16" aria-hidden="true" />
            <span>{{ LECTERN_LENGTH_UNAVAILABLE }}</span>
            <el-button link type="primary" :loading="loading" @click="retryLecternLengths">重新读取长度</el-button>
          </div>

          <div v-else-if="archiveDetailFailed" class="lectern-length-status" role="alert">
            <Info :size="16" aria-hidden="true" />
            <span>产品档案暂时无法读取</span>
            <el-button link type="primary" @click="retryLecternLengths">重试</el-button>
          </div>

          <div v-if="optionalProductsLoading && visibleOptionSections.length" class="option-loading-state compact" role="status">
            <span class="option-loading-spinner" aria-hidden="true"></span>
            <span>正在读取配件和价格…</span>
          </div>
          <div v-else-if="optionalProductsFailed" class="lectern-length-status" role="alert">
            <Info :size="16" aria-hidden="true" />
            <span>配件或价格暂时无法读取</span>
            <el-button link type="primary" @click="retryOptionalProducts">重试</el-button>
          </div>
          <div v-else-if="configurationComplete && selectedOptionPriceUnavailable" class="lectern-length-status" role="status">
            <Info :size="16" aria-hidden="true" />
            <span>所选配件或必选配件组暂无可用价格</span>
          </div>

          <div v-if="!directPurchaseBlocked && !embedded && !solutionPickMode && customizationEnabled" class="option-action-row">
            <el-button plain class="btn-custom" :disabled="!configurationComplete || lecternLengthBlocked || selectedOptionPriceUnavailable" @click="openCustomizeDialog">
              <el-icon><EditPen /></el-icon>我要定制
            </el-button>
          </div>
        </div>

        <footer v-if="!directPurchaseBlocked" class="detail-info-footer">
          <div v-if="embedded && !solutionPickMode && customizationEnabled" class="custom-entry-card simple">
            <el-button plain class="btn-custom" :disabled="!configurationComplete || lecternLengthBlocked || selectedOptionPriceUnavailable" @click="openCustomizeDialog">
              <el-icon><EditPen /></el-icon>我要定制
            </el-button>
          </div>
          <div v-if="product.status === 'active'" class="price-actions">
            <el-input-number
              v-model="addQty"
              :min="PRODUCT_QUANTITY_MIN"
              :max="999999"
              :step="PRODUCT_QUANTITY_STEP"
              :precision="3"
              size="large"
              class="qty-input"
            />
            <el-button size="large" class="btn-add" :loading="adding" :disabled="!configurationComplete || lecternLengthBlocked || selectedOptionPriceUnavailable" @click="addToCart">
              <el-icon><ShoppingCart /></el-icon>{{ addButtonText }}
            </el-button>
            <el-button v-if="solutionPickMode" size="large" plain class="btn-cart" @click="goSolutionMall">继续选品</el-button>
          </div>
          <div v-else class="price-actions">
            <el-tag type="info" size="large" style="padding:10px 20px;font-size:14px">
              {{ product.status === 'draft' ? `草稿状态，暂不可${addButtonText}` : `已下架，暂不可${addButtonText}` }}
            </el-tag>
          </div>
        </footer>
      </div>
      <div v-else-if="archiveDetailFailed" class="lectern-length-status" role="alert">
        <Info :size="16" aria-hidden="true" />
        <span>产品档案暂时无法读取</span>
        <el-button link type="primary" @click="retryLecternLengths">重试</el-button>
      </div>
    </div>
    <div v-else-if="failedProductRequest" class="lectern-length-status" role="alert">
      <Info :size="16" aria-hidden="true" />
      <span>商品详情暂时无法读取</span>
      <el-button link type="primary" @click="retryProductDetail">重试</el-button>
    </div>

    </div>

    <Teleport to="body">
      <div
        v-if="imageGalleryOpen"
        class="mall-image-preview-overlay"
        role="dialog"
        aria-modal="true"
        v-backdrop-dismiss="closeImageGallery"
      >
        <section
          ref="imageGalleryDialogRef"
          class="mall-image-preview-dialog"
          tabindex="-1"
          @click.stop
          @keydown.esc.stop.prevent="closeImageGallery"
        >
          <header class="mall-image-preview-header">
            <div>
              <strong>产品图片</strong>
              <span>{{ imageGalleryTitle }}</span>
            </div>
            <button type="button" class="mall-image-preview-close" title="关闭" @click="closeImageGallery">×</button>
          </header>
          <div class="mall-image-preview-stage">
            <button
              v-if="galleryImageUrls.length > 1"
              type="button"
              class="mall-image-preview-arrow is-left"
              aria-label="上一张"
              @click="selectImageGallery(imageGalleryIndex - 1)"
            >‹</button>
            <img
              :src="galleryCurrentImg"
              :alt="`${imageGalleryTitle}图片${imageGalleryIndex + 1}`"
              class="mall-image-preview-main"
              decoding="async"
            />
            <span v-if="imageGalleryLoading" class="mall-image-preview-loading">正在加载图片...</span>
            <button
              v-if="galleryImageUrls.length > 1"
              type="button"
              class="mall-image-preview-arrow is-right"
              aria-label="下一张"
              @click="selectImageGallery(imageGalleryIndex + 1)"
            >›</button>
            <span v-if="galleryImageUrls.length > 1" class="mall-image-preview-count">{{ imageGalleryIndex + 1 }} / {{ galleryImageUrls.length }}</span>
          </div>
          <div v-if="galleryImageUrls.length > 1" class="mall-image-preview-strip">
            <button
              v-for="(url, index) in galleryImageUrls"
              :key="`${url}-${index}`"
              type="button"
              class="mall-image-preview-thumb"
              :class="{ on: imageGalleryIndex === index }"
              :title="`查看第${index + 1}张图片`"
              @click="selectImageGallery(index)"
            >
              <img :src="url" :alt="`缩略图${index + 1}`" loading="lazy" decoding="async" />
              <span>{{ index + 1 }}</span>
            </button>
          </div>
          <CardCoverActions
            v-if="showCardCoverActions && !imageGallerySource"
            :current="isCardCoverImage(galleryImageUrls[imageGalleryIndex])"
            :manual="product.card_cover_slot === cardCoverSlot(galleryImageUrls[imageGalleryIndex], product.product_archive_id)"
            :editable="canSetCardCover" :supported="product.card_cover_supported === true"
            :saving="cardCoverSaving" :selected="Boolean(product.card_cover_slot)"
            :selectable="Boolean(cardCoverSlot(galleryImageUrls[imageGalleryIndex], product.product_archive_id))"
            @set-cover="saveCardCover(galleryImageUrls[imageGalleryIndex])" @reset-cover="saveCardCover(null)"
          />
        </section>
      </div>
    </Teleport>

    <ArchiveAssetPreviewDialog
      :open="Boolean(archiveAssetPreview)"
      :asset="archiveAssetPreview"
      @close="closeArchiveAssetPreview"
    />

    <el-dialog
      v-model="customDialogVisible"
      title="我要定制"
      width="1080px"
      class="custom-dialog"
      append-to-body
      :close-on-click-modal="false"
      :before-close="beforeCloseCustomization"
    >
      <div class="custom-workspace">
        <div class="custom-map-card">
          <div class="custom-map-head">
            <div>
              <span>选择定制位置</span>
              <strong>{{ activeCustomMap?.title || product?.name || '商品' }}</strong>
            </div>
            <el-tag effect="plain" round>{{ activeCustomPoint }} 区</el-tag>
          </div>
          <div class="custom-map">
            <img :src="customizationMapImage" alt="产品可定制位置示意图" />
            <button
              v-for="point in activeMapPoints"
              :key="point.key"
              type="button"
              class="custom-hotspot"
              :class="{ active: activeCustomPoint === point.key, filled: customizationDrafts[point.key]?.note || customizationDrafts[point.key]?.image }"
              :style="{ left: point.left, top: point.top }"
              @click="selectCustomPoint(point.key)"
            >
              {{ point.key }}
            </button>
          </div>
          <div v-if="customizationMapImages.length > 1" class="custom-map-tabs">
            <button
              v-for="image in customizationMapImages"
              :key="image.id"
              type="button"
              :class="{ active: activeCustomMap?.id === image.id }"
              @click="selectCustomMap(image.id)"
            >
              <img :src="image.url" alt="定制图缩略图" />
              <span>{{ image.title }}</span>
            </button>
          </div>
        </div>

        <aside class="custom-editor">
          <div class="custom-point-title">
            <span>{{ activePointConfig.title }}</span>
            <strong>{{ activePointConfig.position }}</strong>
          </div>
          <div v-if="activePointConfig.fields?.length" class="custom-standard">
            <div v-for="field in activePointConfig.fields" :key="field.label">
              <span>{{ field.label }}</span>
              <strong>{{ field.value }}</strong>
            </div>
          </div>
          <p class="custom-note">{{ activePointConfig.note }}</p>

          <el-input
            v-model="currentCustomDraft.note"
            type="textarea"
            :rows="5"
            maxlength="600"
            show-word-limit
            placeholder="填写该位置的定制说明，例如开孔、标识、颜色、走线、尺寸要求等"
          />

          <div class="custom-upload">
            <FileDropZone accept="image/*" class="custom-image-drop" @files="onCustomImageFiles">
              <el-icon><Upload /></el-icon>
              <span>上传参考图（可拖拽或粘贴）</span>
            </FileDropZone>
            <div v-if="currentCustomDraft.image" class="custom-preview">
              <el-image
                :src="currentCustomDraft.image"
                :preview-src-list="[currentCustomDraft.image]"
                alt="定制参考图预览"
                fit="cover"
                preview-teleported
                hide-on-click-modal
                title="点击查看大图"
              />
              <button type="button" @click="removeCustomImage">移除</button>
            </div>
          </div>

          <div class="custom-list">
            <button
              v-for="point in customPoints"
              :key="point.key"
              type="button"
              :class="{ active: activeCustomPoint === point.key }"
              @click="selectCustomPoint(point.key)"
            >
              <span>{{ point.key }} 区</span>
              <strong>{{ customizationDrafts[point.key]?.note || customizationDrafts[point.key]?.image ? '已填写' : '待填写' }}</strong>
            </button>
          </div>
        </aside>
      </div>
      <template #footer>
        <el-button @click="requestCloseCustomization">先不定制</el-button>
        <el-button plain @click="clearCustomization">清空定制</el-button>
        <el-button type="primary" :loading="adding" @click="saveCustomizationToCart">
            保存定制并加入购物车
        </el-button>
      </template>
    </el-dialog>

    <QuoteCustomizationDialog
      v-model="quoteCustomizationVisible"
      :product-name="product?.name || ''"
      :value="quoteCustomization"
      :saving="adding"
      :save-text="`${quoteCustomization?.enabled ? '保存修改并' : '定制并'}${addButtonText}`"
      @save="saveQuoteCustomizationAndAdd"
      @clear="quoteCustomization = null"
    />
  </div>
</template>

<script setup>
import { isNamedCategory } from '../utils/categoryDesktop'
import { isLecternDisplayProduct } from '../utils/screenVariants'
import { productDisplayPrice } from '../utils/priceDisplay'
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { ref, reactive, computed, nextTick, onBeforeUnmount, onMounted, watch } from 'vue'
import { useMediaQuery } from '@vueuse/core'
import { boardScreenConstraint, boardSpecConstraints, applyBoardSpecConstraint } from '../utils/boardSpecConstraints'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Check, ChevronLeft, ChevronRight, Database, FileBadge, FileText, Image as ImageIcon, Info, ListTree, SquarePlay, Video } from 'lucide-vue-next'
import api, { apiFetchRaw } from '../api'
import { archiveMeasurementSnapshot as buildArchiveMeasurementSnapshot, loadProductArchiveGallery, productImagePreviewUrl, productImageDetailUrl } from '../utils/productArchiveGallery'
import { useProgressiveProductImage } from '../composables/useProgressiveProductImage'
import { isPreviewableArchiveAsset, productArchiveAssetRequestPath } from '../utils/archiveAssetRequest'
import { archiveLinkNavigation } from '../utils/archiveLinkNavigation'
import { productIntroductionVideoUrl } from '../utils/productIntroductionVideo'
import { hasProductIntroductionSwitch } from '../utils/introductionMediaVisibility'
import { isProductOrderType } from '../utils/orderType'
import { splitParameterItems } from '../utils/parameterText'
import { visibleArchiveParameterRows } from '../utils/archiveParameterRows'
import { productAttributeTag } from '../utils/productAttributeTag'
import { isLecternAccessoryProduct } from '../utils/mallAccessoryProducts'
import { lecternLengthAvailability, LECTERN_LENGTH_UNSUPPORTED, LECTERN_LENGTH_UNAVAILABLE } from '../utils/lecternLength'
import { isScreenCompatible, pruneIncompatibleScreens, selectedBracketScreenCounts } from '../utils/screenCompatibility'
import { normalizeProductQuantity, PRODUCT_QUANTITY_MIN, PRODUCT_QUANTITY_STEP } from '../utils/productQuantity'
import { confirmDiscardChanges, stableSnapshot } from '../utils/unsavedChanges'
import ArchiveAssetPreviewDialog from '../components/archive/ArchiveAssetPreviewDialog.vue'
import FileDropZone from '../components/FileDropZone.vue'
import QuoteCustomizationDialog from '../components/solution/QuoteCustomizationDialog.vue'
import CardCoverActions from '../components/CardCoverActions.vue'
import { useAuthStore } from '../stores/auth'
import { cardCoverSlot, effectiveCardCoverSlot, isClassroomBoardCommodity, publishCardCoverChange } from '../utils/productCardCovers'

const props = defineProps({
  productId: { type: [Number, String], default: null },
  embedded: { type: Boolean, default: false },
  // Read-only detail surfaces, such as a product opened from a solution row,
  // show the archive information without exposing the option/cart panel.
  viewOnly: { type: Boolean, default: false },
  solutionItemId: { type: [Number, String], default: null },
  cartItemId: { type: [Number, String], default: null },
  // The solution picker embeds this page as a third-level drawer. In that
  // context the configured product is returned to the solution draft instead
  // of being written to the standalone mall cart.
  selectionMode: { type: String, default: '' },
  deferSelectionNotice: { type: Boolean, default: false },
  productBusiness: { type: Boolean, default: false },
  initialSnapshot: { type: Object, default: null },
  initialQuantity: { type: [Number, String], default: 1 },
})
const emit = defineEmits(['close', 'select-option', 'update-option'])

const route = useRoute()
const router = useRouter()
const loading = ref(false)
const product = ref(null)
const authStore = useAuthStore()
const cardCoverSaving = ref(false)
defineExpose({ cardCoverSaving })
let detailMounted = true
let productLoadSequence = 0
let productRequestController = null
const failedProductRequest = ref(null)
const archiveDetailFailed = ref(false)
const archiveGallery = ref({ cover: '', coverPreview: '', supplemental: [], supplementalPreviews: [] })
const currentImgIndex = ref(0)
const galleryView = ref('image')
const introductionVideoRef = ref(null)
const videoError = ref(false)
const imageGalleryOpen = ref(false)
const imageGalleryIndex = ref(0)
const imageGalleryDialogRef = ref(null)
const imageGallerySource = ref(null)
const imageGalleryLoading = ref(false)
const addQty = ref(1)
const adding = ref(false)
const tab = ref('desc')
const parameterView = ref('parameters')
const parameterViews = [
  { key: 'parameters', label: '产品参数' },
  { key: 'size', label: '产品尺寸' },
  { key: 'resources', label: '产品资料' },
]
const solutionInfo = ref(null)
const customDialogVisible = ref(false)
const quoteCustomizationVisible = ref(false)
const quoteCustomization = ref(null)
const activeCustomPoint = ref('')
const activeCustomMapId = ref('')
const customizationDrafts = reactive({})
const customizationInitialSnapshot = ref('')
const effectiveProductId = computed(() => props.productId || route.params.id)
const detailPageRef = ref(null)
const overviewSection = ref(null)
const detailGalleryRef = ref(null)
const detailSideWidth = ref(0)
const detailMainStyle = computed(() => detailSideWidth.value
  ? { '--detail-info-width': `${detailSideWidth.value}px` }
  : {})
const basicsSection = ref(null)
const parametersSection = ref(null)
const parameterScrollbarRef = ref(null)
const parameterTableRef = ref(null)
const parameterScrollVisible = ref(false)
const parameterScrollbarContentWidth = ref(840)
let parameterRangeObserver = null
let parameterSizeObserver = null
const documentsSection = ref(null)
const instructionsSection = ref(null)
const certificatesSection = ref(null)
const openingArchiveAsset = ref('')
const archiveAssetPreview = ref(null)
let archiveAssetRequestSequence = 0
let cachedArchiveAsset = null
const quickNavTarget = ref(null)
const quickNavItems = [
  { key: 'basics', label: '基础资料', icon: Database },
  { key: 'parameters', label: '产品参数', icon: ListTree },
  { key: 'documents', label: '产品资料', icon: FileText },
  { key: 'instructions', label: '说明书', icon: FileText },
  { key: 'certificates', label: '相关证书', icon: FileBadge },
]

function scrollToSection(key) {
  const targets = {
    overview: overviewSection.value,
    basics: basicsSection.value,
    parameters: parametersSection.value,
    documents: documentsSection.value,
    instructions: instructionsSection.value,
    certificates: certificatesSection.value,
  }
  const target = targets[key]
  if (!target) return
  target.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

function syncParameterScroll(event) {
  const source = event?.currentTarget
  if (!source) return
  const sourceRange = Math.max(0, source.scrollWidth - source.clientWidth)
  const scrollRatio = sourceRange > 0 ? source.scrollLeft / sourceRange : 0
  const targets = [parameterScrollbarRef.value, parameterTableRef.value]
  targets.forEach((target) => {
    if (!target || target === source) return
    const targetRange = Math.max(0, target.scrollWidth - target.clientWidth)
    const nextScrollLeft = targetRange > 0 ? targetRange * scrollRatio : 0
    if (Math.abs(target.scrollLeft - nextScrollLeft) > 0.5) {
      target.scrollLeft = nextScrollLeft
    }
  })
}

function updateParameterScrollbarWidth() {
  const table = parameterTableRef.value
  if (!table) return
  parameterScrollbarContentWidth.value = Math.max(
    840,
    Math.ceil(table.scrollWidth || 0),
    Math.ceil(table.clientWidth || 0),
  )
}

function observeParameterRange() {
  parameterRangeObserver?.disconnect()
  parameterRangeObserver = null
  parameterSizeObserver?.disconnect()
  parameterSizeObserver = null
  nextTick(updateParameterScrollbarWidth)
  if (typeof ResizeObserver !== 'undefined' && parameterTableRef.value) {
    parameterSizeObserver = new ResizeObserver(updateParameterScrollbarWidth)
    parameterSizeObserver.observe(parameterTableRef.value)
  }
  const root = detailGalleryRef.value
  const target = parametersSection.value
  if (!root || !target || typeof IntersectionObserver === 'undefined') {
    parameterScrollVisible.value = Boolean(target)
    return
  }
  parameterRangeObserver = new IntersectionObserver((entries) => {
    parameterScrollVisible.value = entries.some(entry => entry.isIntersecting)
  }, {
    root,
    threshold: 0.01,
  })
  parameterRangeObserver.observe(target)
}

const statusLabel = computed(() => {
  if (!product.value) return ''
  const labels = { draft: '草稿状态', inactive: '已下架', archived: '已归档', active: '可加入购物车' }
  return labels[product.value.status] || product.value.status
})
const solutionPickMode = computed(() => Boolean(route.query.solution_id))
const solutionId = computed(() => Number(route.query.solution_id) || null)
const optionPickerMode = computed(() => props.selectionMode === 'solution')
const directPurchaseBlocked = computed(() => (
  isLecternAccessoryProduct(product.value)
  && !solutionPickMode.value
  && !optionPickerMode.value
))
const isProductBusiness = computed(() => props.productBusiness || isProductOrderType(solutionInfo.value?.opportunity_order_type))
const opportunityId = computed(() => Number(route.query.opportunity_id || solutionInfo.value?.opportunity_id) || null)
const targetRoom = computed(() => String(route.query.room || '未分组'))
const targetRoomLabel = computed(() => targetRoom.value || '未分组')
const activeStatusLabel = computed(() => solutionPickMode.value ? (isProductBusiness.value ? '可加入产品清单' : '可加入当前教室') : '可加入购物车')
const editingExistingItem = computed(() => Boolean(props.solutionItemId || props.cartItemId))
const addButtonText = computed(() => {
  if (isCustomProductSelection.value) {
    if (editingExistingItem.value) return '保存定制选购'
    if (optionPickerMode.value) return '完成定制并选择'
    return solutionPickMode.value
      ? (isProductBusiness.value ? '定制并加入产品清单' : '定制并加入当前教室')
      : '定制并加入购物车'
  }
  if (editingExistingItem.value) return '保存选配'
  if (optionPickerMode.value) return '完成选配'
  return solutionPickMode.value ? (isProductBusiness.value ? '加入产品清单' : '加入当前教室') : '加入购物车'
})
const customizationConfig = computed(() => product.value?.customization_config || null)
const customizationEnabled = computed(() => Boolean(customizationConfig.value?.enabled && customPoints.value.length))
const customizationMapImages = computed(() => {
  const config = customizationConfig.value || {}
  const rawImages = Array.isArray(config.map_images) && config.map_images.length
    ? config.map_images
    : (config.map_image ? [{ id: 'map_1', url: config.map_image, title: '定制图 1' }] : [])
  return rawImages
    .map((image, index) => ({
      id: String(image.id || `map_${index + 1}`).trim(),
      url: String(image.url || '').trim(),
      title: String(image.title || `定制图 ${index + 1}`).trim(),
    }))
    .filter(image => image.id && image.url)
})
const activeCustomMap = computed(() => {
  return customizationMapImages.value.find(image => image.id === activeCustomMapId.value) || customizationMapImages.value[0] || null
})
const customizationMapImage = computed(() => activeCustomMap.value?.url || customizationConfig.value?.map_image || '')
const customPoints = computed(() => {
  const points = Array.isArray(customizationConfig.value?.points) ? customizationConfig.value.points : []
  const defaultMapId = customizationMapImages.value[0]?.id || 'map_1'
  const mapImageIds = new Set(customizationMapImages.value.map(image => image.id))
  return points.map((point, index) => {
    const key = String(point.key || String.fromCharCode(65 + index)).trim().toUpperCase()
    const imageId = mapImageIds.has(point.image_id) ? point.image_id : defaultMapId
    const fixedFields = [
      { label: '标准尺寸', value: point.size },
      { label: '推荐工艺', value: point.craft },
      { label: '图纸编号', value: point.code },
    ]
    const extraFields = Array.isArray(point.extra_fields)
      ? point.extra_fields.map(field => ({ label: field.label || field.name, value: field.value ?? field.content }))
      : []
    const fields = [...fixedFields, ...extraFields]
      .map(field => ({
        label: String(field.label || '').trim(),
        value: String(field.value || '').trim(),
      }))
      .filter(field => field.label && field.value)
    return {
      key,
      image_id: imageId,
      map_image: customizationMapImages.value.find(image => image.id === imageId)?.url || customizationMapImages.value[0]?.url || '',
      map_title: customizationMapImages.value.find(image => image.id === imageId)?.title || '定制图',
      left: point.left || `${Math.min(86, 18 + index * 12)}%`,
      top: point.top || `${Math.min(82, 24 + index * 8)}%`,
      title: point.title || `${point.key || index + 1} 区定制`,
      position: point.position || '定制位置',
      size: point.size || '',
      craft: point.craft || '',
      code: point.code || '',
      fields,
      extra_fields: extraFields
        .map(field => ({
          label: String(field.label || '').trim(),
          value: String(field.value || '').trim(),
        }))
        .filter(field => field.label && field.value),
      note: point.note || '',
    }
  })
})
const activeMapPoints = computed(() => {
  const imageId = activeCustomMap.value?.id
  if (!imageId) return customPoints.value
  return customPoints.value.filter(point => point.image_id === imageId)
})
const activePointConfig = computed(() => customPoints.value.find(point => point.key === activeCustomPoint.value) || customPoints.value[0] || {})
const currentCustomDraft = computed(() => getCustomizationDraft(activeCustomPoint.value))
const customizationItems = computed(() => customPoints
  .value
  .map(point => ({
    ...point,
    note: customizationDrafts[point.key]?.note?.trim() || '',
    image: customizationDrafts[point.key]?.image || '',
  }))
  .filter(item => item.note || item.image))
const contextPathItems = computed(() => [
  { label: '客户', value: solutionInfo.value?.customer_name || '--' },
  { label: '商机', value: solutionInfo.value?.opportunity_name || '--' },
  { label: '方案', value: solutionInfo.value?.name || '--' },
  ...(isProductBusiness.value ? [] : [{ label: '教室', value: targetRoomLabel.value }]),
])
// The product archive owns optional-product groups. Keep the mall-side
// enrichment map separate from the archive response so option groups remain
// usable even when an option product has not yet been synced locally.
const optionalProductsById = ref({})
const accessoryParameterDetails = ref({})
let accessoryParameterLoadSequence = 0
const optionsReady = ref(false)
const basicOptionsReady = ref(false)
const optionalProductsLoading = ref(false)
const optionalProductsFailed = ref(false)
const configurationComplete = computed(() => (
  optionsReady.value && !archiveDetailFailed.value && !optionalProductsFailed.value
))
const selectedOptions = reactive({})
const isDesktopOptions = useMediaQuery('(min-width: 768px)')
const customOptionInputs = reactive({})
const customDimensionInputs = reactive({})
const commodityProductOrder = ref([])
const customDimensionFields = Object.freeze([
  { key: 'length', label: '长' },
  { key: 'height', label: '高' },
  { key: 'thickness', label: '厚' },
])
const linkedPlatformOptionLabels = new Set(['基础平台', '设备接入授权'])

function normalizedOptionLabel(value) {
  return String(value || '').replace(/\s+/g, '').trim()
}

function linkedPlatformOptionKeys(group) {
  const matches = (group?.options || []).filter(option => (
    linkedPlatformOptionLabels.has(normalizedOptionLabel(option?.label))
  ))
  return matches.length === linkedPlatformOptionLabels.size
    ? matches.map(option => option.key)
    : []
}

function normalizeLinkedOptionGroup(group) {
  const linkedKeys = linkedPlatformOptionKeys(group)
  if (!linkedKeys.length) return group
  const linkedPriceUnavailable = group.options.some(option => linkedKeys.includes(option.key) && option.priceUnavailable)
  return {
    ...group,
    type: 'multiple',
    options: linkedPriceUnavailable
      ? group.options.map(option => linkedKeys.includes(option.key) ? { ...option, priceUnavailable: true } : option)
      : group.options,
  }
}

function normalizeOptionGroups(raw) {
  const groups = Array.isArray(raw) ? raw : Array.isArray(raw?.groups) ? raw.groups : []
  return groups.map((group, index) => {
    const key = String(group?.key || group?.code || `group_${index + 1}`).trim()
    const type = group?.type === 'color' || group?.kind === 'swatch' ? 'swatch' : group?.multiple ? 'multiple' : group?.type
    const options = Array.isArray(group?.options || group?.values) ? (group.options || group.values) : []
    return {
      key,
      label: String(group?.label || group?.name || `选择${index + 1}`).trim(),
      hint: String(group?.hint || '').trim(),
      required: group?.required === true,
      dependsOn: String(group?.dependsOn || group?.depends_on || group?.parentKey || '').trim(),
      type: type === 'multiple' ? 'multiple' : type === 'swatch' ? 'swatch' : 'choice',
      options: options.map((option, optionIndex) => ({
        key: String(option?.key || option?.code || `option_${optionIndex + 1}`).trim(),
        label: String(option?.label || option?.name || option?.value || `选项${optionIndex + 1}`).trim(),
        color: String(option?.color || '').trim(),
        image: String(option?.image || option?.image_url || '').trim(),
        product_id: Number(option?.product_id || option?.productId || 0) || null,
        model: String(option?.model || '').trim(),
        delta: Number(option?.delta ?? option?.price_delta ?? option?.extra_price ?? 0) || 0,
        disabled: option?.disabled === true,
        selected: Boolean(option?.selected || option?.default),
      })).filter(option => option.key && option.label),
    }
  }).filter(group => group.key && group.label && group.options.length)
}

function attributeOptionDelta(value) {
  const text = String(value || '')
  let delta = 0
  if (text.includes('高配') || text.includes('增强')) delta += 2000
  if (text.includes('旗舰')) delta += 5000
  if (text.includes('短焦')) delta += 1500
  if (text.includes('5000流明') || text.includes('6000流明')) delta += text.includes('6000') ? 3000 : 1500
  if (text.includes('2×300W') || text.includes('2x300W')) delta += 800
  if (text.includes('4路')) delta += 1000
  if (text.includes('98英寸')) delta += 3000
  if (text.includes('中学')) delta += 30
  if (text.includes('红外感应')) delta += 500
  return delta
}

function productAttributeOptionGroups() {
  const attributes = Array.isArray(product.value?.attributes) ? product.value.attributes : []
  const grouped = new Map()
  attributes.forEach(attribute => {
    const label = String(attribute?.attr_group || attribute?.attr_key || '默认').trim()
    const value = String(attribute?.attr_value || '').trim()
    if (!label || !value) return
    if (!grouped.has(label)) grouped.set(label, [])
    const options = grouped.get(label)
    if (!options.some(option => option.label === value)) {
      options.push({
        key: `attribute-${label}-${value}`,
        label: value,
        delta: attributeOptionDelta(value),
        selected: false,
      })
    }
  })
  return [...grouped.entries()]
    .filter(([, options]) => options.length > 1)
    .map(([label, options]) => ({
      key: `attribute-${label}`,
      label,
      required: true,
      options,
    }))
}

const orderedCommodityProducts = computed(() => {
  const rows = Array.isArray(product.value?.commodity_products)
    ? product.value.commodity_products.filter(item => item?.id)
    : []
  const ranks = new Map(commodityProductOrder.value.map((id, index) => [Number(id), index]))
  return [...rows].sort((left, right) => (
    (ranks.get(Number(left.id)) ?? Number.MAX_SAFE_INTEGER)
    - (ranks.get(Number(right.id)) ?? Number.MAX_SAFE_INTEGER)
  ))
})

function rememberCommodityProductOrder(loadedProduct, preserveOrder) {
  const productIds = (Array.isArray(loadedProduct?.commodity_products) ? loadedProduct.commodity_products : [])
    .map(item => Number(item?.id))
    .filter(Boolean)
  if (!preserveOrder || !commodityProductOrder.value.length) {
    commodityProductOrder.value = productIds
    return
  }
  const available = new Set(productIds)
  const retained = commodityProductOrder.value.filter(id => available.has(Number(id)))
  const retainedSet = new Set(retained.map(Number))
  commodityProductOrder.value = [...retained, ...productIds.filter(id => !retainedSet.has(id))]
}

const commodityStyleGroup = computed(() => {
  const rows = orderedCommodityProducts.value
  if (!rows.length) return null
  return {
    key: 'commodity-style',
    label: '产品',
    required: true,
    options: rows.map((item, index) => {
      const commodity = item.commodity || item.commodity_info || {}
      const snapshotAttribute = item.product_attribute
        ?? item.productAttribute
        ?? commodity.productAttribute
        ?? commodity.product_attribute
      const currentArchiveAttribute = Number(item.id) === Number(product.value?.id)
        ? (archiveProduct.value?.productAttribute ?? archiveProduct.value?.product_attribute)
        : null
      const productTag = productAttributeTag(currentArchiveAttribute ?? snapshotAttribute)
      return {
        key: `commodity-product-${item.id}`,
        // 商品产品选项展示产品简称；产品全称仍由下方基础资料区域展示。
        label: String(item.name || item.full_name || `产品${index + 1}`).trim(),
        model: String(item.model || '').trim(),
        image: String(item.image_url || item.image_urls?.[0] || '').trim(),
        product_id: Number(item.id) || null,
        commodity_values: item.commodity_values || item.commodityValues || item.commodity?.commodityValues || {},
        selected: Number(item.id) === Number(product.value?.id),
        productTag,
        delta: 0,
      }
    }),
  }
})

const currentProductAttributeTag = computed(() => {
  const commodity = product.value?.commodity || product.value?.commodity_info || {}
  return productAttributeTag(
    archiveProduct.value?.productAttribute
      ?? archiveProduct.value?.product_attribute
      ?? product.value?.product_attribute
      ?? product.value?.productAttribute
      ?? commodity.productAttribute
      ?? commodity.product_attribute,
  )
})

const commodityVariantRows = computed(() => {
  return orderedCommodityProducts.value.map(item => ({
    productId: Number(item.id),
    values: item.commodity_values || item.commodityValues || item.commodity?.commodityValues || {},
  }))
})

const commodityFieldRows = computed(() => (
  Array.isArray(archiveProduct.value?.commodityFields)
    ? archiveProduct.value.commodityFields.filter(field => field && field.enabled !== false)
    : []
))

function commodityInfoValue(keys) {
  const info = product.value?.commodity || product.value?.commodity_info || {}
  for (const key of keys) {
    const value = String(info?.[key] || '').trim()
    if (value) return value
  }
  return ''
}

const representativeCommodityProduct = computed(() => {
  const rows = orderedCommodityProducts.value
  const representative = rows.find(item => {
    const commodity = item?.commodity || item?.commodity_info || {}
    if (commodity.isRepresentative === true || commodity.is_representative === true) return true
    const representativeArchiveId = Number(
      commodity.representativeProductId
        ?? commodity.representative_product_id
        ?? commodity.representativeProduct?.id,
    )
    return representativeArchiveId > 0 && representativeArchiveId === Number(item?.product_archive_id)
  })
  return representative || rows[0] || product.value || {}
})

const isLecternCommodity = computed(() => {
  const categoryNames = [
    archiveProduct.value?.category,
    product.value?.category_name,
    ...(Array.isArray(product.value?.category_path) ? product.value.category_path : []),
  ]
  return categoryNames.some(name => normalizedOptionLabel(name) === '讲台系列产品')
})

const lecternLengthInfoTooltips = ref([])
const openLecternLengthInfo = new Set()
function closeLecternLengthInfoOnEscape(event) {
  if (event.key !== 'Escape' || !openLecternLengthInfo.size) return
  event.stopPropagation()
  lecternLengthInfoTooltips.value.forEach(tooltip => tooltip.hide())
  openLecternLengthInfo.clear()
}

const lecternLengths = computed(() => lecternLengthAvailability(
  isLecternCommodity.value && Boolean(product.value?.product_archive_id || product.value?.commodity?.id || product.value?.commodity_info?.id),
  archiveGallery.value.archiveProduct,
  orderedCommodityProducts.value,
))
const lecternLengthBlocked = computed(() => {
  if (!isLecternCommodity.value) return false
  const { field, options, unavailable } = lecternLengths.value
  if (!field) return unavailable
  return !options.some(option => option.key === selectedOptions[field.key] && option.status === 'supported')
})
const lecternLengthMessage = computed(() => {
  const { field, options, unavailable } = lecternLengths.value
  const selected = options.find(option => option.key === selectedOptions[field?.key])
  if (!field || selected?.status === 'unknown' || (!selected && unavailable)) return LECTERN_LENGTH_UNAVAILABLE
  if (selected?.status === 'unsupported') return `原选长度 ${selected.label} 暂不支持，请重新选择。`
  if (selectedOptions[field.key]) return '原选长度已不再提供，请重新选择。'
  if (!options.some(option => option.status === 'supported')) return '当前商品暂无可选长度。'
  return '请选择支持的讲台长度。'
})
function lecternLengthOptionStatus(group, option) {
  if (group?.key !== lecternLengths.value.field?.key) return ''
  return lecternLengths.value.options.find(item => item.key === option?.key)?.status || 'unknown'
}
async function retryLecternLengths() {
  await loadProduct(product.value?.id, { preserveSelections: true })
}

function representativeCommodityValue(groupKey) {
  const representative = representativeCommodityProduct.value || {}
  const commodity = representative.commodity || representative.commodity_info || {}
  const values = representative.commodity_values
    || representative.commodityValues
    || commodity.commodityValues
    || commodity.commodity_values
    || {}
  const value = String(values?.[groupKey] || '').trim()
  if (value) return value

  const archiveCommodity = archiveProduct.value?.commodity || {}
  const representativeArchiveId = Number(
    archiveCommodity.representativeProductId
      ?? archiveCommodity.representative_product_id,
  )
  if (representativeArchiveId !== Number(archiveProduct.value?.id)) return ''
  const field = commodityFieldRows.value.find(item => String(item?.key || '') === String(groupKey || ''))
  return String(field?.valueOptionKey || '').trim()
}

function isRecommendedLecternSizeOption(group, option) {
  if (!isLecternCommodity.value || normalizedOptionLabel(group?.label) !== '长度') return false
  // A recommendation only has meaning when the commodity offers a choice
  // between multiple concrete products.  Single-product commodities should
  // keep the option list unannotated.
  if (orderedCommodityProducts.value.length < 2) return false
  const recommendedValue = representativeCommodityValue(group?.key)
  return Boolean(recommendedValue) && recommendedValue === String(option?.key || '')
}

const fallbackCommodityProduct = computed(() => representativeCommodityProduct.value)

const selectedCommodityCandidates = computed(() => {
  const fields = commodityFieldRows.value
  if (!fields.length) return []
  return commodityVariantRows.value.filter(row => fields.every(field => {
    const selected = selectedOptions[String(field.key || '')]
    return selected && String(row.values?.[field.key] || '') === String(selected)
  }))
})

function isCustomDimensionOption(group, option) {
  const groupLabel = normalizedOptionLabel(group?.label)
  const optionLabel = normalizedOptionLabel(option?.label)
  return groupLabel.includes('尺寸') && optionLabel === '定制尺寸'
}

function selectedOptionForGroup(group) {
  return (group?.options || []).find(option => option.key === selectedOptions[group.key]) || null
}

function isCustomDimensionSelected(group) {
  return isCustomDimensionOption(group, selectedOptionForGroup(group))
}

function parseCustomDimension(value) {
  if (value && typeof value === 'object') {
    return {
      length: String(value.length || '').slice(0, 12),
      height: String(value.height || value.width || '').slice(0, 12),
      thickness: String(value.thickness || '15').slice(0, 12),
    }
  }
  const numericParts = String(value || '').match(/\d+(?:\.\d+)?/g) || []
  return {
    length: String(numericParts[0] || '').slice(0, 12),
    height: String(numericParts[1] || '').slice(0, 12),
    thickness: String(numericParts[2] || '15').slice(0, 12),
  }
}

function ensureCustomDimension(key, value = '') {
  if (!customDimensionInputs[key]) customDimensionInputs[key] = parseCustomDimension(value)
  return customDimensionInputs[key]
}

function customDimensionValue(key, field) {
  return customDimensionInputs[key]?.[field] ?? (field === 'thickness' ? '15' : '')
}

function formattedCustomDimension(key) {
  const dimension = customDimensionInputs[key]
  if (!dimension) return String(customOptionInputs[key] || '').trim()
  const length = String(dimension.length || '').trim()
  const height = String(dimension.height || '').trim()
  const thickness = String(dimension.thickness || '').trim()
  if (!length || !height || !thickness) return ''
  return `${length} × ${height} × ${thickness} mm`
}

function setCustomDimensionValue(key, field, value) {
  const dimension = ensureCustomDimension(key)
  dimension[field] = String(value || '').replace(/[^\d.]/g, '').slice(0, 12)
  const formatted = formattedCustomDimension(key)
  if (formatted) customOptionInputs[key] = formatted
  else delete customOptionInputs[key]
}

function isCustomDimensionComplete(group) {
  if (!isCustomDimensionSelected(group)) return true
  const dimension = customDimensionInputs[group.key]
  return Boolean(
    String(dimension?.length || '').trim()
    && String(dimension?.height || '').trim()
    && String(dimension?.thickness || '').trim(),
  )
}

const hasCustomDimensionSelection = computed(() => optionGroups.value.some(group => (
  isCustomDimensionSelected(group) && isCustomDimensionComplete(group)
)))

const hasCompleteCommoditySelection = computed(() => (
  commodityFieldRows.value.length > 0
  && commodityFieldRows.value.every(field => {
    const group = optionGroups.value.find(item => String(item.key || '') === String(field.key || ''))
    return Boolean(group && selectedOptionForGroup(group))
  })
))

const isCustomProductSelection = computed(() => (
  !lecternLengthBlocked.value
  && hasCompleteCommoditySelection.value
  && (hasCustomDimensionSelection.value || selectedCommodityCandidates.value.length === 0)
))

const customCommodityName = computed(() => (
  commodityInfoValue(['shortName', 'name'])
  || product.value?.name
  || product.value?.short_name
  || '商品'
))

function customProductName() {
  const name = String(customCommodityName.value || '商品').replace(/[（(]定制[）)]$/, '').trim()
  return `${name}（定制）`
}

const customSelectionProduct = computed(() => {
  const source = fallbackCommodityProduct.value || {}
  const current = product.value || {}
  const name = customProductName()
  const categoryPath = Array.isArray(current.category_path)
    ? [...current.category_path]
    : Array.isArray(source.category_path)
      ? [...source.category_path]
      : []
  return {
    ...source,
    id: null,
    product_archive_id: null,
    name,
    short_name: name,
    full_name: name,
    model: '定制',
    brand: '迈杰',
    sku: '',
    kingdee_code: '',
    category_id: current.category_id || source.category_id || null,
    category_name: current.category_name || source.category_name || categoryPath.at(-1) || '',
    category_path: categoryPath,
    primary_category_name: current.primary_category_name || source.primary_category_name || categoryPath[0] || '',
    image_url: '',
    image_urls: [],
    media: [],
  }
})

const displayProduct = computed(() => (
  isCustomProductSelection.value ? customSelectionProduct.value : (product.value || {})
))

function isCommodityVariantGroup(group) {
  return group?.key === 'commodity-style'
    || commodityFieldRows.value.some(field => String(field.key || '') === String(group?.key || ''))
}

function commodityOptionMatches(row, group, option) {
  if (group?.key === 'commodity-style') return Number(row.productId) === Number(option?.product_id)
  return String(row.values?.[group?.key] || '') === String(option?.key || '')
}

function commodityOptionAvailable(group, option) {
  const rows = commodityVariantRows.value
  if (!rows.length || !isCommodityVariantGroup(group)) return true
  // Older mall snapshots may predate attribute mappings. Keep the options
  // usable until the next product-archive sync supplies the mappings.
  if (!rows.some(row => Object.keys(row.values || {}).length)) return true
  const fieldKeys = commodityFieldRows.value.map(field => String(field.key || '')).filter(Boolean)
  return rows.some(row => {
    for (const fieldKey of fieldKeys) {
      if (fieldKey === group.key) continue
      const selected = selectedOptions[fieldKey]
      if (selected && String(row.values?.[fieldKey] || '') !== String(selected)) return false
    }
    // Selecting a field is allowed to move to another style. Selecting the
    // style itself, however, must respect the values already chosen below it.
    if (group.key === 'commodity-style') {
      return commodityOptionMatches(row, group, option)
    }
    return commodityOptionMatches(row, group, option)
  })
}

function commodityCandidatesForSelection(group, option) {
  const rows = commodityVariantRows.value
  if (!rows.length || !isCommodityVariantGroup(group)) return []
  const fieldKeys = commodityFieldRows.value.map(field => String(field.key || '')).filter(Boolean)
  return rows.filter(row => {
    if (!commodityOptionMatches(row, group, option)) return false
    for (const fieldKey of fieldKeys) {
      if (fieldKey === group.key) continue
      const selected = selectedOptions[fieldKey]
      if (selected && String(row.values?.[fieldKey] || '') !== String(selected)) return false
    }
    return true
  })
}

function archiveCommodityOptionGroups() {
  const fields = Array.isArray(archiveProduct.value?.commodityFields)
    ? archiveProduct.value.commodityFields
    : []
  return fields
    .filter(field => field && field.enabled !== false)
    .map((field, index) => ({
      key: String(field.key || `commodity-${index + 1}`).trim(),
      label: String(field.label || field.name || `选择${index + 1}`).trim(),
      required: field.required === true,
      options: (Array.isArray(field.options) ? field.options : [])
        .filter(option => option && option.enabled !== false)
        .map((option, optionIndex) => ({
          key: String(option.key || option.id || `option-${optionIndex + 1}`).trim(),
          label: String(option.label || option.value || '').trim(),
          delta: Number(option.delta || option.price_delta || 0) || 0,
          commodity_values: { [String(field.key || '')]: String(option.key || '') },
          selected: String(option.key || '') === String(field.valueOptionKey || ''),
        }))
        .filter(option => option.key && option.label),
    }))
    .filter(group => group.key && group.label && group.options.length)
}

function optionalSelectionType(value) {
  const normalized = String(value || '').trim().toLowerCase()
  return [
    'multiple',
    'multi',
    'multiple_select',
    'multiple-select',
    '多选',
  ].includes(normalized) ? 'multiple' : 'choice'
}

function optionalProductId(option) {
  const value = option?.productId ?? option?.product_id ?? option?.id
  const id = Number(value)
  return Number.isInteger(id) && id > 0 ? id : null
}

function optionalProductPriceCandidates(option, mallProduct) {
  const priceInfo = option?.priceInfo && typeof option.priceInfo === 'object' ? option.priceInfo : {}
  const mallPriceInfo = mallProduct?.priceInfo && typeof mallProduct.priceInfo === 'object' ? mallProduct.priceInfo : {}
  return [
    mallProduct?.guide_price,
    mallProduct?.guidePrice,
    mallProduct?.a1_price,
    mallProduct?.a1Price,
    mallProduct?.dealer_price,
    mallProduct?.dealerPrice,
    mallProduct?.cost_price,
    mallProduct?.costPrice,
    option?.guidePrice,
    option?.guide_price,
    option?.a1Price,
    option?.a1_price,
    option?.dealerPrice,
    option?.dealer_price,
    option?.price,
    mallPriceInfo.marketAuto,
    mallPriceInfo.a1Approved,
    mallPriceInfo.a1Auto,
    priceInfo.marketAuto,
    priceInfo.a1Approved,
    priceInfo.a1Auto,
  ]
}

function optionalProductPrice(option, mallProduct) {
  const candidates = optionalProductPriceCandidates(option, mallProduct)
  // A zero guide price is an empty sync value for an option product. Keep
  // looking for the corresponding A1/approved price before falling back to
  // zero, otherwise every option card can incorrectly display ¥0.00.
  const value = candidates.find(item => isOptionPriceValue(item) && Number(item) > 0)
    ?? candidates.find(isOptionPriceValue)
  return Number(value || 0) || 0
}

function isOptionPriceValue(value) {
  return (typeof value === 'number' || typeof value === 'string' && value.trim() !== '')
    && Number.isFinite(Number(value)) && Number(value) >= 0
}

function hasExplicitOptionPrice(option, mallProduct) {
  // A zero synchronized guide price means the archive price is still missing.
  // Only a returned archive price can establish that the accessory is free.
  if (hasPositiveProductPrice(mallProduct) || optionalProductPrice(option, null) > 0) return true
  return optionalProductPriceCandidates(option, { priceInfo: mallProduct?.priceInfo }).some(isOptionPriceValue)
}

function optionalProductDisplayPrice(option, mallProduct, fallback) {
  const value = mallProduct?.display_price
  if (value === null || value === undefined || value === '') return fallback
  const price = Number(value)
  return Number.isFinite(price) && price >= 0 ? price : fallback
}

function hasPositiveProductPrice(product) {
  if (!product || typeof product !== 'object') return false
  return optionalProductPrice({}, product) > 0
}

function optionalProductQuantity(option) {
  const value = Number(option?.quantity)
  return Number.isFinite(value) && value > 0 ? value : 1
}

function productTierPrice(value, fallback = 0) {
  if (value === null || value === undefined || String(value).trim() === '') return fallback
  const price = Number(value)
  return Number.isFinite(price) && price >= 0 ? price : fallback
}

function formatOptionQuantity(value) {
  const quantity = Number(value)
  if (!Number.isFinite(quantity) || quantity <= 0 || quantity === 1) return ''
  return Number.isInteger(quantity) ? String(quantity) : String(quantity).replace(/\.0+$/, '')
}

function archiveOptionalOptionGroups() {
  const sourceGroups = Array.isArray(archiveProduct.value?.optionalGroups)
    ? archiveProduct.value.optionalGroups
    : []
  return sourceGroups
    .map((group, groupIndex) => {
      const groupId = group?.id || groupIndex + 1
      const key = `archive-optional-group-${groupId}`
      const options = (Array.isArray(group?.items) ? group.items : [])
        .map((item, optionIndex) => {
          const productId = optionalProductId(item)
          if (!productId) return null
          const mallProduct = optionalProductsById.value[productId] || {}
          const quantity = optionalProductQuantity(item)
          const price = optionalProductPrice(item, mallProduct)
          const displayPrice = optionalProductDisplayPrice(item, mallProduct, price)
          const image = String(
            mallProduct.image_url
              || mallProduct.image_urls?.[0]
              || item.imageThumb
              || item.image_thumb
              || '',
          ).trim()
          return {
            key: `${key}-product-${productId}-${optionIndex}`,
            product_id: productId,
            archive_product_id: productId,
            screenRole: item.screenRole,
            screenCount: item.screenCount,
            mall_product_id: Number(mallProduct.id) || null,
            label: String(
              mallProduct.name
                || mallProduct.full_name
                || item.shortName
                || item.short_name
                || item.name
                || item.label
                || `产品${optionIndex + 1}`,
            ).trim(),
            model: String(mallProduct.model || item.model || '').trim(),
            brand: String(mallProduct.brand || item.brand || '').trim(),
            unit: String(mallProduct.unit || item.unit || '件').trim(),
            image,
            quantity,
            quantityLabel: formatOptionQuantity(quantity),
            unit_price: price,
            display_price: displayPrice,
            solution_price_override: mallProduct.solution_price_override
              ? { ...mallProduct.solution_price_override }
              : null,
            priceUnavailable: mallProduct.priceUnverified === true && !hasExplicitOptionPrice(item, mallProduct),
            a1_price: productTierPrice(mallProduct.a1_price ?? mallProduct.cost_price ?? item.a1_price, price),
            a0_price: mallProduct.a0_price,
            bom_price: mallProduct.bom_price,
            salesperson_price: productTierPrice(
                mallProduct.salesperson_price
                ?? item.salesperson_price
                ?? item.priceInfo?.salespersonAuto
                ?? mallProduct.a1_price
                ?? item.a1_price,
              price,
            ),
            dealer_price: productTierPrice(mallProduct.dealer_price ?? mallProduct.guide_price ?? item.dealer_price, price),
            delta: price * quantity,
            display_delta: displayPrice * quantity,
            selected: Boolean(group?.required) && optionIndex === 0,
          }
        })
        .filter(option => option && option.label)
      return {
        key,
        label: String(group?.name || group?.label || `选配组${groupIndex + 1}`).trim(),
        type: optionalSelectionType(group?.selectionType || group?.selection_type || group?.type),
        required: Boolean(group?.required),
        isAccessory: true,
        options,
      }
    })
    .filter(group => group.label && group.options.length)
}

const optionGroups = computed(() => {
  const raw = product.value?.option_groups || product.value?.variant_options || product.value?.sku_options
  const groups = [
    ...archiveCommodityOptionGroups(),
    // Commodity attributes are the primary choice.  The product/style row is
    // deliberately rendered after them so the user first narrows the
    // attribute values, then chooses the matching product.
    ...(commodityStyleGroup.value ? [commodityStyleGroup.value] : []),
    ...productAttributeOptionGroups(),
    ...normalizeOptionGroups(raw),
    ...archiveOptionalOptionGroups(),
  ].map(normalizeLinkedOptionGroup)
  const seen = new Set()
  return groups.filter(group => {
    if (!group.key || seen.has(group.key)) return false
    seen.add(group.key)
    return true
  })
})

const boardQuantityRules = [
  {
    commodity: '大屏配套板',
    style: '结构',
    quantity: '板面数量',
    counts: { '左右款': '1块', '左中右款': '2块', '左中右推拉款': '3块', '左右推拉款': '2块' },
  },
  {
    commodity: '壁挂式书写板',
    style: '类型',
    quantity: '板块数量',
    counts: { '投影左右组合款': '2块', 'LED左右组合款': '2块', '投影左中右组合款': '4块', 'LED左中右组合款': '4块' },
  },
]

const boardQuantityConstraint = computed(() => {
  const commodity = archiveProduct.value?.commodity || product.value?.commodity || product.value?.commodity_info || {}
  const names = [commodity.shortName, commodity.name].map(normalizedOptionLabel)
  const rule = boardQuantityRules.find(item => names.includes(item.commodity))
  if (!rule) return null
  const styleGroup = optionGroups.value.find(group => normalizedOptionLabel(group.label) === rule.style)
  const quantityGroup = optionGroups.value.find(group => normalizedOptionLabel(group.label) === rule.quantity)
  const style = styleGroup && selectedOptionForGroup(styleGroup)
  const count = rule.counts[normalizedOptionLabel(style?.label)]
  if (!quantityGroup || !count) return null
  return {
    groupKey: quantityGroup.key,
    options: quantityGroup.options.filter(option => normalizedOptionLabel(option.label) === count),
  }
})

function applyBoardQuantityConstraint() {
  applyBoardSpecConstraint(currentBoardScreenConstraint.value, selectedOptions)
  currentBoardSpecConstraints.value.forEach(constraint => applyBoardSpecConstraint(constraint, selectedOptions))
  const constraint = boardQuantityConstraint.value
  if (!constraint) return
  selectedOptions[constraint.groupKey] = constraint.options[0]?.key || ''
}

const currentBoardScreenConstraint = computed(() => isDesktopOptions.value
  ? boardScreenConstraint(
    archiveProduct.value?.commodity || product.value?.commodity || product.value?.commodity_info,
    optionGroups.value,
  )
  : null)

const currentBoardSpecConstraints = computed(() => isDesktopOptions.value
  ? boardSpecConstraints(
    archiveProduct.value?.commodity || product.value?.commodity || product.value?.commodity_info,
    optionGroups.value,
    selectedOptions,
  )
  : [])

function reconcileBoardProductSelection() {
  if (!currentBoardSpecConstraints.value.length) return null
  const candidates = selectedCommodityCandidates.value
  const selected = candidates.find(row => `commodity-product-${row.productId}` === selectedOptions['commodity-style'])
  const next = selected || candidates[0]
  selectedOptions['commodity-style'] = next ? `commodity-product-${next.productId}` : ''
  return next?.productId || null
}

function visibleOptionOptions(group) {
  if (group?.key === 'commodity-style' && lecternLengthBlocked.value) return []
  if (group?.key === currentBoardScreenConstraint.value?.groupKey) return currentBoardScreenConstraint.value.options
  const specConstraint = currentBoardSpecConstraints.value.find(constraint => constraint.groupKey === group?.key)
  if (specConstraint) return specConstraint.options
  if (group?.key === boardQuantityConstraint.value?.groupKey) return boardQuantityConstraint.value.options
  if (group?.key !== 'commodity-style') {
    const counts = selectedBracketScreenCounts(optionGroups.value, selectedOptions)
    return (group?.options || []).filter(option => isScreenCompatible(option, counts))
  }
  // Non-matching styles are removed from the list instead of being rendered
  // as disabled cards.  This keeps the style picker readable when an
  // attribute value changes.
  return (group.options || []).filter(option => commodityOptionAvailable(group, option))
}

// Split the presentation only: both sections share the original group keys,
// selection handlers, pricing and saved snapshots.
const optionSections = computed(() => {
  const sections = []
  const customGroups = []
  for (const group of optionGroups.value) {
    const options = visibleOptionOptions(group)
    const regularOptions = options.filter(option => !isCustomDimensionOption(group, option))
    const customOptions = options.filter(option => isCustomDimensionOption(group, option))
    if (!customOptions.length || regularOptions.length) {
      sections.push({
        key: `regular:${group.key}`,
        label: group.label,
        hint: group.hint,
        isAccessory: group.isAccessory,
        groups: [{ group, options: regularOptions, customDimension: false }],
      })
    }
    if (customOptions.length) {
      customGroups.push({ group, options: customOptions, customDimension: true })
    }
  }
  if (customGroups.length) {
    sections.push({ key: 'custom-dimensions', label: '定制', groups: customGroups })
  }
  return sections
})

const visibleOptionSections = computed(() => {
  if (configurationComplete.value) return optionSections.value
  if (basicOptionsReady.value && isDesktopOptions.value) {
    return optionSections.value.filter(section => !section.isAccessory)
  }
  return []
})

function initializeSelectedOptions({ preserve = false, archiveOptionsOnly = false } = {}) {
  const previousSelections = preserve ? { ...selectedOptions } : {}
  const previousCustomInputs = preserve ? { ...customOptionInputs } : {}
  const previousCustomDimensions = preserve
    ? Object.fromEntries(Object.entries(customDimensionInputs).map(([key, value]) => [key, { ...value }]))
    : {}
  if (!archiveOptionsOnly) {
    Object.keys(selectedOptions).forEach(key => delete selectedOptions[key])
    Object.keys(customOptionInputs).forEach(key => delete customOptionInputs[key])
    Object.keys(customDimensionInputs).forEach(key => delete customDimensionInputs[key])
  }
  const savedGroups = Array.isArray(props.initialSnapshot?.option_selection)
    ? props.initialSnapshot.option_selection
    : []
  const savedCustomInputs = props.initialSnapshot?.custom_option_inputs
  const customInputs = savedCustomInputs && typeof savedCustomInputs === 'object'
    ? savedCustomInputs
    : {}
  const groups = archiveOptionsOnly ? optionGroups.value.filter(group => group.isAccessory) : optionGroups.value
  groups.forEach(group => {
    const defaults = group.options.filter(option => option.selected)
    const saved = savedGroups.find(item => String(item?.key || '') === group.key)
    const savedSelection = saved?.selected
    const isCommodityField = commodityFieldRows.value.some(field => String(field.key || '') === String(group.key || ''))
    const previousSelection = previousSelections[group.key]
    const previousValid = typeof previousSelection === 'string' && group.options.some(option => option.key === previousSelection)
    const savedValid = typeof savedSelection === 'string' && group.options.some(option => option.key === savedSelection)
    const isLecternLength = group.key === lecternLengths.value.field?.key
    const retainedLength = isLecternLength && (typeof previousSelection === 'string' && previousSelection || typeof savedSelection === 'string' && savedSelection)
    const supportedLengths = isLecternLength ? lecternLengths.value.options.filter(option => option.status === 'supported') : []
    const representativeLength = supportedLengths.find(option => option.key === representativeCommodityValue(group.key))
    const defaultKey = retainedLength
      ? retainedLength
      : isLecternLength
        ? (representativeLength?.key || supportedLengths[0]?.key || '')
        : previousValid
      ? previousSelection
      : (savedValid
        ? savedSelection
        : (isCommodityField
          ? (defaults[0]?.key || group.options[0]?.key || '')
          : (defaults[0]?.key || (group.required || group.dependsOn || group.isAccessory ? '' : group.options[0]?.key || ''))))
    if (group.type === 'multiple') {
      const savedMultipleSelection = Array.isArray(savedSelection)
        ? savedSelection
        : (typeof savedSelection === 'string' && savedSelection ? [savedSelection] : null)
      const selected = (savedMultipleSelection || defaults.map(option => option.key))
        .filter(key => group.options.some(option => option.key === key))
      const linkedKeys = linkedPlatformOptionKeys(group)
      selectedOptions[group.key] = linkedKeys.some(key => selected.includes(key))
        ? [...new Set([...selected, ...linkedKeys])]
        : selected
    } else {
      selectedOptions[group.key] = defaultKey
    }
  })
  if (archiveOptionsOnly) {
    pruneIncompatibleScreens(optionGroups.value, selectedOptions)
    return null
  }
  for (const group of groups) {
    const value = previousCustomInputs[group.key] ?? customInputs[group.key]
    const isSelectedCustomDimension = isCustomDimensionOption(group, selectedOptionForGroup(group))
    if (previousCustomDimensions[group.key]) {
      customDimensionInputs[group.key] = { ...previousCustomDimensions[group.key] }
    } else if (isSelectedCustomDimension || (value !== undefined && value !== null && String(value).trim())) {
      customDimensionInputs[group.key] = parseCustomDimension(value)
    }
    if (value !== undefined && value !== null && String(value).trim()) {
      customOptionInputs[group.key] = formattedCustomDimension(group.key) || String(value).slice(0, 100)
    }
  }

  applyBoardQuantityConstraint()

  pruneIncompatibleScreens(optionGroups.value, selectedOptions)

  // With no saved selection, use the representative product's mapped values
  // as one complete, valid combination. Picking the first option of each field
  // independently can create a combination that no bound product represents.
  const styleGroup = optionGroups.value.find(group => group.key === 'commodity-style')
  let firstProductId = null
  if (styleGroup && !preserve && !savedGroups.some(item => String(item?.key || '') === 'commodity-style')) {
    const candidates = commodityVariantRows.value.filter(row => commodityFieldRows.value.every(field => {
      const selected = selectedOptions[field.key]
      return !selected || String(row.values?.[field.key] || '') === String(selected)
    }))
    const representativeId = Number(representativeCommodityProduct.value?.id)
    const preferred = candidates.find(row => Number(row.productId) === representativeId) || candidates[0]
    selectedOptions['commodity-style'] = preferred ? `commodity-product-${preferred.productId}` : ''
    firstProductId = preferred?.productId || null
  }
  addQty.value = normalizeProductQuantity(props.initialQuantity)
  if (currentBoardSpecConstraints.value.length) firstProductId = reconcileBoardProductSelection()
  return firstProductId
}

function optionDelta(option) {
  return Number(option?.delta) || 0
}

function optionDisplayDelta(option) {
  return Number(option?.display_delta ?? option?.delta) || 0
}

function optionDeltaLabel(option) {
  return `+¥${formatPrice(optionDisplayDelta(option))}`
}

function selectOption(group, option) {
  if (cardCoverSaving.value) return
  if (isOptionDisabled(group, option)) return
  const previous = selectedOptions[group.key]
  if (previous === option.key) {
    if (group.required || currentBoardSpecConstraints.value.some(constraint => constraint.groupKey === group.key)) return
    selectedOptions[group.key] = ''
    optionGroups.value
      .filter(item => item.dependsOn === group.key)
      .forEach(item => {
        selectedOptions[item.key] = item.type === 'multiple' ? [] : ''
      })
    return
  }
  selectedOptions[group.key] = option.key
  pruneIncompatibleScreens(optionGroups.value, selectedOptions)
  if (isCustomDimensionOption(group, option)) ensureCustomDimension(group.key)
  if (group.key === 'commodity-style' && Number(option.product_id) && Number(option.product_id) !== Number(product.value?.id)) {
    // A style is a concrete product variant.  Copy its mapped field values
    // into the controls before loading the product so changing styles never
    // resets the user's selection back to the first field value.
    const mappedValues = option.commodity_values || {}
    commodityFieldRows.value.forEach(field => {
      const value = mappedValues[field.key]
      if (value !== undefined && value !== null && String(value).trim()) {
        selectedOptions[field.key] = String(value)
      }
    })
    applyBoardQuantityConstraint()
    loadProduct(Number(option.product_id), { preserveSelections: true })
    return
  }
  applyBoardQuantityConstraint()
  if (isCommodityVariantGroup(group) && group.key !== 'commodity-style') {
    const candidates = commodityCandidatesForSelection(group, option)
    // Changing a field invalidates the previous style selection.  Clear it
    // first so the style row shows only products matching the new field set.
    const nextProductId = candidates[0]?.productId || null
    selectedOptions['commodity-style'] = nextProductId ? `commodity-product-${nextProductId}` : ''
    if (nextProductId && nextProductId !== Number(product.value?.id || 0)) {
      loadProduct(nextProductId, { preserveSelections: true })
      return
    }
  }
  optionGroups.value
    .filter(item => item.dependsOn === group.key)
    .forEach(item => {
      selectedOptions[item.key] = item.type === 'multiple' ? [] : ''
    })
}

function isOptionDisabled(group, _option) {
  if (cardCoverSaving.value) return true
  if (_option?.disabled) return true
  if (isUnavailablePriceSelection(group, _option)) return true
  if (['unsupported', 'unknown'].includes(lecternLengthOptionStatus(group, _option))) return true
  const screenConstraint = currentBoardScreenConstraint.value
  if (group?.key === screenConstraint?.groupKey && !screenConstraint.options.some(option => option.key === _option?.key)) return true
  const specConstraint = currentBoardSpecConstraints.value.find(constraint => constraint.groupKey === group?.key)
  if (group?.key === specConstraint?.groupKey && !specConstraint.options.some(option => option.key === _option?.key)) return true
  if (!isScreenCompatible(_option, selectedBracketScreenCounts(optionGroups.value, selectedOptions))) return true
  const constraint = boardQuantityConstraint.value
  if (group?.key === constraint?.groupKey && !constraint.options.some(option => option.key === _option?.key)) return true
  // The commodity style list is already filtered to matching products.
  if (group?.key === 'commodity-style') return false
  // Attribute values remain editable at all times.  A combination with no
  // matching product simply leaves the style list empty; it must not lock the
  // field itself and prevent the user from correcting the selection.
  if (commodityFieldRows.value.some(field => String(field.key || '') === String(group?.key || ''))) return false
  if (isCommodityVariantGroup(group) && !commodityOptionAvailable(group, _option)) return true
  if (!group?.dependsOn) return false
  const dependency = selectedOptions[group.dependsOn]
  return Array.isArray(dependency) ? dependency.length === 0 : !dependency
}

function isUnavailablePriceSelection(group, option) {
  if (!option.priceUnavailable) return false
  const selected = selectedOptions[group.key]
  // A selected multi-choice item can be removed even if its price is unavailable.
  if (Array.isArray(selected)) return !selected.includes(option.key)
  return group.required || selected !== option.key
}

function toggleOption(group, option) {
  if (isOptionDisabled(group, option)) return
  const current = Array.isArray(selectedOptions[group.key]) ? selectedOptions[group.key] : []
  const linkedKeys = linkedPlatformOptionKeys(group)
  const toggledKeys = linkedKeys.includes(option.key) ? linkedKeys : [option.key]
  selectedOptions[group.key] = current.includes(option.key)
    ? current.filter(key => !toggledKeys.includes(key))
    : [...new Set([...current, ...toggledKeys])]
  pruneIncompatibleScreens(optionGroups.value, selectedOptions)
}

function selectedOptionSnapshot() {
  return optionGroups.value.map(group => ({
    key: group.key,
    label: group.label,
    selected: group.type === 'multiple'
      ? (Array.isArray(selectedOptions[group.key]) ? [...selectedOptions[group.key]] : [])
      : selectedOptions[group.key] || '',
    products: group.type === 'multiple'
      ? (Array.isArray(selectedOptions[group.key]) ? selectedOptions[group.key] : [])
        .map(key => group.options.find(option => option.key === key))
        .filter(Boolean)
        .map(option => ({
          product_id: option.product_id,
          archive_product_id: option.archive_product_id || null,
          mall_product_id: option.mall_product_id || null,
          label: selectedOptionValueLabel(group, option),
          model: option.model,
          brand: option.brand,
          unit: option.unit,
          image: option.image,
          quantity: option.quantity || 1,
          unit_price: Number(option.unit_price ?? option.guide_price ?? (optionDelta(option) / Math.max(Number(option.quantity) || 1, 1))) || 0,
          display_price: Number(option.display_price ?? option.unit_price ?? option.guide_price ?? (optionDisplayDelta(option) / Math.max(Number(option.quantity) || 1, 1))) || 0,
          solution_price_override: option.solution_price_override
            ? { ...option.solution_price_override }
            : null,
          a1_price: Number(option.a1_price ?? option.unit_price ?? option.guide_price ?? 0) || 0,
          a0_price: option.a0_price,
          bom_price: option.bom_price,
          salesperson_price: Number(option.salesperson_price ?? option.a1_price ?? option.unit_price ?? option.guide_price ?? 0) || 0,
          dealer_price: Number(option.dealer_price ?? option.unit_price ?? option.guide_price ?? 0) || 0,
        }))
      : (() => {
          const option = group.options.find(item => item.key === selectedOptions[group.key])
          return option ? [{
            product_id: option.product_id,
            archive_product_id: option.archive_product_id || null,
            mall_product_id: option.mall_product_id || null,
            label: selectedOptionValueLabel(group, option),
            model: option.model,
            brand: option.brand,
            unit: option.unit,
            image: option.image,
            quantity: option.quantity || 1,
            unit_price: Number(option.unit_price ?? option.guide_price ?? (optionDelta(option) / Math.max(Number(option.quantity) || 1, 1))) || 0,
            display_price: Number(option.display_price ?? option.unit_price ?? option.guide_price ?? (optionDisplayDelta(option) / Math.max(Number(option.quantity) || 1, 1))) || 0,
            solution_price_override: option.solution_price_override
              ? { ...option.solution_price_override }
              : null,
            a1_price: Number(option.a1_price ?? option.unit_price ?? option.guide_price ?? 0) || 0,
            a0_price: option.a0_price,
            bom_price: option.bom_price,
            salesperson_price: Number(option.salesperson_price ?? option.a1_price ?? option.unit_price ?? option.guide_price ?? 0) || 0,
            dealer_price: Number(option.dealer_price ?? option.unit_price ?? option.guide_price ?? 0) || 0,
          }] : []
        })(),
  }))
}

function optionCandidateProductsSnapshot() {
  const candidates = []
  const seen = new Set()
  for (const group of optionGroups.value) {
    if (group?.key === 'commodity-style') continue
    for (const option of group?.options || []) {
      const productId = Number(option?.product_id || 0) || null
      const archiveProductId = Number(option?.archive_product_id || 0) || null
      const mallProductId = Number(option?.mall_product_id || 0) || null
      if (!productId && !archiveProductId && !mallProductId) continue
      const identity = `${archiveProductId || ''}:${mallProductId || ''}:${productId || ''}`
      if (seen.has(identity)) continue
      seen.add(identity)
      candidates.push({
        product_id: productId,
        archive_product_id: archiveProductId,
        mall_product_id: mallProductId,
        name: String(option?.label || '').trim(),
        model: String(option?.model || '').trim(),
      })
    }
  }
  return candidates
}

function optionDisplayLabel(option) {
  const label = String(option?.label || '').trim()
  const quantity = formatOptionQuantity(option?.quantity)
  return quantity ? `${label} ×${quantity}` : label
}

function selectedOptionValueLabel(group, option) {
  if (!option) return ''
  if (isCustomDimensionOption(group, option)) {
    const customValue = formattedCustomDimension(group.key)
    if (customValue) return customValue
    return '定制尺寸'
  }
  return String(option.label || '').trim()
}

const customParameterRows = computed(() => commodityFieldRows.value
  .map(field => {
    const group = optionGroups.value.find(item => String(item.key || '') === String(field.key || ''))
    const option = selectedOptionForGroup(group)
    const value = selectedOptionValueLabel(group, option)
    if (!group || !value) return null
    const text = `${group.label}：${value}`
    return { scheme: text, tender: text, bid: text }
  })
  .filter(Boolean))

const customParameterText = computed(() => customParameterRows.value
  .map((row, index) => `${index + 1}.${row.scheme}`)
  .join('  '))

const selectedOptionSummary = computed(() => optionGroups.value
  .map(group => {
    const keys = group.type === 'multiple'
      ? (Array.isArray(selectedOptions[group.key]) ? selectedOptions[group.key] : [])
      : [selectedOptions[group.key]]
    const labels = keys
      .map(key => {
        const option = group.options.find(item => item.key === key)
        const label = selectedOptionValueLabel(group, option)
        const quantity = formatOptionQuantity(option?.quantity)
        return quantity ? `${label} ×${quantity}` : label
      })
      .filter(Boolean)
    return labels.length ? `${group.label}：${labels.join('、')}` : ''
  })
  .filter(Boolean)
  .join('；'))

const selectedOptionDelta = computed(() => optionGroups.value.reduce((total, group) => {
  const selected = group.type === 'multiple'
    ? (Array.isArray(selectedOptions[group.key]) ? selectedOptions[group.key] : [])
    : [selectedOptions[group.key]]
  return total + selected.reduce((sum, key) => {
    const option = group.options.find(item => item.key === key)
    return sum + optionDelta(option)
  }, 0)
}, 0))

const selectedOptionDisplayDelta = computed(() => optionGroups.value.reduce((total, group) => {
  const selected = group.type === 'multiple'
    ? (Array.isArray(selectedOptions[group.key]) ? selectedOptions[group.key] : [])
    : [selectedOptions[group.key]]
  return total + selected.reduce((sum, key) => {
    const option = group.options.find(item => item.key === key)
    return sum + optionDisplayDelta(option)
  }, 0)
}, 0))

function missingRequiredOptionGroups() {
  return optionGroups.value
    .filter(group => group.required)
    .filter(group => !(group.key === 'commodity-style' && isCustomProductSelection.value))
    .filter(group => {
      if (group.type === 'multiple') {
        const selected = Array.isArray(selectedOptions[group.key]) ? selectedOptions[group.key] : []
        return !selected.some(key => group.options.some(option => option.key === key))
      }
      const selected = selectedOptions[group.key]
      return !selected || !group.options.some(option => option.key === selected)
    })
    .map(group => group.label)
}

const businessComputedPrice = computed(() => Number(
  (isCustomProductSelection.value ? fallbackCommodityProduct.value : product.value)?.guide_price || 0,
) + selectedOptionDelta.value)

const computedPrice = computed(() => Number(
  (isCustomProductSelection.value ? fallbackCommodityProduct.value : product.value)?.display_price
    ?? (isCustomProductSelection.value ? fallbackCommodityProduct.value : product.value)?.guide_price
    ?? 0,
) + selectedOptionDisplayDelta.value)

const selectedOptionPriceUnavailable = computed(() => optionGroups.value.some(group => {
  if (!group.isAccessory || !group.options.some(option => option.priceUnavailable)) return false
  const selected = selectedOptions[group.key]
  const keys = Array.isArray(selected) ? selected : [selected]
  return (group.required && group.options.every(option => option.priceUnavailable))
    || group.options.some(option => option.priceUnavailable && keys.includes(option.key))
}))

const hasVisiblePrice = computed(() => !lecternLengthBlocked.value && !selectedOptionPriceUnavailable.value && productDisplayPrice(
  isCustomProductSelection.value ? fallbackCommodityProduct.value : product.value,
) !== null)
const detailPriceStatus = computed(() => {
  if (lecternLengthBlocked.value) return '请选择支持的长度'
  if (archiveDetailFailed.value || optionalProductsFailed.value || selectedOptionPriceUnavailable.value) return '暂时无法确认价格'
  return configurationComplete.value ? '暂无标价' : '正在确认价格…'
})

// Parse JSON specs into table rows
const parsedSpecs = computed(() => {
  if (!product.value?.specs) return []
  try {
    const obj = JSON.parse(product.value.specs)
    return Object.entries(obj).map(([key, value]) => ({ key, value }))
  } catch {
    // If not JSON, return raw text
    return [{ key: '参数', value: product.value.specs }]
  }
})

function normalizedArchiveParameterRows(rows) {
  return visibleArchiveParameterRows(rows).map((row, index) => ({
    id: row?.id || index + 1,
    scheme: String(row?.scheme || '').trim(),
    tender: String(row?.tender || '').trim(),
    bid: String(row?.bid || '').trim(),
  })).filter(row => row.scheme || row.tender || row.bid)
}

const parameterRows = computed(() => normalizedArchiveParameterRows(archiveGallery.value.archiveProduct?.parameterRows))

const selectedAccessoryParameterProducts = computed(() => {
  if (!optionsReady.value) return []
  const seen = new Set()
  return optionGroups.value.filter(group => group.isAccessory).flatMap(group => {
    const selected = selectedOptions[group.key]
    const keys = Array.isArray(selected) ? selected : [selected]
    return group.options.filter(option => keys.includes(option.key)).flatMap(option => {
      const archiveProductId = String(option.archive_product_id || '').trim()
      if (!archiveProductId || seen.has(archiveProductId)) return []
      seen.add(archiveProductId)
      return [{ key: archiveProductId, archiveProductId, label: option.label, title: `配件参数 · ${option.label}` }]
    })
  })
})

const parameterBlocks = computed(() => [
  { key: 'main', rows: parameterRows.value, isAccessory: false },
  ...selectedAccessoryParameterProducts.value.map(item => ({
    ...item,
    isAccessory: true,
    rows: accessoryParameterDetails.value[item.key]?.rows || [],
    loading: !accessoryParameterDetails.value[item.key] || accessoryParameterDetails.value[item.key].loading,
    error: accessoryParameterDetails.value[item.key]?.error || '',
  })),
])

const accessoryParameterCopyBlockedReason = computed(() => {
  const accessories = parameterBlocks.value.filter(block => block.isAccessory)
  if (accessories.some(block => block.loading)) return '配件参数正在加载，请稍后复制'
  if (accessories.some(block => block.error)) return '请先重新加载失败的配件参数，再复制'
  return ''
})

async function loadAccessoryParameters(item) {
  const sequence = accessoryParameterLoadSequence
  accessoryParameterDetails.value[item.key] = { loading: true, error: '', rows: [] }
  const state = accessoryParameterDetails.value[item.key]
  try {
    const gallery = await loadProductArchiveGallery(item.archiveProductId, { refresh: true })
    if (sequence !== accessoryParameterLoadSequence || accessoryParameterDetails.value[item.key] !== state) return
    if (!gallery?.archiveProduct) throw new Error('配件参数读取失败')
    state.rows = normalizedArchiveParameterRows(gallery.archiveProduct.parameterRows)
  } catch {
    if (sequence !== accessoryParameterLoadSequence || accessoryParameterDetails.value[item.key] !== state) return
    state.error = '配件参数读取失败，请重试'
  } finally {
    if (sequence === accessoryParameterLoadSequence && accessoryParameterDetails.value[item.key] === state) state.loading = false
  }
}

watch(selectedAccessoryParameterProducts, products => {
  for (const item of products) {
    if (!accessoryParameterDetails.value[item.key]) loadAccessoryParameters(item)
  }
})

const parameterColumns = [
  { key: 'scheme', label: '方案参数' },
  { key: 'tender', label: '招标参数' },
  { key: 'bid', label: '投标参数' },
]

const archiveProduct = computed(() => archiveGallery.value.archiveProduct || {})
const introductionVideoUrl = computed(() => productIntroductionVideoUrl(archiveProduct.value))
const showGalleryMediaSwitch = computed(() => hasProductIntroductionSwitch(product.value, archiveProduct.value, introductionVideoUrl.value))

function setGalleryView(view) {
  if (view !== 'video') introductionVideoRef.value?.pause()
  galleryView.value = view
}

function retryIntroductionVideo() {
  videoError.value = false
}

watch(introductionVideoUrl, () => {
  introductionVideoRef.value?.pause()
  videoError.value = false
})

watch(showGalleryMediaSwitch, visible => {
  if (!visible && galleryView.value === 'video') setGalleryView('image')
})

function archiveField(keys) {
  const source = archiveProduct.value || {}
  for (const key of keys) {
    const value = source[key]
    if (value !== undefined && value !== null && String(value).trim()) return value
  }
  return ''
}

function archiveText(value) {
  if (value === undefined || value === null || value === '') return ''
  if (Array.isArray(value)) return value.filter(Boolean).join(' / ')
  if (typeof value === 'object') return Object.values(value).filter(Boolean).join(' × ')
  return String(value).trim()
}

function archiveDimensions(value) {
  if (!value || typeof value !== 'object') return archiveText(value)
  const dimensions = [value.length, value.width, value.height].map(item => String(item ?? '').trim())
  const present = dimensions.filter(Boolean)
  if (!present.length) return ''
  const volume = String(value.volumeM3 ?? value.volume_m3 ?? '').trim()
  return `${present.join(' × ')} cm${volume ? ` = ${volume} m³` : ''}`
}

function archiveWeight(value) {
  const text = archiveText(value)
  if (!text) return ''
  return /\bkg\b/i.test(text) ? text : `${text} kg`
}

const archiveBaseFields = computed(() => {
  const packageSize = archiveField(['packageSize', 'package_size'])
  return [
    { key: 'shortName', label: '产品简称', value: archiveField(['shortName']), wide: true },
    { key: 'name', label: '产品名称', value: archiveField(['name']), wide: true },
    { key: 'model', label: '规格型号', value: archiveField(['model']) },
    { key: 'code', label: '金蝶代码', value: archiveField(['kingdeeCode', 'code']) },
    { key: 'unit', label: '单位', value: archiveField(['unit']) },
    { key: 'brand', label: '品牌', value: archiveField(['brand']) },
    { key: 'packageInfo', label: '包装方式', value: archiveField(['packageInfo', 'packagingMethod']) },
    { key: 'configInfo', label: '配置信息', value: archiveField(['configInfo', 'configurationInfo']) },
    { key: 'packageSize', label: '包装尺寸(长*宽*高)', value: archiveDimensions(packageSize), wide: true },
    { key: 'grossWeight', label: '产品毛重(kg)', value: archiveWeight(archiveField(['grossWeight', 'gross_weight'])), wide: true },
  ]
})

function archiveDocumentUrl(key) {
  const urls = archiveProduct.value?.documentUrls
  const value = urls && typeof urls === 'object' ? String(urls[key] || '').trim() : ''
  return ['未提供', '不准备提供', '暂无资料'].includes(value) ? '' : value
}

function archiveDocumentNavigation(url) {
  return archiveLinkNavigation(url, {
    origin: window.location.origin,
    userAgent: navigator.userAgent,
    platform: window.dd?.env?.platform || window.DingTalkPC?.env?.platform,
    portalEmbedded: window.frameElement?.dataset.portalEmbed === 'true',
    portalDingTalk: window.frameElement?.dataset.portalDingtalk === 'true',
  })
}

function archiveDocumentField(field) {
  const assetRequestPath = productArchiveAssetRequestPath(field.url, window.location.origin)
  return {
    ...field,
    assetRequestPath,
    navigation: assetRequestPath ? null : archiveDocumentNavigation(field.url),
  }
}

const productDocumentFields = computed(() => [
  { key: 'brochure', label: '产品彩页', url: archiveDocumentUrl('brochure') },
  { key: 'render', label: '渲染图', url: archiveDocumentUrl('render') },
  { key: 'spec', label: '产品介绍', url: archiveDocumentUrl('spec') },
  { key: 'video', label: '产品动画', url: archiveDocumentUrl('video') },
].map(archiveDocumentField))

const productInstructionFields = computed(() => [
  { key: 'productManual', label: '产品说明书', url: archiveDocumentUrl('productManual') },
  { key: 'installManual', label: '安装调试说明书', url: archiveDocumentUrl('installManual') },
  { key: 'manual', label: '使用说明书', url: archiveDocumentUrl('manual') },
].map(archiveDocumentField))

const productCertificates = computed(() => {
  const rows = archiveProduct.value?.related?.certificates
  return Array.isArray(rows) ? rows.map(certificate => {
    const previewUrl = String(certificate?.previewUrl || '').trim()
    const assetRequestPath = productArchiveAssetRequestPath(previewUrl, window.location.origin)
    return {
      ...certificate,
      assetRequestPath,
      navigation: assetRequestPath ? null : archiveDocumentNavigation(previewUrl),
    }
  }) : []
})

function archiveAssetFilename(response, fallback) {
  const disposition = response.headers.get('Content-Disposition') || ''
  const encoded = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1]
  if (encoded) {
    try { return decodeURIComponent(encoded) } catch { /* use fallback */ }
  }
  return disposition.match(/filename="?([^";]+)"?/i)?.[1] || fallback || '产品资料'
}

function downloadArchiveAsset(blob, filename) {
  const objectUrl = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = objectUrl
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 0)
}

async function openArchiveAsset(url, fallbackName) {
  const requestPath = productArchiveAssetRequestPath(url, window.location.origin)
  if (!requestPath || openingArchiveAsset.value) return
  const cached = cachedArchiveAsset?.id === requestPath ? cachedArchiveAsset : null
  if (cached) {
    archiveAssetPreview.value = cached
    return
  }

  const sequence = ++archiveAssetRequestSequence
  const pendingName = fallbackName || '产品资料'
  const expectsPreview = isPreviewableArchiveAsset('', pendingName)
  openingArchiveAsset.value = requestPath
  if (expectsPreview) {
    archiveAssetPreview.value = {
      blob: null,
      name: pendingName,
      id: requestPath,
      loading: true,
      error: '',
    }
  }
  try {
    const response = await apiFetchRaw(requestPath, { method: 'GET' }, null, { timeoutMs: 60000 })
    const blob = await response.blob()
    if (sequence !== archiveAssetRequestSequence) return
    const filename = archiveAssetFilename(response, fallbackName)
    if (isPreviewableArchiveAsset(blob.type, filename)) {
      const asset = { blob, name: filename, id: requestPath, loading: false, error: '' }
      cachedArchiveAsset = asset
      archiveAssetPreview.value = asset
    } else {
      archiveAssetPreview.value = null
      downloadArchiveAsset(blob, filename)
    }
  } catch (error) {
    if (sequence !== archiveAssetRequestSequence) return
    const message = error?.message || '附件打开失败，请稍后重试'
    if (expectsPreview) {
      archiveAssetPreview.value = {
        blob: null,
        name: pendingName,
        id: requestPath,
        loading: false,
        error: message,
      }
    } else {
      ElMessage.error(message)
    }
  } finally {
    if (sequence === archiveAssetRequestSequence) openingArchiveAsset.value = ''
  }
}

function closeArchiveAssetPreview() {
  archiveAssetRequestSequence += 1
  openingArchiveAsset.value = ''
  archiveAssetPreview.value = null
}

async function copyTextToClipboard(value) {
  try {
    await navigator.clipboard.writeText(value)
  } catch {
    const input = document.createElement('textarea')
    input.value = value
    input.style.position = 'fixed'
    input.style.opacity = '0'
    document.body.appendChild(input)
    input.select()
    document.execCommand('copy')
    input.remove()
  }
}

function parameterColumnCopyText(column) {
  return parameterBlocks.value.map(block => {
    const items = block.rows
      .flatMap(row => splitParameterItems(row[column.key]))
      .map(item => String(item || '').trim())
      .filter(Boolean)
      .map((item, index) => `${index + 1}. ${item}`)
      .join('\n')
    if (!items) return ''
    const title = block.isAccessory
      ? block.title
      : selectedAccessoryParameterProducts.value.length ? `产品参数 · ${displayProduct.value.name || ''}` : ''
    return title ? `${title}\n${items}` : items
  }).filter(Boolean).join('\n\n')
}

async function copyParameterColumn(column) {
  if (accessoryParameterCopyBlockedReason.value) {
    ElMessage.info(accessoryParameterCopyBlockedReason.value)
    return
  }
  const value = parameterColumnCopyText(column)
  if (!value) {
    ElMessage.info('暂无可复制参数')
    return
  }
  try {
    await copyTextToClipboard(value)
    ElMessage.success(`已复制${column.label}`)
  } catch {
    ElMessage.error('复制失败，请手动选择复制')
  }
}

async function copyArchiveUrl(url) {
  const value = String(url || '').trim()
  if (!value) return
  await copyTextToClipboard(value)
  ElMessage.success('网址已复制')
}

const categoryInfo = computed(() => {
  const path = [
    archiveField(['productDomain']),
    archiveField(['levelTwo']),
    archiveField(['category']),
    archiveField(['levelFour']) || product.value?.category_path?.[3],
  ].map(value => String(value || '').trim())
  return [
    { label: '一级分类', value: path[0] },
    { label: '二级分类', value: path[1] },
    { label: '三级分类', value: path[2] },
    ...(isDesktopOptions.value && isNamedCategory(path[3]) ? [{ label: '子分类', value: path[3] }] : []),
  ]
})

const categoryPathLabel = computed(() => categoryInfo.value.map(item => item.value).filter(Boolean).join(' / ') || '--')

function productFieldValue(keys) {
  const record = product.value || {}
  for (const key of keys) {
    if (record[key] !== undefined && record[key] !== null && String(record[key]).trim()) return formatSpecValue(record[key])
  }
  const attributes = Array.isArray(record.attributes) ? record.attributes : []
  const normalizedKeys = keys.map(key => String(key).toLowerCase().replace(/[ _-]/g, ''))
  const attribute = attributes.find(item => {
    const attrKey = String(item.attr_key || item.key || item.name || '').toLowerCase().replace(/[ _-]/g, '')
    return normalizedKeys.some(key => attrKey === key || attrKey.includes(key) || key.includes(attrKey))
  })
  if (attribute && (attribute.attr_value ?? attribute.value) !== undefined) {
    return formatSpecValue(attribute.attr_value ?? attribute.value)
  }
  const spec = parsedSpecs.value.find(item => {
    const specKey = String(item.key || '').toLowerCase().replace(/[ _-]/g, '')
    return normalizedKeys.some(key => specKey === key || specKey.includes(key) || key.includes(specKey))
  })
  return spec ? formatSpecValue(spec.value) : ''
}

const descriptionBlocks = computed(() => splitTextBlocks(product.value?.description))
const usageBlocks = computed(() => splitTextBlocks(product.value?.usage_guide))
const usageGuideFiles = computed(() => {
  if (!product.value?.media) return []
  return product.value.media.filter(media => media.type === 'usage_guide' || media.type === 'usage_attachment')
})

const imageUrls = computed(() => {
  const archiveImages = [
    archiveGallery.value.cover,
    ...(archiveGallery.value.supplemental || []),
  ].map(url => String(url || '').trim()).filter(Boolean)
  if (archiveGallery.value.archiveProduct) return archiveImages

  const mallImageRows = Array.isArray(product.value?.media)
    ? product.value.media.filter(m => m.type === 'image')
    : []
  return mallImageRows.map(m => String(m.url || '').trim()).filter(Boolean)
})
const imagePreviewUrls = computed(() => {
  const archivePreviews = [
    archiveGallery.value.coverPreview,
    ...(archiveGallery.value.supplementalPreviews || []),
  ].map(url => String(url || '').trim()).filter(Boolean)
  if (archiveGallery.value.archiveProduct) {
    return archivePreviews.length === imageUrls.value.length ? archivePreviews : imageUrls.value
  }

  const mallImageRows = Array.isArray(product.value?.media)
    ? product.value.media.filter(m => m.type === 'image')
    : []
  const previews = mallImageRows
    .map(m => productImagePreviewUrl(m.preview_url || m.url))
    .filter(Boolean)
  return previews.length === imageUrls.value.length ? previews : imageUrls.value
})
const showCardCoverActions = computed(() => !loading.value && !isCustomProductSelection.value && isClassroomBoardCommodity(product.value))
const canSetCardCover = computed(() => authStore.hasPermission('product.admin'))
function isCardCoverImage(url) {
  const slot = cardCoverSlot(url, product.value?.product_archive_id)
  return Boolean(slot && slot === effectiveCardCoverSlot(product.value, imageUrls.value))
}
async function saveCardCover(url) {
  if (!canSetCardCover.value || cardCoverSaving.value || product.value?.card_cover_supported !== true) return
  const id = product.value.id
  const identity = authStore.user?.user_id
  const focusContainer = document.activeElement?.closest('.card-cover-actions')
  const slot = url === null ? null : cardCoverSlot(url, product.value.product_archive_id)
  if (url !== null && !slot) return
  cardCoverSaving.value = true
  try {
    const { data } = await api.put(`/products/${id}/card-cover`, { slot })
    if (authStore.user?.user_id !== identity) return
    const cover = Object.fromEntries(Object.entries(data).filter(([key]) => key.startsWith('card_cover_')))
    publishCardCoverChange({ id, ...cover })
    if (!detailMounted || Number(product.value?.id) !== Number(id)) return
    Object.assign(product.value, cover)
    const member = product.value.commodity_products?.find(item => Number(item.id) === Number(id))
    if (member) Object.assign(member, cover)
    ElMessage.success(slot ? '卡片封面已保存' : '已恢复默认封面')
  } catch {
    // The shared API presents the server error; preserve the previous cover.
  } finally {
    cardCoverSaving.value = false
    await nextTick()
    // The set button becomes disabled when it is the cover. Keep keyboard
    // focus inside its gallery so Escape and subsequent Tab still work.
    if (focusContainer?.isConnected && (document.activeElement === document.body || document.activeElement?.disabled)) focusContainer.focus({ preventScroll: true })
  }
}
function protectCardCoverSave(event) {
  if (cardCoverSaving.value) { event.preventDefault(); event.returnValue = '' }
}
onBeforeRouteLeave(() => !cardCoverSaving.value)
const imageGalleryPreviewUrls = computed(() => (
  imagePreviewUrls.value.length === imageUrls.value.length
    ? imagePreviewUrls.value
    : imageUrls.value
))
const imageGalleryTitle = computed(() => imageGallerySource.value?.title || product.value?.name || '商品详情')
const galleryImageUrls = computed(() => (
  Array.isArray(imageGallerySource.value?.urls) ? imageGallerySource.value.urls : imageUrls.value
))
const galleryImagePreviewUrls = computed(() => {
  if (!imageGallerySource.value) return imageGalleryPreviewUrls.value
  const previews = imageGallerySource.value?.previews
  return Array.isArray(previews) && previews.length === galleryImageUrls.value.length
    ? previews.map(productImagePreviewUrl)
    : galleryImageUrls.value.map(productImagePreviewUrl)
})
// 与产品档案的只读画廊一致：缩略栏只保留前四张，其余图片以数量入口收纳。
const galleryVisibleUrls = computed(() => imageUrls.value.slice(0, 4))
const galleryOtherCount = computed(() => Math.max(0, imageUrls.value.length - 4))
const galleryOtherCover = computed(() => imageUrls.value[4] || '')
const currentImgThumbnail = computed(() => imageUrls.value[currentImgIndex.value] || imageUrls.value[0] || '')
const { url: currentImg } = useProgressiveProductImage(
  currentImgThumbnail,
  () => productImageDetailUrl(currentImgThumbnail.value),
  () => galleryView.value === 'image' && !isCustomProductSelection.value,
)
const { url: galleryCurrentImg } = useProgressiveProductImage(
  () => {
    if (!imageGalleryOpen.value) return ''
    if (!imageGallerySource.value && imageGalleryIndex.value === currentImgIndex.value) return currentImg.value
    return galleryImageUrls.value[imageGalleryIndex.value] || ''
  },
  () => imageGalleryOpen.value ? galleryImagePreviewUrls.value[imageGalleryIndex.value] || '' : '',
  imageGalleryOpen,
)

function openImageGallery(index = 0) {
  if (!imageUrls.value.length) return
  imageGallerySource.value = null
  imageGalleryLoading.value = false
  imageGalleryIndex.value = Math.min(Math.max(Number(index) || 0, 0), imageUrls.value.length - 1)
  imageGalleryOpen.value = true
  nextTick(() => imageGalleryDialogRef.value?.focus?.({ preventScroll: true }))
}

async function openOptionProductDetail(option) {
  const productId = Number(option?.mall_product_id || (!option?.archive_product_id ? option?.product_id : 0) || 0)
  const archiveProductId = Number(option?.archive_product_id || 0)
  if (!productId && !archiveProductId) return
  const fallbackUrl = String(option?.image || '').trim()
  imageGallerySource.value = {
    productId: productId || null,
    archiveProductId: archiveProductId || null,
    title: String(option?.label || '商品详情').trim(),
    urls: fallbackUrl ? [fallbackUrl] : [],
    previews: fallbackUrl ? [fallbackUrl] : [],
  }
  imageGalleryIndex.value = 0
  imageGalleryOpen.value = true
  imageGalleryLoading.value = true
  nextTick(() => imageGalleryDialogRef.value?.focus?.({ preventScroll: true }))
  try {
    if (productId) {
      const response = await api.get(`/products/${productId}`)
      const detail = response.data || {}
      const media = Array.isArray(detail.media) ? detail.media.filter(item => item?.type === 'image') : []
      const urls = media.map(item => String(item.url || '').trim()).filter(Boolean)
      const previews = media.map(item => String(item.preview_url || item.url || '').trim()).filter(Boolean)
      if (imageGalleryOpen.value && imageGallerySource.value?.productId === productId && urls.length) {
        imageGallerySource.value = {
          productId,
          archiveProductId: archiveProductId || null,
          title: String(detail.name || detail.short_name || option?.label || '商品详情').trim(),
          urls,
          previews: previews.length === urls.length ? previews : urls,
        }
        imageGalleryIndex.value = 0
      }
    } else if (archiveProductId) {
      const gallery = await loadProductArchiveGallery(archiveProductId)
      const urls = [gallery.cover, ...(gallery.supplemental || [])].filter(Boolean)
      const previews = [gallery.coverPreview, ...(gallery.supplementalPreviews || [])].filter(Boolean)
      if (imageGalleryOpen.value && imageGallerySource.value?.archiveProductId === archiveProductId && urls.length) {
        imageGallerySource.value = {
          productId: null,
          archiveProductId,
          title: String(option?.label || '商品详情').trim(),
          urls,
          previews: previews.length === urls.length ? previews : urls,
        }
        imageGalleryIndex.value = 0
      }
    }
  } catch {
    // Keep the summary thumbnail as a usable fallback if the detail request fails.
  } finally {
    if (
      (productId && imageGallerySource.value?.productId === productId)
      || (archiveProductId && imageGallerySource.value?.archiveProductId === archiveProductId)
    ) imageGalleryLoading.value = false
  }
}

function handleOptionMediaClick(group, option) {
  if (option?.product_id || option?.archive_product_id || option?.mall_product_id) {
    openOptionProductDetail(option)
    return
  }
  if (group?.type === 'multiple') toggleOption(group, option)
  else selectOption(group, option)
}

function closeImageGallery() {
  imageGalleryOpen.value = false
  imageGallerySource.value = null
  imageGalleryLoading.value = false
}

function selectImageGallery(index) {
  if (!galleryImageUrls.value.length) return
  const count = galleryImageUrls.value.length
  imageGalleryIndex.value = (Number(index) + count) % count
}

function selectCurrentImage(index) {
  if (!imageUrls.value.length) return
  const count = imageUrls.value.length
  currentImgIndex.value = (Number(index) + count) % count
}

function goBack() {
  if (cardCoverSaving.value) return
  if (props.embedded) {
    emit('close')
    return
  }
  if (solutionPickMode.value) {
    goSolutionMall()
    return
  }
  if (window.history.length > 1) {
    router.back()
  } else {
    router.push('/mall')
  }
}

function targetClassroomPayload() {
  return targetRoom.value === '未分组' ? null : targetRoom.value
}

function solutionMallQuery() {
  const query = {
    ...route.query,
    solution_id: solutionId.value,
    opportunity_id: opportunityId.value || solutionInfo.value?.opportunity_id || route.query.opportunity_id,
    room: targetRoom.value,
    project_scope: route.query.project_scope || 'presales',
  }
  delete query.from_solution_mall
  for (const key of Object.keys(query)) {
    if (query[key] == null || query[key] === '') delete query[key]
  }
  return query
}

function goSolutionMall() {
  if (!solutionId.value) {
    router.push('/mall')
    return
  }
  router.push({ path: '/solution-mall', query: solutionMallQuery() })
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

function formatPrice(v) {
  if (v == null) return '0.00'
  return Number(v).toLocaleString('zh-CN', { minimumFractionDigits: 2 })
}

function formatSpecValue(v) {
  if (v == null || v === '') return '--'
  if (Array.isArray(v)) return v.join(' / ')
  if (typeof v === 'object') return Object.entries(v).map(([k, val]) => `${k}: ${val}`).join(' / ')
  return String(v)
}

function formatFileSize(size) {
  const value = Number(size) || 0
  if (!value) return '未知大小'
  if (value < 1024) return `${value} B`
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`
  return `${(value / 1024 / 1024).toFixed(1)} MB`
}

function splitTextBlocks(text) {
  if (!text) return []
  return String(text).split(/\r?\n+/).map(line => line.trim()).filter(Boolean)
}

function openCustomizeDialog() {
  if (solutionPickMode.value) return
  if (!customizationEnabled.value) {
    ElMessage.warning('当前商品未配置定制服务')
    return
  }
  if (product.value?.status !== 'active') {
    ElMessage.warning('当前商品暂不可定制')
    return
  }
  ensureCustomizationDrafts()
  customizationInitialSnapshot.value = customizationDraftSnapshot()
  customDialogVisible.value = true
}

function customizationDraftSnapshot() {
  return stableSnapshot(Object.fromEntries(
    customPoints.value.map(point => [point.key, {
      note: customizationDrafts[point.key]?.note || '',
      image: customizationDrafts[point.key]?.image || '',
    }]),
  ))
}

function hasUnsavedCustomization() {
  return customizationDraftSnapshot() !== customizationInitialSnapshot.value
}

async function requestCloseCustomization() {
  if (adding.value) return
  if (hasUnsavedCustomization() && !(await confirmDiscardChanges({
    message: '当前填写的定制内容或参考图尚未保存，退出后将不会保留。',
  }))) return
  customDialogVisible.value = false
}

async function beforeCloseCustomization(done) {
  if (adding.value) return
  if (hasUnsavedCustomization() && !(await confirmDiscardChanges({
    message: '当前填写的定制内容或参考图尚未保存，退出后将不会保留。',
  }))) return
  done()
}

function openQuoteCustomization() {
  if (!product.value || product.value.status !== 'active') {
    ElMessage.warning(`当前商品暂不可${addButtonText.value}`)
    return
  }
  quoteCustomizationVisible.value = true
}

async function saveQuoteCustomizationAndAdd(value) {
  quoteCustomization.value = { ...value }
  if (await addToCart({ quoteCustomization: quoteCustomization.value })) {
    quoteCustomizationVisible.value = false
  }
}

function selectCustomPoint(point) {
  activeCustomPoint.value = point
  getCustomizationDraft(point)
  const config = customPoints.value.find(item => item.key === point)
  if (config?.image_id) {
    activeCustomMapId.value = config.image_id
  }
}

function selectCustomMap(imageId) {
  activeCustomMapId.value = imageId
  if (!activeMapPoints.value.some(point => point.key === activeCustomPoint.value)) {
    activeCustomPoint.value = activeMapPoints.value[0]?.key || customPoints.value[0]?.key || ''
  }
  getCustomizationDraft(activeCustomPoint.value)
}

function getCustomizationDraft(pointKey) {
  const key = pointKey || customPoints.value[0]?.key || ''
  if (!key) return { note: '', image: '' }
  if (!customizationDrafts[key]) {
    customizationDrafts[key] = { note: '', image: '' }
  }
  return customizationDrafts[key]
}

function ensureCustomizationDrafts() {
  for (const point of customPoints.value) {
    getCustomizationDraft(point.key)
  }
  if (!activeCustomPoint.value || !customPoints.value.some(point => point.key === activeCustomPoint.value)) {
    activeCustomPoint.value = customPoints.value[0]?.key || ''
  }
  const activePoint = customPoints.value.find(point => point.key === activeCustomPoint.value)
  activeCustomMapId.value = activePoint?.image_id || customizationMapImages.value[0]?.id || ''
}

function resetCustomizationDrafts() {
  for (const key of Object.keys(customizationDrafts)) {
    delete customizationDrafts[key]
  }
  activeCustomPoint.value = customPoints.value[0]?.key || ''
  activeCustomMapId.value = customPoints.value[0]?.image_id || customizationMapImages.value[0]?.id || ''
  ensureCustomizationDrafts()
}

function onCustomImageFiles(files) {
  const file = files?.[0]
  if (!file) return
  if (file.size > 2 * 1024 * 1024) {
    ElMessage.warning('参考图请控制在 2MB 以内')
    return
  }
  const reader = new FileReader()
  reader.onload = (readerEvent) => {
    getCustomizationDraft(activeCustomPoint.value).image = readerEvent.target?.result || ''
  }
  reader.readAsDataURL(file)
}

function removeCustomImage() {
  getCustomizationDraft(activeCustomPoint.value).image = ''
}

function clearCustomization() {
  for (const point of customPoints.value) {
    getCustomizationDraft(point.key).note = ''
    getCustomizationDraft(point.key).image = ''
  }
  activeCustomPoint.value = customPoints.value[0]?.key || ''
  activeCustomMapId.value = customPoints.value[0]?.image_id || customizationMapImages.value[0]?.id || ''
}

function customizationPayload() {
  const points = customizationItems.value.map(item => ({
    key: item.key,
    label: `${item.key}区`,
    title: item.title,
    position: item.position,
    size: item.size,
    craft: item.craft,
    code: item.code,
    fields: item.fields,
    extra_fields: item.extra_fields,
    image_id: item.image_id,
    map_image: item.map_image,
    map_title: item.map_title,
    left: item.left,
    top: item.top,
    note: item.note,
    image: item.image,
  }))
  if (!points.length) return null
  return {
    version: 1,
    map_image: customizationMapImages.value[0]?.url || customizationMapImage.value,
    map_images: customizationMapImages.value,
    summary: `定制 ${points.map(point => point.label).join('、')}`,
    points,
    created_at: new Date().toISOString(),
  }
}

async function saveCustomizationToCart() {
  const customization = customizationPayload()
  if (!customization) {
    ElMessage.info('请至少填写一个定制位置')
    return
  }
  if (await addToCart({ customization })) {
    customDialogVisible.value = false
  }
}

async function loadProduct(
  productId = effectiveProductId.value,
  { preserveSelections = false, preserveProductOrder = preserveSelections, followDefault = true } = {},
) {
  const sequence = ++productLoadSequence
  productRequestController?.abort()
  productRequestController = new AbortController()
  const { signal } = productRequestController
  failedProductRequest.value = null
  archiveDetailFailed.value = false
  loading.value = true
  introductionVideoRef.value?.pause()
  optionsReady.value = false
  basicOptionsReady.value = false
  optionalProductsLoading.value = false
  optionalProductsFailed.value = false
  currentImgIndex.value = 0
  archiveGallery.value = { cover: '', coverPreview: '', supplemental: [], supplementalPreviews: [], archiveProduct: null }
  optionalProductsById.value = {}
  accessoryParameterLoadSequence += 1
  accessoryParameterDetails.value = {}
  try {
    const res = await api.get(`/products/${productId}`, { inlineError: true, signal })
    if (!isCurrentProductLoad(sequence)) return
    if (!res?.data?.id) throw new Error('商品详情返回无效')
    rememberCommodityProductOrder(res.data, preserveProductOrder)
    product.value = res.data
    resetCustomizationDrafts()
    const loadedProductId = Number(res.data?.id)
    await enrichArchiveGallery(res.data, sequence)
    if (!isCurrentProductLoad(sequence)) return
    if (archiveDetailFailed.value) {
      optionsReady.value = true
      return
    }

    const showBasicOptionsEarly = isDesktopOptions.value
    if (showBasicOptionsEarly) {
      const initialProductId = initializeSelectedOptions({ preserve: preserveSelections })
      if (followDefault && !preserveSelections && initialProductId && initialProductId !== loadedProductId) {
        return loadProduct(initialProductId, { preserveProductOrder: true, followDefault: false })
      }
      basicOptionsReady.value = true
    }
    await loadOptionalProducts(sequence, signal)
    if (!isCurrentProductLoad(sequence)) return
    const initialProductId = initializeSelectedOptions({
      preserve: preserveSelections || showBasicOptionsEarly,
      archiveOptionsOnly: showBasicOptionsEarly,
    })
    // Mobile keeps its complete panel together while the accessory lookups finish.
    if (followDefault && !preserveSelections && initialProductId && initialProductId !== loadedProductId) {
      return loadProduct(initialProductId, { preserveProductOrder: true, followDefault: false })
    }
    basicOptionsReady.value = true
    optionsReady.value = true
  } catch {
    if (!isCurrentProductLoad(sequence)) return
    product.value = null
    failedProductRequest.value = { productId, preserveSelections, preserveProductOrder, followDefault }
  } finally {
    if (isCurrentProductLoad(sequence)) {
      loading.value = false
      nextTick(() => {
        if (!isCurrentProductLoad(sequence)) return
        initializeDetailSideWidth()
        observeParameterRange()
      })
    }
  }
}

function isCurrentProductLoad(sequence) {
  return detailMounted && productLoadSequence === sequence
}

function retryProductDetail() {
  const request = failedProductRequest.value
  if (request) return loadProduct(request.productId, request)
}

function initializeDetailSideWidth() {
  if (detailSideWidth.value) return
  const width = Math.round(overviewSection.value?.getBoundingClientRect?.().width || 0)
  if (width > 0) {
    detailSideWidth.value = Math.max(340, Math.round(width * 0.4))
  }
}

async function loadOptionalProducts(sequence, signal) {
  const groups = Array.isArray(archiveProduct.value?.optionalGroups)
    ? archiveProduct.value.optionalGroups
    : []
  const optionsById = new Map()
  for (const option of groups.flatMap(group => Array.isArray(group?.items) ? group.items : [])) {
    const id = optionalProductId(option)
    if (!id) continue
    if (!optionsById.has(id)) optionsById.set(id, [])
    optionsById.get(id).push(option)
  }
  const productIds = [...optionsById.keys()]
  if (!productIds.length) return
  optionalProductsLoading.value = true
  optionalProductsFailed.value = false
  try {
    const batches = []
    for (let offset = 0; offset < productIds.length; offset += 100) {
      batches.push(productIds.slice(offset, offset + 100))
    }
    const settled = await Promise.allSettled(batches.map(ids => loadOptionProductBatch(ids, optionsById, sequence, signal)))
    if (!isCurrentProductLoad(sequence)) return
    optionalProductsById.value = Object.fromEntries(settled.flatMap(result => (
      result.status === 'fulfilled' ? result.value.entries : []
    )))
    optionalProductsFailed.value = settled.some(result => result.status === 'rejected' || result.value.failed)
  } finally {
    if (isCurrentProductLoad(sequence)) optionalProductsLoading.value = false
  }
}

async function loadOptionProductBatch(ids, optionsById, sequence, signal) {
  let rows
  try {
    const response = await api.get('/products/options', {
      params: { product_archive_ids: ids.join(',') },
      inlineError: true,
      signal,
    })
    if (Array.isArray(response?.data)) {
      rows = new Map(response.data.map(row => [Number(row?.product_archive_id), row]))
    }
  } catch (error) {
    // During the staged rollout an older server may not know this route.
    if (![404, 405].includes(error?.response?.status)) throw error
  }
  if (!isCurrentProductLoad(sequence)) return { entries: [], failed: false }

  const results = await Promise.allSettled(ids.map(async id => {
    const product = rows ? rows.get(id) : await loadOptionProduct(id, signal)
    if (!isCurrentProductLoad(sequence)) return [id, null]
    if (hasPositiveProductPrice(product)) return [id, product]

    // Unsynced prices may still be available from the archive. Use the same
    // ID and retain the synchronized mall row for media and personal prices.
    const gallery = await loadProductArchiveGallery(id)
    if (!gallery.archiveProduct && 'errorStatus' in gallery && gallery.errorStatus !== 404) {
      throw new Error('配件档案暂时无法读取')
    }
    const priceInfo = gallery.archiveProduct?.priceInfo
    const enriched = priceInfo && typeof priceInfo === 'object' ? { ...product, priceInfo } : product
    const priceUnverified = !optionsById.get(id).every(option => hasExplicitOptionPrice(option, enriched))
    return [id, priceUnverified ? { ...enriched, priceUnverified } : enriched]
  }))
  return {
    entries: results.flatMap(result => result.status === 'fulfilled' && result.value[1] ? [result.value] : []),
    failed: results.some(result => result.status === 'rejected'),
  }
}

async function loadOptionProduct(archiveId, signal) {
  // Archive IDs and mall product IDs are independent.
  const response = await api.get('/products', {
    params: {
      product_archive_id: archiveId,
      source_only: 1,
      mall_price_context: true,
      view: 'summary',
      page: 1,
      page_size: 1,
    },
    inlineError: true,
    signal,
  })
  if (!Array.isArray(response?.data?.items)) throw new Error('配件列表返回无效')
  return response.data.items.find(row => Number(row?.product_archive_id) === archiveId)
}

async function retryOptionalProducts() {
  const sequence = productLoadSequence
  optionsReady.value = false
  await loadOptionalProducts(sequence, productRequestController?.signal)
  if (!isCurrentProductLoad(sequence)) return
  initializeSelectedOptions({ preserve: true, archiveOptionsOnly: true })
  optionsReady.value = true
}

async function enrichArchiveGallery(loadedProduct, sequence) {
  const archiveProductId = String(loadedProduct?.product_archive_id || '').trim()
  const gallery = await loadProductArchiveGallery(archiveProductId, {
    refresh: Boolean(archiveProductId),
  })
  if (!isCurrentProductLoad(sequence)) return
  archiveGallery.value = gallery
  const archiveProduct = gallery.archiveProduct
  archiveDetailFailed.value = Boolean(archiveProductId && !archiveProduct)
  if (!archiveProduct) return

  // The archive detail endpoint is the source of truth for basic product data.
  // Keep the mall response as a fallback so local/legacy products still render.
  const source = product.value || {}
  const path = [archiveProduct.productDomain, archiveProduct.levelTwo, archiveProduct.category]
    .map(value => String(value || '').trim())
    .filter(Boolean)
  product.value = {
    ...source,
    name: archiveProduct.shortName || source.name,
    full_name: archiveProduct.name || source.full_name,
    model: archiveProduct.model || source.model,
    brand: archiveProduct.brand || source.brand,
    unit: archiveProduct.unit || source.unit,
    kingdee_code: archiveProduct.kingdeeCode || source.kingdee_code,
    category_path: path.length ? path : source.category_path,
  }
}

async function loadSolutionContext() {
  if (!solutionPickMode.value || !solutionId.value) {
    solutionInfo.value = null
    return
  }
  const res = await api.get(`/solutions/${solutionId.value}`)
  solutionInfo.value = res.data
}

function archiveMeasurementSnapshot() {
  return buildArchiveMeasurementSnapshot(archiveProduct.value)
}

async function addToCart(options = {}) {
  if (!product.value || adding.value) return false
  if (directPurchaseBlocked.value) {
    ElMessage.info('附件产品不能在商城单独购买')
    return false
  }
  if (lecternLengthBlocked.value) {
    ElMessage.warning(lecternLengthMessage.value)
    return false
  }
  if (!configurationComplete.value) {
    ElMessage.info(optionsReady.value ? '请先重新读取可选配置' : '可选配置加载中，请稍后再试')
    return false
  }
  if (selectedOptionPriceUnavailable.value) {
    ElMessage.warning('请重新选择价格已确认的配件')
    return false
  }
  if (product.value.status !== 'active') {
    ElMessage.warning(`当前商品暂不可${addButtonText.value}`)
    return false
  }
  const invalidConstraint = currentBoardSpecConstraints.value.find(constraint => !constraint.options.some(option => option.key === selectedOptions[constraint.groupKey]))
  if (invalidConstraint) {
    ElMessage.warning(`请选择与当前规格对应的${invalidConstraint.label}`)
    return false
  }
  const missingGroups = missingRequiredOptionGroups()
  if (missingGroups.length) {
    ElMessage.warning(`请先完成必选配置：${missingGroups.join('、')}`)
    return false
  }
  const emptyCustomDimension = optionGroups.value.find(group => (
    isCustomDimensionSelected(group) && !isCustomDimensionComplete(group)
  ))
  if (emptyCustomDimension) {
    ElMessage.warning(`请完整填写${emptyCustomDimension.label}的长、高、厚`)
    return false
  }
  adding.value = true
  try {
    const selectedProduct = displayProduct.value
    const customSelection = isCustomProductSelection.value
    const sourceProductId = Number(fallbackCommodityProduct.value?.id || product.value?.id || 0) || null
    const persistedProductId = customSelection ? null : (Number(selectedProduct.id) || null)
    const optionCandidateProducts = optionCandidateProductsSnapshot()
    const snapshot = {
      image_url: customSelection ? '' : currentImg.value,
      // Keep the selected product's display fields in the option snapshot.
      // Updating an existing solution row replaces its snapshot directly, so
      // relying on the initial row's metadata would otherwise leave model and
      // brand empty after a selection is saved.
      name: selectedProduct.name || selectedProduct.short_name || '',
      short_name: selectedProduct.short_name || selectedProduct.name || '',
      full_name: selectedProduct.full_name || '',
      model: selectedProduct.model || '',
      brand: selectedProduct.brand || '',
      unit: selectedProduct.unit || '件',
      category_id: selectedProduct.category_id || null,
      category_name: selectedProduct.category_name || '',
      category_path: Array.isArray(selectedProduct.category_path) ? [...selectedProduct.category_path] : [],
      primary_category_name: selectedProduct.primary_category_name || selectedProduct.category_path?.[0] || '',
      product_archive_id: selectedProduct.product_archive_id || null,
      kingdeeCode: selectedProduct.kingdee_code || '',
      guide_price: Number(selectedProduct.guide_price || 0),
      cost_price: Number(selectedProduct.cost_price ?? selectedProduct.a1_price ?? 0) || 0,
      a1_price: Number(selectedProduct.a1_price ?? selectedProduct.cost_price ?? 0) || 0,
      a0_price: selectedProduct.a0_price,
      bom_price: selectedProduct.bom_price,
      salesperson_price: Number(selectedProduct.salesperson_price ?? selectedProduct.a1_price ?? selectedProduct.cost_price ?? 0) || 0,
      dealer_price: Number(selectedProduct.dealer_price ?? selectedProduct.guide_price ?? 0) || 0,
      ...(customSelection ? {} : archiveMeasurementSnapshot()),
      option_selection: selectedOptionSnapshot(),
      option_summary: selectedOptionSummary.value,
      option_price_delta: selectedOptionDelta.value,
      option_display_price_delta: selectedOptionDisplayDelta.value,
      ...(optionCandidateProducts.length ? { option_candidate_products: optionCandidateProducts } : {}),
      ...(customSelection
        ? {
            custom_option_product: true,
            price_status: 'pending',
            custom_option_source_product_id: sourceProductId,
            custom_option_inputs: { ...customOptionInputs },
            custom_parameter_text: customParameterText.value,
            archive_parameters: customParameterRows.value,
            specs: customParameterText.value,
            manual_product_ownership: '自有',
          }
        : {}),
      quote_customization: options.quoteCustomization || undefined,
      customization: options.customization || undefined,
    }
    if (optionPickerMode.value && props.solutionItemId) {
      emit('update-option', {
        itemId: props.solutionItemId,
        productId: persistedProductId,
        product: { ...selectedProduct },
        quantity: addQty.value,
        unitPrice: businessComputedPrice.value,
        snapshot,
      })
      ElMessage.success('选购已保存')
      emit('close')
      return true
    }
    if (optionPickerMode.value) {
      emit('select-option', {
        product: { ...selectedProduct },
        quantity: addQty.value,
        unitPrice: businessComputedPrice.value,
        snapshot,
      })
      if (!props.deferSelectionNotice) ElMessage.success('已完成选配并选择商品')
      emit('close')
      return true
    }
    if (props.solutionItemId) {
      await api.put(`/solution-items/${props.solutionItemId}`, {
        quantity: addQty.value,
        unit_price: businessComputedPrice.value,
        snapshot_json: snapshot,
      })
      ElMessage.success('选配已保存')
      return true
    }
    if (props.cartItemId) {
      await api.put(`/cart-items/${props.cartItemId}`, {
        quantity: addQty.value,
        unit_price: businessComputedPrice.value,
        snapshot_json: snapshot,
      })
      ElMessage.success('选配已保存')
      return true
    }
    if (solutionPickMode.value) {
      if (!solutionId.value) {
        ElMessage.warning(`缺少方案信息，无法${addButtonText.value}`)
        return false
      }
      await api.post('/solution-items', {
        solution_id: solutionId.value,
        product_id: persistedProductId,
        quantity: addQty.value,
        unit_price: businessComputedPrice.value,
        mall_price_context: true,
        discount: 1.0,
        cost_price: selectedProduct.cost_price ?? selectedProduct.a1_price,
        classroom_type: isProductBusiness.value ? null : targetClassroomPayload(),
        snapshot_json: snapshot,
      })
      ElMessage.success(isProductBusiness.value ? '已加入产品清单' : '已加入当前教室')
      return true
    }
    await api.post('/cart-items', {
      product_id: customSelection ? sourceProductId : persistedProductId,
      quantity: addQty.value,
      unit_price: businessComputedPrice.value,
      snapshot_json: snapshot,
    })
    ElMessage.success(options.customization || options.quoteCustomization ? '定制内容已保存到购物车' : '已加入购物车')
    return true
  } catch {
    // The shared API handler shows the request error. Keep the draft open.
    return false
  } finally {
    adding.value = false
  }
}

onMounted(() => {
  document.addEventListener('keydown', closeLecternLengthInfoOnEscape, true)
  window.addEventListener('beforeunload', protectCardCoverSave)
  loadProduct()
  loadSolutionContext()
  nextTick(() => {
    quickNavTarget.value = detailPageRef.value?.closest('.el-drawer') || detailPageRef.value
    initializeDetailSideWidth()
    observeParameterRange()
  })
})

watch(effectiveProductId, productId => { if (productId) loadProduct(productId) })

watch(isDesktopOptions, desktop => {
  if (!desktop || !optionsReady.value) return
  applyBoardQuantityConstraint()
  const nextProductId = reconcileBoardProductSelection()
  if (nextProductId && nextProductId !== Number(product.value?.id)) {
    loadProduct(nextProductId, { preserveSelections: true })
  }
})

watch(
  () => parameterBlocks.value.map(block => `${block.key}:${block.rows.length}:${block.loading}`).join('|'),
  () => nextTick(observeParameterRange),
)

onBeforeUnmount(() => {
  document.removeEventListener('keydown', closeLecternLengthInfoOnEscape, true)
  detailMounted = false
  productRequestController?.abort()
  window.removeEventListener('beforeunload', protectCardCoverSave)
  accessoryParameterLoadSequence += 1
  archiveAssetRequestSequence += 1
  cachedArchiveAsset = null
  introductionVideoRef.value?.pause()
  parameterRangeObserver?.disconnect()
  parameterRangeObserver = null
  parameterSizeObserver?.disconnect()
  parameterSizeObserver = null
})
</script>

<style scoped>
.price-unavailable { color: #94a3b8; }
.detail-page {
  position: relative;
  box-sizing: border-box;
  width: 100%;
  max-width: 1392px;
  margin: 0 auto;
  color: #111827;
}

.detail-content {
  min-width: 0;
}

.product-quick-nav {
  position: absolute;
  left: -88px;
  top: 96px;
  z-index: 1;
  display: flex;
  width: 112px;
  flex-direction: column;
  gap: 8px;
}

.product-quick-nav button {
  display: flex;
  min-height: 34px;
  width: 100%;
  align-items: center;
  gap: 7px;
  padding: 0 12px;
  border: 1px solid #bfdbfe;
  border-right: 0;
  border-radius: 8px 0 0 8px;
  background: rgba(255, 255, 255, 0.96);
  color: #1d4ed8;
  font-size: 12px;
  font-weight: 800;
  line-height: 1;
  cursor: pointer;
  box-shadow: 0 8px 18px rgba(15, 23, 42, 0.12);
  transition: transform 160ms ease, background 160ms ease, border-color 160ms ease, color 160ms ease, box-shadow 160ms ease;
}

.product-quick-nav button:hover {
  border-color: #2563eb;
  background: #2563eb;
  color: #fff;
  box-shadow: 0 12px 24px rgba(37, 99, 235, 0.22);
}

.product-quick-nav span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.top-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  min-height: 64px;
  margin-bottom: 12px;
  padding: 8px 14px 8px 8px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 1px 2px rgba(15, 23, 42, .05);
}

.back-btn,
.edit-btn {
  border-radius: 6px;
}

.top-copy {
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 8px;
}

.top-copy > div {
  min-width: 0;
  padding-left: 12px;
  border-left: 1px solid #e2e8f0;
}

.top-copy span,
.top-copy strong { display: block; }
.top-copy span { margin-bottom: 3px; color: #64748b; font-size: 11px; }
.top-copy strong { max-width: 520px; overflow: hidden; color: #1e293b; font-size: 14px; text-overflow: ellipsis; white-space: nowrap; }

.solution-context-strip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  margin-bottom: 14px;
  padding: 12px 14px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.05);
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

.context-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.context-actions :deep(.el-button) {
  margin-left: 0;
  border-radius: 7px;
  font-weight: 800;
}

.detail-main {
  box-sizing: border-box;
  width: 100%;
  display: grid;
  align-items: start;
  grid-template-columns: minmax(380px, 460px) minmax(0, 1fr);
  gap: 24px;
  padding: 20px;
  margin-bottom: 12px;
  border-radius: 8px;
  background: #fff;
  border: 1px solid #e2e8f0;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.05);
}

.detail-gallery {
  min-width: 0;
}

.gallery-main {
  position: relative;
  isolation: isolate;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  overflow: hidden;
  aspect-ratio: 4 / 3;
}

.detail-product-attribute-tag,
.option-product-attribute-tag {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 5px;
  color: #fff;
  font-weight: 800;
  line-height: 1;
  white-space: nowrap;
}

.detail-product-attribute-tag {
  position: absolute;
  top: 10px;
  left: 10px;
  z-index: 3;
  min-height: 25px;
  padding: 0 10px;
  font-size: 12px;
  pointer-events: none;
}

.option-choice .option-product-attribute-tag {
  flex: 0 0 auto;
  min-height: 20px;
  padding: 0 7px;
  font-size: 10px;
  font-weight: 800;
  overflow: visible;
}

.detail-product-attribute-tag.is-recommended,
.option-choice .option-product-attribute-tag.is-recommended { background: #2563eb; }

.detail-product-attribute-tag.is-economy,
.option-choice .option-product-attribute-tag.is-economy { background: #0f766e; }

.detail-product-attribute-tag.is-traffic,
.option-choice .option-product-attribute-tag.is-traffic { background: #00a653; }

.detail-product-attribute-tag.is-star,
.option-choice .option-product-attribute-tag.is-star { background: #e8320c; }

.gallery-main-arrow {
  position: absolute;
  z-index: 10;
  top: 50%;
  display: inline-flex;
  width: 42px;
  height: 64px;
  align-items: center;
  justify-content: center;
  padding: 0;
  transform: translateY(-50%);
  border: 1px solid #cbd5e1;
  border-radius: 9px;
  color: #1e3a5f;
  background: rgba(255, 255, 255, 0.96);
  box-shadow: 0 4px 14px rgba(15, 23, 42, 0.14);
  cursor: pointer;
  opacity: 1;
  pointer-events: auto;
  visibility: visible;
  transition: background 0.18s, color 0.18s, box-shadow 0.18s;
}

.gallery-main-arrow:hover {
  color: #1d4ed8;
  background: #fff;
  box-shadow: 0 6px 18px rgba(15, 23, 42, 0.2);
}

.gallery-main-arrow.is-left { left: 12px; }
.gallery-main-arrow.is-right { right: 12px; }

.gallery-img {
  position: relative;
  z-index: 0;
  width: 100%;
  height: 100%;
}

.gallery-image-disclaimer {
  position: absolute;
  right: 12px;
  bottom: 8px;
  left: 12px;
  z-index: 2;
  margin: 0;
  color: #9ca3af;
  font-size: 11px;
  font-weight: 400;
  line-height: 1.4;
  text-align: right;
  pointer-events: none;
}

.gallery-pl {
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #f1f5f9;
  color: #cbd5e1;
}

.gallery-thumbs {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 9px;
  margin-top: 12px;
}

.gallery-thumb {
  position: relative;
  display: flex;
  width: 100%;
  aspect-ratio: 4 / 3;
  min-width: 0;
  align-items: center;
  justify-content: center;
  border: 2px solid transparent;
  border-radius: 8px;
  padding: 0;
  background: #f8fafc;
  cursor: pointer;
  overflow: hidden;
  transition: border-color 0.2s, transform 0.2s;
}

.gallery-thumb-image {
  width: 100%;
  height: 100%;
}

.gallery-thumb:hover {
  border-color: #dbeafe;
  transform: translateY(-1px);
}

.gallery-thumb.on {
  border-color: #2563eb;
}

.gallery-more {
  border: 0;
  color: #fff;
  isolation: isolate;
}

.gallery-more :deep(.el-image) {
  width: 100%;
  height: 100%;
}

.gallery-more::after {
  position: absolute;
  z-index: 1;
  inset: 0;
  content: '';
  background: rgba(15, 23, 42, 0.55);
}

.gallery-more span {
  position: absolute;
  z-index: 2;
  color: #fff;
  font-size: 20px;
  font-weight: 850;
  line-height: 1;
}

.gallery-more.on {
  box-shadow: 0 0 0 2px #2563eb;
}

.mall-image-preview-overlay {
  position: fixed;
  z-index: 3000;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
  background: rgba(15, 23, 42, 0.62);
}

.mall-image-preview-dialog {
  display: flex;
  width: min(1280px, 94vw);
  height: min(860px, 90vh);
  min-height: 0;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid rgba(71, 85, 105, 0.35);
  border-radius: 8px;
  outline: none;
  background: #fff;
  box-shadow: 0 24px 60px rgba(15, 23, 42, 0.32);
}

.mall-image-preview-header {
  display: flex;
  min-height: 64px;
  flex: 0 0 auto;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 18px;
  border-bottom: 1px solid #e2e8f0;
  background: #fff;
}

.mall-image-preview-header > div {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.mall-image-preview-header strong {
  overflow: hidden;
  color: #0f172a;
  font-size: 16px;
  font-weight: 850;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.mall-image-preview-header span {
  overflow: hidden;
  color: #94a3b8;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.mall-image-preview-close {
  display: inline-flex;
  width: 32px;
  height: 32px;
  flex: 0 0 32px;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 6px;
  color: #94a3b8;
  background: transparent;
  cursor: pointer;
  font-size: 27px;
  line-height: 1;
}

.mall-image-preview-close:hover {
  color: #334155;
  background: #f1f5f9;
}

.mall-image-preview-stage {
  position: relative;
  display: flex;
  min-height: 0;
  flex: 1 1 auto;
  align-items: center;
  justify-content: center;
  padding: 20px 56px;
  background: #d7dbe1;
}

.mall-image-preview-main {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: contain;
}

.mall-image-preview-loading {
  position: absolute;
  top: 14px;
  left: 50%;
  transform: translateX(-50%);
  border-radius: 999px;
  padding: 5px 10px;
  color: #475569;
  background: rgba(255, 255, 255, 0.9);
  font-size: 11px;
}

.mall-image-preview-count {
  position: absolute;
  bottom: 18px;
  left: 50%;
  transform: translateX(-50%);
  border-radius: 6px;
  padding: 7px 13px;
  color: #fff;
  background: rgba(15, 23, 42, 0.72);
  font-size: 12px;
  font-weight: 800;
  line-height: 1;
}

.mall-image-preview-arrow {
  position: absolute;
  z-index: 1;
  top: 50%;
  display: inline-flex;
  width: 38px;
  height: 54px;
  align-items: center;
  justify-content: center;
  transform: translateY(-50%);
  border: 0;
  border-radius: 7px;
  color: #fff;
  background: rgba(15, 23, 42, 0.38);
  cursor: pointer;
  font-size: 36px;
  line-height: 1;
}

.mall-image-preview-arrow:hover {
  background: rgba(15, 23, 42, 0.68);
}

.mall-image-preview-arrow.is-left { left: 14px; }
.mall-image-preview-arrow.is-right { right: 14px; }

.mall-image-preview-strip {
  display: flex;
  min-height: 90px;
  flex: 0 0 auto;
  align-items: center;
  gap: 10px;
  overflow-x: auto;
  padding: 12px 18px;
  border-top: 1px solid #cbd5e1;
  background: #f1f5f9;
  scrollbar-width: thin;
}

.mall-image-preview-thumb {
  position: relative;
  display: flex;
  width: 92px;
  height: 68px;
  flex: 0 0 92px;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  border: 2px solid transparent;
  border-radius: 7px;
  padding: 0;
  background: #d7dbe1;
  box-shadow: 0 0 0 1px #cbd5e1;
  cursor: pointer;
  opacity: 0.78;
}

.mall-image-preview-thumb:hover,
.mall-image-preview-thumb.on {
  opacity: 1;
}

.mall-image-preview-thumb.on {
  border-color: #2563eb;
  box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.2);
}

.mall-image-preview-thumb img {
  width: 100%;
  height: 100%;
  object-fit: contain;
  pointer-events: none;
}

.mall-image-preview-thumb span {
  position: absolute;
  right: 3px;
  bottom: 3px;
  min-width: 17px;
  height: 17px;
  border-radius: 4px;
  padding: 0 4px;
  color: #fff;
  background: rgba(15, 23, 42, 0.72);
  font-size: 10px;
  font-weight: 800;
  line-height: 17px;
  text-align: center;
}

.detail-info {
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.info-header {
  margin-bottom: 18px;
}

.info-kicker {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 9px;
}

.info-kicker span {
  color: #2563eb;
  font-size: 12px;
  font-weight: 900;
}

.info-kicker em {
  padding: 2px 8px;
  border-radius: 999px;
  background: #f8fafc;
  color: #1d4ed8;
  font-size: 12px;
  font-style: normal;
  font-weight: 700;
}

.info-name {
  margin: 0 0 12px;
  color: #111827;
  font-size: 18px;
  font-weight: 400;
  line-height: 1.28;
}

.info-full-name {
  margin: -5px 0 12px;
  color: #64748b;
  font-size: 14px;
  line-height: 1.55;
}

.info-meta {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.meta-tag {
  padding: 5px 10px;
  border-radius: 5px;
  background: #f1f5f9;
  font-size: 12px;
  color: #475569;
  max-width: 180px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.meta-tag.muted {
  background: #f8fafc;
  color: #1d4ed8;
}

.sku-block {
  margin-bottom: 18px;
  padding: 14px;
  border-radius: 8px;
  background: #fff;
  border: 1px solid #e2e8f0;
}

.sku-row + .sku-row {
  margin-top: 12px;
}

.sku-title {
  display: block;
  font-size: 12px;
  color: #64748b;
  font-weight: 700;
  margin-bottom: 8px;
}

.sku-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.sku-pill {
  padding: 7px 14px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  font-size: 13px;
  color: #475569;
  cursor: pointer;
  transition: all 0.2s;
  user-select: none;
  background: #fff;
}

.sku-pill:hover {
  border-color: #dbeafe;
  color: #2563eb;
}

.sku-pill.sel {
  background: #2563eb;
  border-color: #2563eb;
  color: #fff;
  font-weight: 700;
}

.price-block {
  padding: 18px;
  margin-bottom: 18px;
  border-radius: 8px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
}

.price-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 12px;
}

.price-row {
  min-width: 0;
}

.price-label {
  display: block;
  margin-bottom: 4px;
  font-size: 13px;
  color: #64748b;
  font-weight: 700;
}

.price-num {
  color: #1d4ed8;
  font-size: 30px;
  font-weight: 700;
  line-height: 1;
  word-break: break-word;
}

.price-note {
  flex-shrink: 0;
  color: #1d4ed8;
  font-size: 12px;
  font-weight: 700;
  padding: 5px 9px;
  border-radius: 999px;
  background: rgba(255,255,255,0.72);
  border: 1px solid #64748b;
}

.price-selected {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  margin-bottom: 14px;
}

.sel-chip {
  font-size: 12px;
  padding: 4px 9px;
  background: #fff;
  border: 1px solid #cbd5e1;
  border-radius: 5px;
  color: #475569;
}

.custom-entry-card {
  display: flex;
  align-items: center;
  justify-content: flex-start;
  margin: 4px 0 16px;
}

.custom-point-title span,
.custom-standard span {
  display: block;
  color: #64748b;
  font-size: 12px;
  font-weight: 800;
}

.btn-custom {
  flex-shrink: 0;
  border-radius: 8px;
  border-color: #2563eb;
  color: #2563eb;
  font-weight: 900;
}

.btn-custom :deep(.el-icon) {
  margin-right: 5px;
}

.price-actions {
  display: flex;
  gap: 12px;
  align-items: center;
  flex-wrap: wrap;
}

.qty-input :deep(.el-input__wrapper) {
  border-radius: 8px;
}

.btn-add {
  min-width: 178px;
  background: #2563eb !important;
  border-color: #2563eb !important;
  color: #fff !important;
  border-radius: 8px;
  font-weight: 800;
  transition: all 0.2s;
}

.btn-add:hover {
  background: #1d4ed8 !important;
  border-color: #1d4ed8 !important;
}

.btn-quote-custom {
  border-radius: 8px;
  color: #2563eb;
  border-color: #bfdbfe;
  font-weight: 800;
}

.btn-cart {
  border-radius: 8px;
  font-weight: 800;
  color: #2563eb;
  border-color: #cbd5e1;
}

.archive-basics,
.detail-tabs {
  box-sizing: border-box;
  width: 100%;
  margin-top: 12px;
  padding: 18px 20px 22px;
  border-radius: 8px;
  background: #fff;
  border: 1px solid #e2e8f0;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.05);
}

.archive-section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 16px;
}

.archive-section-title {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 10px;
}

.archive-section-mark {
  width: 4px;
  height: 18px;
  flex-shrink: 0;
  border-radius: 2px;
  background: #2563eb;
}

.archive-section-head h2 {
  margin: 0;
  color: #0f172a;
  font-size: 17px;
  line-height: 1.3;
}

.section-collapse-button {
  display: inline-flex;
  min-width: 62px;
  height: 30px;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  gap: 5px;
  padding: 0 9px;
  border: 1px solid #dbe4f0;
  border-radius: 6px;
  background: #fff;
  color: #475569;
  font: inherit;
  font-size: 12px;
  font-weight: 700;
  cursor: pointer;
  transition: border-color 0.18s ease, background 0.18s ease, color 0.18s ease;
}

.section-collapse-button:hover {
  border-color: #93c5fd;
  background: #eff6ff;
  color: #1d4ed8;
}

.section-collapse-button:focus-visible {
  outline: 2px solid #93c5fd;
  outline-offset: 2px;
}

.archive-basics.is-collapsed .archive-section-head,
.detail-tabs.is-collapsed .tabs-head {
  margin-bottom: 0;
}

.detail-tabs.is-collapsed .tabs-head {
  padding-bottom: 0;
  border-bottom: 0;
}

.category-overview {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 18px;
}

.category-field {
  min-width: 0;
  padding: 12px;
  border: 1px solid #dbe4f0;
  border-radius: 8px;
  background: #f8fafc;
}

.category-field span,
.archive-info-grid dt {
  display: block;
  margin-bottom: 7px;
  color: #64748b;
  font-size: 12px;
  font-weight: 700;
}

.category-field strong {
  display: inline-block;
  max-width: 100%;
  padding: 3px 9px;
  overflow-wrap: anywhere;
  border: 1px solid #bfdbfe;
  border-radius: 5px;
  background: #eff6ff;
  color: #1d4ed8;
  font-size: 13px;
}

.archive-info-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 16px;
  margin: 0;
}

.archive-info-grid > div {
  min-width: 0;
  padding: 10px 0 12px;
  border-bottom: 1px solid #edf1f6;
}

.archive-info-grid > div.wide {
  grid-column: 1 / -1;
}

.archive-info-grid dt {
  margin: 0 0 5px;
}

.archive-info-grid dd {
  margin: 0;
  color: #334155;
  font-size: 14px;
  line-height: 1.65;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}

.tabs-head {
  min-width: 0;
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 18px;
  padding-bottom: 18px;
  margin-bottom: 22px;
  border-bottom: 1px solid #e2e8f0;
}

.tabs-kicker {
  margin-bottom: 5px;
  color: #2563eb;
  font-size: 12px;
  font-weight: 900;
}

.tabs-head h2 {
  margin: 0;
  color: #111827;
  font-size: 18px;
  font-weight: 700;
  line-height: 1.25;
}

.parameter-heading-row {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
}

.parameter-view-tabs {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px;
  border: 1px solid #dbe4f0;
  border-radius: 7px;
  background: #f8fafc;
}

.parameter-view-tabs button {
  min-height: 28px;
  padding: 0 11px;
  border: 0;
  border-radius: 5px;
  color: #64748b;
  background: transparent;
  font: inherit;
  font-size: 12px;
  font-weight: 800;
  cursor: pointer;
  transition: color .16s ease, background-color .16s ease, box-shadow .16s ease;
}

.parameter-view-tabs button:hover,
.parameter-view-tabs button:focus-visible {
  color: #1d4ed8;
  background: #eff6ff;
  outline: none;
}

.parameter-view-tabs button.active {
  color: #1d4ed8;
  background: #fff;
  box-shadow: 0 1px 3px rgba(15, 23, 42, .12);
}

.parameter-view-content {
  min-width: 0;
}

.archive-measurement-grid,
.archive-resource-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.archive-detail-field {
  display: grid;
  min-width: 0;
  min-height: 66px;
  align-content: center;
  gap: 8px;
  padding: 12px 14px;
  border: 1px solid #e2e8f0;
  border-radius: 7px;
  background: #fbfdff;
}

.archive-detail-field > span {
  color: #64748b;
  font-size: 12px;
  font-weight: 800;
}

.archive-detail-field > strong {
  min-width: 0;
  overflow: hidden;
  color: #1e3a5f;
  font-size: 14px;
  font-weight: 850;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.archive-resource-links {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.archive-resource-links a {
  display: inline-flex;
  min-height: 26px;
  align-items: center;
  padding: 0 9px;
  border: 1px solid #bfdbfe;
  border-radius: 5px;
  color: #1d4ed8;
  background: #eff6ff;
  font-size: 11px;
  font-weight: 800;
  text-decoration: none;
}

.archive-resource-links a:hover {
  border-color: #93c5fd;
  background: #dbeafe;
}

.archive-parameter-table {
  --archive-parameter-min-width: 840px;
  overflow: hidden;
  border: 1px solid #dbe4f0;
  border-radius: 8px;
  counter-reset: scheme-parameter tender-parameter bid-parameter;
}

.archive-parameter-block {
  min-width: var(--archive-parameter-min-width);
  counter-reset: scheme-parameter tender-parameter bid-parameter;
}

.accessory-parameter-heading {
  margin: 0;
  padding: 12px 14px;
  border-top: 1px solid var(--el-border-color-light);
  background: var(--el-color-primary-light-9);
  color: var(--el-color-primary);
  font-size: 13px;
  font-weight: 600;
}

.accessory-parameter-message {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 14px;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}

.accessory-parameter-message.is-error {
  color: var(--el-color-danger);
}

.parameter-copy-button:disabled {
  cursor: default;
  opacity: 0.5;
}

.archive-parameter-columns,
.archive-parameter-row {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
}

.archive-parameter-columns {
  background: #f8fafc;
  color: #475569;
  font-size: 13px;
}

.archive-parameter-columns strong,
.archive-parameter-row > div {
  min-width: 0;
  padding: 12px 14px;
  border-right: 0;
}

.archive-parameter-columns strong {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.parameter-copy-button {
  display: inline-flex;
  min-width: 44px;
  height: 24px;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  border: 1px solid #bfdbfe;
  border-radius: 6px;
  padding: 0 8px;
  color: #1d4ed8;
  background: #eff6ff;
  font: inherit;
  font-size: 12px;
  font-weight: 600;
  line-height: 1;
  cursor: pointer;
  transition: border-color 150ms ease, background 150ms ease;
}

.parameter-copy-button:hover {
  border-color: #93c5fd;
  background: #dbeafe;
}

.archive-parameter-row {
  color: #334155;
  font-size: 14px;
  line-height: 1.75;
  white-space: pre-wrap;
  word-break: break-word;
}

.parameter-list {
  margin: 0;
  padding: 0;
  white-space: normal;
  list-style: none;
}

.parameter-list li {
  position: relative;
  margin: 0 0 2px;
  padding: 4px 0 4px 30px;
  color: #334155;
  line-height: 1.45;
}

.parameter-list.is-scheme li { counter-increment: scheme-parameter; }
.parameter-list.is-tender li { counter-increment: tender-parameter; }
.parameter-list.is-bid li { counter-increment: bid-parameter; }

.parameter-list li:last-child {
  margin-bottom: 0;
}

.parameter-list li::before {
  position: absolute;
  top: 4px;
  left: 4px;
  display: inline-flex;
  width: 18px;
  height: 18px;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background: #e8f1ff;
  color: #2563eb;
  font-size: 11px;
  font-weight: 700;
  line-height: 1;
}

.parameter-list.is-scheme li::before { content: counter(scheme-parameter); }
.parameter-list.is-tender li::before { content: counter(tender-parameter); }
.parameter-list.is-bid li::before { content: counter(bid-parameter); }

.tabs-nav {
  max-width: 100%;
  display: flex;
  gap: 6px;
  padding: 4px;
  border: 1px solid #e2e8f0;
  border-radius: 7px;
  background: #f1f5f9;
  overflow-x: auto;
}

.tab-item {
  appearance: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  min-height: 34px;
  padding: 7px 12px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  font-size: 14px;
  font-weight: 800;
  color: #64748b;
  cursor: pointer;
  transition: all 0.2s;
  user-select: none;
  white-space: nowrap;
}

.tab-item:hover {
  background: rgba(255, 255, 255, 0.62);
}

.tab-item .el-icon {
  font-size: 15px;
}

.tab-item.on {
  color: #1d4ed8;
  background: #fff;
  box-shadow: 0 8px 18px rgba(19, 84, 122, 0.12);
}

.tab-panel {
  box-sizing: border-box;
  width: 100%;
  min-width: 0;
  min-height: 180px;
}

.content-panel {
  box-sizing: border-box;
  width: 100%;
  padding: 20px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
}

.panel-title {
  margin-bottom: 12px;
  color: #334155;
  font-size: 15px;
  font-weight: 900;
}

.rich-copy {
  color: #475569;
  font-size: 15px;
  line-height: 1.9;
}

.rich-copy p {
  margin: 0;
}

.rich-copy p + p {
  margin-top: 10px;
}

.param-grid {
  width: 100%;
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}

.param-card {
  min-width: 0;
  padding: 15px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
  transition: border-color 0.2s, transform 0.2s, box-shadow 0.2s;
}

.param-card:hover {
  border-color: #64748b;
  box-shadow: 0 10px 22px rgba(15, 23, 42, 0.06);
  transform: translateY(-1px);
}

.param-card span,
.internal-card span,
.internal-note span {
  display: block;
  margin-bottom: 7px;
  color: #64748b;
  font-size: 12px;
  font-weight: 800;
}

.param-card strong {
  display: block;
  color: #111827;
  font-size: 15px;
  font-weight: 900;
  line-height: 1.5;
  word-break: break-word;
}

.guide-list {
  width: 100%;
  display: grid;
  gap: 10px;
}

.guide-card {
  display: grid;
  grid-template-columns: 32px minmax(0, 1fr);
  gap: 12px;
  align-items: flex-start;
  padding: 14px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
}

.guide-card span {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border-radius: 8px;
  background: #f8fafc;
  color: #2563eb;
  font-size: 13px;
  font-weight: 900;
}

.guide-card p {
  margin: 4px 0 0;
  color: #475569;
  font-size: 14px;
  line-height: 1.75;
  word-break: break-word;
}

.guide-file-card {
  min-width: 0;
  display: grid;
  grid-template-columns: 36px minmax(0, 1fr) auto;
  gap: 12px;
  align-items: center;
  padding: 14px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
}

.guide-file-card > .el-icon {
  width: 36px;
  height: 36px;
  padding: 9px;
  border-radius: 8px;
  color: #2563eb;
  background: #f8fafc;
  box-sizing: border-box;
}

.guide-file-card div {
  min-width: 0;
  display: grid;
  gap: 4px;
}

.guide-file-card strong {
  min-width: 0;
  overflow: hidden;
  color: #111827;
  font-size: 14px;
  font-weight: 900;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.guide-file-card small {
  color: #64748b;
  font-size: 12px;
  font-weight: 800;
}

.guide-file-card a {
  padding: 6px 11px;
  border: 1px solid #cbd5e1;
  border-radius: 7px;
  color: #2563eb;
  font-size: 13px;
  font-weight: 900;
  text-decoration: none;
  background: #f8fafc;
}

.internal-panel {
  width: 100%;
  display: grid;
  gap: 14px;
}

.internal-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}

.internal-card,
.internal-note {
  min-width: 0;
  padding: 16px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
}

.internal-card.accent {
  border-color: #64748b;
  background: #f8fafc;
}

.internal-card strong {
  display: block;
  color: #111827;
  font-size: 18px;
  font-weight: 900;
  line-height: 1.45;
  word-break: break-word;
}

.internal-card.accent strong {
  color: #e11d48;
  font-family: 'Inter', 'SF Mono', Consolas, monospace;
}

.internal-note p {
  margin: 0;
  color: #475569;
  font-size: 14px;
  line-height: 1.8;
  white-space: pre-wrap;
  word-break: break-word;
}

.spec-table {
  max-width: 760px;
}

.custom-dialog :deep(.el-dialog) {
  max-width: calc(100vw - 32px);
  border-radius: 8px;
  overflow: hidden;
}

.custom-dialog :deep(.el-dialog__header) {
  margin: 0;
  padding: 18px 22px;
  border-bottom: 1px solid #e2e8f0;
}

.custom-dialog :deep(.el-dialog__title) {
  color: #111827;
  font-size: 18px;
  font-weight: 900;
}

.custom-dialog :deep(.el-dialog__body) {
  padding: 18px 22px;
  background: #f8fafc;
}

.custom-dialog :deep(.el-dialog__footer) {
  padding: 14px 22px 18px;
  border-top: 1px solid #e2e8f0;
}

.custom-workspace {
  display: grid;
  grid-template-columns: minmax(0, 1.45fr) minmax(320px, 0.95fr);
  gap: 16px;
  align-items: stretch;
}

.custom-map-card,
.custom-editor {
  min-width: 0;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 12px 28px rgba(15, 23, 42, 0.05);
}

.custom-map-card {
  padding: 14px;
}

.custom-map-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}

.custom-map-head span {
  display: block;
  color: #2563eb;
  font-size: 12px;
  font-weight: 900;
}

.custom-map-head strong {
  display: block;
  margin-top: 4px;
  color: #111827;
  font-size: 15px;
  font-weight: 900;
}

.custom-map {
  position: relative;
  width: 100%;
  overflow: hidden;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #f1f5f9;
}

.custom-map img {
  display: block;
  width: 100%;
  aspect-ratio: 16 / 10;
  object-fit: cover;
}

.custom-map-tabs {
  display: flex;
  gap: 8px;
  margin-top: 10px;
  overflow-x: auto;
  padding-bottom: 2px;
}

.custom-map-tabs button {
  display: grid;
  grid-template-columns: 52px minmax(74px, 1fr);
  align-items: center;
  gap: 8px;
  flex: 0 0 168px;
  min-width: 0;
  padding: 6px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
  color: #111827;
  text-align: left;
  cursor: pointer;
}

.custom-map-tabs button.active {
  border-color: #2563eb;
  background: #f8fafc;
  color: #1d4ed8;
  box-shadow: 0 8px 18px rgba(19, 84, 122, 0.1);
}

.custom-map-tabs img {
  width: 52px;
  height: 36px;
  object-fit: cover;
  border-radius: 6px;
  background: #f1f5f9;
}

.custom-map-tabs span {
  overflow: hidden;
  font-size: 12px;
  font-weight: 900;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.custom-hotspot {
  position: absolute;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  transform: translate(-50%, -50%);
  border: 2px solid #fff;
  border-radius: 999px;
  background: #2563eb;
  color: #fff;
  font-size: 14px;
  font-weight: 900;
  cursor: pointer;
  box-shadow: 0 10px 22px rgba(15, 23, 42, 0.24);
  transition: transform 0.18s, background 0.18s, box-shadow 0.18s;
}

.custom-hotspot:hover,
.custom-hotspot.active {
  transform: translate(-50%, -50%) scale(1.12);
  background: #e11d48;
  box-shadow: 0 12px 26px rgba(225, 29, 72, 0.28);
}

.custom-hotspot.filled {
  background: #1d4ed8;
}

.custom-hotspot.active.filled {
  background: #e11d48;
}

.custom-editor {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 14px;
}

.custom-point-title {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.custom-point-title strong {
  color: #111827;
  font-size: 17px;
  font-weight: 900;
  line-height: 1.4;
}

.custom-standard {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.custom-standard div {
  min-width: 0;
  padding: 10px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #f8fafc;
}

.custom-standard strong {
  display: block;
  margin-top: 5px;
  color: #0f172a;
  font-size: 13px;
  font-weight: 900;
  line-height: 1.35;
  word-break: break-word;
}

.custom-note {
  margin: 0;
  padding: 10px 12px;
  border-radius: 8px;
  background: #f8fafc;
  color: #475569;
  font-size: 13px;
  line-height: 1.65;
}

.custom-upload {
  display: grid;
  gap: 10px;
}

.custom-upload label {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  min-height: 40px;
  border: 1px dashed #dbeafe;
  border-radius: 8px;
  background: #fff;
  color: #2563eb;
  font-size: 13px;
  font-weight: 900;
  cursor: pointer;
}

.custom-image-drop {
  width: 100%;
  min-height: 42px;
}

.custom-image-drop :deep(span) {
  color: #2563eb;
  font-size: 13px;
  font-weight: 900;
}

.custom-upload input {
  display: none;
}

.custom-preview {
  display: grid;
  grid-template-columns: 96px minmax(0, 1fr);
  gap: 10px;
  align-items: center;
  padding: 10px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #f8fafc;
}

.custom-preview :deep(.el-image) {
  width: 96px;
  height: 64px;
  border-radius: 7px;
  border: 1px solid #e2e8f0;
  cursor: zoom-in;
}

.custom-preview button {
  justify-self: start;
  padding: 6px 10px;
  border: 1px solid #fecdd3;
  border-radius: 7px;
  background: #fff;
  color: #be123c;
  font-size: 12px;
  font-weight: 800;
  cursor: pointer;
}

.custom-list {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 8px;
  margin-top: auto;
}

.custom-list button {
  min-width: 0;
  padding: 9px 7px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
  cursor: pointer;
  text-align: center;
  transition: border-color 0.18s, background 0.18s;
}

.custom-list button.active {
  border-color: #2563eb;
  background: #f8fafc;
}

.custom-list span,
.custom-list strong {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.custom-list span {
  color: #0f172a;
  font-size: 13px;
  font-weight: 900;
}

.custom-list strong {
  margin-top: 4px;
  color: #64748b;
  font-size: 12px;
}

@media (max-width: 980px) {
  .detail-content {
    margin-left: 0;
  }

  .product-quick-nav {
    position: absolute;
    left: 10px;
    right: 10px;
    top: 64px;
    z-index: 3;
    float: none;
    width: auto;
    flex-direction: row;
    margin-bottom: 10px;
    padding: 6px;
    box-sizing: border-box;
    border-bottom: 1px solid #dbe4f0;
    background: rgba(241, 245, 249, 0.96);
  }

  .product-quick-nav button {
    width: auto;
    flex: 1;
    justify-content: center;
  }

  .category-overview {
    grid-template-columns: 1fr;
  }

  .solution-context-strip {
    align-items: flex-start;
    flex-direction: column;
  }

  .context-actions {
    width: 100%;
    justify-content: flex-end;
    flex-wrap: wrap;
  }

  .detail-main {
    grid-template-columns: 1fr;
    padding: 18px;
  }

  .gallery-main {
    max-height: 520px;
  }

  .price-head {
    align-items: flex-start;
    flex-direction: column;
  }

  .tabs-head {
    align-items: stretch;
    flex-direction: column;
  }

  .tabs-head .section-collapse-button {
    align-self: flex-end;
  }

  .parameter-heading-row {
    align-items: flex-start;
    flex-direction: column;
    gap: 10px;
  }

  .parameter-view-tabs {
    max-width: 100%;
    overflow-x: auto;
  }

  .tabs-nav {
    width: 100%;
  }

  .tab-item {
    flex: 1;
  }

  .param-grid,
  .internal-grid,
  .archive-parameter-columns,
  .archive-parameter-row,
  .archive-measurement-grid,
  .archive-resource-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .custom-workspace {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 640px) {
  .archive-basics,
  .detail-tabs {
    padding: 16px;
  }

  .archive-info-grid {
    grid-template-columns: 1fr;
  }

  .archive-info-grid > div.wide {
    grid-column: auto;
  }

  .top-bar {
    align-items: center;
  }

  .top-copy > div { display: none; }

  .context-actions {
    display: grid;
    grid-template-columns: 1fr 1fr;
  }

  .context-actions :deep(.el-button) {
    width: 100%;
  }

  .spec-list {
    grid-template-columns: 1fr;
  }

  .tabs-head h2 {
    font-size: 20px;
  }

  .tabs-nav {
    display: grid;
    grid-template-columns: 1fr 1fr;
  }

  .tab-item {
    min-width: 0;
  }

  .param-grid,
  .internal-grid,
  .archive-parameter-columns,
  .archive-parameter-row,
  .archive-measurement-grid,
  .archive-resource-grid {
    grid-template-columns: 1fr;
  }

.price-actions,
.btn-add,
.btn-cart {
    width: 100%;
  }

  .custom-point-title {
    align-items: stretch;
    flex-direction: column;
  }

  .custom-standard,
  .custom-list {
    grid-template-columns: 1fr;
  }

  .custom-preview {
    grid-template-columns: 1fr;
  }
}

/* Product detail prototype: compact commerce-style summary and option panel. */
.product-summary-bar {
  min-height: 60px;
  margin-bottom: 10px;
  padding: 7px 12px 7px 6px;
  gap: 12px;
  border-radius: 6px;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
}

.product-summary-bar .back-btn {
  display: inline-flex;
  width: 34px;
  height: 34px;
  flex: 0 0 34px;
  align-items: center;
  justify-content: center;
  margin: 0;
  padding: 0;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  color: #0f172a;
}

.product-summary-bar .back-btn:hover {
  border-color: #93c5fd;
  color: #1d4ed8;
  background: #eff6ff;
}

.product-summary-copy {
  min-width: 0;
  flex: 1 1 auto;
}

.product-summary-copy h1 {
  min-width: 0;
  margin: 0 0 3px;
  overflow: hidden;
  color: #111827;
  font-size: 19px;
  font-weight: 850;
  line-height: 1.2;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.product-summary-tags {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 5px;
  overflow: hidden;
}

.product-summary-tags span {
  max-width: 130px;
  overflow: hidden;
  padding: 2px 6px;
  border-radius: 3px;
  color: #475569;
  background: #f1f5f9;
  font-size: 9px;
  line-height: 1.2;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.product-summary-tags .summary-status {
  color: #1d4ed8;
  background: #eff6ff;
}

.product-summary-actions {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  gap: 12px;
}

.summary-price {
  color: #ef4444;
  font-size: 25px;
  font-weight: 850;
  line-height: 1;
  white-space: nowrap;
}

.summary-qty {
  width: 86px;
}

.summary-qty :deep(.el-input-number__decrease),
.summary-qty :deep(.el-input-number__increase) {
  width: 24px;
}

.summary-qty :deep(.el-input__wrapper) {
  min-height: 30px;
  padding: 0 25px;
  border-radius: 4px;
  box-shadow: 0 0 0 1px #e2e8f0 inset;
}

.summary-add {
  min-width: 126px;
  height: 36px;
  border-radius: 18px;
  font-size: 13px;
  font-weight: 800;
}

.detail-main {
  grid-template-columns: minmax(320px, 400px) minmax(0, 1fr);
  gap: 24px;
  padding: 12px 20px 20px;
  border-radius: 6px;
}

.gallery-main {
  aspect-ratio: 4 / 3;
  border-color: #eef2f7;
  background: #fff;
}

.gallery-main-arrow {
  width: 34px;
  height: 48px;
  border-color: #e2e8f0;
  border-radius: 6px;
  opacity: 0;
}

.gallery-main:hover .gallery-main-arrow,
.gallery-main-arrow:focus-visible {
  opacity: 1;
}

.gallery-main-arrow.is-left { left: 8px; }
.gallery-main-arrow.is-right { right: 8px; }

.gallery-thumbs {
  gap: 8px;
  margin-top: 8px;
}

.gallery-video {
  display: block;
  width: 100%;
  height: 100%;
  background: #0f172a;
  object-fit: contain;
}

.gallery-video-empty {
  display: flex;
  height: 100%;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  color: #64748b;
  font-size: 13px;
}

.gallery-video-empty button {
  border: 0;
  background: transparent;
  color: #2563eb;
  cursor: pointer;
  font: inherit;
}

.gallery-view-switch {
  display: flex;
  width: 100%;
  justify-content: center;
  gap: 20px;
  margin-top: 10px;
  margin-bottom: 8px;
}

.gallery-view-switch button {
  display: inline-flex;
  box-sizing: border-box;
  flex: 0 1 156px;
  min-width: 0;
  height: 44px;
  align-items: center;
  justify-content: center;
  gap: 7px;
  padding: 0 12px;
  border: 0;
  border-radius: 999px;
  background: #f5f7fc;
  color: #475569;
  font: inherit;
  font-size: 17px;
  font-weight: 400;
  white-space: nowrap;
  cursor: pointer;
}

.gallery-view-switch button:hover:not(.active) {
  background: #eff6ff;
}

.gallery-view-switch button.active {
  background: #2563eb;
  color: #fff;
}

.gallery-view-switch button:focus-visible,
.gallery-video-empty button:focus-visible {
  outline: 2px solid #2563eb;
  outline-offset: 2px;
}

.gallery-basics {
  margin-top: 12px;
  margin-bottom: 0;
  padding: 16px 30px 18px;
  border: 0;
  border-radius: 4px;
  background: #fff;
  box-shadow: 0 2px 14px rgba(15, 23, 42, 0.025);
}

.gallery-basics .archive-section-head {
  margin-bottom: 14px;
  align-items: center;
}

.gallery-basics .archive-section-mark,
.gallery-basics .section-collapse-button {
  display: none;
}

.gallery-basics .archive-section-title {
  gap: 0;
}

.gallery-basics .archive-section-head h2 {
  color: #1f2937;
  font-size: 16px;
  font-weight: 500;
}

.gallery-basics-category {
  margin: 0 0 18px;
  overflow: hidden;
  color: #b5bac2;
  font-size: 13px;
  line-height: 1.4;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.gallery-basics-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px 34px;
  margin: 0;
}

.gallery-basics-grid > div {
  display: grid;
  min-width: 0;
  grid-template-columns: auto minmax(0, 1fr);
  align-items: baseline;
  gap: 12px;
}

.gallery-basics-grid > div.wide {
  grid-column: 1 / -1;
}

.gallery-basics-grid dt,
.gallery-basics-grid dd {
  min-width: 0;
  margin: 0;
  font-size: 13px;
  line-height: 1.45;
}

.gallery-basics-grid dt {
  color: #8b929c;
  white-space: nowrap;
}

.gallery-basics-grid dd {
  overflow: hidden;
  color: #1f2937;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.gallery-basics-grid > div.is-package-size dd {
  overflow: visible;
  text-overflow: clip;
  white-space: normal;
  overflow-wrap: anywhere;
}

.gallery-thumb {
  border-radius: 5px;
  background: #fff;
}

.detail-info {
  box-sizing: border-box;
  min-height: 0;
  padding: 2px 0 0;
  scrollbar-color: #cbd5e1 transparent;
  scrollbar-width: thin;
}

.detail-info::-webkit-scrollbar { width: 6px; }
.detail-info::-webkit-scrollbar-track { background: transparent; }
.detail-info::-webkit-scrollbar-thumb { border-radius: 999px; background: #cbd5e1; }

.embedded-product-summary {
  margin-bottom: 16px;
  padding-bottom: 12px;
  border-bottom: 1px solid #eef2f7;
}

.embedded-product-summary .info-header {
  margin-bottom: 0;
}

.option-panel {
  display: grid;
  gap: 16px;
  min-width: 0;
}

.option-loading-state {
  display: flex;
  min-height: 126px;
  align-items: center;
  justify-content: center;
  gap: 9px;
  border: 1px solid #edf2f7;
  border-radius: 6px;
  color: #94a3b8;
  background: #fbfdff;
  font-size: 12px;
}

.option-loading-spinner {
  width: 16px;
  height: 16px;
  border: 2px solid #dbeafe;
  border-top-color: #2563eb;
  border-radius: 50%;
  animation: option-loading-spin 0.8s linear infinite;
}

.option-loading-state.compact {
  min-height: 40px;
  margin-top: 8px;
}

@keyframes option-loading-spin {
  to { transform: rotate(360deg); }
}

.option-empty-state {
  display: flex;
  min-height: 84px;
  align-items: center;
  justify-content: center;
  margin-bottom: 4px;
  border: 1px dashed #dbe4f0;
  border-radius: 6px;
  color: #94a3b8;
  background: #f8fafc;
  font-size: 12px;
}

.option-group {
  min-width: 0;
}

.option-group-content + .option-group-content {
  margin-top: 16px;
}

.option-group-head {
  display: flex;
  min-width: 0;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 7px;
}

.option-group-head h2 {
  min-width: 0;
  margin: 0;
  overflow: hidden;
  color: #334155;
  font-size: 13px;
  font-weight: 850;
  line-height: 1.3;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.option-group-head span {
  flex: 0 0 auto;
  color: #ef4444;
  font-size: 11px;
}

.option-choice-list {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px;
  align-content: start;
}

.option-choice {
  display: flex;
  min-width: 0;
  min-height: 36px;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 10px;
  border: 1px solid #cbd5e1;
  border-radius: 5px;
  color: #334155;
  background: #fff;
  cursor: pointer;
  font: inherit;
  text-align: left;
  transition: border-color 150ms ease, background 150ms ease, color 150ms ease;
}

.option-choice.selected {
  border-color: #2563eb;
  color: #1d4ed8;
  background: #eff6ff;
}

.option-choice:disabled,
.option-choice.disabled {
  border-color: #e5e7eb;
  color: #cbd5e1;
  background: #f8fafc;
  cursor: not-allowed;
  opacity: 0.72;
}

.option-choice:disabled span,
.option-choice.disabled span {
  color: #cbd5e1;
}

.option-choice span {
  min-width: 0;
  overflow: hidden;
  font-size: 12px;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.option-choice .option-selection-box,
.option-multiple .option-selection-box {
  display: inline-flex;
  width: 16px;
  height: 16px;
  min-width: 16px;
  flex: 0 0 16px;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  border: 1px solid #b8c5d4;
  border-radius: 3px;
  color: transparent;
  background: #fff;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
  transition: border-color 150ms ease, background-color 150ms ease, color 150ms ease, box-shadow 150ms ease;
}

.option-choice:hover:not(:disabled) .option-selection-box,
.option-multiple:hover .option-selection-box {
  border-color: #6b9df5;
}

.option-choice .option-selection-box.checked,
.option-multiple .option-selection-box.checked {
  border-color: #2563eb;
  color: #fff;
  background: #2563eb;
  box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.1);
}

.option-choice:disabled .option-selection-box,
.option-choice.disabled .option-selection-box {
  border-color: #dbe2ea;
  background: #f1f5f9;
  box-shadow: none;
}

.option-choice .option-product-media,
.option-multiple .option-product-media {
  display: inline-flex;
  width: 32px;
  height: 28px;
  flex: 0 0 32px;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  border-radius: 3px;
  background: #f8fafc;
}

.option-product-media.is-clickable {
  cursor: pointer;
}

.option-choice .option-product-media {
  width: 36px;
  height: 32px;
  flex-basis: 36px;
}

.option-product-media img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: contain;
}

.option-product-placeholder {
  display: block;
  width: 13px;
  height: 13px;
  border-radius: 2px;
  background: #d8dee8;
}

.option-choice .option-choice-label {
  flex: 1 1 auto;
  font-size: 12px;
  font-weight: 700;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.option-choice em,
.option-multiple em {
  flex: 0 0 auto;
  color: #ef4444;
  font-size: 10px;
  font-style: normal;
  font-weight: 800;
  white-space: nowrap;
}

.option-swatch-list {
  display: flex;
  align-items: center;
  gap: 22px;
  min-height: 42px;
  padding: 0 10px;
}

.option-swatch {
  display: inline-flex;
  width: 36px;
  height: 36px;
  align-items: center;
  justify-content: center;
  padding: 0;
  border: 0;
  border-radius: 50%;
  background: transparent;
  cursor: pointer;
}

.option-swatch span {
  display: block;
  width: 23px;
  height: 23px;
  border: 2px solid transparent;
  border-radius: 50%;
  background: var(--swatch-color);
  box-shadow: 0 0 0 1px rgba(15, 23, 42, 0.08);
  transition: box-shadow 150ms ease, transform 150ms ease;
}

.option-swatch:hover span,
.option-swatch.selected span {
  box-shadow: 0 0 0 2px #fff, 0 0 0 4px #2563eb;
  transform: scale(1.02);
}

.option-multiple-list {
  display: grid;
  gap: 5px;
  align-content: start;
}

.option-multiple {
  display: flex;
  min-width: 0;
  min-height: 34px;
  align-items: center;
  gap: 8px;
  padding: 5px 10px;
  border: 1px solid #cbd5e1;
  border-radius: 5px;
  color: #475569;
  background: #fff;
  cursor: pointer;
  font: inherit;
  text-align: left;
  transition: border-color 150ms ease, background 150ms ease;
}

.option-multiple.selected {
  border-color: #2563eb;
  color: #1d4ed8;
  background: #eff6ff;
}

.option-action-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 2px;
}

.option-action-row :deep(.el-button) {
  margin-left: 0;
  min-height: 34px;
}

.option-multiple strong {
  min-width: 0;
  flex: 1 1 auto;
  overflow: hidden;
  color: #475569;
  font-size: 12px;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.embedded-price-actions {
  margin-top: 18px;
  padding-top: 14px;
  border-top: 1px solid #eef2f7;
}

.embedded-price-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}

.embedded-price-row span {
  color: #64748b;
  font-size: 12px;
  font-weight: 700;
}

.embedded-price-row strong {
  color: #ef4444;
  font-size: 25px;
  font-weight: 850;
}

.mall-archive-sections {
  display: grid;
  gap: 12px;
  margin-top: 12px;
}

.mall-archive-section {
  min-width: 0;
  padding: 18px 20px 22px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.05);
}

.mall-archive-section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  margin-bottom: 16px;
  padding-bottom: 12px;
  border-bottom: 1px solid #e2e8f0;
}

.mall-archive-section-title {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 8px;
  color: #2563eb;
}

.mall-archive-section-title > span {
  width: 4px;
  height: 18px;
  flex: 0 0 4px;
  border-radius: 2px;
  background: #2563eb;
}

.mall-archive-section-title h2 {
  margin: 0;
  color: #1e293b;
  font-size: 16px;
  font-weight: 650;
  line-height: 1.3;
}

.mall-archive-category-grid,
.mall-archive-field-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px 12px;
}

.mall-archive-category-grid {
  margin-bottom: 12px;
}

.mall-archive-category-field,
.mall-archive-field {
  display: grid;
  min-width: 0;
  gap: 6px;
  padding: 10px 12px;
  border: 1px solid #e2e8f0;
  border-radius: 7px;
  background: #fbfdff;
}

.mall-archive-category-field span,
.mall-archive-field span {
  color: #64748b;
  font-size: 12px;
  font-weight: 700;
}

.mall-archive-category-field strong,
.mall-archive-field strong {
  min-width: 0;
  overflow: hidden;
  color: #334155;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.5;
  overflow-wrap: anywhere;
}

.mall-archive-field.wide {
  grid-column: 1 / -1;
}

.mall-archive-empty,
.mall-certificate-empty {
  padding: 28px 12px;
  color: #94a3b8;
  font-size: 13px;
  text-align: center;
}

.mall-archive-link-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 18px;
}

.mall-archive-link-field {
  min-width: 0;
  border-bottom: 1px solid #e2e8f0;
}

.mall-archive-link-desktop {
  display: flex;
  min-width: 0;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-height: 44px;
  padding: 6px 2px;
}

.mall-archive-link-desktop > span:first-child {
  min-width: 0;
  color: #334155;
  font-size: 13px;
  font-weight: 600;
  overflow-wrap: anywhere;
}

.mall-archive-link-desktop a,
.mall-archive-link-desktop button {
  flex: 0 0 auto;
  border: 0;
  padding: 0;
  color: #2563eb;
  background: transparent;
  font: inherit;
  font-size: 13px;
  font-weight: 600;
  text-decoration: none;
  cursor: pointer;
}

.mall-archive-link-desktop a:hover,
.mall-archive-link-desktop button:hover { text-decoration: underline; }
.mall-archive-link-desktop a:focus-visible,
.mall-archive-link-desktop button:focus-visible { outline: 2px solid #2563eb; outline-offset: 3px; }
.mall-archive-link-desktop button:disabled { color: #94a3b8; cursor: wait; text-decoration: none; }
.mall-archive-link-unavailable { color: #94a3b8; font-size: 13px; }
.mall-archive-link-mobile { display: none; }

.mall-archive-link-mobile input {
  box-sizing: border-box;
  width: 100%;
  min-height: 36px;
  border: 1px solid #dbe4f0;
  border-radius: 6px;
  padding: 0 10px;
  color: #334155;
  background: #fff;
  font: inherit;
  font-size: 12px;
  outline: none;
}

.mall-archive-link-actions {
  display: flex;
  flex: 0 0 auto;
  gap: 6px;
}

.mall-archive-link-actions button,
.mall-archive-link-actions a {
  display: inline-flex;
  min-height: 26px;
  align-items: center;
  justify-content: center;
  border: 1px solid #bfdbfe;
  border-radius: 6px;
  padding: 0 8px;
  color: #2563eb;
  background: #eff6ff;
  font: inherit;
  font-size: 11px;
  font-weight: 700;
  text-decoration: none;
  white-space: nowrap;
  cursor: pointer;
}

.mall-archive-link-actions a {
  border-color: #bbf7d0;
  color: #059669;
  background: #ecfdf5;
}

.mall-certificate-table-wrap {
  overflow-x: auto;
  border: 1px solid #e2e8f0;
  border-radius: 7px;
  scrollbar-width: thin;
  scrollbar-color: #b8c6d8 transparent;
}

.mall-certificate-table-wrap::-webkit-scrollbar {
  height: 4px;
}

.mall-certificate-table-wrap::-webkit-scrollbar-track {
  background: transparent;
}

.mall-certificate-table-wrap::-webkit-scrollbar-thumb {
  border-radius: 999px;
  background: #b8c6d8;
}

.mall-certificate-table {
  width: 100%;
  min-width: 720px;
  border-collapse: collapse;
  color: #475569;
  font-size: 12px;
}

.mall-certificate-table th,
.mall-certificate-table td {
  padding: 10px 12px;
  border-bottom: 1px solid #eef2f7;
  text-align: left;
  white-space: nowrap;
}

.mall-certificate-table th {
  color: #64748b;
  background: #f8fafc;
  font-weight: 700;
}

.mall-certificate-table th:first-child,
.mall-certificate-table td:first-child,
.mall-certificate-table th:nth-child(3),
.mall-certificate-table td:nth-child(3),
.mall-certificate-table th:nth-child(4),
.mall-certificate-table td:nth-child(4),
.mall-certificate-table th:nth-child(5),
.mall-certificate-table td:nth-child(5) {
  text-align: center;
}

.mall-certificate-table tr:last-child td {
  border-bottom: 0;
}

.mall-certificate-table a,
.mall-certificate-table button {
  border: 0;
  padding: 0;
  color: #2563eb;
  background: transparent;
  font: inherit;
  font-weight: 700;
  text-decoration: none;
  cursor: pointer;
}

.mall-certificate-table button:disabled { color: #94a3b8; cursor: wait; }

@media (max-width: 980px) {
  .mall-archive-category-grid,
  .mall-archive-field-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 540px) {
  .mall-archive-section {
    padding: 15px;
  }

  .mall-archive-category-grid,
  .mall-archive-field-grid,
  .mall-archive-link-grid {
    grid-template-columns: 1fr;
  }

  .mall-archive-link-grid { gap: 10px 12px; }

  .mall-archive-field.wide {
    grid-column: auto;
  }

  .mall-archive-link-desktop { display: none; }
  .mall-archive-link-mobile { display: block; }
  .mall-archive-link-field { padding: 12px; border: 1px solid #e2e8f0; border-radius: 7px; background: #f8fafc; }
  .mall-archive-link-mobile > div { display: flex; min-width: 0; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 8px; }
  .mall-archive-link-mobile > div > span { min-width: 0; overflow: hidden; color: #64748b; font-size: 12px; font-weight: 700; text-overflow: ellipsis; white-space: nowrap; }
}

@media (max-width: 980px) {
  .product-summary-actions {
    gap: 8px;
  }

  .summary-price {
    font-size: 21px;
  }

  .summary-add {
    min-width: 108px;
  }

  .detail-main {
    grid-template-columns: minmax(280px, 0.88fr) minmax(260px, 1.12fr);
    gap: 16px;
    padding: 8px 14px 18px;
  }

  .option-panel {
    gap: 14px;
  }
}

@media (max-width: 540px) {
  .product-summary-bar {
    flex-wrap: wrap;
    padding-right: 8px;
  }

  .product-summary-copy {
    flex-basis: calc(100% - 52px);
  }

  .product-summary-actions {
    width: 100%;
    justify-content: flex-end;
    padding-left: 46px;
  }

  .summary-price {
    margin-right: auto;
  }

  .detail-main {
    gap: 18px;
    padding: 12px;
  }

  .detail-info {
    height: auto !important;
    max-height: none !important;
    overflow: visible !important;
  }

  .gallery-basics {
    padding: 14px 16px 16px;
  }

  .option-choice-list {
    grid-template-columns: 1fr;
  }

  .option-multiple-list {
    max-height: 360px;
    overflow-y: auto;
  }
}

/* Product detail split layout: the left archive area scrolls independently;
   the right summary/options/actions column remains pinned.  The side width
   is captured once at the initial 40% proportion so resizing the drawer only
   gives space back to the left column. */
.detail-page,
.detail-content {
  height: calc(100dvh - 84px);
  min-height: 0;
}

.detail-content {
  display: flex;
  min-height: 0;
  flex-direction: column;
}

.product-summary-bar {
  flex: 0 0 auto;
  min-height: 48px;
  margin-bottom: 10px;
}

.detail-main {
  display: grid;
  flex: 1 1 0;
  min-height: 0;
  height: 0;
  align-items: stretch;
  grid-template-columns: minmax(0, 1fr) var(--detail-info-width, clamp(340px, 40%, 620px));
  gap: 0;
  overflow: hidden;
  padding: 0;
}

.detail-gallery {
  min-width: 0;
  min-height: 0;
  overflow-x: hidden;
  overflow-y: auto;
  padding: 16px 20px 22px;
  scrollbar-width: thin;
  scrollbar-color: #cbd5e1 transparent;
}

.detail-gallery-pane {
  position: relative;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
}

.detail-gallery-pane > .detail-gallery {
  box-sizing: border-box;
  height: 100%;
}

.detail-gallery::-webkit-scrollbar,
.detail-info-scroll::-webkit-scrollbar {
  width: 4px;
}

.detail-gallery::-webkit-scrollbar-track,
.detail-info-scroll::-webkit-scrollbar-track {
  background: transparent;
}

.detail-gallery::-webkit-scrollbar-thumb,
.detail-info-scroll::-webkit-scrollbar-thumb {
  border-radius: 999px;
  background: #cbd5e1;
}

.detail-info {
  box-sizing: border-box;
  min-width: 0;
  min-height: 0;
  height: 100% !important;
  max-height: none !important;
  overflow: hidden !important;
  display: flex;
  flex-direction: column;
  padding: 16px 20px 18px;
  border-left: 1px solid #e2e8f0;
  background: #fff;
}

.detail-info-header {
  display: flex;
  flex: 0 0 auto;
  min-width: 0;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
  padding-bottom: 14px;
  border-bottom: 1px solid #eef2f7;
}

.detail-info-summary {
  min-width: 0;
  flex: 1 1 auto;
}

.detail-info-top-price {
  display: flex;
  flex: 0 0 auto;
  min-width: 92px;
  align-self: stretch;
  align-items: center;
  padding-top: 0;
  white-space: nowrap;
}

.detail-info-top-price strong {
  color: #ef4444;
  font-size: 28px;
  font-weight: 850;
  line-height: 1;
}

.detail-info-top-price strong.price-unavailable {
  color: #94a3b8;
  font-size: 16px;
}

.detail-info-scroll {
  min-width: 0;
  min-height: 0;
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  /* All option groups share one scroll track. The footer remains outside this
     area so the quantity and cart controls never cover the last option. */
  overflow-x: hidden;
  overflow-y: auto;
  padding: 16px 2px 14px 0;
  scrollbar-gutter: stable;
  scrollbar-width: thin;
  scrollbar-color: #cbd5e1 transparent;
}

.accessory-detail-notice {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  margin-top: 2px;
  border: 1px solid #fecaca;
  border-radius: 7px;
  background: #fff7f7;
  padding: 14px;
  color: #b42318;
}

.accessory-detail-notice + .option-panel {
  margin-top: 12px;
}

.accessory-detail-notice > svg {
  flex: 0 0 auto;
  margin-top: 1px;
}

.accessory-detail-notice strong {
  display: block;
  font-size: 15px;
  font-weight: 750;
  line-height: 22px;
}

.accessory-detail-notice p {
  margin: 5px 0 0;
  color: #7f1d1d;
  font-size: 12px;
  line-height: 1.65;
}

.detail-info-scroll > .option-panel {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-height: 0;
  flex: 0 0 auto;
  overflow: visible;
}

.detail-info-scroll .option-group.is-accessory-group {
  /* Keep each group at its content height. Allowing these items to shrink
     makes the next heading overlap the previous group's option cards. */
  flex: 0 0 auto;
  min-height: max-content;
  display: flex;
  flex-direction: column;
}

/* Accessory choices are the only potentially long part of the fixed right
   column.  Keep the product summary and other fields visible while allowing
   this list to scroll in a compact track. */
.detail-info-scroll .option-multiple-list {
  max-height: none;
  min-height: 0;
  flex: 0 0 auto;
  overflow: visible;
  padding-right: 0;
}

.detail-info-scroll .option-multiple-list::-webkit-scrollbar {
  display: none;
}

.detail-info-footer {
  flex: 0 0 auto;
  min-width: 0;
  padding-top: 14px;
  border-top: 1px solid #eef2f7;
}

.detail-info-footer .custom-entry-card {
  margin-bottom: 10px;
}

.detail-info-footer .price-actions {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 8px;
}

.detail-info-footer .qty-input {
  flex: 0 0 118px;
}

.detail-info-footer .btn-add {
  min-width: 0;
  flex: 1 1 auto;
}

.detail-info-footer .btn-cart {
  flex: 0 0 auto;
}

.gallery-main.is-custom-product {
  border-style: dashed;
  border-color: #cbd5e1;
  background: #f8fafc;
}

.custom-product-placeholder {
  display: flex;
  width: 100%;
  height: 100%;
  align-items: center;
  justify-content: center;
  flex-direction: column;
  gap: 7px;
  color: #94a3b8;
  text-align: center;
}

.custom-product-placeholder strong {
  color: #64748b;
  font-size: 17px;
  font-weight: 700;
}

.custom-product-placeholder span {
  font-size: 12px;
}

.option-choice-list .custom-product-choice {
  grid-column: 1 / -1;
  justify-content: center;
  border-style: dashed;
  color: #1d4ed8;
  background: #eff6ff;
  cursor: default;
}

.custom-product-choice-dot {
  width: 7px;
  height: 7px;
  flex: 0 0 7px;
  border-radius: 50%;
  background: #2563eb;
}

.option-choice-list .custom-product-choice .option-choice-label {
  flex: 0 1 auto;
  color: #1d4ed8;
  text-align: center;
}

.custom-option-input {
  display: grid;
  grid-template-columns: 64px minmax(0, 1fr);
  align-items: center;
  gap: 8px;
  margin-top: 10px;
}

.custom-option-input-label {
  color: #475569;
  font-size: 12px;
  font-weight: 700;
}

.custom-dimension-inputs {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
  min-width: 0;
}

.custom-dimension-field {
  position: relative;
  display: grid;
  grid-template-columns: 18px minmax(78px, 1fr);
  align-items: center;
  gap: 5px;
  min-width: 0;
  color: #64748b;
  font-size: 12px;
}

.custom-dimension-field > b {
  position: absolute;
  right: -12px;
  color: #94a3b8;
  font-size: 13px;
  font-weight: 500;
}

.custom-dimension-field :deep(.el-input__wrapper) {
  min-height: 34px;
  border-radius: 5px;
  box-shadow: 0 0 0 1px #cbd5e1 inset;
}

.custom-dimension-field :deep(.el-input__wrapper.is-focus) {
  box-shadow: 0 0 0 1px #2563eb inset;
}

.custom-dimension-unit {
  color: #94a3b8;
  font-size: 11px;
}

.custom-dimension-hint {
  grid-column: 2;
  color: #94a3b8;
  font-size: 11px;
  line-height: 1.4;
}

@media (max-width: 720px) {
  .custom-option-input {
    grid-template-columns: 1fr;
  }

  .custom-dimension-inputs {
    grid-template-columns: 1fr;
    gap: 7px;
  }

  .custom-dimension-field > b {
    display: none;
  }

  .custom-dimension-hint {
    grid-column: 1;
  }
}

.mall-archive-sections {
  margin-top: 14px;
}

/* A mirror scrollbar stays at the bottom of the left viewport while the
   parameter section is in view. It is synchronized with the table's hidden
   native scrollbar, so the user can move the three columns at any point. */
.archive-parameter-scrollbar {
  position: absolute;
  right: 20px;
  bottom: 0;
  left: 20px;
  z-index: 8;
  height: 8px;
  margin: 0;
  overflow-x: auto;
  overflow-y: hidden;
  border-radius: 999px;
  background: #f8fafc;
  opacity: 0;
  pointer-events: none;
  scrollbar-width: thin;
  scrollbar-color: #b8c6d8 transparent;
}

.archive-parameter-scrollbar.is-visible {
  opacity: 1;
  pointer-events: auto;
}

.archive-parameter-scrollbar::-webkit-scrollbar {
  height: 6px;
}

.archive-parameter-scrollbar::-webkit-scrollbar-track {
  border-radius: 999px;
  background: transparent;
}

.archive-parameter-scrollbar::-webkit-scrollbar-thumb {
  border-radius: 999px;
  background: #b8c6d8;
}

.archive-parameter-scrollbar-spacer {
  height: 1px;
}

/* Keep the three parameter columns readable after the drawer is resized. The
   section scrolls horizontally instead of squeezing long Chinese text into
   narrow, tall cards. */
.archive-parameter-table {
  overflow-x: auto;
  overflow-y: hidden;
  scrollbar-width: none;
}

.archive-parameter-table::-webkit-scrollbar {
  height: 0;
}

.archive-parameter-columns,
.archive-parameter-row {
  min-width: var(--archive-parameter-min-width);
  grid-template-columns: repeat(3, minmax(280px, 1fr));
}

.archive-parameter-columns {
  position: sticky;
  top: 0;
  z-index: 2;
}

.archive-parameter-row > div {
  vertical-align: top;
}

.parameter-list li {
  min-height: 36px;
  font-size: 13px;
  line-height: 1.55;
  overflow-wrap: anywhere;
}

@media (max-width: 860px) {
  .detail-page,
  .detail-content {
    height: auto;
  }

  .detail-main {
    display: block;
    height: auto;
    flex: 0 0 auto;
    overflow: visible;
  }

  .detail-gallery {
    overflow-x: hidden;
    overflow-y: visible;
    padding: 14px;
  }

  .detail-info {
    height: auto !important;
    max-height: none !important;
    overflow: visible !important;
    border-top: 1px solid #e2e8f0;
    border-left: 0;
    padding: 16px 14px 18px;
  }

  .detail-info-scroll {
    overflow: visible;
  }
}

@media (max-width: 540px) {
  .detail-info-header {
    gap: 8px;
  }

  .detail-info-top-price strong {
    font-size: 23px;
  }

  .detail-info-footer .price-actions {
    flex-wrap: wrap;
  }

  .detail-info-footer .qty-input,
  .detail-info-footer .btn-add,
  .detail-info-footer .btn-cart {
    flex: 1 1 100%;
    width: 100%;
  }

}

/* A product opened from a solution row is an information surface, not an
   option picker. With the right column removed, let the archive area use the
   complete drawer width while keeping its existing scroll behavior. */
.detail-main.is-view-only {
  grid-template-columns: minmax(0, 1fr);
}
.screen-option-model { display: none; }
.option-choice .lectern-length-note {
  font-size: var(--el-font-size-extra-small);
}
/* Lectern-only notice metrics; other product option cards retain their layout. */
.lectern-length-choice {
  --lectern-info-target: 36px;
  position: relative;
  min-width: 0;
}
.lectern-length-choice .is-lectern-length-unsupported {
  width: 100%;
  height: 100%;
  padding-right: var(--lectern-info-target);
  opacity: 1;
  color: var(--el-text-color-secondary);
  background: var(--el-fill-color-light);
  border-color: var(--el-border-color);
}
.lectern-length-choice .is-lectern-length-unsupported.selected {
  border-color: var(--el-color-primary);
}
.lectern-length-choice .option-choice:disabled .option-choice-label {
  color: var(--el-text-color-secondary);
  white-space: normal;
  overflow: visible;
}
.lectern-length-info {
  position: absolute;
  top: 50%;
  right: 0;
  transform: translateY(-50%);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--lectern-info-target);
  height: var(--lectern-info-target);
  padding: 0;
  border: 0;
  border-radius: var(--el-border-radius-base);
  background: transparent;
  color: var(--el-text-color-secondary);
  cursor: help;
}
.lectern-length-info:hover,
.lectern-length-info:focus-visible {
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
}
.lectern-length-info:focus-visible {
  outline: 2px solid var(--el-color-primary);
  outline-offset: -2px;
}
.lectern-length-status {
  display: flex;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 6px;
  padding: 8px;
  border-radius: var(--el-border-radius-base);
  background: var(--el-fill-color-light);
  color: var(--el-text-color-secondary);
  font-size: var(--el-font-size-extra-small);
  line-height: 1.5;
}
.lectern-length-status > svg {
  flex: 0 0 auto;
  margin-top: 1px;
}
.lectern-length-status > span {
  flex: 1;
  min-width: 0;
}
.lectern-length-status :deep(.el-button) {
  font-size: inherit;
  padding: 0;
  height: auto;
  min-height: 0;
}
@media (pointer: coarse) {
  .lectern-length-choice { --lectern-info-target: 44px; }
}
.option-choice.is-lectern-length-unavailable .option-selection-box:not(.checked) :deep(svg) {
  visibility: hidden;
}
.recommended-size-note { display: none; }
@media (min-width: 768px) {
  .option-choice .recommended-size-note {
    display: inline;
    margin-left: 3px;
    color: #2563eb;
    font-size: 12px;
    font-weight: 700;
  }
  .option-choice .screen-option-model {
    display: block;
    margin-top: 4px;
    font-size: 12px;
    color: var(--el-text-color-secondary);
    overflow-wrap: anywhere;
  }
}
</style>
