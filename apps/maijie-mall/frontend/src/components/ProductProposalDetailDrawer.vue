<script setup>
import { computed, ref } from 'vue'
import { MessageSquareText, X } from '@lucide/vue'
import { PlatformDetailDrawer } from '@platform-ui'
import { mallProductRequirementDisplayTitle, mallProductRequirementImageUrl, mallProductRequirementStage } from '../utils/productFeedback'

const props = defineProps({ record: { type: Object, default: null } })
const emit = defineEmits(['close'])
const previewing = ref(false)
const product = computed(() => ({ product_archive_id: props.record?.productArchiveId }))
const imageUrl = attachment => mallProductRequirementImageUrl(props.record, attachment, product.value)
function formatTime(value) {
  return value && !Number.isNaN(Date.parse(value))
    ? new Date(value).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false }) : '—'
}
</script>

<template>
  <PlatformDetailDrawer :open="Boolean(record)" labelled-by="product-proposal-title" :suspended="previewing" @close="emit('close')">
    <div v-if="record" class="proposal-detail">
      <header class="proposal-detail-header">
        <span class="proposal-detail-icon"><MessageSquareText :size="20" aria-hidden="true" /></span>
        <div class="proposal-detail-heading">
          <h2 id="product-proposal-title">{{ mallProductRequirementDisplayTitle(record) }}</h2>
          <p>{{ record.requirementNo }} · {{ mallProductRequirementStage(record.stage) }}</p>
        </div>
        <button type="button" class="proposal-close" aria-label="关闭产品提议详情" @click="emit('close')"><X :size="20" /></button>
      </header>
      <div class="proposal-detail-body">
        <section class="proposal-detail-section">
          <h3>提议信息</h3>
          <dl class="proposal-fields">
            <div><dt>{{ record.productScopeLevel && record.productScopeLevel !== 'product' ? '对应分类' : '对应产品' }}</dt><dd>{{ record.mallProductName || record.product?.name || '—' }}</dd></div>
            <div><dt>提议范围</dt><dd>{{ record.productScopeLevel && record.productScopeLevel !== 'product' ? '分类提议' : '具体产品' }}</dd></div>
            <div v-if="record.mallProductModel"><dt>型号</dt><dd>{{ record.mallProductModel }}</dd></div>
            <div><dt>提交人</dt><dd>{{ record.createdByName || record.createdByUserId || '—' }}</dd></div>
            <div><dt>负责人</dt><dd>{{ record.owner || '未分配' }}</dd></div>
            <div><dt>提交时间</dt><dd>{{ formatTime(record.createdAt) }}</dd></div>
            <div><dt>更新时间</dt><dd>{{ formatTime(record.updatedAt) }}</dd></div>
          </dl>
        </section>
        <section v-if="record.stage === '已驳回'" class="proposal-detail-section">
          <h3>驳回原因</h3><p>{{ record.rejectionReason || '未填写原因' }}</p>
        </section>
        <section class="proposal-detail-section"><h3>需求描述</h3><p>{{ record.description || '未填写' }}</p></section>
        <section class="proposal-detail-section"><h3>预期结果</h3><p>{{ record.expectedOutcome || '未填写' }}</p></section>
        <section v-if="record.attachments?.length" class="proposal-detail-section">
          <h3>附件</h3>
          <ul class="proposal-attachments">
            <li v-for="attachment in record.attachments" :key="attachment.id">
              <el-image v-if="imageUrl(attachment)" :src="imageUrl(attachment)" :preview-src-list="[imageUrl(attachment)]"
                :alt="attachment.name || '提议图片'" fit="cover" preview-teleported hide-on-click-modal
                @show="previewing = true" @close="previewing = false">
                <template #error><span>图片加载失败</span></template>
              </el-image>
              <span>{{ attachment.name }}</span>
            </li>
          </ul>
        </section>
      </div>
      <footer class="proposal-detail-footer"><el-button @click="emit('close')">关闭</el-button></footer>
    </div>
  </PlatformDetailDrawer>
</template>

<style scoped>
.proposal-detail { --detail-gap: 16px; display: flex; flex-direction: column; height: 100%; min-height: 0; color: var(--el-text-color-primary); font-size: 14px; background: var(--el-fill-color-light); }
.proposal-detail-header { display: flex; align-items: center; gap: 12px; padding: var(--detail-gap); background: var(--el-bg-color); border-bottom: 1px solid var(--el-border-color); }
.proposal-detail-icon { display: grid; place-items: center; flex-shrink: 0; width: 40px; height: 40px; border-radius: 50%; color: var(--el-color-primary); background: var(--el-color-primary-light-9); }
.proposal-detail-heading { min-width: 0; flex: 1; }
.proposal-detail-heading h2 { margin: 0; font-size: 17px; overflow-wrap: anywhere; }
.proposal-detail-heading p { margin: 6px 0 0; font-size: 12px; color: var(--el-text-color-secondary); }
.proposal-close { display: grid; place-items: center; width: 36px; height: 36px; flex-shrink: 0; border: 0; border-radius: 50%; color: var(--el-text-color-secondary); background: transparent; }
.proposal-close:hover { background: var(--el-fill-color-light); }
.proposal-detail-body { display: flex; flex: 1; min-height: 0; flex-direction: column; gap: var(--detail-gap); padding: var(--detail-gap); overflow-y: auto; }
.proposal-detail-section { padding: var(--detail-gap); border: 1px solid var(--el-border-color); border-radius: var(--el-border-radius-base); background: var(--el-bg-color); box-shadow: var(--el-box-shadow-lighter); }
.proposal-detail-section h3 { margin: 0 0 14px; padding-left: 9px; border-left: 3px solid var(--el-color-primary); font-size: 13px; }
.proposal-detail-section p { margin: 0; white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.7; }
.proposal-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--detail-gap); margin: 0; }
.proposal-fields dt { margin-bottom: 5px; font-size: 12px; color: var(--el-text-color-secondary); }
.proposal-fields dd { margin: 0; overflow-wrap: anywhere; }
.proposal-attachments { display: flex; flex-wrap: wrap; gap: 12px; margin: 0; padding: 0; list-style: none; }
.proposal-attachments li { display: grid; gap: 6px; max-width: 100%; overflow-wrap: anywhere; font-size: 12px; }
.proposal-attachments .el-image { width: 120px; height: 90px; border-radius: var(--el-border-radius-base); border: 1px solid var(--el-border-color); }
.proposal-detail-footer { display: flex; justify-content: center; padding: 12px; border-top: 1px solid var(--el-border-color); background: var(--el-bg-color); }
</style>
