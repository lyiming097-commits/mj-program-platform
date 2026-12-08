<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import {
  Check,
  Copy,
  KeyRound,
  LoaderCircle,
  RefreshCw,
  Save,
} from "@lucide/vue";

import { apiGet, apiPatch, apiPost } from "@/api";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";

const groups = ref([]);
const loading = ref(true);
const errorMessage = ref("");
const pendingGroup = ref(null);
const rotatingGroupName = ref("");
const savingGroupName = ref("");
const copiedGroupName = ref("");
const successMessage = ref("");

let copyTimer = null;
let messageTimer = null;

const confirmMessage = computed(() => {
  const name = pendingGroup.value?.subscriptionName || "该分组";
  return `确认刷新“${name}”的密钥吗？该分组将改用随机生成的新密钥。`;
});

function editableGroup(group) {
  return {
    ...group,
    draftApiKey: String(group?.apiKey || ""),
  };
}

function replaceGroup(subscriptionName, group) {
  const index = groups.value.findIndex((item) => item.subscriptionName === subscriptionName);
  if (index >= 0 && group) {
    groups.value.splice(index, 1, editableGroup(group));
  }
}

function keyChanged(group) {
  return String(group?.draftApiKey ?? "") !== String(group?.apiKey || "");
}

function showSuccess(message) {
  successMessage.value = message;
  window.clearTimeout(messageTimer);
  messageTimer = window.setTimeout(() => {
    successMessage.value = "";
  }, 2400);
}

function formatDateTime(value) {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  }).format(date).replaceAll("/", "-");
}

async function loadGroups() {
  loading.value = true;
  errorMessage.value = "";
  successMessage.value = "";
  try {
    const data = await apiGet("/api/procurement-intelligence/source-groups");
    groups.value = Array.isArray(data?.items) ? data.items.map(editableGroup) : [];
  } catch (reason) {
    errorMessage.value = reason instanceof Error ? reason.message : "来源分组加载失败";
  } finally {
    loading.value = false;
  }
}

async function copyKey(group) {
  if (keyChanged(group)) return;
  const value = String(group?.apiKey || "");
  if (!value) return;
  try {
    await navigator.clipboard.writeText(value);
    copiedGroupName.value = group.subscriptionName;
    window.clearTimeout(copyTimer);
    copyTimer = window.setTimeout(() => {
      copiedGroupName.value = "";
    }, 1800);
  } catch {
    errorMessage.value = "密钥复制失败，请检查浏览器剪贴板权限";
  }
}

function requestRotate(group) {
  if (rotatingGroupName.value || savingGroupName.value || keyChanged(group)) return;
  pendingGroup.value = group;
}

function cancelRotate() {
  pendingGroup.value = null;
}

async function confirmRotate() {
  const group = pendingGroup.value;
  if (!group) return;
  pendingGroup.value = null;
  rotatingGroupName.value = group.subscriptionName;
  errorMessage.value = "";
  successMessage.value = "";
  try {
    const data = await apiPost("/api/procurement-intelligence/source-groups", {
      subscriptionName: group.subscriptionName,
    });
    replaceGroup(group.subscriptionName, data?.item);
    showSuccess(`“${group.subscriptionName}”密钥已刷新`);
  } catch (reason) {
    errorMessage.value = reason instanceof Error ? reason.message : "密钥刷新失败";
  } finally {
    rotatingGroupName.value = "";
  }
}

async function saveKey(group) {
  if (!group || rotatingGroupName.value || savingGroupName.value || !keyChanged(group)) return;
  const apiKey = String(group.draftApiKey || "").trim();
  if (!apiKey) {
    errorMessage.value = "密钥不能为空";
    return;
  }
  if (apiKey.length > 128) {
    errorMessage.value = "密钥不能超过 128 个字符";
    return;
  }

  savingGroupName.value = group.subscriptionName;
  errorMessage.value = "";
  successMessage.value = "";
  try {
    const data = await apiPatch("/api/procurement-intelligence/source-groups", {
      subscriptionName: group.subscriptionName,
      apiKey,
    });
    replaceGroup(group.subscriptionName, data?.item);
    showSuccess(`“${group.subscriptionName}”密钥已保存`);
  } catch (reason) {
    errorMessage.value = reason instanceof Error ? reason.message : "密钥保存失败";
  } finally {
    savingGroupName.value = "";
  }
}

onMounted(loadGroups);

onBeforeUnmount(() => {
  window.clearTimeout(copyTimer);
  window.clearTimeout(messageTimer);
});
</script>

