<template>
  <section class="template-page" aria-labelledby="solution-template-title">
    <nav class="template-scope-tabs" aria-label="方案模板分类">
      <button
        type="button"
        :aria-current="activeScope === 'company' ? 'page' : undefined"
        :class="{ active: activeScope === 'company' }"
        @click="setScope('company')"
      >
        <Building2 :size="15" />
        <span>公司模板</span>
      </button>
      <button
        type="button"
        :aria-current="activeScope === 'personal' ? 'page' : undefined"
        :class="{ active: activeScope === 'personal' }"
        @click="setScope('personal')"
      >
        <UserRound :size="15" />
        <span>我的模板</span>
      </button>
    </nav>

    <header class="template-page-header">
      <div>
        <h1 id="solution-template-title">方案模板</h1>
        <p>按分类整理方案，悬浮模板行查看适用场景和主要设备。</p>
      </div>
      <div v-if="canCreateCurrentScope" class="template-header-actions">
        <el-button plain :disabled="moving || !activeCategories.length" data-ai-action="solution-template.create.open" @click="openCreateDialog()"><Plus :size="15" />新建模板</el-button>
        <el-button type="primary" :disabled="moving" @click="openCategoryDialog()"><FolderPlus :size="15" />新建分类</el-button>
      </div>
    </header>

    <TemplateCategoryTable
      v-model:keyword="keyword" v-model:business="businessFilter"
      :categories="activeCategories" :templates="activeTemplates" :loading="loading"
      :can-create="canCreateCurrentScope" :scope="activeScope"
      :moving="moving" :move-error="moveError" :move-status="moveStatus"
      @query-change="syncQueryState" @create-category="openCategoryDialog()"
      @edit-category="openCategoryDialog" @delete-category="deleteCategory"
      @create-template="openCreateDialog" @open-template="openTemplate"
      @edit-preview="openMetadataEditor" @delete-template="deleteTemplate"
      @move-template="moveTemplate"
      @merge-template="mergeTemplates" @ungroup-template="ungroupTemplate"
    />

    <TemplateCategoryDialog v-model="categoryDialogVisible" :category="editingCategory" :scope="activeScope" @saved="loadTemplates" @dirty-change="categoryDirty = $event" @busy-change="categorySaving = $event" />
    <TemplateMetadataDrawer v-model="metadataDrawerVisible" :template="editingTemplate" :categories="metadataCategories" @saved="loadTemplates" @dirty-change="metadataDirty = $event" @busy-change="metadataSaving = $event" />

    <el-dialog
      v-model="createDialogVisible"
      :title="`新建${activeScope === 'company' ? '公司' : '我的'}模板`"
      width="min(560px, calc(100vw - 32px))"
      class="modern-dialog template-create-dialog"
      :close-on-click-modal="false"
      :before-close="beforeCloseCreateDialog"
      @closed="resetCreateForm"
    >
      <el-form ref="createFormRef" :model="createForm" :rules="createRules" :disabled="creating" label-position="top" @submit.prevent>
        <el-form-item label="所属分类" prop="category_id"><el-select v-model="createForm.category_id" placeholder="选择模板分类" class="full-width"><el-option v-for="category in activeCategories" :key="category.id" :label="category.name" :value="category.id" /></el-select></el-form-item>
        <el-form-item label="创建方式">
          <el-radio-group v-model="createForm.mode" class="source-mode" @change="handleCreateModeChange">
            <el-radio-button value="solution">从已有方案生成</el-radio-button>
            <el-radio-button value="template">从方案模板导入</el-radio-button>
            <el-radio-button value="blank">从空白创建</el-radio-button>
            <el-radio-button value="excel">从 Excel 导入</el-radio-button>
          </el-radio-group>
        </el-form-item>

        <el-form-item v-if="createForm.mode === 'solution'" label="来源方案" prop="source_solution_id">
          <button
            type="button"
            class="source-picker-trigger"
            :class="{ 'has-selection': selectedSource }"
            aria-haspopup="dialog"
            data-ai-action="solution-template.source-picker.open"
            @click="openSourcePicker"
          >
            <span class="source-picker-trigger-icon"><Search :size="17" /></span>
            <span class="source-picker-trigger-copy">
              <template v-if="selectedSource">
                <strong>{{ selectedSource.name }}</strong>
                <small>{{ selectedSource.opportunity_name }} · {{ selectedSource.business_type_label }} · V{{ selectedSource.version_no }}</small>
              </template>
              <template v-else>
                <strong>选择来源方案</strong>
              </template>
            </span>
            <span class="source-picker-trigger-action">{{ selectedSource ? '重新选择' : '选择' }}</span>
            <ChevronRight :size="16" />
          </button>
        </el-form-item>

        <el-form-item v-else label="业务类型" prop="business_type">
          <el-radio-group v-model="createForm.business_type" class="business-mode" @change="handleBusinessTypeChange">
            <el-radio-button value="product">产品销售</el-radio-button>
            <el-radio-button value="project">项目销售</el-radio-button>
          </el-radio-group>
        </el-form-item>

        <el-form-item v-if="createForm.mode === 'template'" label="方案模板" prop="source_template_id" required>
          <SolutionTemplateSelect
            v-model="createForm.source_template_id"
            :templates="sourceTemplates"
            :business-type="createForm.business_type"
            :loading="loading"
            :disabled="creating"
            @change="applyTemplateSelection"
          />
        </el-form-item>

        <SolutionExcelImportPanel
          v-if="createForm.mode === 'excel' && createForm.business_type"
          v-model="createImportFile"
          :business-type="createForm.business_type"
          :import-mode="createImportMode"
          :allow-direct-import="canUseDirectSolutionImport"
          :disabled="creating"
          overlay-hint="文件会用于新模板"
          @update:import-mode="createImportMode = $event"
          @update:model-value="createError = ''"
          @download-template="downloadCreateImportTemplate"
        />

        <el-form-item label="模板名称" prop="name">
          <el-input
            v-model="createForm.name"
            maxlength="200"
            show-word-limit
            placeholder="输入便于识别的模板名称"
            @keyup.enter="submitCreate"
          />
        </el-form-item>
        <el-form-item label="适用场景"><el-input v-model="createForm.usage_scenarios" type="textarea" :rows="3" maxlength="4000" placeholder="每行填写一个场景，创建后可在简介中继续编辑" /></el-form-item>
        <el-form-item label="主要设备"><el-input v-model="createForm.main_equipment" type="textarea" :rows="3" maxlength="4000" placeholder="每行填写一项设备名称" /></el-form-item>
        <p v-if="createError" class="template-create-error" role="alert">{{ createError }}</p>
      </el-form>
      <template #footer>
        <el-button :disabled="creating" @click="requestCloseCreateDialog">取消</el-button>
        <el-button
          type="primary"
          :loading="creating"
          data-ai-action="solution-template.create.submit"
          @click="submitCreate"
        >
          {{ creating ? '创建中...' : createForm.mode === 'excel' ? '创建并导入' : '创建并编辑' }}
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="sourcePickerVisible"
      title="选择来源方案"
      width="720px"
      append-to-body
      class="modern-dialog source-picker-dialog"
      :close-on-click-modal="false"
      :before-close="beforeCloseSourcePicker"
      @opened="focusSourceSearch"
      @closed="resetSourcePicker"
    >
      <div class="source-picker-toolbar">
        <label class="sr-only" for="source-solution-search">搜索来源方案</label>
        <el-input
          id="source-solution-search"
          ref="sourceSearchInputRef"
          v-model="sourceSearchKeyword"
          clearable
          placeholder="搜索方案、项目或客户"
          data-testid="solution-template.source-picker.search"
          @keyup.enter.prevent="selectFirstSourceResult"
        >
          <template #prefix><el-icon><Search /></el-icon></template>
        </el-input>
        <div class="source-business-filter" role="group" aria-label="来源方案业务类型">
          <button
            v-for="option in sourceBusinessOptions"
            :key="option.value"
            type="button"
            :aria-pressed="sourceBusinessFilter === option.value"
            :class="{ active: sourceBusinessFilter === option.value }"
            @click="sourceBusinessFilter = option.value"
          >{{ option.label }}</button>
        </div>
      </div>

      <div class="source-picker-results" v-loading="sourcesLoading">
        <div v-if="sourceLoadError && !sourcesLoading" class="source-picker-state" role="alert">
          <strong>来源方案加载失败</strong>
          <span>{{ sourceLoadError }}</span>
          <el-button @click="loadSources(true)">重新加载</el-button>
        </div>
        <div v-else-if="pagedSourceSolutions.length" class="source-result-list" aria-label="来源方案列表">
          <button
            v-for="source in pagedSourceSolutions"
            :key="source.id"
            type="button"
            class="source-result-row"
            :class="{ selected: Number(sourcePickerDraftId) === Number(source.id) }"
            :aria-pressed="Number(sourcePickerDraftId) === Number(source.id)"
            @click="sourcePickerDraftId = source.id"
            @dblclick="confirmSourceSelection"
          >
            <span class="source-result-main">
              <strong>{{ source.name }}</strong>
              <small>{{ source.opportunity_name }}<template v-if="source.customer_name"> · {{ source.customer_name }}</template></small>
            </span>
            <span class="source-result-meta">
              <em class="business-tag" :class="`is-${source.business_type}`">{{ source.business_type_label }}</em>
              <small class="source-version">V{{ source.version_no }}</small>
              <small class="source-product-count">{{ source.item_count }} 种产品</small>
              <CheckCircle2 v-if="Number(sourcePickerDraftId) === Number(source.id)" :size="18" />
            </span>
          </button>
        </div>
        <div v-else-if="!sourcesLoading" class="source-picker-state" role="status">
          <SearchX :size="28" />
          <strong>{{ sourceSearchKeyword || sourceBusinessFilter ? '没有匹配的方案' : '暂无可用方案' }}</strong>
          <span>{{ sourceSearchKeyword || sourceBusinessFilter ? '调整搜索词或业务类型后再试。' : '创建并保存方案后，可在这里选择。' }}</span>
          <el-button v-if="sourceSearchKeyword || sourceBusinessFilter" @click="clearSourceFilters">清除筛选</el-button>
        </div>
      </div>

      <div v-if="filteredSourceSolutions.length" class="source-picker-pagination">
        <span>共 {{ filteredSourceSolutions.length }} 个方案</span>
        <el-pagination
          v-model:current-page="sourcePage"
          :page-size="sourcePageSize"
          :total="filteredSourceSolutions.length"
          layout="prev, pager, next"
          small
        />
      </div>

      <template #footer>
        <el-button @click="requestCloseSourcePicker">取消</el-button>
        <el-button
          type="primary"
          :disabled="!sourcePickerDraftId"
          data-ai-action="solution-template.source-picker.confirm"
          @click="confirmSourceSelection"
        >确认选择</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<script setup>
