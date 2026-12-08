<script setup>
import { computed } from "vue";
import { notificationLevels } from "@platform-ui/notification-levels.js";
const props = defineProps({ recipients: { type: Array, default: () => [] } });
const groups = computed(() => notificationLevels.map(level => ({ ...level, people: props.recipients.filter(person => person.level === level.value || level.value === "accept" && person.level === "confirm") })));
</script>

<template>
  <div class="notice-audience-summary">
    <section v-for="group in groups" :key="group.value" :aria-label="`${group.label}最终人员`">
      <h4>{{ group.label }}<span>{{ group.people.length }} 人</span></h4>
      <div v-if="group.people.length" class="notice-audience-scroll" tabindex="0" :aria-label="`${group.label}人员名单`">
        <table><thead><tr><th scope="col">姓名</th><th scope="col">部门</th></tr></thead><tbody><tr v-for="person in group.people" :key="person.userId"><td>{{ person.name }}<span class="notice-person-id">{{ person.userId }}</span></td><td>{{ person.departmentNames?.join(' / ') || '未分配部门' }}</td></tr></tbody></table>
      </div>
      <p v-else>未配置人员</p>
    </section>
  </div>
</template>

<style scoped>
.notice-audience-summary{--audience-gap:12px;--audience-list-height:224px;display:grid;gap:var(--audience-gap);min-width:0}.notice-audience-summary section{min-width:0}.notice-audience-summary h4{display:flex;align-items:center;justify-content:space-between;margin:0;border-bottom:1px solid var(--mj-border,#e2e8f0);padding:10px 0;color:var(--mj-text,#0f172a);font-size:13px;font-weight:600}.notice-audience-summary h4 span,.notice-audience-summary p{color:var(--mj-muted,#64748b);font-size:12px;font-weight:400}.notice-audience-summary p{margin:10px 0}.notice-audience-scroll{max-height:var(--audience-list-height);overflow:auto}.notice-audience-scroll:focus-visible{outline:2px solid var(--mj-primary,#2563eb);outline-offset:2px}.notice-audience-summary table{width:100%;border-collapse:collapse;table-layout:fixed;text-align:left;font-size:13px}.notice-audience-summary th{position:sticky;top:0;background:var(--mj-surface-soft,#f8fafc);color:var(--mj-muted,#64748b);font-size:12px;font-weight:500}.notice-audience-summary th,.notice-audience-summary td{border-bottom:1px solid var(--mj-border,#e2e8f0);padding:8px;overflow-wrap:anywhere;color:var(--mj-body,#475569)}.notice-audience-summary th:first-child{width:40%}.notice-person-id{display:block;margin-top:2px;color:var(--mj-muted,#64748b);font-size:12px}
</style>
