<script setup>
import { computed, ref, watch } from 'vue';
import { ChevronRight, FileText } from '@lucide/vue';
import { approvalEntry } from './usePortalApprovals';
const props = defineProps({ data: Object, loading: Boolean, error: String, available: Boolean });
const emit = defineEmits(['open', 'start', 'refresh']);
const category = ref('');
const categories = computed(() => (props.data?.categories || []).filter(item => !item.deletedAt));
const workflows = computed(() => (props.data?.workflows || []).filter(item => !category.value || item.category === category.value));
watch(categories, values => { if (!values.some(item => item.key === category.value)) category.value = ''; });
</script>
<template>
  <section class="pa-panel pa-launcher" aria-labelledby="portal-start-approval-title" :aria-busy="loading">
    <header class="pa-launcher-header"><h2 id="portal-start-approval-title">发起审批</h2>
      <a v-if="available" class="pa-more" :href="approvalEntry('workspace')" @click="emit('open', $event, approvalEntry('workspace'))">更多<ChevronRight :size="14" /></a>
    </header>
    <nav v-if="categories.length" class="pa-category-tabs" aria-label="审批流程分类">
      <button type="button" :class="{ active: !category }" :aria-pressed="!category" @click="category = ''">全部流程</button>
      <button v-for="item in categories" :key="item.key" type="button" :class="{ active: category === item.key }" :aria-pressed="category === item.key" @click="category = item.key">{{ item.name }}</button>
    </nav>
    <p v-if="!available" class="pa-launcher-state">新版审批中心尚未启用</p>
    <p v-else-if="error" class="pa-launcher-state pa-error" role="alert">{{ error }} <button type="button" class="pa-retry" @click="emit('refresh')">重试</button></p>
    <p v-else-if="loading && !data" class="pa-launcher-state" role="status">正在加载可发起流程…</p>
    <div v-else-if="workflows.length" class="pa-workflows">
      <a v-for="workflow in workflows" :key="workflow.id" :href="approvalEntry('start', workflow.id)" :aria-label="`发起${workflow.formName}`"
        @click="emit('start', $event, approvalEntry('start', workflow.id))"><FileText :size="18" /><span>{{ workflow.formName }}</span></a>
    </div>
    <p v-else class="pa-launcher-state">暂无可发起的审批流程</p>
  </section>
</template>