import { computed, nextTick, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  Building2,
  CheckCircle2,
  ChevronRight,
  FolderPlus,
  Plus,
  Search,
  SearchX,
  UserRound,
} from 'lucide-vue-next'
import api, { apiFetchRaw } from '../api'
import { useMediaQuery } from '@vueuse/core'
import { solutionImportSummary } from '../utils/solutionImportSummary'
import SolutionExcelImportPanel from '../components/solution/SolutionExcelImportPanel.vue'
import SolutionTemplateSelect from '../components/solution/SolutionTemplateSelect.vue'
import TemplateCategoryTable from '../components/templates/TemplateCategoryTable.vue'
import TemplateCategoryDialog from '../components/templates/TemplateCategoryDialog.vue'
import TemplateMetadataDrawer from '../components/templates/TemplateMetadataDrawer.vue'
import { useAuthStore } from '../stores/auth'
import { matchesSearch } from '../utils/search'
import { confirmDiscardChanges, stableSnapshot } from '../utils/unsavedChanges'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()
const isDesktopImportView = useMediaQuery('(min-width: 768px)')
const loading = ref(false)
const moving = ref(false)
const moveError = ref('')
const moveStatus = ref('')
const companyTemplates = ref([])
const personalTemplates = ref([])
const sourceTemplates = computed(() => [...companyTemplates.value, ...personalTemplates.value])
const companyCategories = ref([])
const personalCategories = ref([])
const categoryDialogVisible = ref(false)
const editingCategory = ref(null)
const categoryDirty = ref(false)
const categorySaving = ref(false)
const metadataDrawerVisible = ref(false)
const editingTemplate = ref(null)
const metadataDirty = ref(false)
const metadataSaving = ref(false)
const activeScope = ref(route.query.tab === 'personal' ? 'personal' : 'company')
const keyword = ref(String(route.query.q || ''))
const businessFilter = ref(['product', 'project'].includes(route.query.business) ? route.query.business : '')
const createDialogVisible = ref(false)
const createFormRef = ref(null)
const creating = ref(false)
const createImportFile = ref(null)
const createImportMode = ref('match')
const createError = ref('')
const sourcesLoading = ref(false)
const sourceSolutions = ref([])
const sourceLoadError = ref('')
const sourcePickerVisible = ref(false)
const sourcePickerDraftId = ref(null)
const sourceSearchInputRef = ref(null)
const sourceSearchKeyword = ref('')
const sourceBusinessFilter = ref('')
const sourcePage = ref(1)
const sourcePageSize = 7
const createInitialSnapshot = ref('')
const sourcePickerInitialId = ref(null)
const sourceBusinessOptions = [
  { label: '全部', value: '' },
  { label: '产品销售', value: 'product' },
  { label: '项目销售', value: 'project' },
]
const createForm = reactive({ mode: 'solution', source_solution_id: null, source_template_id: null, business_type: 'project', name: '', category_id: null, usage_scenarios: '', main_equipment: '' })
const createRules = {
  category_id: [{ required: true, message: '请选择模板分类', trigger: 'change' }],
  source_solution_id: [{
    validator: (_rule, value, callback) => {
      if (createForm.mode === 'solution' && !value) callback(new Error('请选择来源方案'))
      else callback()
    },
    trigger: 'change',
  }],
  source_template_id: [{
    validator: (_rule, value, callback) => {
      if (createForm.mode === 'template' && !value) callback(new Error('请选择方案模板'))
      else callback()
    },
    trigger: 'change',
  }],
  business_type: [{ required: true, message: '请选择业务类型', trigger: 'change' }],
  name: [{ required: true, message: '请输入模板名称', trigger: 'blur' }],
}

