<script setup>
import { Check, LoaderCircle, Pencil, Plus, Save, X } from "lucide-vue-next";
import { watch } from "vue";

import { fieldSections, settingGroups, useFieldSettings } from "@/composables/useFieldSettings";

const emit = defineEmits(["notify", "dirty-change"]);
const settings = useFieldSettings({ notify: (message) => emit("notify", message) });

function draftFor(item) { return settings.drafts.value[item.id] || item; }
function sectionName(code) { return fieldSections.find((section) => section.codes.includes(code))?.title || "其他"; }
function chooseGroup(group) {
  if (!settings.selectGroup(group)) emit("notify", "请先保存或取消当前修改");
}
watch(settings.dirty, (value) => emit("dirty-change", value), { immediate: true });
</script>

<template>
  <section class="mobile-fields">
    <div class="group-scroll">
      <button v-for="group in settingGroups" :key="group.id" type="button" :class="{ active: settings.activeGroup.value === group.id }" @click="chooseGroup(group.id)">{{ group.label }}<span>{{ settings.rows.value.filter((item) => item.group === group.id).length }}</span></button>
    </div>
    <header class="field-head"><div><h2>{{ settings.section.value.label }}</h2><p>{{ settings.section.value.description }}</p></div><div v-if="settings.editing.value" class="head-actions"><button type="button" class="icon-btn primary" :disabled="settings.saving.value || !settings.dirty.value" aria-label="保存" @click="settings.save"><LoaderCircle v-if="settings.saving.value" class="spin" :size="15" /><Save v-else :size="15" /></button><button type="button" class="icon-btn" aria-label="取消" @click="settings.cancelEditing"><X :size="15" /></button></div><button v-else-if="settings.activeGroup.value !== 'region'" type="button" class="btn btn-primary" @click="settings.startEditing"><Pencil :size="14" />编辑</button></header>
    <div v-if="settings.loading.value" class="empty-state">正在加载字段设置...</div>
    <div v-else class="field-list">
      <article v-for="item in settings.items.value" :key="item.id" class="field-card">
        <small v-if="settings.activeGroup.value === 'collection_field'">{{ sectionName(item.code) }}</small>
        <input v-if="settings.editing.value" class="control" :value="draftFor(item).label" @input="settings.patchDraft(item, { label: $event.target.value })" /><strong v-else>{{ item.label }}</strong>
        <div class="field-states">
          <button type="button" :class="{ active: draftFor(item).enabled }" :disabled="!settings.editing.value || settings.lockedFieldCodes.has(item.code) || (settings.activeGroup.value !== 'collection_field' && draftFor(item).enabled && settings.enabledCount.value === 1)" @click="settings.patchDraft(item, { enabled: !draftFor(item).enabled })"><Check v-if="draftFor(item).enabled" :size="11" />{{ draftFor(item).enabled ? '显示' : '关闭' }}</button>
          <button v-if="settings.activeGroup.value === 'collection_field'" type="button" :class="{ active: draftFor(item).required }" :disabled="!settings.editing.value || settings.lockedFieldCodes.has(item.code) || !draftFor(item).enabled" @click="settings.patchDraft(item, { required: !draftFor(item).required })"><Check v-if="draftFor(item).required" :size="11" />{{ draftFor(item).required ? '必填' : '选填' }}</button>
        </div>
      </article>
      <label v-if="settings.editing.value && settings.activeGroup.value !== 'collection_field'" class="new-option"><span><Plus :size="13" />保存时新增</span><input v-model="settings.newLabel.value" class="control" placeholder="输入新选项名称" /></label>
    </div>
  </section>
</template>

<style scoped>
.mobile-fields { padding: 10px 12px 18px; }.group-scroll { display: flex; gap: 7px; overflow-x: auto; padding-bottom: 9px; scrollbar-width: none; }.group-scroll button { display: flex; height: 34px; flex: 0 0 auto; align-items: center; gap: 6px; border: 1px solid #dfe6ee; border-radius: 6px; background: #fff; padding: 0 10px; color: #64748b; font-size: 10px; font-weight: 700; }.group-scroll button.active { border-color: #2563eb; background: #2563eb; color: #fff; }.group-scroll span { opacity: .7; }.field-head { display: flex; min-height: 58px; align-items: center; justify-content: space-between; gap: 10px; border: 1px solid #dfe6ee; border-radius: 7px 7px 0 0; background: #fff; padding: 9px 11px; }.field-head h2 { margin: 0; font-size: 14px; }.field-head p { margin: 3px 0 0; color: #94a3b8; font-size: 9px; }.head-actions { display: flex; gap: 6px; }.icon-btn.primary { border-color: #2563eb; background: #2563eb; color: #fff; }.field-list { border: 1px solid #dfe6ee; border-top: 0; border-radius: 0 0 7px 7px; background: #fff; }.field-card { padding: 11px; border-bottom: 1px solid #edf1f5; }.field-card:last-child { border-bottom: 0; }.field-card small { display: block; margin-bottom: 4px; color: #94a3b8; font-size: 8px; }.field-card strong { display: block; color: #334155; font-size: 12px; }.field-states { display: flex; gap: 7px; margin-top: 8px; }.field-states button { display: inline-flex; height: 27px; align-items: center; gap: 4px; border: 1px solid #dfe6ee; border-radius: 5px; background: #fff; padding: 0 9px; color: #94a3b8; font-size: 9px; font-weight: 700; }.field-states button.active { border-color: #bfdbfe; background: #eff6ff; color: #1d4ed8; }.field-states button:disabled { cursor: default; opacity: 1; }.new-option { display: block; padding: 11px; }.new-option span { display: flex; align-items: center; gap: 4px; margin-bottom: 7px; color: #2563eb; font-size: 9px; font-weight: 700; }.spin { animation: spin .8s linear infinite; }@keyframes spin { to { transform: rotate(360deg); } }
</style>
