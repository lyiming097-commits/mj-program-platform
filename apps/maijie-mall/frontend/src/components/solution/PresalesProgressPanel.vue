<script setup>
import { computed } from 'vue'
import {
  Check,
} from '@element-plus/icons-vue'

const props = defineProps({
  nodes: { type: Array, default: () => [] },
  progressPercent: { type: Number, default: 0 },
  activeKey: { type: String, default: '' },
})

const emit = defineEmits(['selectNode'])

const activeNode = computed(() => (
  props.nodes.find(node => node.key === props.activeKey) || props.nodes[0] || null
))
const doneNodeCount = computed(() => props.nodes.filter(node => node.status === 'done').length)
const taskCounts = computed(() => activeNode.value?.counts || { pending: 0, doing: 0, done: 0 })
const isRecommendedNode = computed(() => {
  const firstIncomplete = props.nodes.find(node => node.status !== 'done')
  return firstIncomplete?.key === activeNode.value?.key
})

function nodeStatusLabel(node) {
  if (node.status === 'done') return '已完成'
  const counts = node.counts || {}
  const total = Number(counts.pending || 0) + Number(counts.doing || 0) + Number(counts.done || 0)
  if (!total) return '未建任务'
  if (node.status === 'doing') return '推进中'
  return '待开始'
}

function nodeTaskSummary(node) {
  const counts = node.counts || {}
  const done = Number(counts.done || 0)
  const total = done + Number(counts.pending || 0) + Number(counts.doing || 0)
  return total ? `${done}/${total} 项` : '0 项'
}

function taskStatusLabel(status) {
  return {
    pending: '待处理',
    doing: '进行中',
    done: '已完成',
  }[status] || '待处理'
}

</script>

<template>
  <div class="presales-panel">
    <header class="progress-overview">
      <div class="progress-overview-copy">
        <span>整体进度</span>
        <strong>{{ doneNodeCount }}/{{ nodes.length }} 个节点完成</strong>
        <small>完成当前节点的全部任务，进度才会向前推进</small>
      </div>
      <div class="progress-overview-meter">
        <b>{{ progressPercent }}%</b>
        <el-progress :percentage="progressPercent" :stroke-width="8" :show-text="false" color="#2563eb" />
      </div>
    </header>

    <nav class="progress-track" aria-label="售前流程节点">
      <button
        v-for="(node, index) in nodes"
        :key="node.key"
        type="button"
        class="progress-node"
        :class="{
          active: node.key === activeNode?.key,
          done: node.status === 'done',
          doing: node.status === 'doing',
        }"
        @click="emit('selectNode', node.key)"
      >
        <span class="progress-node-index">
          <Check v-if="node.status === 'done'" />
          <b v-else>{{ index + 1 }}</b>
        </span>
        <span class="progress-node-copy">
          <strong>{{ node.label }}</strong>
          <small>{{ nodeStatusLabel(node) }} · {{ nodeTaskSummary(node) }}</small>
        </span>
      </button>
    </nav>

    <section v-if="activeNode" class="node-command">
      <div class="node-command-head">
        <div>
          <span>{{ isRecommendedNode ? '建议当前推进' : '正在查看节点' }}</span>
          <h3>{{ activeNode.label }}</h3>
          <p>{{ activeNode.owner }}负责</p>
        </div>
        <span class="node-state" :class="`is-${activeNode.status}`">{{ nodeStatusLabel(activeNode) }}</span>
      </div>

      <div class="node-rule">
        <span class="node-rule-mark"><Check /></span>
        <div>
          <strong>节点完成条件</strong>
          <p>至少建立 1 个任务，并完成本节点全部任务。</p>
        </div>
      </div>

      <div class="node-task-line">
        <div class="task-count">
          <span>未处理</span><b>{{ taskCounts.pending || 0 }}</b>
        </div>
        <div class="task-count">
          <span>执行中</span><b>{{ taskCounts.doing || 0 }}</b>
        </div>
        <div class="task-count">
          <span>已完成</span><b>{{ taskCounts.done || 0 }}</b>
        </div>
      </div>

      <div class="related-tasks">
        <div class="related-tasks-head">
          <span>关联任务</span>
          <strong>{{ activeNode.tasks?.length || 0 }} 项</strong>
        </div>

        <div v-if="activeNode.tasks?.length" class="related-task-list">
          <div v-for="task in activeNode.tasks" :key="task.id" class="related-task-item">
            <div class="related-task-copy">
              <strong>{{ task.title || '未命名任务' }}</strong>
              <span class="task-status" :class="`is-${task.status || 'pending'}`">
                {{ taskStatusLabel(task.status) }}
              </span>
            </div>
          </div>
        </div>

        <div v-else class="related-tasks-empty">
          <span>本节点还没有任务</span>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.presales-panel {
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-width: 0;
  padding: 14px;
}

.progress-overview {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(180px, 34%);
  align-items: center;
  gap: 24px;
  padding: 4px 2px 14px;
  border-bottom: 1px solid #e2e8f0;
}

.progress-overview-copy span,
.node-command-head span:first-child,
.task-collaboration-copy span {
  display: block;
  color: #64748b;
  font-size: 12px;
  font-weight: 700;
}

.progress-overview-copy strong {
  display: block;
  margin-top: 3px;
  color: #172033;
  font-size: 18px;
}