const isSystemAdmin = computed(() => Boolean(authStore.user?.can_use_system_admin))
const canManageCompanyTemplates = computed(() => (
  isSystemAdmin.value || authStore.roles.some(role => ['admin', 'project_manager'].includes(role))
))
const canUseDirectSolutionImport = computed(() => (
  isSystemAdmin.value || authStore.hasPermission('solution.direct_import')
))
const canCreateCurrentScope = computed(() => activeScope.value === 'personal' || canManageCompanyTemplates.value)
const activeTemplates = computed(() => activeScope.value === 'company' ? companyTemplates.value : personalTemplates.value)
const activeCategories = computed(() => activeScope.value === 'company' ? companyCategories.value : personalCategories.value)
const metadataCategories = computed(() => editingTemplate.value?.scope === 'company' ? companyCategories.value : personalCategories.value)
const selectedSource = computed(() => sourceSolutions.value.find(
  item => Number(item.id) === Number(createForm.source_solution_id),
) || null)
const filteredSourceSolutions = computed(() => sourceSolutions.value.filter((source) => {
  if (sourceBusinessFilter.value && source.business_type !== sourceBusinessFilter.value) return false
  return matchesSearch(sourceSearchKeyword.value, [
    source.name,
    source.opportunity_name,
    source.customer_name,
    source.business_type_label,
  ])
}))
const pagedSourceSolutions = computed(() => {
  const start = (sourcePage.value - 1) * sourcePageSize
  return filteredSourceSolutions.value.slice(start, start + sourcePageSize)
})
function formatDateTime(value) {
  if (!value) return '--'
  return new Date(value).toLocaleString('zh-CN', { hour12: false })
}

