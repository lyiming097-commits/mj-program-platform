<script setup>
import { computed } from "vue";
import { ExternalLink, Pencil, X } from "@lucide/vue";

import { projectOutputLinkLabel, projectOutputLinkNavigation } from "./project-output-links";

const props = defineProps({
  links: { type: Array, default: () => [] },
  outputName: { type: String, default: "" },
  editable: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
});
const emit = defineEmits(["edit", "delete"]);

const navigationRows = computed(() => props.links.map((link) => ({
  link,
  navigation: projectOutputLinkNavigation(link.url, {
    origin: window.location.origin,
    userAgent: navigator.userAgent,
    platform: window.dd?.env?.platform || window.DingTalkPC?.env?.platform,
    portalEmbedded: window.frameElement?.dataset.portalEmbed === "true",
    portalDingTalk: window.frameElement?.dataset.portalDingtalk === "true",
  }),
})));

function accessibleLabel(link, navigation) {
  const target = props.outputName.trim() ? `：${props.outputName.trim()}` : "";
  const action = navigation.mode === "dingtalk" ? "在钉钉工作台打开" : "在新页面打开";
  return `${action}成果链接${target} - ${projectOutputLinkLabel(link)}`;
}
</script>

<template>
  <div v-if="links.length" class="project-output-links">
    <div v-for="{ link, navigation } in navigationRows" :key="link.id || link.url" class="project-output-link-row">
      <a
        v-if="navigation"
        :href="navigation.href"
        :target="navigation.target"
        :rel="navigation.rel"
        :title="link.url"
        :aria-label="accessibleLabel(link, navigation)"
      >
        <ExternalLink :size="13" aria-hidden="true" />
        <span>{{ projectOutputLinkLabel(link) }}</span>
      </a>
      <span v-else class="project-output-link-unavailable" :title="link.url">
        <span>{{ projectOutputLinkLabel(link) }}</span><small>链接不可用</small>
      </span>
      <template v-if="editable">
        <button type="button" title="编辑链接" :aria-label="`编辑成果链接：${projectOutputLinkLabel(link)}`" :disabled="disabled" @click="emit('edit', link)"><Pencil :size="13" aria-hidden="true" /></button>
        <button type="button" class="danger" title="删除链接" :aria-label="`删除成果链接：${projectOutputLinkLabel(link)}`" :disabled="disabled" @click="emit('delete', link)"><X :size="13" aria-hidden="true" /></button>
      </template>
    </div>
  </div>
</template>

<style scoped>
.project-output-links { display: grid; min-width: 0; gap: 6px; }
.project-output-link-row { display: flex; min-width: 0; align-items: center; gap: 4px; }
.project-output-links a, .project-output-link-unavailable { display: inline-flex; min-width: 0; min-height: 28px; flex: 1; align-items: center; gap: 5px; overflow: hidden; border: 1px solid #bfdbfe; border-radius: 6px; background: #eff6ff; padding: 0 9px; color: #1d4ed8; font-size: 11px; font-weight: 700; text-decoration: none; }
.project-output-links a span, .project-output-link-unavailable > span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.project-output-links a:hover { border-color: #93c5fd; background: #dbeafe; color: #1e40af; }
.project-output-link-unavailable { border-color: #dbe5ef; background: #f8fafc; color: #64748b; }
.project-output-link-unavailable small { flex: 0 0 auto; font-size: 10px; }
.project-output-links a:focus-visible, .project-output-link-row button:focus-visible { outline: 2px solid #246bfe; outline-offset: 2px; }
.project-output-links svg { flex: 0 0 auto; }
.project-output-link-row button { display: inline-flex; width: 28px; height: 28px; flex: 0 0 28px; align-items: center; justify-content: center; border: 1px solid #dbe5ef; border-radius: 6px; background: #fff; color: #64748b; cursor: pointer; }
.project-output-link-row button:hover { border-color: #93c5fd; background: #eff6ff; color: #2563eb; }
.project-output-link-row button.danger:hover { border-color: #fecaca; background: #fef2f2; color: #dc2626; }
.project-output-link-row button:disabled { cursor: not-allowed; opacity: .55; }
</style>
