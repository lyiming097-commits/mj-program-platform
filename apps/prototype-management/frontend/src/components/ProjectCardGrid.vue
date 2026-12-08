<script setup>
import ProjectHomepageThumbnail from './ProjectHomepageThumbnail.vue';
const props=defineProps({cards:Array,thumbnailApi:Object,identityKey:String,showAudience:Boolean,suspended:Boolean});
const emit=defineEmits(['preview','versions','proposals','people','ownership','schools','invalidated']);
</script>
<template>
  <ul class="project-card-grid" aria-label="原型项目卡片">
    <li v-for="card in cards" :key="card.id" class="project-card">
      <ProjectHomepageThumbnail :metadata="card.homepagePreview" :has-prototype="card.hasPrototype" :name="card.name" :api="thumbnailApi" :identity-key="identityKey" :suspended="suspended" @open="emit('preview',card.source)" @invalidated="emit('invalidated')"/>
      <div class="project-card-body">
        <h2 class="project-card-heading"><button type="button" :data-school-project="card.id" :title="card.name" @click="emit('preview',card.source)">{{ card.name }}</button></h2>
        <time class="project-card-updated" :datetime="card.updatedAt" :aria-label="`最新更新日期：${card.updatedLabel}`">{{ card.updatedLabel }}</time>
      </div>
    </li>
  </ul>
</template>
<style scoped>
.project-card-grid{--project-card-min:280px;--project-card-gap:16px;display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,var(--project-card-min)),1fr));align-content:start;gap:var(--project-card-gap);list-style:none;padding:16px;margin:0}
.project-card{min-width:0;overflow:hidden;border:1px solid var(--mj-border,#e2e8f0);border-radius:var(--mj-panel-radius,8px);background:var(--mj-surface,#fff);transition:border-color .15s}
.project-card:hover{border-color:var(--mj-primary,#2563eb)}
.project-card-body{display:flex;align-items:center;gap:12px;padding:8px 12px}.project-card-heading{flex:1;min-width:0;margin:0;font-size:15px;font-weight:600;line-height:22px}
.project-card button{font:inherit;text-align:left;color:inherit;cursor:pointer}.project-card-heading button{border:0;background:transparent;padding:0;max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;display:block}
.project-card-heading button:hover{color:var(--mj-primary,#2563eb)}
.project-card button:focus-visible{outline:2px solid var(--mj-primary,#2563eb);outline-offset:3px;border-radius:3px}
.project-card-updated{flex-shrink:0;font-size:12px;line-height:20px;white-space:nowrap;color:var(--mj-muted,#64748b);font-variant-numeric:tabular-nums}
@media(prefers-reduced-motion:reduce){.project-card{transition:none}}
</style>