function syncQueryState() {
  router.replace({
    path: '/solution-templates',
    query: {
      tab: activeScope.value,
      ...(keyword.value.trim() ? { q: keyword.value.trim() } : {}),
      ...(businessFilter.value ? { business: businessFilter.value } : {}),
    },
  })
}

async function setScope(scope) {
  if (scope === activeScope.value || !(await confirmLeaveEditors())) return
  activeScope.value = scope
  moveError.value = ''
  moveStatus.value = ''
  syncQueryState()
}

async function confirmLeaveEditors() {
  if (moving.value || creating.value || categorySaving.value || metadataSaving.value) return false
  const dirty = metadataDirty.value || categoryDirty.value
    || (createDialogVisible.value && hasUnsavedCreateChanges())
    || (sourcePickerVisible.value && hasUnsavedSourceSelection())
  if (dirty && !(await confirmDiscardChanges({ title: '是否放弃修改' }))) return false
  categoryDialogVisible.value = false
  metadataDrawerVisible.value = false
  createDialogVisible.value = false
  sourcePickerVisible.value = false
  return true
}
onBeforeRouteLeave(confirmLeaveEditors)
onBeforeRouteUpdate(to => to.query.tab === route.query.tab ? true : confirmLeaveEditors())

function openCategoryDialog(category = null) {
  editingCategory.value = category
  categoryDialogVisible.value = true
}
function protectEditorBeforeUnload(event) {
  if (!(moving.value || creating.value || categorySaving.value || metadataSaving.value
    || metadataDirty.value || categoryDirty.value
    || (createDialogVisible.value && hasUnsavedCreateChanges())
    || (sourcePickerVisible.value && hasUnsavedSourceSelection()))) return
  event.preventDefault()
  event.returnValue = ''
}
function openMetadataEditor(template) {
  if (!template.can_edit) return
  editingTemplate.value = template
  metadataDrawerVisible.value = true
}
async function deleteCategory(category) {
  try {
    await ElMessageBox.confirm(`删除分类“${category.name}”？分类下有模板时无法删除，请先移动或删除模板。`, '删除模板分类', {
      confirmButtonText: '确认删除', cancelButtonText: '取消', confirmButtonClass: 'el-button--danger', type: 'warning',
    })
  } catch { return }
  try {
    await api.delete(`/solution-template-categories/${category.id}`)
    ElMessage.success('分类已删除')
    await loadTemplates()
  } catch { /* The shared API client displays server errors. */ }
}

async function loadTemplates() {
  loading.value = true
  try {
    const [company, personal, companyGroups, personalGroups] = await Promise.all([
      api.get('/solution-templates', { params: { scope: 'company' } }),
      api.get('/solution-templates', { params: { scope: 'personal' } }),
      api.get('/solution-template-categories', { params: { scope: 'company' } }),
      api.get('/solution-template-categories', { params: { scope: 'personal' } }),
    ])
    companyTemplates.value = company.data || []
    personalTemplates.value = personal.data || []
    companyCategories.value = companyGroups.data || []
    personalCategories.value = personalGroups.data || []
  } finally {
    loading.value = false
  }
}

async function moveTemplate({ template, categoryId, anchorId = null, placement = 'end' }) {
  if (moving.value || !template.can_edit) return
  moving.value = true
  moveError.value = ''
  moveStatus.value = ''
  try {
    const { data } = await api.post(`/solution-templates/${template.id}/move`, {
      category_id: categoryId, source_category_id: template.category_id ?? null,
      source_group_id: template.variant_group_id ?? null,
      placement, ...(anchorId ? { anchor_template_id: anchorId } : {}),
    })
    const collection = template.scope === 'company' ? companyTemplates : personalTemplates
    const changed = new Map((data.templates || [data.template]).map(row => [row.id, row]))
    const rows = collection.value.map(row => changed.get(row.id) || row)
    const byId = new Map(rows.map(row => [row.id, row]))
    collection.value = [
      ...rows.filter(row => row.category_id !== data.category_id),
      ...data.ordered_ids.map(id => byId.get(id)).filter(Boolean),
    ]
    moveStatus.value = `“${template.name}”的位置已保存`
  } catch (error) {
    moveError.value = error?.response?.data?.message || error?.message || '移动失败，请重试；原位置已保留。'
  } finally {
    moving.value = false
  }
}

