<script setup>
import { ref, useId } from 'vue';
import PlatformDetailDrawer from '@platform-ui/PlatformDetailDrawer.vue';
import CrmAttendanceSettingsPanel from './CrmAttendanceSettingsPanel_web.vue';

const monthlyPanel = ref(null), groupPanel = ref(null);
const groupOpen = ref(false), groupOverlay = ref(false), groupBusy = ref(false);
const groupTitleId = `${useId()}-group-settings-title`;

function openGroups() {
  monthlyPanel.value?.requestLeave(() => { groupOpen.value = true; });
}
function closeGroups() {
  groupPanel.value?.requestLeave(() => {
    groupOpen.value = false;
    groupOverlay.value = false;
    groupBusy.value = false;
  });
}
defineExpose({
  hasPendingChanges: () => Boolean(monthlyPanel.value?.hasPendingChanges() || groupPanel.value?.hasPendingChanges()),
  isBusy: () => Boolean(monthlyPanel.value?.isBusy() || groupPanel.value?.isBusy()),
});
</script>

<template>
  <div class="attendance-monthly-view" :inert="groupOpen ? true : undefined" :aria-hidden="groupOpen ? 'true' : undefined">
    <CrmAttendanceSettingsPanel ref="monthlyPanel" @open-settings="openGroups" />
  </div>
  <PlatformDetailDrawer :open="groupOpen" :suspended="groupOverlay" :close-on-backdrop="!groupBusy" :close-on-escape="!groupBusy" :labelled-by="groupTitleId" @close="closeGroups">
    <CrmAttendanceSettingsPanel v-if="groupOpen" ref="groupPanel" group-management :title-id="groupTitleId" @close-settings="closeGroups" @overlay-change="groupOverlay = $event" @busy-change="groupBusy = $event" @saved="monthlyPanel?.reload()" />
  </PlatformDetailDrawer>
</template>

<style scoped>
.attendance-monthly-view{height:100%;min-height:0;min-width:0}
</style>
