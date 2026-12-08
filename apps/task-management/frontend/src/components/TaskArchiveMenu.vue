<script setup>
import { computed, nextTick, onMounted, ref, watch } from "vue";
import { Folder, Plus } from "@lucide/vue";
const props = defineProps({ options: { type: Array, default: () => [] }, loading: Boolean, error: String, busy: Boolean });
const emit = defineEmits(["archive", "retry", "back"]);
const title = ref(""), input = ref(null), root = ref(null);
const matches = computed(() => props.options.filter(row => row.path.toLowerCase().includes(title.value.trim().toLowerCase())));
onMounted(() => nextTick(() => input.value?.focus()));
watch(() => props.loading, loading => { if (!loading && !props.error) nextTick(() => input.value?.focus()); });
function keydown(event) {
  if (event.key === "ArrowLeft" && event.target === input.value) return;
  if (["Escape", "ArrowLeft"].includes(event.key)) { event.preventDefault(); event.stopPropagation(); emit("back"); return; }
  if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
  const items = [...root.value.querySelectorAll('input, button:not(:disabled)')];
  const at = items.indexOf(document.activeElement);
  event.preventDefault(); event.stopPropagation();
  items[event.key === "Home" ? 0 : event.key === "End" ? items.length - 1
    : (at + (event.key === "ArrowDown" ? 1 : -1) + items.length) % items.length]?.focus();
}
</script>
<template>
  <section ref="root" class="task-archive-menu" aria-label="选择归档标签" @keydown="keydown">
    <form @submit.prevent="title.trim() && !busy && !loading && !error && emit('archive', { newLabel: { title: title.trim() } })">
      <input ref="input" v-model="title" aria-label="新增归档标签" placeholder="输入新标签并归档" maxlength="200" :disabled="busy || loading || Boolean(error)" />
      <button type="submit" aria-label="新建标签并归档" :disabled="!title.trim() || busy || loading || Boolean(error)"><Plus :size="15" /></button>
    </form>
    <p v-if="loading" role="status">加载中…</p>
    <div v-else-if="error" role="alert"><p>{{ error }}</p><button type="button" @click="emit('retry')">重试</button></div>
    <div v-else class="task-archive-options" role="menu" aria-label="归档标签">
      <button v-for="option in matches" :key="option.id" type="button" role="menuitem" :disabled="busy"
        @click="emit('archive', { labelId: option.id })"><Folder :size="14" /><span>{{ option.path }}</span></button>
      <p v-if="!matches.length">{{ options.length ? '没有匹配的标签' : '暂无标签，可在上方新建' }}</p>
    </div>
    <p v-if="busy" role="status">正在保存归档记录…</p>
  </section>
</template>
<style scoped>
.task-archive-menu { width: 260px; border: 1px solid var(--mj-border, #e2e8f0); border-radius: 8px; background: var(--mj-surface, #fff); padding: 6px; box-shadow: 0 12px 30px rgb(15 23 42 / 16%); color: var(--mj-text-body, #475569); font-size: 12px; }
form { display: flex; gap: 4px; padding-bottom: 5px; }
input { min-width: 0; flex: 1; height: 32px; padding: 5px 8px; border: 1px solid var(--mj-border, #e2e8f0); border-radius: 6px; background: #fff; }
button { display: flex; align-items: center; gap: 8px; border: 0; border-radius: 5px; background: transparent; padding: 7px 8px; text-align: left; color: inherit; cursor: pointer; }
button:hover:not(:disabled), button:focus-visible { background: var(--mj-primary-soft, #eff6ff); color: var(--mj-primary, #2563eb); }
button:disabled { opacity: .5; cursor: default; }
.task-archive-options { max-height: 280px; overflow-y: auto; }
.task-archive-options button { width: 100%; }
svg { flex-shrink: 0; } span { overflow-wrap: anywhere; } p { margin: 6px; font-size: 12px; }
</style>
