import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import { apiDelete, apiFetchRaw, apiGet, apiPost, apiPut, apiUpload } from '@/api';
import { richTextToPlainText, sanitizeRichHtml } from '@platform-ui';

export function useQuestionAnswerLibrary(emit) {
  const url = new URL(location.href);
  const tab = ref(['knowledge', 'typical', 'questions'].includes(url.searchParams.get('qaTab')) ? url.searchParams.get('qaTab') : 'knowledge');
  const query = ref(url.searchParams.get('qaSearch') || ''), searchDraft = ref(query.value), category = ref(url.searchParams.get('qaCategory') || ''), filter = ref(url.searchParams.get('qaFilter') || 'all');
  const overview = ref({ categories: [], materialCount: 0, typicalCount: 0, pendingCount: 0, questionCount: 0, pending: [], typical: [], canManage: false });
  const items = ref([]), page = ref(1), total = ref(0), totalPages = ref(1), loading = ref(true), error = ref(''), overviewError = ref(''), notice = ref('');
  const dialogs = ref([]), busy = ref(false), discardOpen = ref(false), deleteTarget = ref(null), deleteError = ref('');
  const assignees = ref([]), assigneeLoading = ref(false), assigneeError = ref('');
  const previewSource = ref(''); let previewTrigger;
  let sequence = 0, dialogKey = 0, pendingLeave;
  const clone = value => JSON.parse(JSON.stringify(value));
  const dialogDirty = dialog => dialog.draft && (dialog.type === 'reply' ? Boolean(richTextToPlainText(dialog.draft.bodyHtml) || dialog.draft.sourceIds.length) : JSON.stringify(dialog.draft) !== dialog.original);
  const dirty = computed(() => dialogs.value.some(dialogDirty));
  const categoryOptions = computed(() => overview.value.categories);
  const peopleOptions = computed(() => {
    const options = assignees.value.map(row => ({ value: row.userId, label: row.name, pinyin: row.pinyin, pinyinInitials: row.pinyinInitials }));
    for (const dialog of dialogs.value) {
      const item = dialog.type === 'ask' && dialog.item;
      if (item?.assignedTo && !options.some(row => row.value === item.assignedTo)) {
        options.push({ value: item.assignedTo, label: `${item.assignedToName || '原回答人'}（原指定人员）`, disabled: true });
      }
    }
    return options;
  });
  const allCount = computed(() => overview.value.materialCount + overview.value.typicalCount);
  const statusText = item => item.isTypical ? '典型问题' : ({ open: '待解答', answered: '待提问人确认', satisfied: '已确认', needs_more: '需补充' }[item.workflowStatus] || '待解答');
  const statusClass = item => ({ open: 'is-open', answered: 'is-answered', satisfied: 'is-satisfied', needs_more: 'is-more' }[item.workflowStatus] || 'is-open');
  const formatTime = value => value ? new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false }).format(new Date(value)) : '—';
  function updateUrl() {
    const next = new URL(location.href); next.searchParams.set('qa', '1');
    const question = dialogs.value.find(dialog => dialog.type === 'question');
    for (const [key, value] of Object.entries({ qaTab: tab.value, qaSearch: query.value, qaCategory: category.value, qaFilter: filter.value === 'all' ? '' : filter.value, qaId: question?.id })) {
      if (value) next.searchParams.set(key, value); else next.searchParams.delete(key);
    }
    history.replaceState(history.state, '', next);
  }
  function clearNavigationState() {
    const next = new URL(location.href);
    for (const key of [...next.searchParams.keys()]) if (key === 'qa' || key.startsWith('qa')) next.searchParams.delete(key);
    history.replaceState(history.state, '', next);
  }
  async function loadOverview() {
    overviewError.value = '';
    try { overview.value = await apiGet('/api/crm/qa/overview'); }
    catch (caught) { overviewError.value = caught.message || '知识库概览加载失败'; }
  }
  async function loadItems(nextPage = 1) {
    const current = ++sequence; loading.value = true; error.value = '';
    try {
      const params = new URLSearchParams({ tab: tab.value, q: query.value, categoryId: category.value, filter: filter.value, page: String(nextPage) });
      const data = await apiGet(`/api/crm/qa/search?${params}`);
      if (sequence !== current) return;
      items.value = data.items; page.value = data.page; total.value = data.total; totalPages.value = data.totalPages;
    } catch (caught) { if (sequence === current) error.value = caught.message || '内容加载失败'; }
    finally { if (sequence === current) loading.value = false; }
  }
  async function refresh() { await Promise.all([loadOverview(), loadItems(page.value)]); }
  function search() { query.value = searchDraft.value.trim(); updateUrl(); loadItems(); }
  function switchTab(value) { tab.value = value; filter.value = 'all'; updateUrl(); loadItems(); }
  function chooseCategory(value) { category.value = value; if (tab.value === 'questions') tab.value = 'knowledge'; updateUrl(); loadItems(); }
  function changeFilter() { updateUrl(); loadItems(); }
  function clearSearch() { searchDraft.value = ''; query.value = ''; search(); }
  function newDialog(type, title, draft = null, extra = {}) {
    const trigger = document.activeElement;
    const state = reactive({ key: ++dialogKey, type, title, draft, original: draft ? JSON.stringify(draft) : '', error: '', loading: false, item: null, trigger, ...extra });
    dialogs.value.push(state); return dialogs.value.at(-1);
  }
  function closeNow(dialog) { const index = dialogs.value.indexOf(dialog); if (index >= 0) dialogs.value.splice(index); updateUrl(); }
  function requestLeave(action, hasChanges = dirty.value) {
    if (busy.value) return;
    if (!hasChanges) { action(); return; }
    pendingLeave = action; discardOpen.value = true;
  }
  function closeDialog(dialog) { requestLeave(() => closeNow(dialog), dialogDirty(dialog)); }
  function confirmDiscard() { const action = pendingLeave; pendingLeave = null; discardOpen.value = false; action?.(); }
  async function loadPeople() {
    if (assigneeLoading.value) return;
    assigneeLoading.value = true; assigneeError.value = '';
    try { assignees.value = (await apiGet('/api/crm/qa/assignees')).items || []; }
    catch (caught) { assigneeError.value = caught.message || '回答人加载失败'; }
    finally { assigneeLoading.value = false; }
  }
  function ask(item = null) {
    const draft = { question: item?.question || '', description: item?.description || '', categoryId: item?.categoryId || category.value || categoryOptions.value[0]?.id || '', assignedTo: item?.assignedTo || '', attachments: clone(item?.attachments || []) };
    newDialog('ask', item ? '编辑问题' : '提出问题', draft, { item }); loadPeople();
  }
  async function reloadQuestion(dialog) {
    const data = await apiGet(`/api/crm/question-answers/${dialog.id}?grouped=1`);
    if (dialogs.value.includes(dialog)) dialog.item = data.item;
  }
  async function refreshSavedQuestion(dialog, message) {
    try { await reloadQuestion(dialog); }
    catch (caught) { dialog.error = `${message}，详情刷新失败，请关闭后重新打开。${caught.message || ''}`; }
  }
  async function openQuestion(row) {
    const dialog = newDialog('question', '问题详情', null, { id: row.id, loading: true }); updateUrl();
    try { await reloadQuestion(dialog); }
    catch (caught) { dialog.error = caught.message || '问题加载失败'; }
    finally { dialog.loading = false; }
  }
  async function openMaterial(row) {
    const dialog = newDialog('materialDetail', '知识资料详情', null, { id: row.id, loading: true });
    try { const data = await apiGet(`/api/crm/qa/materials/${row.id}`); if (dialogs.value.includes(dialog)) dialog.item = data.item; }
    catch (caught) { dialog.error = caught.message || '资料加载失败'; }
    finally { dialog.loading = false; }
  }
  function editMaterial(item = null) {
    newDialog('material', item ? '编辑知识资料' : '上传知识资料', {
      title: item?.title || '', categoryId: item?.categoryId || category.value || categoryOptions.value[0]?.id || '',
      tags: (item?.tags || []).join('、'), summary: item?.summary || '', content: item?.content || '', attachment: clone(item?.attachment || null),
    }, { item });
  }
  function openReply(dialog) { newDialog('reply', '回答问题', { bodyHtml: '', sourceIds: [] }, { parent: dialog }); }
  function openPromote(dialog) { newDialog('promote', '沉淀为典型问题', { title: dialog.item.typicalTitle || dialog.item.question }, { parent: dialog }); }
  function manageCategories() {
    const draft = { items: clone(categoryOptions.value).map(({ id, name, revision }) => ({ id, name, revision })), newName: '' };
    newDialog('categories', '分类管理', draft, { snapshot: Object.fromEntries(categoryOptions.value.map(row => [row.id, row.revision])) });
  }
  function moveCategory(dialog, index, direction) {
    const target = index + direction; if (target < 0 || target >= dialog.draft.items.length) return;
    [dialog.draft.items[index], dialog.draft.items[target]] = [dialog.draft.items[target], dialog.draft.items[index]];
  }
  async function upload(dialog, event) {
    const files = [...(event.target.files || [])]; event.target.value = '';
    if (!files.length || busy.value) return;
    if ((dialog.draft.attachments?.length || 0) + files.length > 10) { dialog.error = '最多上传10个附件'; return; }
    busy.value = true; dialog.error = '';
    try {
      for (const file of files) {
        if (file.size > 20 * 1024 * 1024) throw new Error('单个文件不能超过20MB');
        const form = new FormData(); form.append('file', file);
        const data = await apiUpload('/api/crm/qa/attachments', form);
        if (dialog.type === 'material') {
          dialog.draft.attachment = data.item;
          if (!dialog.draft.content && data.text) dialog.draft.content = data.text;
        } else dialog.draft.attachments.push(data.item);
      }
    } catch (caught) { dialog.error = caught.message || '附件上传失败，请重试'; }
    finally { busy.value = false; }
  }
  async function download(file, dialog) {
    try {
      const response = await apiFetchRaw(file.url); const blob = await response.blob();
      const objectUrl = URL.createObjectURL(blob), link = document.createElement('a');
      link.href = objectUrl; link.download = file.name; document.body.appendChild(link); link.click(); link.remove();
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
    } catch (caught) { dialog.error = caught.message || '附件下载失败'; }
  }
  async function submit(dialog) {
    if (busy.value) return;
    dialog.error = ''; busy.value = true;
    try {
      const draft = dialog.draft;
      if (dialog.type === 'ask') {
        if (!draft.question.trim() || !draft.description.trim()) throw new Error('请填写问题标题和问题描述');
        const payload = { ...draft, attachmentIds: draft.attachments.map(row => row.id), revision: dialog.item?.revision }; delete payload.attachments;
        const data = dialog.item ? await apiPut(`/api/crm/question-answers/${dialog.item.id}?grouped=1`, payload) : await apiPost('/api/crm/question-answers?grouped=1', payload);
        const parent = dialogs.value.find(row => row.type === 'question' && row.id === data.item.id); if (parent) parent.item = data.item;
        if (!dialog.item) { tab.value = 'questions'; filter.value = 'all'; category.value = ''; query.value = ''; searchDraft.value = ''; page.value = 1; }
        closeNow(dialog); notice.value = dialog.item ? '问题已保存' : '问题已发布';
      } else if (dialog.type === 'reply') {
        if (!richTextToPlainText(draft.bodyHtml)) throw new Error('请填写回答内容');
        await apiPost(`/api/crm/question-answers/${dialog.parent.id}/comments`, { bodyHtml: sanitizeRichHtml(draft.bodyHtml), sourceIds: draft.sourceIds });
        closeNow(dialog);
        notice.value = '回答已提交'; await refreshSavedQuestion(dialog.parent, '回答已提交');
      } else if (dialog.type === 'material') {
        if (!draft.title.trim()) throw new Error('请填写资料标题');
        const payload = { title: draft.title, categoryId: draft.categoryId, summary: draft.summary, content: draft.content,
          tags: [...new Set(draft.tags.split(/[\s,，、;；|]+/).filter(Boolean))], attachmentId: draft.attachment?.id || '', revision: dialog.item?.revision };
        const data = dialog.item ? await apiPut(`/api/crm/qa/materials/${dialog.item.id}`, payload) : await apiPost('/api/crm/qa/materials', payload);
        const parent = dialogs.value.find(row => row.type === 'materialDetail' && row.id === data.item.id); if (parent) parent.item = data.item;
        closeNow(dialog); notice.value = '资料已保存';
      } else if (dialog.type === 'categories') {
        const entries = [...draft.items]; if (draft.newName.trim()) entries.push({ name: draft.newName.trim() });
        await apiPut('/api/crm/qa/categories', { items: entries, snapshot: dialog.snapshot });
        if (!entries.some(row => row.id === category.value)) category.value = '';
        closeNow(dialog); notice.value = '分类已保存';
      } else if (dialog.type === 'promote') {
        const data = await apiPost(`/api/crm/question-answers/${dialog.parent.id}/workflow?grouped=1`, { action: 'promote', title: draft.title, latestCommentId: dialog.parent.item.latestCommentId });
        dialog.parent.item = data.item; closeNow(dialog); tab.value = 'typical'; category.value = ''; query.value = ''; searchDraft.value = ''; page.value = 1; notice.value = '已沉淀为典型问题';
      }
      updateUrl(); await refresh();
    } catch (caught) { dialog.error = caught.message || '保存失败，请重试'; }
    finally { busy.value = false; }
  }
  async function confirmAnswer(dialog, action) {
    if (busy.value) return; busy.value = true; dialog.error = '';
    try {
      const data = await apiPost(`/api/crm/question-answers/${dialog.id}/workflow?grouped=1`, { action, latestCommentId: dialog.item.latestCommentId });
      dialog.item = data.item; await refresh();
    } catch (caught) { dialog.error = caught.message || '确认失败'; }
    finally { busy.value = false; }
  }
  async function pin(dialog, comment) {
    if (busy.value) return; busy.value = true; dialog.error = '';
    try {
      await apiPut(`/api/crm/question-answers/${dialog.id}/comments/${comment.id}?grouped=1`, { isPinned: !comment.isPinned });
      await refreshSavedQuestion(dialog, '置顶状态已保存'); await refresh();
    } catch (caught) { dialog.error = caught.message || '置顶失败'; }
    finally { busy.value = false; }
  }
  async function moreAnswers(dialog, group) {
    if (busy.value) return; busy.value = true; dialog.error = '';
    try {
      const current = dialog.item.discussion[group];
      const data = await apiGet(`/api/crm/question-answers/${dialog.id}/comments?group=${group}&page=${current.page + 1}`);
      dialog.item.discussion[group] = { ...data, items: [...new Map([...current.items, ...data.items].map(row => [row.id, row])).values()] };
    } catch (caught) { dialog.error = caught.message || '回答加载失败'; }
    finally { busy.value = false; }
  }
  function askDelete(dialog, comment = null) { deleteError.value = ''; deleteTarget.value = { dialog, comment }; }
  async function confirmDelete() {
    if (!deleteTarget.value || busy.value) return; busy.value = true; deleteError.value = '';
    const { dialog, comment } = deleteTarget.value;
    try {
      const path = comment ? `/api/crm/question-answers/${dialog.id}/comments/${comment.id}` : dialog.type === 'question' ? `/api/crm/question-answers/${dialog.id}` : `/api/crm/qa/materials/${dialog.id}`;
      await apiDelete(path, { body: comment ? {} : { revision: dialog.item.revision } });
      deleteTarget.value = null;
      if (comment) await refreshSavedQuestion(dialog, '回答已删除'); else closeNow(dialog);
      await refresh();
    } catch (caught) { deleteError.value = caught.message || '删除失败'; }
    finally { busy.value = false; }
  }
  function richHtml(comment) {
    if (comment.bodyHtml) return sanitizeRichHtml(comment.bodyHtml);
    const node = document.createElement('div'); node.textContent = comment.body || '';
    return `<p>${node.innerHTML.replace(/\n/g, '<br>')}</p>`;
  }
  function previewImage(event) {
    const image = event.target.closest('.mj-qa-rich img');
    if (!image || (event.type === 'keydown' && !['Enter', ' '].includes(event.key))) return;
    event.preventDefault(); event.stopPropagation(); previewTrigger = image; previewSource.value = image.src;
  }
  function closePreview() { previewSource.value = ''; nextTick(() => previewTrigger?.isConnected && previewTrigger.focus()); }
  watch(dialogs, async () => { await nextTick(); document.querySelectorAll('.mj-qa-rich img').forEach(image => { image.tabIndex = 0; image.setAttribute('role', 'button'); image.setAttribute('aria-label', '预览回答图片'); }); }, { deep: true });
  watch(dirty, value => emit('dirty-change', value));
  function beforeUnload(event) { if (dirty.value || busy.value) { event.preventDefault(); event.returnValue = ''; } }
  onMounted(async () => { window.addEventListener('beforeunload', beforeUnload); await refresh(); if (url.searchParams.get('qaId')) await openQuestion({ id: url.searchParams.get('qaId') }); updateUrl(); });
  onBeforeUnmount(() => { ++sequence; window.removeEventListener('beforeunload', beforeUnload); emit('dirty-change', false); });
  return { tab, query, searchDraft, category, filter, overview, items, page, total, totalPages, loading, error, overviewError, notice,
    dialogs, busy, dirty, discardOpen, deleteTarget, deleteError, assigneeLoading, assigneeError, categoryOptions, peopleOptions, allCount, previewSource,
    statusText, statusClass, formatTime, refresh, loadOverview, loadItems, search, switchTab, chooseCategory, changeFilter, clearSearch,
    clearNavigationState, requestLeave, closeDialog, confirmDiscard, loadPeople, ask, openQuestion, openMaterial, editMaterial, openReply, openPromote,
    manageCategories, moveCategory, upload, download, submit, confirmAnswer, pin, moreAnswers, askDelete, confirmDelete, richHtml, previewImage, closePreview };
}