function templateGroupSnapshot(template, prefix) {
  return { [`${prefix}_category_id`]: template.category_id ?? null, [`${prefix}_group_id`]: template.variant_group_id ?? null }
}

async function mergeTemplates({ template, target }) {
  if (moving.value || !template?.can_edit || !target?.can_edit) return
  moving.value = true
  let groupName
  try {
    const { value } = await ElMessageBox.prompt(`将“${template.variant_display_name || template.name}”与“${target.variant_display_name || target.name}”合并为一行。请填写合并后的模板名称，原版本名称和内容会分别保留。`, '合并模板版本', {
      inputValue: target.variant_group_name || '', inputPlaceholder: '合并后的模板名称（必填）',
      inputValidator: value => Boolean(String(value || '').trim()) && String(value).trim().length <= 200 || '请填写合并后的模板名称，最多 200 字',
      confirmButtonText: '确认合并', cancelButtonText: '取消', type: 'info',
    })
    groupName = value.trim()
  } catch { moving.value = false; return }
  moveError.value = ''
  moveStatus.value = ''
  try {
    await api.post(`/solution-templates/${template.id}/merge`, {
      target_template_id: target.id,
      group_name: groupName,
      ...templateGroupSnapshot(template, 'source'), ...templateGroupSnapshot(target, 'target'),
    })
    await loadTemplates()
    moveStatus.value = '模板版本已合并，可在简介中切换设备'
  } catch (error) {
    moveError.value = error?.response?.data?.message || error?.message || '合并失败，原模板已保留，请重试。'
  } finally { moving.value = false }
}

async function ungroupTemplate(template) {
  if (moving.value || !template.can_edit) return
  moving.value = true
  try {
    await ElMessageBox.confirm(`将“${template.name}”拆回独立模板？内容保持不变。`, '拆分模板版本', {
      confirmButtonText: '拆出当前版本', cancelButtonText: '取消',
    })
  } catch { moving.value = false; return }
  moveError.value = ''
  moveStatus.value = ''
  try {
    await api.post(`/solution-templates/${template.id}/ungroup`, templateGroupSnapshot(template, 'source'))
    await loadTemplates()
    moveStatus.value = '当前版本已拆回独立模板'
  } catch (error) {
    moveError.value = error?.response?.data?.message || error?.message || '拆分失败，请重试。'
  } finally { moving.value = false }
}

async function loadSources(force = false) {
  if ((!force && sourceSolutions.value.length) || sourcesLoading.value) return
  sourcesLoading.value = true
  sourceLoadError.value = ''
  try {
    const response = await api.get('/solution-templates/sources')
    sourceSolutions.value = response.data || []
  } catch (error) {
    sourceSolutions.value = []
    sourceLoadError.value = error?.response?.data?.message || error?.response?.data?.error
      || (error?.code === 'ECONNABORTED' ? '来源方案加载超时，请重新加载。' : '请检查网络后重新加载。')
  } finally {
    sourcesLoading.value = false
  }
}

function resetCreateForm() {
  Object.assign(createForm, {
    mode: 'solution',
    source_solution_id: null,
    source_template_id: null,
    business_type: 'project',
    name: '',
    category_id: activeCategories.value.length === 1 ? activeCategories.value[0].id : null,
    usage_scenarios: '',
    main_equipment: '',
  })
  sourcePickerVisible.value = false
  createImportFile.value = null
  createImportMode.value = 'match'
  createError.value = ''
  createInitialSnapshot.value = createSnapshot()
  createFormRef.value?.clearValidate()
}

function createSnapshot() {
  const file = createImportFile.value
  return stableSnapshot({
    ...createForm,
    importMode: createImportMode.value,
    importFile: file ? { name: file.name, size: file.size, lastModified: file.lastModified } : null,
  })
}

function openCreateDialog(category = null) {
  if (!canCreateCurrentScope.value) return
  if (!activeCategories.value.length) { openCategoryDialog(); return }
  resetCreateForm()
  if (category?.id) createForm.category_id = category.id
  createInitialSnapshot.value = createSnapshot()
  createDialogVisible.value = true
}

function hasUnsavedCreateChanges() {
  return createSnapshot() !== createInitialSnapshot.value
}

async function requestCloseCreateDialog() {
  if (creating.value) return
  if (hasUnsavedCreateChanges() && !(await confirmDiscardChanges())) return
  createDialogVisible.value = false
}

async function beforeCloseCreateDialog(done) {
  if (creating.value) return
  if (hasUnsavedCreateChanges() && !(await confirmDiscardChanges())) return
  done()
}

function handleCreateModeChange() {
  createForm.source_solution_id = null
  createForm.source_template_id = null
  createForm.business_type = createForm.mode === 'excel' ? '' : 'project'
  createForm.name = ''
  createImportFile.value = null
  createImportMode.value = 'match'
  createError.value = ''
  createFormRef.value?.clearValidate()
}

function handleBusinessTypeChange() {
  createForm.source_template_id = null
  createImportFile.value = null
  createError.value = ''
  createFormRef.value?.clearValidate('source_template_id')
}

