<script setup>
import { reactive } from 'vue';
import { ArrowDown, ArrowUp, LoaderCircle, Pin } from '@lucide/vue';
import { PlatformConfirmDialog, PlatformImagePreviewDialog, PlatformRichTextEditor } from '@platform-ui';
import CrmSearchableSelect from './CrmSearchableSelect.vue';
import CrmQaModal from './CrmQaModal_web.vue';
import CrmQaDiscardDialog from './CrmQaDiscardDialog_web.vue';
import { useQuestionAnswerLibrary } from './useQuestionAnswerLibrary_web';
import './crm-question-answer-library.css';
defineProps({ crmPermission: Object, subPage: String, navigationSuspended: Boolean });
const emit = defineEmits(['dirty-change', 'navigate-back']);
const qa = reactive(useQuestionAnswerLibrary(emit));
const questionFilters = [['all', '全部问题'], ['open', '待解答'], ['answered', '待确认/已确认'], ['mine', '我的提问'], ['assigned', '指定给我'], ['typical', '典型问题']];
defineExpose({ hasPendingChanges: () => qa.dirty || qa.busy, isBusy: () => qa.busy, clearNavigationState: qa.clearNavigationState, requestLeave: qa.requestLeave });
</script>

<template>
  <section class="mj-qa-workspace mj-qa-shell" aria-label="一问一答知识库" :inert="qa.dialogs.length || qa.discardOpen || qa.deleteTarget ? true : undefined">
    <header class="mj-qa-head">
      <div class="mj-qa-head-title"><h2>一问一答</h2><span>销售知识库、提问墙与经验沉淀</span></div>
      <div class="mj-qa-head-actions">
        <button type="button" class="mj-qa-button is-secondary" @click="qa.editMaterial()">上传资料</button>
        <button type="button" class="mj-qa-button" @click="qa.ask()">我要提问</button>
        <button type="button" class="mj-qa-button is-secondary" @click="emit('navigate-back')">返回</button>
      </div>
    </header>
    <div class="mj-qa-layout">
      <aside class="mj-qa-sidebar" aria-label="知识库导航">
        <section class="mj-qa-panel">
          <div class="mj-qa-panel-title"><strong>知识库</strong><span>{{ qa.overview.materialCount }} 份资料</span></div>
          <nav class="mj-qa-nav-list" aria-label="知识库视图">
            <button v-for="view in [{ key: 'knowledge', label: '全部资料', count: qa.allCount }, { key: 'typical', label: '典型问题', count: qa.overview.typicalCount }, { key: 'questions', label: '提问墙', count: qa.overview.pendingCount }]" :key="view.key" type="button" class="mj-qa-nav-item" :class="{ 'is-active': qa.tab === view.key }" :aria-current="qa.tab === view.key ? 'page' : undefined" @click="qa.switchTab(view.key)"><span>{{ view.label }}</span><span class="mj-qa-count">{{ view.count }}</span></button>
          </nav>
        </section>
        <section class="mj-qa-panel">
          <div class="mj-qa-panel-title"><strong>分类</strong><button v-if="qa.overview.canManage" type="button" class="mj-qa-reference-link" @click="qa.manageCategories">管理</button></div>
          <nav class="mj-qa-category-list" aria-label="知识分类">
            <button type="button" class="mj-qa-category-item" :class="{ 'is-active': !qa.category }" :aria-pressed="!qa.category" @click="qa.chooseCategory('')"><span>全部分类</span><span class="mj-qa-count">{{ qa.allCount }}</span></button>
            <button v-for="item in qa.categoryOptions" :key="item.id" type="button" class="mj-qa-category-item" :class="{ 'is-active': qa.category === item.id }" :aria-pressed="qa.category === item.id" @click="qa.chooseCategory(item.id)"><span>{{ item.name }}</span><span class="mj-qa-count">{{ item.count }}</span></button>
          </nav>
        </section>
      </aside>
      <main class="mj-qa-main" aria-label="知识库内容">
        <section class="mj-qa-search-panel">
          <form class="mj-qa-search-form" @submit.prevent="qa.search">
            <input v-model="qa.searchDraft" type="search" class="mj-qa-input" aria-label="检索知识库" placeholder="输入销售问题、客户场景、产品或关键词，例如：竞品绑定怎么办" />
            <select v-model="qa.category" class="mj-qa-select" aria-label="资料分类" @change="qa.search"><option value="">全部分类</option><option v-for="item in qa.categoryOptions" :key="item.id" :value="item.id">{{ item.name }}</option></select>
            <button type="submit" class="mj-qa-button">智能检索</button><button type="button" class="mj-qa-button is-secondary" @click="qa.clearSearch">清除</button>
          </form>
          <div class="mj-qa-search-hint"><em>智能理解</em><span>会结合关键词、同义词、分类和资料正文匹配多个来源，答案由你自行判断。</span></div>
        </section>
        <p v-if="qa.notice" class="mj-qa-notice" role="status">{{ qa.notice }}</p>
        <div v-if="qa.overviewError" class="mj-qa-error" role="alert">{{ qa.overviewError }}<button type="button" class="mj-qa-reference-link" @click="qa.loadOverview">重试</button></div>
        <section class="mj-qa-section-head">
          <strong>{{ qa.tab === 'questions' ? '提问墙' : qa.tab === 'typical' ? '典型问题' : qa.query ? `检索结果（${qa.total}）` : '推荐资料与典型问题' }}</strong>
          <div class="mj-qa-inline-actions">
            <template v-if="qa.tab === 'questions'"><select v-model="qa.filter" class="mj-qa-select" aria-label="问题筛选" @change="qa.changeFilter"><option v-for="[value, label] in questionFilters" :key="value" :value="value">{{ label }}</option></select><button type="button" class="mj-qa-button" @click="qa.ask()">我要提问</button></template>
            <template v-else><span>{{ qa.query ? '按相关度排序' : '最近更新优先' }}</span><button type="button" class="mj-qa-button is-secondary" @click="qa.editMaterial()">上传资料</button></template>
          </div>
        </section>
        <div v-if="qa.loading" class="mj-qa-empty" role="status">正在加载…</div>
        <div v-else-if="qa.error" class="mj-qa-error" role="alert">{{ qa.error }}<button class="mj-qa-button is-secondary" @click="qa.loadItems()">重试</button></div>
        <div v-else class="mj-qa-result-list">
          <div v-if="!qa.items.length" class="mj-qa-empty">{{ qa.tab === 'questions' ? '当前筛选下还没有问题。' : '没有找到匹配内容。可以换一种问法，或直接发布一个问题。' }}</div>
          <button v-for="item in qa.items" :key="item.id" type="button" class="mj-qa-result-card" @click="item.kind === 'material' ? qa.openMaterial(item) : qa.openQuestion(item)">
            <span class="mj-qa-result-top"><strong class="mj-qa-result-title">{{ item.title }}</strong><span class="mj-qa-badge" :class="qa.tab === 'questions' ? qa.statusClass(item) : item.kind === 'typical' ? 'is-typical' : 'is-category'">{{ qa.tab === 'questions' ? qa.statusText(item) : item.kind === 'typical' ? '典型问题' : '知识资料' }}</span></span>
            <span class="mj-qa-result-summary">{{ qa.tab === 'questions' ? item.description : item.summary }}</span>
            <span class="mj-qa-meta-line"><span :class="qa.tab === 'questions' ? 'mj-qa-badge is-category' : ''">{{ item.category }}</span><template v-if="qa.tab === 'questions'"><span>提问人：{{ item.createdByName || '—' }}</span><span>{{ item.assignedToName ? `指定：${item.assignedToName}` : '提问墙' }}</span><span>{{ item.commentCount }} 个回答</span></template><span v-else>来源：{{ item.sourceName }}</span><time :datetime="item.updatedAt">{{ qa.formatTime(item.updatedAt) }}</time></span>
            <span v-if="item.matchedTerms?.length" class="mj-qa-match-line"><span>匹配</span><span v-for="term in item.matchedTerms" :key="term">{{ term }}</span></span>
          </button>
          <nav v-if="qa.totalPages > 1" class="mj-qa-pagination" aria-label="内容分页"><button type="button" class="mj-qa-button is-secondary" :disabled="qa.page <= 1" @click="qa.loadItems(qa.page - 1)">上一页</button><span>{{ qa.page }} / {{ qa.totalPages }} · 共 {{ qa.total }} 条</span><button type="button" class="mj-qa-button is-secondary" :disabled="qa.page >= qa.totalPages" @click="qa.loadItems(qa.page + 1)">下一页</button></nav>
        </div>
      </main>
      <aside class="mj-qa-right" aria-label="提问与待处理">
        <section class="mj-qa-panel">
          <div class="mj-qa-panel-title"><strong>快速提问</strong><span>不指定人＝提问墙</span></div>
          <div class="mj-qa-quick-copy">遇到客户、产品、竞品、项目或商务问题，可以先检索；找不到答案时直接提问，指定回答人或交给团队共同回答。</div>
          <div class="mj-qa-quick-actions"><button class="mj-qa-button" @click="qa.ask()">写下一个问题</button><button class="mj-qa-button is-secondary" @click="qa.editMaterial()">上传知识资料</button></div>
          <div class="mj-qa-stat-grid"><div class="mj-qa-stat"><span>知识资料</span><strong>{{ qa.overview.materialCount }}</strong></div><div class="mj-qa-stat"><span>待处理问题</span><strong>{{ qa.overview.pendingCount }}</strong></div></div>
        </section>
        <section v-for="group in [{ key: 'pending', title: '待处理问题' }, { key: 'typical', title: '最近典型问题' }]" :key="group.key" class="mj-qa-panel">
          <div class="mj-qa-panel-title"><strong>{{ group.title }}</strong><span>{{ group.key === 'pending' ? qa.overview.pendingCount : qa.overview.typicalCount }} 条</span></div>
          <div class="mj-qa-mini-list"><button v-for="item in qa.overview[group.key]" :key="item.id" type="button" class="mj-qa-mini-item" @click="qa.openQuestion(item)"><strong>{{ item.typicalTitle || item.title }}</strong><span>{{ group.key === 'pending' ? (item.assignedToName ? `指定给 ${item.assignedToName}` : '提问墙待回答') : qa.formatTime(item.updatedAt) }}｜{{ item.category }}</span></button><div v-if="!qa.overview[group.key].length" class="mj-qa-empty">{{ group.key === 'pending' ? '暂时没有需要处理的问题。' : '还没有沉淀典型问题。' }}</div></div>
        </section>
      </aside>
    </div>
  </section>
  <CrmQaModal v-for="(dialog, index) in qa.dialogs" :key="dialog.key" :title="dialog.title" :subtitle="dialog.type === 'ask' ? '可以指定回答人，也可以直接发布到提问墙。' : dialog.type === 'material' ? '资料会参与后续检索，也可以作为回答引用来源。' : dialog.item?.category || ''" :small="['ask', 'promote', 'categories'].includes(dialog.type)" :busy="qa.busy" :return-focus="dialog.trigger" :suspended="index !== qa.dialogs.length - 1 || qa.discardOpen || Boolean(qa.deleteTarget) || navigationSuspended || Boolean(qa.previewSource)" @close="qa.closeDialog(dialog)">
    <p v-if="dialog.loading" class="mj-qa-empty" role="status">正在加载…</p>
    <form v-else-if="dialog.draft" :id="`qa-form-${dialog.key}`" @submit.prevent="qa.submit(dialog)">
      <fieldset :disabled="qa.busy" class="mj-qa-form-grid">
        <template v-if="dialog.type === 'ask'">
          <label class="mj-qa-field is-full"><span>问题标题 <em class="mj-qa-required">*</em></span><input v-model="dialog.draft.question" data-autofocus class="mj-qa-input" maxlength="500" required placeholder="例如：客户长期绑定竞品时还有哪些切入方式？" /></label>
          <label class="mj-qa-field"><span>问题分类</span><select v-model="dialog.draft.categoryId" class="mj-qa-select"><option value="">未分类</option><option v-for="item in qa.categoryOptions" :key="item.id" :value="item.id">{{ item.name }}</option></select></label>
          <div class="mj-qa-field"><span>指定回答人</span><CrmSearchableSelect v-model="dialog.draft.assignedTo" :options="qa.peopleOptions" directory-search :disabled="qa.busy || qa.assigneeLoading" aria-label="指定回答人" :placeholder="qa.assigneeLoading ? '正在加载回答人…' : '不指定，发布到提问墙'" /><span v-if="qa.assigneeError" role="alert" class="mj-qa-error">{{ qa.assigneeError }}<button type="button" class="mj-qa-reference-link" @click="qa.loadPeople">重试</button></span></div>
          <label class="mj-qa-field is-full"><span>问题描述 <em class="mj-qa-required">*</em></span><textarea v-model="dialog.draft.description" class="mj-qa-textarea" maxlength="20000" required placeholder="请写清楚客户场景、已知条件和你希望得到的帮助。" /></label>
          <label class="mj-qa-field is-full"><span>相关附件</span><input type="file" multiple class="mj-qa-input" @change="qa.upload(dialog, $event)" /><span class="mj-qa-field-note">支持报价、方案、截图等，每个文件不超过20MB。</span></label>
          <div v-if="dialog.draft.attachments.length" class="mj-qa-attachment-list mj-qa-full"><div v-for="(file, fileIndex) in dialog.draft.attachments" :key="file.id" class="mj-qa-attachment mj-qa-attachment-row"><span>{{ file.name }}</span><button type="button" class="mj-qa-reference-link" :aria-label="`移除附件：${file.name}`" @click="dialog.draft.attachments.splice(fileIndex, 1)">移除</button></div></div>
        </template>
        <template v-else-if="dialog.type === 'material'">
          <label class="mj-qa-field is-full"><span>资料标题 <em class="mj-qa-required">*</em></span><input v-model="dialog.draft.title" data-autofocus class="mj-qa-input" required maxlength="500" placeholder="例如：区域经销商开发方法" /></label>
          <label class="mj-qa-field"><span>资料分类</span><select v-model="dialog.draft.categoryId" class="mj-qa-select"><option value="">未分类</option><option v-for="item in qa.categoryOptions" :key="item.id" :value="item.id">{{ item.name }}</option></select></label>
          <label class="mj-qa-field"><span>检索标签</span><input v-model="dialog.draft.tags" class="mj-qa-input" placeholder="用顿号或逗号分隔" /></label>
          <label class="mj-qa-field is-full"><span>摘要</span><input v-model="dialog.draft.summary" class="mj-qa-input" maxlength="2000" placeholder="用一句话说明这份资料解决什么问题" /></label>
          <label class="mj-qa-field is-full"><span>上传文件</span><input type="file" class="mj-qa-input" @change="qa.upload(dialog, $event)" /><span class="mj-qa-field-note">TXT、MD、CSV、JSON、HTML等文本文件会读取正文；PDF、Word、PPT请补充正文摘要。单个文件不超过20MB。</span></label>
          <div v-if="dialog.draft.attachment" class="mj-qa-attachment mj-qa-attachment-row mj-qa-full"><span>{{ dialog.draft.attachment.name }}</span><button type="button" class="mj-qa-reference-link" @click="dialog.draft.attachment = null">移除附件</button></div>
          <label class="mj-qa-field is-full"><span>正文或知识摘要</span><textarea v-model="dialog.draft.content" class="mj-qa-textarea" maxlength="250000" placeholder="可以粘贴资料正文、会议纪要或整理后的知识摘要。" /></label>
        </template>
        <template v-else-if="dialog.type === 'categories'">
          <div class="mj-qa-category-edit-list mj-qa-full"><div v-for="(item, rowIndex) in dialog.draft.items" :key="item.id" class="mj-qa-category-edit-row"><input v-model="item.name" class="mj-qa-input" aria-label="分类名称" required maxlength="80" /><div class="mj-qa-inline-actions"><button type="button" class="mj-qa-button is-secondary" :aria-label="`上移分类：${item.name}`" :disabled="rowIndex === 0" @click="qa.moveCategory(dialog, rowIndex, -1)"><ArrowUp class="h-3 w-3" /></button><button type="button" class="mj-qa-button is-secondary" :aria-label="`下移分类：${item.name}`" :disabled="rowIndex === dialog.draft.items.length - 1" @click="qa.moveCategory(dialog, rowIndex, 1)"><ArrowDown class="h-3 w-3" /></button><button type="button" class="mj-qa-button is-danger" @click="dialog.draft.items.splice(rowIndex, 1)">删除</button></div></div></div>
          <label class="mj-qa-field is-full"><span>新增分类</span><input v-model="dialog.draft.newName" class="mj-qa-input" maxlength="80" placeholder="例如：区域市场" /></label><span class="mj-qa-field-note mj-qa-full">删除分类后，原有资料和问题保留为未分类。</span>
        </template>
        <template v-else-if="dialog.type === 'reply'">
          <strong class="mj-qa-detail-title mj-qa-full">{{ dialog.parent.item.question }}</strong><div class="mj-qa-field is-full"><span>写回答</span><PlatformRichTextEditor v-model="dialog.draft.bodyHtml" aria-label="回答内容" :disabled="qa.busy" placeholder="结合实际经验回答，写清楚判断依据和下一步动作，可粘贴图片。" /></div>
          <div v-if="dialog.parent.item.references?.length" class="mj-qa-field is-full"><span>引用知识资料（可多选）</span><div class="mj-qa-source-list"><label v-for="source in dialog.parent.item.references" :key="source.id" class="mj-qa-source-choice"><input v-model="dialog.draft.sourceIds" type="checkbox" :value="source.id" /><span><strong>{{ source.title }}</strong><span>{{ source.summary || source.category }}</span></span></label></div></div>
        </template>
        <template v-else-if="dialog.type === 'promote'"><label class="mj-qa-field is-full"><span>典型问题标题 <em class="mj-qa-required">*</em></span><input v-model="dialog.draft.title" data-autofocus class="mj-qa-input" required maxlength="500" /></label><span class="mj-qa-field-note mj-qa-full">沉淀后，其他销售可以在知识库检索到这个问题和已确认的回答。</span></template>
      </fieldset>
    </form>
    <article v-else-if="dialog.type === 'materialDetail' && dialog.item" class="mj-qa-material-detail">
      <h3 class="mj-qa-detail-title">{{ dialog.item.title }}</h3><div class="mj-qa-meta-line"><span class="mj-qa-badge is-category">{{ dialog.item.category }}</span><span>上传人：{{ dialog.item.createdByName || '—' }}</span><span>更新时间：{{ qa.formatTime(dialog.item.updatedAt) }}</span></div>
      <section v-if="dialog.item.summary" class="mj-qa-answer-card"><strong>摘要</strong><div class="mj-qa-detail-copy">{{ dialog.item.summary }}</div></section><section class="mj-qa-answer-card"><strong>正文</strong><div class="mj-qa-detail-copy">{{ dialog.item.content || '暂无正文，请编辑资料补充。' }}</div></section>
      <div class="mj-qa-meta-line"><span v-for="tag in dialog.item.tags" :key="tag" class="mj-qa-badge">{{ tag }}</span></div><div v-if="dialog.item.attachment" class="mj-qa-attachment"><button type="button" class="mj-qa-reference-link" @click="qa.download(dialog.item.attachment, dialog)">下载附件：{{ dialog.item.attachment.name }}</button></div>
    </article>
    <article v-else-if="dialog.type === 'question' && dialog.item" class="mj-qa-question-detail">
      <h3 class="mj-qa-detail-title">{{ dialog.item.question }}</h3><div class="mj-qa-meta-line"><span class="mj-qa-badge" :class="qa.statusClass(dialog.item)">{{ qa.statusText(dialog.item) }}</span><span>提问人：{{ dialog.item.createdByName || '—' }}</span><span v-if="dialog.item.assignedToName">指定给：{{ dialog.item.assignedToName }}</span><time :datetime="dialog.item.createdAt">{{ qa.formatTime(dialog.item.createdAt) }}</time></div>
      <section v-if="dialog.item.description" class="mj-qa-answer-card"><div class="mj-qa-detail-copy">{{ dialog.item.description }}</div></section><div v-if="dialog.item.attachments?.length" class="mj-qa-attachment-list"><div v-for="file in dialog.item.attachments" :key="file.id" class="mj-qa-attachment"><button type="button" class="mj-qa-reference-link" @click="qa.download(file, dialog)">问题附件：{{ file.name }}</button></div></div>
      <section v-for="group in ['pinned', 'regular']" :key="group" class="mj-qa-answer-section" :aria-label="group === 'pinned' ? '置顶解答' : '回答记录'">
        <div class="mj-qa-section-head"><strong>{{ group === 'pinned' ? '置顶解答' : '回答记录' }}（{{ dialog.item.discussion[group]?.total || 0 }}）</strong><span v-if="group === 'regular'">可以引用知识资料作为来源</span></div>
        <div class="mj-qa-answer-list"><div v-if="!dialog.item.discussion[group]?.items.length" class="mj-qa-empty">{{ group === 'pinned' ? '暂无置顶解答。' : '还没有回答，欢迎补充。' }}</div>
          <article v-for="answer in dialog.item.discussion[group]?.items" :key="answer.id" class="mj-qa-answer-card"><div class="mj-qa-answer-head"><strong>{{ answer.createdByName || '—' }}</strong><div class="mj-qa-inline-actions"><Pin v-if="answer.isPinned" class="h-3 w-3 text-amber-600" aria-label="已置顶" /><time :datetime="answer.createdAt">{{ qa.formatTime(answer.createdAt) }}</time><button v-if="answer.canPin" type="button" class="mj-qa-reference-link" :disabled="qa.busy" @click="qa.pin(dialog, answer)">{{ answer.isPinned ? '取消置顶' : '置顶' }}</button><button v-if="answer.canDelete" type="button" class="mj-qa-reference-link is-danger" :disabled="qa.busy" :aria-label="`删除回答：${answer.createdByName}`" @click="qa.askDelete(dialog, answer)">删除</button></div></div><div class="mj-qa-rich mj-qa-answer-copy" @click="qa.previewImage" @keydown="qa.previewImage" v-html="qa.richHtml(answer)" /><div v-if="answer.sources?.length" class="mj-qa-meta-line"><span>引用来源：</span><template v-for="source in answer.sources" :key="source.id"><span v-if="source.isDeleted">{{ source.title }}（已删除）</span><button v-else type="button" class="mj-qa-reference-link" @click="qa.openMaterial(source)">{{ source.title }}</button></template></div></article>
        </div>
        <button v-if="dialog.item.discussion[group]?.page < dialog.item.discussion[group]?.totalPages" class="mj-qa-reference-link" :disabled="qa.busy" @click="qa.moreAnswers(dialog, group)">{{ group === 'pinned' ? '加载更多置顶解答' : '加载更多回答' }}</button>
      </section>
      <div v-if="dialog.item.permissions.canConfirm" class="mj-qa-satisfaction"><span>这个回答是否解决了你的问题？</span><button class="mj-qa-button" :disabled="qa.busy" @click="qa.confirmAnswer(dialog, 'satisfied')">满意</button><button class="mj-qa-button is-secondary" :disabled="qa.busy" @click="qa.confirmAnswer(dialog, 'needs_more')">需要补充</button></div><div v-else-if="dialog.item.satisfaction === 'needs_more'" class="mj-qa-satisfaction">已标记为需要补充，回答人可以继续补充说明。</div>
      <div v-if="dialog.item.permissions.canPromote" class="mj-qa-satisfaction"><span>提问人已确认满意，可以沉淀为典型问题。</span><button class="mj-qa-button is-warning" :disabled="qa.busy" @click="qa.openPromote(dialog)">沉淀为典型问题</button></div><div v-if="dialog.item.isTypical" class="mj-qa-satisfaction">已进入典型问题库：{{ dialog.item.typicalTitle || dialog.item.question }}</div>
      <div class="mj-qa-inline-actions mj-qa-answer-action"><button v-if="dialog.item.permissions.canComment" class="mj-qa-button" :disabled="qa.busy" @click="qa.openReply(dialog)">写回答</button><span v-else class="mj-qa-field-note">当前问题已指定给其他回答人。</span></div>
    </article>
    <p v-if="dialog.error" class="mj-qa-error" role="alert">{{ dialog.error }}</p>
    <template #footer>
      <template v-if="dialog.draft"><button class="mj-qa-button is-secondary" :disabled="qa.busy" @click="qa.closeDialog(dialog)">取消</button><button type="submit" :form="`qa-form-${dialog.key}`" class="mj-qa-button" :class="{ 'is-warning': dialog.type === 'promote' }" :disabled="qa.busy"><LoaderCircle v-if="qa.busy" class="h-3 w-3 animate-spin" />{{ qa.busy ? '正在保存…' : ({ ask: dialog.item ? '保存问题' : '发布问题', material: '保存资料', categories: '保存分类', reply: '提交回答', promote: '确认沉淀' }[dialog.type]) }}</button></template>
      <template v-else><template v-if="dialog.type === 'question' && dialog.item"><button v-if="dialog.item.permissions.canDelete" class="mj-qa-button is-danger" :disabled="qa.busy" @click="qa.askDelete(dialog)">删除问题</button><button v-if="dialog.item.permissions.canEditQuestion" class="mj-qa-button is-secondary" :disabled="qa.busy" @click="qa.ask(dialog.item)">编辑问题</button></template><template v-if="dialog.type === 'materialDetail' && dialog.item?.canEdit"><button class="mj-qa-button is-danger" :disabled="qa.busy" @click="qa.askDelete(dialog)">删除资料</button><button class="mj-qa-button is-secondary" :disabled="qa.busy" @click="qa.editMaterial(dialog.item)">编辑资料</button></template><button class="mj-qa-button is-secondary" :disabled="qa.busy" @click="qa.closeDialog(dialog)">{{ index > 0 ? '返回' : '关闭' }}</button></template>
    </template>
  </CrmQaModal>
  <CrmQaDiscardDialog :open="qa.discardOpen" @cancel="qa.discardOpen = false" @confirm="qa.confirmDiscard" />
  <PlatformConfirmDialog :open="Boolean(qa.deleteTarget)" title="是否确认删除" message="删除后，其他人员将无法查看这条内容。" :busy="qa.busy" :error="qa.deleteError" @cancel="qa.deleteTarget = null" @confirm="qa.confirmDelete" />
  <PlatformImagePreviewDialog :open="Boolean(qa.previewSource)" :source="qa.previewSource" @close="qa.closePreview" />
</template>
