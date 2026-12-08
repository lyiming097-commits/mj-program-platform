<script setup>
import { onMounted, ref, shallowRef } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { GitCompareArrows, GitPullRequest, UserRound } from 'lucide-vue-next'
import api from '../../api'
import { createUnsavedPromptBeforeClose } from '../../utils/unsavedChanges'
import SolutionDiffDialog from './SolutionDiffDialog.vue'

const loading = shallowRef(false)
const reviewingId = shallowRef(null)
const versions = ref([])
const diffVisible = shallowRef(false)
const diffLoading = shallowRef(false)
const diffData = ref({ changes: [] })

function formatDate(value) {
  return value ? new Date(value).toLocaleString('zh-CN', { hour12: false }) : '--'
}

async function loadReviews() {
  loading.value = true
  try {
    const res = await api.get('/solution-reviews')
    versions.value = res.data || []
  } finally {
    loading.value = false
  }
}

async function showDiff(version) {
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

async function review(version, decision) {
  let comment = ''
  try {
    if (decision === 'reject') {
      const result = await ElMessageBox.prompt('请清楚说明需要修改的内容。', `驳回 V${version.version_no}`, {
        confirmButtonText: '确认驳回', cancelButtonText: '取消',
        inputValidator: value => Boolean(String(value || '').trim()) || '请填写驳回原因',
        beforeClose: createUnsavedPromptBeforeClose({
          message: '当前填写的驳回原因尚未提交，退出后将不会保留。',
        }),
      })
      comment = String(result.value || '').trim()
    } else {
      await ElMessageBox.confirm(`通过后，V${version.version_no} 将成为该项目当前使用方案。`, '确认通过？', {
        confirmButtonText: '通过', cancelButtonText: '取消', type: 'success',
      })
    }
  } catch {
    return
  }
  reviewingId.value = version.id
  try {
    await api.post(`/solutions/${version.id}/review`, { decision, comment })
    versions.value = versions.value.filter(item => item.id !== version.id)
    ElMessage.success(decision === 'approve' ? '版本已通过并生效' : '版本已驳回')
  } finally {
    reviewingId.value = null
  }
}

onMounted(loadReviews)
</script>

<template>
  <section class="review-workbench">
    <header class="review-header">
      <div><span>VERSION REVIEW</span><h1>方案版本审核</h1><p>审核提交内容与基线版本的差异，通过后自动成为项目当前方案</p></div>
      <strong>{{ versions.length }}<small>待审核</small></strong>
    </header>
    <div v-loading="loading" class="review-list">
      <article v-for="version in versions" :key="version.id" class="review-card">
        <div class="version-mark"><GitPullRequest :size="20" /><b>V{{ version.version_no }}</b></div>
        <div class="review-copy">
          <span>{{ version.customer_name }}</span>
          <h2>{{ version.opportunity_name }}</h2>
          <p>{{ version.change_description || '未填写版本说明' }}</p>
          <div><span><UserRound :size="13" />{{ version.submitted_by_name || version.created_by_name || '--' }}</span><span>{{ formatDate(version.submitted_at) }}</span><span>{{ version.base_version_no != null ? `基于 V${version.base_version_no}` : '初始版本' }}</span></div>
        </div>
        <div class="review-actions">
          <el-button plain @click="showDiff(version)"><GitCompareArrows :size="15" />查看 Diff</el-button>
          <el-button type="danger" plain :loading="reviewingId === version.id" @click="review(version, 'reject')">驳回</el-button>
          <el-button type="success" :loading="reviewingId === version.id" @click="review(version, 'approve')">通过并生效</el-button>
        </div>
      </article>
      <div v-if="!versions.length && !loading" class="review-empty"><GitPullRequest :size="30" /><strong>暂无待审核版本</strong><span>业务人员提交新版本后会出现在这里</span></div>
    </div>
    <SolutionDiffDialog v-model="diffVisible" :loading="diffLoading" :diff-data="diffData" title="提交内容对比" />
  </section>
</template>

<style scoped>
.review-workbench { min-height: 0; display: flex; flex: 1; flex-direction: column; gap: 12px; }
.review-header { min-height: 103px; display: flex; flex: 0 0 103px; align-items: center; justify-content: space-between; padding: 12px 16px; border: 1px solid #dbe5ef; border-radius: 8px; background: #fff; box-shadow: 0 2px 8px rgba(15, 47, 84, 0.04); }
.review-header span { color: #64748b; font-size: 10px; font-weight: 800; }
.review-header h1 { margin: 3px 0; color: #172033; font-size: 20px; }
.review-header p { margin: 0; color: #7b8da3; font-size: 12px; }
.review-header > strong { min-width: 88px; color: #155eef; font-size: 28px; text-align: center; }
.review-header small { display: block; color: #7b8da3; font-size: 10px; }
.review-list { min-height: 0; flex: 1; overflow: auto; border: 1px solid #dbe5ef; border-radius: 8px; background: #fff; }
.review-card { min-height: 116px; display: grid; grid-template-columns: 70px minmax(280px, 1fr) auto; align-items: center; gap: 16px; padding: 14px 16px; border-bottom: 1px solid #e8eef5; }
.review-card:last-child { border-bottom: 0; }
.version-mark { width: 60px; height: 64px; display: grid; place-items: center; border-radius: 7px; color: #155eef; background: #eaf2ff; }
.version-mark b { font-size: 12px; }
.review-copy { min-width: 0; }
.review-copy > span { color: #64748b; font-size: 10px; }
.review-copy h2 { margin: 3px 0; color: #172033; font-size: 15px; }
.review-copy p { margin: 0 0 8px; color: #475569; font-size: 12px; }
.review-copy div { display: flex; gap: 14px; color: #7b8da3; font-size: 10px; }
.review-copy div span { display: inline-flex; align-items: center; gap: 4px; }
.review-actions { display: flex; align-items: center; gap: 7px; }
.review-empty { min-height: 280px; display: flex; align-items: center; justify-content: center; flex-direction: column; gap: 8px; color: #94a3b8; }
.review-empty strong { color: #475569; font-size: 14px; }
.review-empty span { font-size: 11px; }
@media (max-width: 900px) { .review-card { grid-template-columns: 54px 1fr; } .review-actions { grid-column: 1 / -1; } }
</style>