function applyTemplateSelection(templateId) {
  const template = sourceTemplates.value.find(item => item.id === templateId)
  if (!template) return
  createForm.name = `${template.name}（副本）`.slice(0, 200)
  createForm.usage_scenarios = template.usage_scenarios || ''
  createForm.main_equipment = template.main_equipment || ''
  createError.value = ''
}

async function downloadCreateImportTemplate() {
  try {
    const businessType = createForm.business_type
    const response = await apiFetchRaw(
      `/api/maijie-mall/solutions/import-template?business_type=${encodeURIComponent(businessType)}&import_mode=${encodeURIComponent(createImportMode.value)}`,
      { method: 'GET' },
      null,
      { timeoutMs: 60000 },
    )
    const blob = await response.blob()
    const url = URL.createObjectURL(blob)
    try {
      const link = document.createElement('a')
      link.href = url
      link.download = `迈杰商城-${businessType === 'product' ? '产品销售' : '项目销售'}方案模板${createImportMode.value === 'direct' ? '（直接录入）' : '（匹配商品）'}.xlsx`
      document.body.appendChild(link)
      link.click()
      link.remove()
    } finally {
      URL.revokeObjectURL(url)
    }
    ElMessage.success('Excel 模板已下载')
  } catch (error) {
    createError.value = error?.message || '模板下载失败'
  }
}

async function openSourcePicker() {
  sourcePickerDraftId.value = createForm.source_solution_id
  sourcePickerInitialId.value = sourcePickerDraftId.value
  sourceSearchKeyword.value = ''
  sourceBusinessFilter.value = ''
  sourcePage.value = 1
  sourcePickerVisible.value = true
  await loadSources()
}

function focusSourceSearch() {
  nextTick(() => sourceSearchInputRef.value?.focus?.())
}

function resetSourcePicker() {
  sourcePickerDraftId.value = null
  sourceSearchKeyword.value = ''
  sourceBusinessFilter.value = ''
  sourcePage.value = 1
  sourcePickerInitialId.value = null
}

function hasUnsavedSourceSelection() {
  return Number(sourcePickerDraftId.value || 0) !== Number(sourcePickerInitialId.value || 0)
}

async function requestCloseSourcePicker() {
  if (hasUnsavedSourceSelection() && !(await confirmDiscardChanges({
    message: '当前选择尚未确认，退出后将不会保留。',
  }))) return
  sourcePickerVisible.value = false
}

async function beforeCloseSourcePicker(done) {
  if (hasUnsavedSourceSelection() && !(await confirmDiscardChanges({
    message: '当前选择尚未确认，退出后将不会保留。',
  }))) return
  done()
}

function clearSourceFilters() {
  sourceSearchKeyword.value = ''
  sourceBusinessFilter.value = ''
  sourcePage.value = 1
  focusSourceSearch()
}

function selectFirstSourceResult() {
  const source = pagedSourceSolutions.value[0]
  if (!source) return
  sourcePickerDraftId.value = source.id
  confirmSourceSelection()
}

function confirmSourceSelection() {
  const source = sourceSolutions.value.find(item => Number(item.id) === Number(sourcePickerDraftId.value))
  if (!source) {
    ElMessage.warning('请选择来源方案')
    return
  }
  applySourceSelection(source)
  sourcePickerInitialId.value = source.id
  sourcePickerVisible.value = false
  nextTick(() => createFormRef.value?.clearValidate('source_solution_id'))
}

function applySourceSelection(source) {
  if (!source) return
  createForm.source_solution_id = source.id
  createForm.business_type = source.business_type
  createForm.name = `${source.name}模板`
}

async function submitCreate() {
  const valid = await createFormRef.value?.validate().catch(() => false)
  if (!valid || creating.value) return
  if (createForm.mode === 'excel' && !createImportFile.value) {
    createError.value = '请选择要导入的 Excel 文件'
    return
  }
  creating.value = true
  createError.value = ''
  try {
    let response
    if (createForm.mode === 'excel') {
      const formData = new FormData()
      formData.append('file', createImportFile.value)
      formData.append('name', createForm.name.trim())
      formData.append('scope', activeScope.value)
      formData.append('business_type', createForm.business_type)
      formData.append('import_mode', createImportMode.value)
      formData.append('category_id', String(createForm.category_id))
      formData.append('usage_scenarios', createForm.usage_scenarios)
      formData.append('main_equipment', createForm.main_equipment)
      response = await api.post('/solution-templates/import', formData, { timeout: 120000 })
    } else {
      response = await api.post('/solution-templates', {
        name: createForm.name.trim(),
        scope: activeScope.value,
        business_type: createForm.business_type,
        source_solution_id: createForm.mode === 'solution' ? createForm.source_solution_id : null,
        source_template_id: createForm.mode === 'template' ? createForm.source_template_id : null,
        category_id: createForm.category_id,
        usage_scenarios: createForm.usage_scenarios,
        main_equipment: createForm.main_equipment,
      })
    }
    createDialogVisible.value = false
    const summary = isDesktopImportView.value && createForm.mode === 'excel' ? solutionImportSummary(response.data?.import_stats) : ''
    ElMessage.success(createForm.mode === 'excel' ? `模板已创建并导入 Excel${summary ? `，${summary}` : ''}` : '模板已创建')
    await loadTemplates()
    openTemplate(response.data)
  } catch (error) {
    createError.value = error?.response?.data?.message || error?.message || '创建模板失败'
  } finally {
    creating.value = false
  }
}

