<script setup>
import { computed } from "vue";
import UnsavedChangesDialog from "./UnsavedChangesDialog.vue";

const props = defineProps({
  state: { type: Object, required: true },
  busy: { type: Boolean, default: false },
  fallbackFocusSelector: { type: String, default: "" },
});
const emit = defineEmits(["cancel", "confirm", "reload"]);
const preview = computed(() => props.state.preview);
const deletionBlocked = computed(() => preview.value?.canDelete === false
  || Number(preview.value?.blockingOriginalCount) > 0
  || preview.value?.blockingOriginals?.length > 0);
const sections = computed(() => !preview.value ? [] : [
  { key: "blocking-originals", title: "需先处理的外来任务本体", rows: preview.value.blockingOriginals },
  { key: "source", title: "本视图创建的任务和标签", rows: preview.value.sourceContents },
  { key: "external", title: "外部引用任务", rows: preview.value.externalReferences },
  { key: "labels", title: "其他标签节点", rows: preview.value.labels },
].filter((section) => section.rows?.length));
</script>

<template>
  <UnsavedChangesDialog
    open wide split
    title="删除视图？"
    :message="`删除「${state.name}」前，会先清空视图中的所有节点及下级，再删除视图。`"
    cancel-text="取消"
    :confirm-text="busy ? '正在清空并删除…' : '删除所有节点并删除视图'"
    :busy="busy"
    :confirm-disabled="state.loading || !preview?.previewDigest || preview.taskDeletionPreservesReferences !== true || deletionBlocked"
    :fallback-focus-selector="fallbackFocusSelector"
    @cancel="emit('cancel')" @confirm="emit('confirm')"
  >
    <template #description>
      <section class="space-y-4 text-sm text-slate-700" aria-label="删除说明">
        <dl class="space-y-3">
          <div>
            <dt class="font-medium text-slate-900">本视图创建的内容</dt>
            <dd class="mt-1 text-xs leading-5 text-slate-500">删除源任务本体和本视图节点；其他位置的引用转为独立文本，保留标题、位置和下级。</dd>
          </div>
          <div>
            <dt class="font-medium text-slate-900">外部引用任务</dt>
            <dd class="mt-1 text-xs leading-5 text-slate-500">只移除本视图中的引用，原任务和其他位置保留。</dd>
          </div>
        </dl>
        <p v-if="preview" class="border-t border-slate-100 pt-3 text-xs leading-6 text-slate-500" role="status">
          删除 {{ preview.counts.tasks }} 个任务本体<br>
          移除 {{ preview.counts.externalPositions }} 个外部引用<br>
          清理 {{ preview.counts.labels }} 个标签
          <span v-if="preview.counts.otherPositions" class="mt-2 block">另涉及其他位置的 {{ preview.counts.otherPositions }} 个节点：本体删除，引用原位转为文本。</span>
        </p>
        <p class="text-xs font-medium text-red-600">此操作不能撤销。</p>
      </section>
    </template>
    <div data-ai-surface="task.view.delete-preview" class="space-y-4 text-sm text-slate-700">
      <p v-if="state.loading" role="status">正在核对删除清单…</p>
      <p v-if="preview && preview.taskDeletionPreservesReferences !== true" role="alert">服务端更新后才可删除，避免旧服务清除其他位置的引用。</p>
      <p v-if="deletionBlocked" role="alert" class="rounded border border-red-200 bg-red-50 p-3 text-red-700">
        {{ preview.blockedReason || `本视图含 ${preview.blockingOriginalCount || preview.blockingOriginals?.length || 0} 个来自其他视图的任务本体，请先处理这些本体的位置，再删除视图。` }}
      </p>
      <div v-if="state.error" role="alert" class="rounded border border-red-200 bg-red-50 p-3 text-red-700">
        <p>{{ state.error }}</p>
        <button type="button" class="mt-2 text-blue-700 underline disabled:opacity-50" :disabled="state.loading || busy" @click="emit('reload')">
          重新加载清单
        </button>
      </div>
      <template v-if="preview">
        <section v-for="section in sections" :key="section.key" :aria-label="section.title">
          <h3 class="font-medium text-slate-900">{{ section.title }}（{{ section.rows.length }}）</h3>
          <ul class="mt-2 divide-y divide-slate-100 rounded border border-slate-200">
            <li v-for="row in section.rows" :key="row.id" class="flex items-start gap-3 px-3 py-2">
              <span class="min-w-0 flex-1 whitespace-pre-wrap break-words [overflow-wrap:anywhere]">{{ row.title || '空白标签' }}</span>
              <span class="shrink-0 text-right text-xs leading-5 text-slate-500">
                <template v-if="section.key === 'source'">
                  {{ row.kind === 'task' ? '任务本体' : '标签内容' }}
                  <span v-if="!row.inViewCount && row.otherPositionCount" class="block">位于其他位置</span>
                  <span v-else-if="!row.inViewCount" class="block">当前无节点位置</span>
                  <span v-else-if="row.inViewCount > 1" class="block">本视图 {{ row.inViewCount }} 处</span>
                  <span v-if="row.otherPositionCount" class="block">另有 {{ row.otherPositionCount }} 处</span>
                </template>
                <template v-else-if="section.key === 'blocking-originals'">{{ row.positionCount }} 个本体</template>
                <template v-else-if="section.key === 'external'">{{ row.positionCount }} 个引用</template>
                <template v-else>标签节点</template>
              </span>
            </li>
          </ul>
        </section>
        <p v-if="!sections.length" class="text-slate-500">此视图没有需要清理的内容。</p>
      </template>
    </div>
  </UnsavedChangesDialog>
</template>