<template>
  <main class="group-page">
    <section class="group-panel">
      <header class="group-toolbar">
        <div class="group-heading">
          <span class="heading-icon"><KeyRound class="h-4 w-4" /></span>
          <div>
            <div class="heading-title">
              <h1>分组设置</h1>
              <span>{{ groups.length }}</span>
            </div>
            <p>来源分组</p>
          </div>
        </div>
        <button
          type="button"
          class="reload-button"
          :disabled="loading"
          title="刷新分组列表"
          @click="loadGroups"
        >
          <RefreshCw :class="['h-4 w-4', { 'animate-spin': loading }]" />
          刷新
        </button>
      </header>

      <div v-if="errorMessage" class="message-bar is-error" role="alert">
        <span>{{ errorMessage }}</span>
        <button type="button" @click="errorMessage = ''">关闭</button>
      </div>
      <div v-else-if="successMessage" class="message-bar is-success" role="status">
        <span>{{ successMessage }}</span>
      </div>

      <div class="group-table-scroll">
        <table class="group-table">
          <colgroup>
            <col class="group-name-column" />
            <col class="count-column" />
            <col class="time-column" />
            <col class="key-column" />
            <col class="action-column" />
          </colgroup>
          <thead>
            <tr>
              <th>来源分组</th>
              <th>情报数量</th>
              <th>最新同步</th>
              <th>密钥</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="loading">
              <td colspan="5" class="state-cell">
                <LoaderCircle class="h-5 w-5 animate-spin" />
                正在加载...
              </td>
            </tr>
            <tr v-else-if="!groups.length">
              <td colspan="5" class="state-cell">暂无来源分组</td>
            </tr>
            <tr v-for="group in groups" v-else :key="group.subscriptionName">
              <td>
                <span class="group-name">{{ group.subscriptionName }}</span>
              </td>
              <td class="count-cell">{{ Number(group.announcementCount || 0).toLocaleString("zh-CN") }}</td>
              <td class="time-cell">{{ formatDateTime(group.latestImportAt) }}</td>
              <td>
                <div :class="['key-value', { 'is-dirty': keyChanged(group) }]">
                  <input
                    v-model="group.draftApiKey"
                    type="text"
                    maxlength="128"
                    autocomplete="off"
                    spellcheck="false"
                    :aria-label="`${group.subscriptionName}密钥`"
                    :disabled="savingGroupName === group.subscriptionName || rotatingGroupName === group.subscriptionName"
                    @keydown.enter.prevent="saveKey(group)"
                  />
                  <button
                    type="button"
                    :aria-label="`复制${group.subscriptionName}密钥`"
                    :title="keyChanged(group) ? '请先保存密钥' : copiedGroupName === group.subscriptionName ? '已复制' : '复制密钥'"
                    :disabled="!group.apiKey || keyChanged(group)"
                    @click="copyKey(group)"
                  >
                    <Check v-if="copiedGroupName === group.subscriptionName" class="h-4 w-4" />
                    <Copy v-else class="h-4 w-4" />
                  </button>
                </div>
              </td>
              <td class="action-cell">
                <div class="action-buttons">
                  <button
                    type="button"
                    class="save-button"
                    :disabled="Boolean(rotatingGroupName || savingGroupName) || !keyChanged(group) || !String(group.draftApiKey || '').trim()"
                    @click="saveKey(group)"
                  >
                    <LoaderCircle v-if="savingGroupName === group.subscriptionName" class="h-4 w-4 animate-spin" />
                    <Save v-else class="h-4 w-4" />
                    保存密钥
                  </button>
                  <button
                    type="button"
                    class="rotate-button"
                    :title="keyChanged(group) ? '请先保存当前修改' : '随机生成新密钥'"
                    :disabled="Boolean(rotatingGroupName || savingGroupName) || keyChanged(group)"
                    @click="requestRotate(group)"
                  >
                    <LoaderCircle
                      v-if="rotatingGroupName === group.subscriptionName"
                      class="h-4 w-4 animate-spin"
                    />
                    <RefreshCw v-else class="h-4 w-4" />
                    刷新密钥
                  </button>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <UnsavedChangesDialog
      :open="Boolean(pendingGroup)"
      title="刷新密钥"
      :message="confirmMessage"
      cancel-text="取消"
      confirm-text="确认刷新"
      @cancel="cancelRotate"
      @confirm="confirmRotate"
    />
  </main>
</template>