.progress-overview-copy small {
  display: block;
  margin-top: 4px;
  color: #64748b;
  font-size: 12px;
}

.progress-overview-meter b {
  display: block;
  margin-bottom: 7px;
  color: #2563eb;
  font-size: 18px;
  text-align: right;
  font-variant-numeric: tabular-nums;
}

.progress-track {
  display: grid;
  grid-template-columns: repeat(5, minmax(184px, 1fr));
  gap: 0;
  width: 100%;
  overflow-x: auto;
  padding: 4px 2px 8px;
}

.progress-node {
  position: relative;
  display: flex;
  align-items: center;
  gap: 9px;
  min-width: 184px;
  padding: 9px 10px;
  border: 0;
  border-bottom: 2px solid #dbe2ea;
  background: transparent;
  color: #64748b;
  text-align: left;
  cursor: pointer;
  transition: color 180ms ease, border-color 180ms ease, background 180ms ease;
}

.progress-node:hover,
.progress-node.active {
  color: #1d4ed8;
  border-bottom-color: #2563eb;
  background: #f8fafc;
}

.progress-node.done { border-bottom-color: #16a34a; }

.progress-node-index {
  flex: 0 0 28px;
  width: 28px;
  height: 28px;
  display: grid;
  place-items: center;
  border: 1px solid #cbd5e1;
  border-radius: 50%;
  background: #fff;
  font-size: 12px;
}

.progress-node-index svg { width: 15px; }
.progress-node.done .progress-node-index { color: #fff; border-color: #16a34a; background: #16a34a; }
.progress-node.doing .progress-node-index { color: #fff; border-color: #2563eb; background: #2563eb; }

.progress-node-copy { min-width: 127px; }
.progress-node-copy strong,
.progress-node-copy small { display: block; white-space: nowrap; }
.progress-node-copy strong { color: #334155; font-size: 13px; }
.progress-node-copy small { margin-top: 3px; font-size: 11px; }

.node-command {
  padding-top: 2px;
}

.node-command-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
}

.node-command-head h3 {
  margin: 3px 0 2px;
  color: #172033;
  font-size: 20px;
}

.node-command-head p { margin: 0; color: #64748b; font-size: 12px; }

.node-state {
  padding: 5px 9px;
  border-radius: 6px;
  color: #64748b;
  background: #f1f5f9;
  font-size: 12px;
  font-weight: 700;
}

.node-state.is-doing { color: #1d4ed8; background: #eff6ff; }
.node-state.is-done { color: #15803d; background: #f0fdf4; }

.node-rule {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 14px;
  padding: 10px 12px;
  border-left: 3px solid #2563eb;
  background: #f8fafc;
}

.node-rule-mark {
  flex: 0 0 26px;
  width: 26px;
  height: 26px;
  display: grid;
  place-items: center;
  border-radius: 50%;
  color: #2563eb;
  background: #dbeafe;
}

.node-rule-mark svg { width: 14px; }
.node-rule strong { color: #334155; font-size: 13px; }
.node-rule p { margin: 2px 0 0; color: #64748b; font-size: 12px; }

.node-task-line {
  display: flex;
  align-items: stretch;
  gap: 8px;
  margin-top: 12px;
}

.task-count {
  min-width: 82px;
  padding: 8px 10px;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  background: #fff;
  color: #64748b;
}

.task-count span,
.task-count b { display: block; }
.task-count span { font-size: 11px; }
.task-count b { margin-top: 2px; color: #172033; font-size: 17px; font-variant-numeric: tabular-nums; }

.related-tasks {
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid #e2e8f0;
}

.related-tasks-head,
.related-task-item,
.related-tasks-empty,
.related-task-copy {
  display: flex;
  align-items: center;
}

.related-tasks-head {
  justify-content: space-between;
  color: #64748b;
  font-size: 12px;
  font-weight: 700;
}

.related-tasks-head strong { color: #334155; }
.related-task-list { margin-top: 8px; }

.related-task-item {
  justify-content: space-between;
  gap: 16px;
  min-height: 48px;
  padding: 8px 0;
  border-top: 1px solid #f1f5f9;
}

.related-task-item:first-child { border-top: 0; }
.related-task-copy { min-width: 0; gap: 10px; }
.related-task-copy > strong { overflow: hidden; color: #334155; font-size: 13px; text-overflow: ellipsis; white-space: nowrap; }

.task-status {
  flex: 0 0 auto;
  padding: 3px 8px;
  border-radius: 999px;
  color: #64748b;
  background: #f1f5f9;
  font-size: 11px;
  font-weight: 700;
}

.task-status.is-doing { color: #1d4ed8; background: #eff6ff; }
.task-status.is-done { color: #15803d; background: #f0fdf4; }
.related-tasks-empty {
  justify-content: space-between;
  gap: 14px;
  min-height: 48px;
  margin-top: 8px;
  color: #94a3b8;
  font-size: 13px;
}

@media (max-width: 760px) {
  .progress-overview { grid-template-columns: 1fr; gap: 10px; }
  .progress-overview-meter b { text-align: left; }
  .related-task-item { align-items: flex-start; }
  .related-task-copy { align-items: flex-start; flex-direction: column; gap: 5px; }
  .node-task-line { flex-wrap: wrap; }
}
</style>
