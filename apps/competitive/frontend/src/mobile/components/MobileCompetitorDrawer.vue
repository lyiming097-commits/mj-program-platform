<script setup>
import { computed, shallowRef, watch } from "vue";

import { deleteCompetitor, fetchCompetitorDetail } from "@/features/competitiveApi";
import AppConfirmDialog from "@/shared/AppConfirmDialog.vue";
import AppDrawer from "@/shared/AppDrawer.vue";
import MobileCompetitorProfile from "./MobileCompetitorProfile.vue";

const props = defineProps({ id: { type: String, default: "" }, access: { type: Object, required: true } });
const emit = defineEmits(["close", "deleted", "notify", "updated"]);
const detail = shallowRef(null);
const loading = shallowRef(false);
const versionLoading = shallowRef(false);
const deleteOpen = shallowRef(false);
const discardOpen = shallowRef(false);
const deleting = shallowRef(false);
const profileDirty = shallowRef(false);
const open = computed(() => Boolean(props.id));

async function load() { profileDirty.value = false; discardOpen.value = false; if (!props.id) { detail.value = null; return; } loading.value = true; try { detail.value = await fetchCompetitorDetail(props.id); } catch (reason) { emit("notify", reason.message || "竞品详情加载失败"); } finally { loading.value = false; } }
async function remove() { deleting.value = true; try { await deleteCompetitor(props.id); deleteOpen.value = false; emit("deleted", props.id); emit("notify", "竞品已删除"); emit("close"); } catch (reason) { emit("notify", reason.message || "删除失败"); } finally { deleting.value = false; } }
function requestClose() { if (profileDirty.value) discardOpen.value = true; else emit("close"); }
async function switchVersion(versionId) { if (!versionId || versionId === detail.value?.selectedVersion?.id) return; versionLoading.value = true; try { detail.value = await fetchCompetitorDetail(props.id, versionId); } catch (reason) { emit("notify", reason.message || "竞品版本加载失败"); } finally { versionLoading.value = false; } }
async function handleUpdated(value) { profileDirty.value = false; versionLoading.value = true; try { detail.value = await fetchCompetitorDetail(props.id, value.versionId); emit("updated", value.competitor); } catch (reason) { emit("notify", reason.message || "竞品详情刷新失败"); } finally { versionLoading.value = false; } }
watch(() => props.id, load, { immediate: true });
</script>

<template>
  <AppDrawer :open="open" :title="detail?.competitor?.name || '竞品详情'" mobile @close="requestClose">
    <div v-if="loading" class="empty-state">正在加载...</div>
    <MobileCompetitorProfile v-else-if="detail" :detail="detail" :access="access" :version-loading="versionLoading" @delete-request="deleteOpen = true" @editing-change="profileDirty = $event" @updated="handleUpdated" @version-change="switchVersion" @notify="emit('notify', $event)" />
  </AppDrawer>
  <AppConfirmDialog :open="deleteOpen" title="删除竞品？" description="删除后该竞品、关联采集和审核记录会立即隐藏，30 天后自动物理清理。" confirm-label="删除竞品" cancel-label="取消" danger mobile @cancel="!deleting && (deleteOpen = false)" @confirm="remove" />
  <AppConfirmDialog :open="discardOpen" title="是否放弃修改" description="当前正式竞品有尚未保存的修改。" confirm-label="确认放弃" cancel-label="继续编辑" danger mobile @cancel="discardOpen = false" @confirm="discardOpen = false; emit('close')" />
</template>
