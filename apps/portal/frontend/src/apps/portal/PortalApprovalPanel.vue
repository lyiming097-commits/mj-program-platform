<script setup>
import { computed, ref } from 'vue';
import { ChevronRight, CircleUserRound, ClipboardCheck, RefreshCw } from '@lucide/vue';
import { approvalEntry } from './usePortalApprovals';

const props = defineProps({ data: Object, loading: Boolean, error: String, available: Boolean });
const emit = defineEmits(['refresh', 'open', 'record']);
const scope = ref('pending');
const tabs = [{ id: 'pending', label: '待我处理' }, { id: 'mine', label: '我创建的' },
  { id: 'processed', label: '我已处理' }, { id: 'copied', label: '抄送我的' }];
const section = computed(() => props.data?.sections?.[scope.value]);
const labels = { pending: '暂无待处理的审批', mine: '暂无我创建的审批', processed: '暂无已处理的审批', copied: '暂无抄送我的审批' };
const states = { pending: '处理中', pending_assignment: '待分配', completed: '已完成', rejected: '已拒绝', returned: '已退回', recalled: '已撤回' };
const dateFormatter = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23' });
function selectTab(event, index) {
  const next = event.key === 'ArrowRight' ? (index + 1) % tabs.length : event.key === 'ArrowLeft' ? (index + tabs.length - 1) % tabs.length
    : event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : null;
  if (next === null) return;
  event.preventDefault(); scope.value = tabs[next].id;
  document.getElementById(`portal-approval-${tabs[next].id}`)?.focus();
}
function time(value) {
  const date = new Date(value);
  if (!value || Number.isNaN(date.getTime())) return '—';
  const parts = Object.fromEntries(dateFormatter.formatToParts(date).map(part => [part.type, part.value]));
  return `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}:${parts.second}`;
}
</script>

<template>
  <article class="pa-panel pa-records" aria-label="审批" :aria-busy="loading">
    <header class="pa-record-header">
      <div class="pa-tabs" role="tablist" aria-label="审批分类">
        <button v-for="(tab, index) in tabs" :id="`portal-approval-${tab.id}`" :key="tab.id" type="button" role="tab"
          :aria-selected="scope === tab.id" aria-controls="portal-approval-records" :tabindex="scope === tab.id ? 0 : -1"
          :class="{ active: scope === tab.id }" @click="scope = tab.id" @keydown="selectTab($event, index)">
          {{ tab.label }}<span v-if="data">{{ data.sections[tab.id].total }}</span>
        </button>
      </div>
      <button class="pa-icon-button" type="button" aria-label="刷新审批" :disabled="loading || !available" @click="emit('refresh')"><RefreshCw :size="15" /></button>
      <a v-if="available" class="pa-more" :href="approvalEntry('records', '', scope)" @click="emit('open', $event, approvalEntry('records', '', scope))">更多<ChevronRight :size="14" /></a>
    </header>
    <div id="portal-approval-records" role="tabpanel" :aria-labelledby="`portal-approval-${scope}`" class="pa-record-body">
      <div v-if="!available" class="pa-empty"><ClipboardCheck /><span>新版审批中心尚未启用</span></div>
      <div v-else-if="error" class="pa-empty pa-error" role="alert"><span>{{ error }}</span><button type="button" class="pa-retry" @click="emit('refresh')">重试</button></div>
      <div v-else-if="loading && !data" class="pa-empty" role="status">正在加载审批…</div>
      <ul v-else-if="section?.items?.length" class="pa-record-list">
        <li v-for="record in section.items" :key="record.id">
          <a :href="approvalEntry(scope === 'pending' && record.canHandle ? 'handle' : 'detail', record.id, scope)"
            @click="emit('record', $event, approvalEntry(scope === 'pending' && record.canHandle ? 'handle' : 'detail', record.id, scope))">
            <span class="pa-record-avatar" aria-hidden="true"><CircleUserRound :size="32" /></span>
            <span class="pa-record-main">
              <span class="pa-record-heading"><strong :title="record.title || record.workflowName">{{ record.title || record.workflowName }}</strong><span :class="['pa-status', record.status]">{{ states[record.status] || record.status }}</span></span>
              <span class="pa-record-meta"><span>类型：流程</span><span class="pa-record-divider" aria-hidden="true">|</span><span>发起时间：<time :datetime="record.createdAt">{{ time(record.createdAt) }}</time></span></span>
            </span>
          </a>
        </li>
      </ul>
      <div v-else class="pa-empty"><ClipboardCheck /><span>{{ labels[scope] }}</span></div>
    </div>
  </article>
</template>

<style src="./portal-approvals.css"></style>