<style scoped>
.group-page { min-width: 0; min-height: 0; flex: 1; overflow: hidden; background: #f5f7fa; padding: 12px; color: #334155; }
.group-panel { display: flex; width: 100%; height: 100%; min-height: 0; flex-direction: column; overflow: hidden; border: 1px solid #d9e1ea; border-radius: 8px; background: #fff; box-shadow: 0 1px 3px rgb(15 23 42 / 5%); }
.group-toolbar { display: flex; min-height: 58px; flex-shrink: 0; align-items: center; justify-content: space-between; gap: 16px; border-bottom: 1px solid #dbe3ec; padding: 8px 12px; }
.group-heading { display: flex; min-width: 0; align-items: center; gap: 9px; }.heading-icon { display: inline-flex; width: 32px; height: 32px; flex-shrink: 0; align-items: center; justify-content: center; border: 1px solid #bfdbfe; border-radius: 7px; background: #eff6ff; color: #2563eb; }.heading-title { display: flex; align-items: center; gap: 7px; }.heading-title h1 { margin: 0; color: #1e293b; font-size: 14px; font-weight: 800; line-height: 20px; }.heading-title span { min-width: 22px; border-radius: 8px; background: #e8edf3; padding: 1px 6px; color: #475569; font-size: 11px; font-weight: 800; text-align: center; }.group-heading p { margin: 1px 0 0; color: #64748b; font-size: 11px; line-height: 16px; }
.reload-button, .save-button, .rotate-button { display: inline-flex; align-items: center; justify-content: center; gap: 6px; border: 1px solid; border-radius: 6px; font-size: 12px; font-weight: 700; cursor: pointer; }.reload-button { height: 32px; border-color: #2563eb; background: #2563eb; padding: 0 11px; color: #fff; }.reload-button:hover:not(:disabled) { background: #1d4ed8; }.reload-button:disabled, .save-button:disabled, .rotate-button:disabled { cursor: default; opacity: .45; }
.message-bar { display: flex; min-height: 38px; flex-shrink: 0; align-items: center; gap: 8px; border-bottom: 1px solid; padding: 7px 12px; font-size: 12px; font-weight: 600; }.message-bar span { min-width: 0; flex: 1; }.message-bar button { border: 0; background: transparent; color: inherit; font-size: 12px; font-weight: 700; cursor: pointer; }.message-bar.is-error { border-color: #fecaca; background: #fef2f2; color: #b91c1c; }.message-bar.is-success { border-color: #bbf7d0; background: #f0fdf4; color: #15803d; }
.group-table-scroll { min-height: 0; flex: 1; overflow: auto; }.group-table { width: 100%; min-width: 1080px; border-collapse: separate; border-spacing: 0; table-layout: fixed; }.group-table th { position: sticky; z-index: 2; top: 0; height: 38px; border-bottom: 1px solid #dbe3ec; background: #f8fafc; padding: 0 14px; color: #475569; font-size: 12px; font-weight: 800; text-align: left; }.group-table td { height: 56px; border-bottom: 1px solid #edf1f5; padding: 9px 14px; color: #334155; font-size: 12px; }.group-table tbody tr:hover td { background: #f8fbff; }.group-name-column { width: 17%; }.count-column { width: 10%; }.time-column { width: 17%; }.key-column { width: 36%; }.action-column { width: 20%; }.group-name { display: inline-flex; min-height: 24px; align-items: center; border: 1px solid #fed7aa; border-radius: 10px; background: #fff7ed; padding: 1px 8px; color: #c2410c; font-weight: 700; }.count-cell { color: #0f172a !important; font-weight: 800; }.time-cell { color: #64748b !important; font-variant-numeric: tabular-nums; white-space: nowrap; }
.key-value { display: flex; width: 100%; height: 34px; align-items: center; overflow: hidden; border: 1px solid #dbe3ec; border-radius: 6px; background: #fff; }.key-value:focus-within { border-color: #60a5fa; box-shadow: 0 0 0 2px #dbeafe; }.key-value.is-dirty { border-color: #f59e0b; background: #fffbeb; }.key-value input { min-width: 0; height: 32px; flex: 1; border: 0; outline: 0; background: transparent; padding: 0 10px; color: #334155; font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 11px; }.key-value input:disabled { color: #94a3b8; }.key-value button { display: inline-flex; width: 34px; height: 32px; flex-shrink: 0; align-items: center; justify-content: center; border: 0; border-left: 1px solid #dbe3ec; background: #fff; color: #64748b; cursor: pointer; }.key-value button:hover:not(:disabled) { background: #eff6ff; color: #2563eb; }.key-value button:disabled { cursor: default; color: #cbd5e1; }.action-cell { text-align: right; }.action-buttons { display: flex; align-items: center; justify-content: flex-end; gap: 6px; }.save-button, .rotate-button { height: 30px; padding: 0 9px; white-space: nowrap; }.save-button { border-color: #86efac; background: #f0fdf4; color: #15803d; }.save-button:hover:not(:disabled) { border-color: #4ade80; background: #dcfce7; }.rotate-button { border-color: #bfdbfe; background: #eff6ff; color: #2563eb; }.rotate-button:hover:not(:disabled) { border-color: #93c5fd; background: #dbeafe; }.state-cell { height: 180px !important; color: #64748b !important; text-align: center; }.state-cell :deep(svg) { display: inline-block; margin-right: 7px; vertical-align: -4px; }
@media (max-width: 760px) { .group-page { padding: 0; }.group-panel { border: 0; border-radius: 0; }.group-toolbar { padding-inline: 14px; }.group-table th, .group-table td { padding-inline: 11px; } }
</style>