function openTemplate(template) {
  router.push({
    path: `/solution-templates/${template.id}/edit`,
    query: { tab: activeScope.value },
  })
}

async function deleteTemplate(template) {
  try {
    await ElMessageBox.confirm(
      `删除模板“${template.name}”后不能再用于创建方案，是否继续？`,
      '删除方案模板',
      {
        confirmButtonText: '确认删除',
        cancelButtonText: '取消',
        confirmButtonClass: 'el-button--danger',
        type: 'warning',
      },
    )
  } catch {
    return
  }
  await api.delete(`/solution-templates/${template.id}`)
  ElMessage.success('模板已删除')
  await loadTemplates()
}

watch(
  () => route.query,
  (query) => {
    activeScope.value = query.tab === 'personal' ? 'personal' : 'company'
    keyword.value = String(query.q || '')
    businessFilter.value = ['product', 'project'].includes(query.business) ? query.business : ''
  },
)

watch([sourceSearchKeyword, sourceBusinessFilter], () => {
  sourcePage.value = 1
})
watch(() => route.path, (path, previous) => {
  if (path === '/solution-templates' && previous?.startsWith('/solution-templates/')) loadTemplates()
})

watch(filteredSourceSolutions, (items) => {
  const totalPages = Math.max(Math.ceil(items.length / sourcePageSize), 1)
  if (sourcePage.value > totalPages) sourcePage.value = totalPages
})

onMounted(async () => {
  window.addEventListener('beforeunload', protectEditorBeforeUnload)
  if (!authStore.user) await authStore.fetchUserInfo()
  await loadTemplates()
})
onUnmounted(() => window.removeEventListener('beforeunload', protectEditorBeforeUnload))
</script>

