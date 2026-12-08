<script setup lang="ts">
import type { Version } from "./contracts";
import { computed } from "vue";
import { ArrowUpRight } from "@lucide/vue";
import ProjectHomepageThumbnail from "../../components/ProjectHomepageThumbnail.vue";
import { thumbnailApi } from "../api";

import { time } from "./contracts";
const props = defineProps<{
  currentVersion?: Version;
  selectedVersion?: Version;
  identityKey?: string;
  suspended?: boolean;
  recycled?: boolean;
}>();
const emit = defineEmits<{ preview: [Version | undefined]; invalidated: [] }>();
const cover = computed(() => {
  const attachment = props.currentVersion?.attachments[0];
  return attachment && { attachmentId: attachment.id, status: "missing" };
});
</script>
<template>
  <section class="iw-card iw-current">
    <header class="iw-card-heading">
      <h3>当前正式版本</h3>
      <span class="iw-stable-dot" />
    </header>
    <div class="iw-card-body">
      <ProjectHomepageThumbnail
        v-if="currentVersion && cover && !recycled"
        :key="`${currentVersion.id}:${currentVersion.revision}`"
        class="iw-version-cover"
        :metadata="cover"
        :api="thumbnailApi"
        :name="currentVersion.label + ' 正式原型'"
        :identity-key="identityKey"
        :suspended="suspended"
        has-prototype
        @open="emit('preview', currentVersion)"
        @invalidated="emit('invalidated')"
      />
      <strong>{{ currentVersion?.label || "暂无正式版本" }}</strong>
      <p>最近发布：{{ time(currentVersion?.publishedAt || "") }}</p>
      <button
        type="button"
        class="iw-button"
        :disabled="!currentVersion"
        @click="emit('preview', currentVersion)"
      >
        查看正式原型<ArrowUpRight :size="15" />
      </button>
    </div>
  </section>
  <section class="iw-card">
    <header class="iw-card-heading"><h3>选中版本信息</h3></header>
    <dl v-if="selectedVersion" class="iw-version-info">
      <div>
        <dt>版本</dt>
        <dd>{{ selectedVersion.label }}</dd>
      </div>
      <div><dt>来源</dt><dd>{{ selectedVersion.sourceType === 'gitea' ? 'Gitea 仓库' : '本地上传' }}</dd></div>
      <div v-if="selectedVersion.remoteCommit"><dt>远程 Commit</dt><dd class="iw-source-commit"><code>{{ selectedVersion.remoteCommit }}</code></dd></div>
      <div>
        <dt>发布于</dt>
        <dd>{{ time(selectedVersion.publishedAt) }}</dd>
      </div>
      <div>
        <dt>版本说明</dt>
        <dd class="iw-pre">{{ selectedVersion.notes || "未填写" }}</dd>
      </div>
      <div>
        <dt>原型附件</dt>
        <dd>{{ selectedVersion.attachments.length }} 个</dd>
      </div>
    </dl>
    <p v-else class="iw-empty">{{ currentVersion ? "选中版本已不可用，请重新选择。" : "暂无正式版本" }}</p>
  </section>
</template>

<style scoped>
.iw-source-commit { overflow-wrap:anywhere; }
.iw-version-cover {
  border-radius: 6px;
  margin-bottom: 14px;
}
</style>
