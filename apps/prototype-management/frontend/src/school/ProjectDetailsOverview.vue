<script setup>
import { useId } from 'vue';
import { Pencil } from '@lucide/vue';

const props = defineProps({
  name: { type: String, required: true },
  stage: String,
  owners: String,
  collaborators: String,
  description: String,
  remarks: String,
  scope: String,
  privateDraft: Boolean,
  canConfigureScope: Boolean,
  proposalEnabled: { type: Boolean, default: undefined },
  schoolSharing: String,
  settingsVisible: { type: Boolean, default: true },
  editable: { type: Array, default: () => [] },
  disabled: Boolean,
});
const emit = defineEmits(['edit']);
const id = useId();
const facts = [
  { field: 'status', label: '项目阶段', value: 'stage', empty: '—' },
  { field: 'owners', label: '负责人', value: 'owners', empty: '未设置' },
  { field: 'collaborators', label: '协作者', value: 'collaborators', empty: '未添加' },
];
const descriptions = [
  { field: 'description', label: '需求说明' },
  { field: 'remarks', label: '备注' },
];
</script>

<template>
  <div class="project-details-overview">
    <section class="project-details-card" aria-label="项目信息">
      <header class="project-details-heading">
        <h2 :aria-label="name">
          <button v-if="editable.includes('name')" type="button" class="project-detail-value" aria-label="编辑项目名称"
            :disabled="disabled" @click="emit('edit', 'name', $event.currentTarget)"><span>{{ name }}</span><Pencil aria-hidden="true" :size="14"/></button>
          <template v-else>{{ name }}</template>
        </h2>
      </header>
      <dl class="project-details-facts">
        <div v-for="{ field, label, value, empty } in facts" :key="field">
          <dt>{{ label }}</dt>
          <dd>
            <button v-if="editable.includes(field)" type="button" class="project-detail-value" :aria-label="`编辑${label}`"
              :disabled="disabled" @click="emit('edit', field, $event.currentTarget)"><span>{{ props[value] || empty }}</span><Pencil aria-hidden="true" :size="14"/></button>
            <template v-else>{{ props[value] || empty }}</template>
          </dd>
        </div>
      </dl>
      <dl class="project-details-description">
        <div v-for="{ field, label } in descriptions" :key="field">
          <dt>{{ label }}</dt>
          <dd>
            <button v-if="editable.includes(field)" type="button" class="project-detail-value" :aria-label="`编辑${label}`"
              :disabled="disabled" @click="emit('edit', field, $event.currentTarget)"><span>{{ props[field] || '未填写' }}</span><Pencil aria-hidden="true" :size="14"/></button>
            <template v-else>{{ props[field] || '未填写' }}</template>
          </dd>
        </div>
      </dl>
    </section>

    <section v-if="settingsVisible" class="project-details-card" :aria-labelledby="id">
      <h3 :id="id">项目设置</h3>
      <dl class="project-details-settings">
        <div>
          <dt>内部可见范围</dt>
          <dd>
            <span>
              {{ privateDraft ? '待设置 · 私有草稿' : scope }}
              <small v-if="privateDraft && canConfigureScope">保存范围后，项目会移出草稿箱。</small>
            </span>
            <slot name="scope"/>
          </dd>
        </div>
        <div>
          <dt>提议</dt>
          <dd><span>{{ proposalEnabled === undefined ? '状态暂不可用' : proposalEnabled ? '已开放' : '未开放' }}</span><slot name="proposal"/></dd>
        </div>
        <div>
          <dt>学校开放</dt>
          <dd><span>{{ schoolSharing }}</span><slot name="school-sharing"/></dd>
        </div>
      </dl>
    </section>
  </div>
</template>

<style scoped>
.project-details-overview {
  --overview-gap: var(--mj-space-3, 12px);
  display: grid;
  gap: var(--overview-gap);
  width: 100%;
  max-width: 1100px;
  margin: 0 auto var(--overview-gap);
}
.project-details-card {
  min-width: 0;
  padding: var(--mj-space-4, 16px);
  background: var(--mj-surface, #fff);
  border: 1px solid var(--mj-border, #e2e8f0);
  border-radius: var(--mj-control-radius, 8px);
}
.project-details-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--overview-gap);
}
.project-details-heading h2 {
  min-width: 0;
  margin: 0;
  font-size: var(--mj-font-size-lg, 18px);
  overflow-wrap: anywhere;
}
.project-details-card h3 { margin: 0; font-size: var(--mj-font-size-sm, 14px); }
.project-details-card dl { margin: 0; }
.project-details-card dt { color: var(--mj-muted, #64748b); }
.project-details-card dd { margin: 0; min-width: 0; overflow-wrap: anywhere; }
.project-detail-value {
  display: inline-flex;
  align-items: baseline;
  gap: var(--mj-space-2, 8px);
  max-width: 100%;
  min-height: var(--mj-control-height-sm, 26px);
  padding: 0;
  border: 0;
  border-radius: var(--mj-control-radius, 6px);
  color: inherit;
  background: transparent;
  font: inherit;
  text-align: start;
  white-space: inherit;
  cursor: pointer;
}
.project-detail-value span { min-width: 0; overflow-wrap: anywhere; }
.project-detail-value svg { flex: none; color: var(--mj-muted, #64748b); }
.project-detail-value:not(:disabled):hover, .project-detail-value:not(:disabled):hover svg { color: var(--mj-primary, #2563eb); }
.project-detail-value:focus-visible { outline: 2px solid var(--mj-primary, #2563eb); outline-offset: 2px; }
.project-detail-value:disabled { cursor: default; }
.project-details-facts {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 166px), 1fr));
  gap: var(--overview-gap);
  padding-block: var(--overview-gap);
}
.project-details-facts dd { margin-top: var(--mj-space-1, 4px); }
.project-details-description {
  display: grid;
  gap: var(--mj-space-2, 8px);
  padding-top: var(--overview-gap);
  border-top: 1px solid var(--mj-border, #e2e8f0);
}
.project-details-description > div {
  display: grid;
  grid-template-columns: max-content minmax(0, 1fr);
  gap: var(--overview-gap);
}
.project-details-description dd { white-space: pre-wrap; }
.project-details-settings > div {
  display: grid;
  grid-template-columns: minmax(6em, 15%) minmax(0, 1fr);
  align-items: baseline;
  gap: var(--overview-gap);
  padding-block: var(--mj-space-2, 8px);
  border-bottom: 1px solid var(--mj-border, #e2e8f0);
}
.project-details-settings > div:last-child { padding-bottom: 0; border-bottom: 0; }
.project-details-settings dd {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--mj-space-2, 8px);
}
.project-details-settings small {
  display: block;
  margin-top: var(--mj-space-1, 4px);
  color: var(--mj-muted, #64748b);
}
</style>
