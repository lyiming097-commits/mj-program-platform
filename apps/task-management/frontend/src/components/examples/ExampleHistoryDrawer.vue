<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, onBeforeUnmount, onMounted } from "vue";
import {
  History,
  Pencil,
  RotateCcw,
  Trash2,
  X,
} from "@lucide/vue";

const props = defineProps({
  open: { type: Boolean, default: false },
  items: { type: Array, default: () => [] },
  loading: { type: Boolean, default: false },
  error: { type: String, default: "" },
});

const emit = defineEmits(["close", "refresh"]);

const title = computed(() => `历史记录 · ${props.items.length} 条`);

function formatDateTime(value) {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "-";
  const pad = (number) => String(number).padStart(2, "0");
  return [
    `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`,
    `${pad(date.getHours())}:${pad(date.getMinutes())}`,
  ].join(" ");
}

function actionMeta(action) {
  if (action === "delete") {
    return {
      label: "删除",
      icon: Trash2,
      className: "border-red-100 bg-red-50 text-red-600",
    };
  }
  if (action === "restore") {
    return {
      label: "恢复",
      icon: RotateCcw,
      className: "border-emerald-100 bg-emerald-50 text-emerald-700",
    };
  }
  return {
    label: "编辑",
    icon: Pencil,
    className: "border-blue-100 bg-blue-50 text-blue-700",
  };
}

function close() {
  emit("close");
}


function handleKeydown(event) {
  if (event.key === "Escape" && props.open) {
    event.preventDefault();
    close();
  }
}

onMounted(() => {
  document.addEventListener("keydown", handleKeydown);
});

onBeforeUnmount(() => {
  document.removeEventListener("keydown", handleKeydown);
});
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="fixed inset-0 z-[80] flex justify-end" role="dialog" aria-modal="true" aria-labelledby="app-history-title">
      <div
        class="absolute inset-0 bg-black/30"
        v-backdrop-dismiss="close"
      />
      <aside class="app-drawer-slide-in relative flex h-full w-full flex-col bg-white shadow-xl md:max-w-[50vw]" @click.stop>
        <div class="z-10 flex shrink-0 items-center justify-between border-b border-gray-200 px-5 py-4">
          <div class="flex min-w-0 items-center gap-3">
            <div class="flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-gray-200 bg-gray-50">
              <History class="h-4.5 w-4.5 text-gray-700" />
            </div>
            <div class="min-w-0">
              <h3 id="app-history-title" class="truncate text-sm font-semibold text-gray-900">{{ title }}</h3>
              <p class="mt-1 text-xs text-gray-400">编辑、删除、恢复都会记录到这里</p>
            </div>
          </div>
          <button type="button" class="rounded-md p-1.5 transition-colors hover:bg-gray-100" aria-label="关闭历史记录" @click="close">
            <X class="h-4.5 w-4.5 text-gray-400" />
          </button>
        </div>

        <div class="flex items-center justify-between border-b border-gray-200 bg-white px-5 py-3">
          <span class="text-xs font-medium text-gray-500">最近操作</span>
          <button
            type="button"
            class="inline-flex h-8 items-center gap-1.5 rounded-md border border-gray-200 bg-white px-3 text-xs font-medium text-gray-600 transition-colors hover:bg-gray-50 hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-60"
            :disabled="loading"
            @click="emit('refresh')"
          >
            <RotateCcw class="h-3.5 w-3.5" />
            刷新
          </button>
        </div>

        <div class="flex-1 overflow-y-auto bg-[#F6F7F9] px-5 py-4" style="scrollbar-width:none">
          <div v-if="loading" class="rounded-lg border border-gray-200 bg-white px-4 py-8 text-center text-sm text-gray-400">
            历史记录加载中...
          </div>
          <div v-else-if="error" class="rounded-lg border border-red-100 bg-red-50 px-4 py-8 text-center text-sm text-red-600">
            {{ error }}
          </div>
          <div v-else-if="!items.length" class="rounded-lg border border-gray-200 bg-white px-4 py-8 text-center text-sm text-gray-400">
            暂无历史记录
          </div>
          <div v-else class="space-y-3">
            <article v-for="item in items" :key="item.id" class="rounded-lg border border-gray-200 bg-white p-4 shadow-sm">
              <div class="flex items-start justify-between gap-3">
                <div class="min-w-0">
                  <div class="flex min-w-0 items-center gap-2">
                    <span class="inline-flex h-6 items-center gap-1.5 rounded-md border px-2 text-xs font-semibold" :class="actionMeta(item.action).className">
                      <component :is="actionMeta(item.action).icon" class="h-3.5 w-3.5" />
                      {{ actionMeta(item.action).label }}
                    </span>
                    <span class="truncate text-sm font-semibold text-gray-900" :title="item.recordDisplay || '-'">
                      {{ item.recordDisplay || "-" }}
                    </span>
                  </div>
                  <p class="mt-1 text-xs text-gray-400">
                    {{ item.actor || "当前用户" }} · {{ formatDateTime(item.createdAt) }}
                  </p>
                </div>
              </div>

              <div v-if="item.changes?.length" class="mt-3 space-y-1.5">
                <div
                  v-for="change in item.changes"
                  :key="`${item.id}-${change.field}`"
                  class="rounded-md border border-gray-100 bg-gray-50 px-3 py-2 text-xs leading-5 text-gray-600"
                >
                  <span class="font-semibold text-gray-800">{{ change.label }}</span>
                  <span class="mx-1 text-gray-300">从</span>
                  <span class="text-gray-500">{{ change.before }}</span>
                  <span class="mx-1 text-gray-300">改为</span>
                  <span class="font-medium text-gray-800">{{ change.after }}</span>
                </div>
              </div>
              <p v-else class="mt-3 rounded-md border border-gray-100 bg-gray-50 px-3 py-2 text-xs text-gray-500">
                {{ item.action === "delete" ? "该记录已移入回收站" : "该记录已从回收站恢复" }}
              </p>
            </article>
          </div>
        </div>
      </aside>
    </div>
  </Teleport>
</template>
