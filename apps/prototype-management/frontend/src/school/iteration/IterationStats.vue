<script setup lang="ts">
import type { Workspace } from "./contracts";
import { FileStack, GitBranch, GitPullRequest, History } from "@lucide/vue";

defineProps<{ stats: Workspace["stats"] }>();
const emit = defineEmits<{ current: []; filter: [string]; history: [] }>();
</script>
<template>
  <section class="iw-stats" aria-label="迭代统计">
    <button type="button" @click="emit('current')">
      <span class="iw-stat-icon stable"><GitBranch :size="19" /></span>
      <div>
        <span>当前正式版本</span><strong>{{ stats.currentVersion }}</strong>
      </div></button
    ><button type="button" @click="emit('filter', 'active')">
      <span class="iw-stat-icon feature"><GitPullRequest :size="19" /></span>
      <div>
        <span>进行中的方案</span
        ><strong>{{ stats.activeProposals }}<small>个</small></strong>
      </div></button
    ><button type="button" @click="emit('filter', 'review')">
      <span class="iw-stat-icon review"><FileStack :size="19" /></span>
      <div>
        <span>待审核方案</span
        ><strong>{{ stats.reviewProposals }}<small>个</small></strong>
      </div></button
    ><button type="button" @click="emit('history')">
      <span class="iw-stat-icon design"><History :size="19" /></span>
      <div>
        <span>历史版本</span
        ><strong>{{ stats.historyVersions }}<small>个</small></strong>
      </div>
    </button>
  </section>
</template>