<style scoped>
.template-page { display: flex; height: calc(100vh - 84px); min-height: 560px; flex-direction: column; gap: 12px; overflow: hidden; color: #0f172a; }
.template-scope-tabs { display: flex; min-height: 44px; flex: 0 0 44px; align-items: center; gap: 6px; overflow-x: auto; border: 1px solid #e2e8f0; border-radius: 8px; background: #fff; padding: 6px; }
.template-scope-tabs button { display: inline-flex; height: 32px; flex-shrink: 0; align-items: center; gap: 7px; border: 0; border-radius: 6px; background: transparent; padding: 0 12px; color: #64748b; font-size: 13px; font-weight: 700; cursor: pointer; transition: background .16s ease, color .16s ease, transform .16s ease; }
.template-scope-tabs button:hover { background: #f1f5f9; color: #334155; }
.template-scope-tabs button:focus-visible, .source-picker-trigger:focus-visible, .source-business-filter button:focus-visible, .source-result-row:focus-visible { outline: 2px solid #2563eb; outline-offset: 2px; }
.template-scope-tabs button:active { transform: translateY(1px); }
.template-scope-tabs button.active { background: #0f172a; color: #fff; }
.template-page-header { display: flex; min-height: 72px; flex: 0 0 72px; align-items: center; justify-content: space-between; gap: 20px; border: 1px solid #dbe5ef; border-radius: 8px; background: #fff; padding: 12px 18px; box-shadow: 0 2px 8px rgba(15, 47, 84, .04); }
.template-page-header h1 { margin: 0; font-size: 20px; font-weight: 760; }
.template-page-header p { margin: 5px 0 0; color: #64748b; font-size: 13px; }
.template-header-actions { display: flex; align-items: center; flex-shrink: 0; gap: 8px; }
.template-header-actions :deep(.el-button) { margin: 0; }
.template-header-actions :deep(.el-button > span) { gap: 5px; }
.business-tag { display: inline-flex; width: 72px; min-height: 24px; align-items: center; justify-content: center; border: 1px solid #cbd5e1; border-radius: 5px; padding: 0 6px; color: #475569; background: #f8fafc; font-size: 11px; font-weight: 700; white-space: nowrap; }
.business-tag.is-product { border-color: #bfdbfe; color: #1d4ed8; background: #eff6ff; }
.business-tag.is-project { border-color: #cbd5e1; color: #334155; background: #f8fafc; }
.source-mode, .business-mode { display: flex; width: 100%; }
.source-mode :deep(.el-radio-button), .business-mode :deep(.el-radio-button) { flex: 1; }
.source-mode :deep(.el-radio-button__inner), .business-mode :deep(.el-radio-button__inner) { width: 100%; }
.source-mode :deep(.el-radio-button__inner) { display: grid; min-height: 38px; place-items: center; padding: 6px; line-height: 1.25; white-space: normal; }
.template-create-error { margin: 0 0 8px; color: #dc2626; font-size: 13px; }
.full-width { width: 100%; }
.source-picker-trigger { display: flex; width: 100%; min-width: 0; min-height: 58px; align-items: center; gap: 10px; border: 1px solid #cbd5e1; border-radius: 8px; background: #fff; padding: 8px 11px; color: #334155; text-align: left; transition: border-color .16s ease, box-shadow .16s ease, background .16s ease; }
.source-picker-trigger:hover { border-color: #60a5fa; background: #fbfdff; box-shadow: 0 0 0 3px rgba(37, 99, 235, .08); }
.source-picker-trigger.has-selection { border-color: #bfdbfe; background: #f8fbff; }
.source-picker-trigger-icon { display: grid; width: 32px; height: 32px; flex: 0 0 32px; place-items: center; border-radius: 7px; background: #eff6ff; color: #2563eb; }
.source-picker-trigger-copy { min-width: 0; flex: 1; }
.source-picker-trigger-copy strong, .source-picker-trigger-copy small { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.source-picker-trigger-copy strong { color: #0f172a; font-size: 13px; font-weight: 750; }
.source-picker-trigger-copy small { margin-top: 3px; color: #64748b; font-size: 11px; }
.source-picker-trigger-action { flex: 0 0 auto; color: #2563eb; font-size: 12px; font-weight: 700; }
.source-picker-trigger > svg { flex: 0 0 auto; color: #94a3b8; }
.source-picker-toolbar { display: flex; align-items: center; gap: 10px; margin-bottom: 12px; }
.source-picker-toolbar :deep(.el-input) { min-width: 220px; flex: 1 1 auto; }
.source-business-filter { display: inline-flex; flex: 0 0 auto; align-items: center; gap: 3px; border-radius: 7px; background: #f1f5f9; padding: 3px; }
.source-business-filter button { height: 30px; border: 0; border-radius: 5px; background: transparent; padding: 0 10px; color: #64748b; font-size: 12px; font-weight: 700; }
.source-business-filter button:hover { background: #e2e8f0; color: #334155; }
.source-business-filter button.active { background: #fff; color: #1d4ed8; box-shadow: 0 1px 2px rgba(15, 23, 42, .08); }
.source-picker-results { height: 372px; overflow-y: auto; border: 1px solid #e2e8f0; border-radius: 8px; background: #fff; }
.source-result-list { min-height: 100%; }
.source-result-row { display: flex; width: 100%; min-width: 0; min-height: 53px; align-items: center; justify-content: space-between; gap: 14px; border: 0; border-bottom: 1px solid #edf2f7; background: #fff; padding: 8px 12px; color: #334155; text-align: left; transition: background .14s ease, box-shadow .14s ease; }
.source-result-row:last-child { border-bottom: 0; }
.source-result-row:hover { background: #f8fafc; }
.source-result-row.selected { background: #eff6ff; box-shadow: 3px 0 0 #2563eb inset; }
.source-result-main { min-width: 0; flex: 1; }
.source-result-main strong, .source-result-main small { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.source-result-main strong { color: #0f172a; font-size: 13px; font-weight: 750; }
.source-result-main small { margin-top: 4px; color: #64748b; font-size: 11px; }
.source-result-meta { display: grid; width: 218px; flex: 0 0 218px; grid-template-columns: 72px 28px 78px 18px; align-items: center; gap: 7px; color: #64748b; }
.source-result-meta small { min-width: 0; font-size: 11px; font-variant-numeric: tabular-nums; white-space: nowrap; }
.source-result-meta .source-version { text-align: center; }
.source-result-meta .source-product-count { text-align: right; }
.source-result-meta svg { color: #2563eb; }
.source-result-meta .business-tag { width: 72px; min-height: 22px; justify-content: center; padding: 0 5px; font-size: 11px; font-style: normal; }
.source-picker-state { display: flex; height: 100%; align-items: center; justify-content: center; flex-direction: column; padding: 30px; color: #94a3b8; text-align: center; }
.source-picker-state > svg { margin-bottom: 9px; color: #94a3b8; }
.source-picker-state strong { color: #334155; font-size: 14px; }
.source-picker-state span { margin: 6px 0 13px; color: #64748b; font-size: 12px; }
.source-picker-pagination { display: flex; min-height: 42px; align-items: center; justify-content: space-between; gap: 12px; color: #64748b; font-size: 12px; }
.source-picker-pagination :deep(.el-pagination) { flex: 0 0 auto; }
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; }
@media (max-width: 760px) {
  .template-page { height: auto; min-height: calc(100vh - 84px); overflow: visible; }
  .template-page-header { flex: 0 0 auto; align-items: stretch; flex-direction: column; }
  .template-page-header { padding: 14px; }
  .source-picker-toolbar { align-items: stretch; flex-direction: column; }
  .source-picker-toolbar :deep(.el-input), .source-business-filter { width: 100%; }
  .source-business-filter button { flex: 1; }
  .source-result-meta { display: flex; width: auto; flex: 0 0 auto; }
  .source-result-meta small { display: none; }
  .source-result-row { gap: 8px; padding: 8px 10px; }
  .source-picker-pagination > span { display: none; }
  .source-picker-pagination { justify-content: flex-end; }
}
</style>
