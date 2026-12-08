<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import {
  AuiIf,
  ThreadListItemByIndexProvider,
  ThreadListItemPrimitiveDelete,
  ThreadListItemPrimitiveRoot,
  ThreadListItemPrimitiveTitle,
  ThreadListItemPrimitiveTrigger,
  ThreadListPrimitiveNew,
  ThreadListPrimitiveRoot,
  useAuiState,
} from "@assistant-ui/vue";
import {
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuRoot,
  DropdownMenuTrigger,
} from "reka-ui";
import {
  MoreHorizontalIcon,
  PencilIcon,
  PlusIcon,
  SearchIcon,
  TrashIcon,
} from "@lucide/vue";

defineProps<{ disabled: boolean }>();
const emit = defineEmits<{
  rename: [id: string, title: string];
  remove: [id: string, title: string];
  current: [];
}>();
const root = ref<InstanceType<typeof ThreadListPrimitiveRoot>>();

const dateGroupLabel = (
  date: Date | undefined,
  startOfToday: number,
  startOfYesterday: number,
) => {
  if (!date || date.getTime() >= startOfToday) return "今天";
  if (date.getTime() >= startOfYesterday) return "昨天";
  return "更早";
};

const search = ref("");
const hasThreads = useAuiState((s) => s.threads.threadIds.length > 0);
const threadIds = useAuiState((s) => s.threads.threadIds);
const threadItems = useAuiState((s) => s.threads.threadItems);
const currentId = useAuiState((s) => s.threads.mainThreadId);
const itemTitle = (index: number) => threadItems.value.find(item => item.id === threadIds.value[index])?.title || "新会话";
const startOfToday = ref<number | undefined>(undefined);
let rollover: ReturnType<typeof setTimeout> | undefined;
const scheduleNextDay = () => {
  const now = new Date();
  startOfToday.value = new Date(
    now.getFullYear(),
    now.getMonth(),
    now.getDate(),
  ).getTime();
  rollover = setTimeout(
    scheduleNextDay,
    new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1).getTime() -
      now.getTime(),
  );
};
onMounted(scheduleNextDay);
onBeforeUnmount(() => clearTimeout(rollover));
const query = computed(() =>
  (hasThreads.value ? search.value : "").trim().toLowerCase(),
);

const threadListGroups = computed(() => {
  const itemsById = new Map(threadItems.value.map((item) => [item.id, item]));
  const dates = threadIds.value.map((id) => itemsById.get(id)?.lastMessageAt);
  const filteredIndices = threadIds.value
    .map((id, index) => ({ id, index }))
    .filter(
      ({ id }) =>
        !query.value ||
        (itemsById.get(id)?.title || "新会话")
          .toLowerCase()
          .includes(query.value),
    )
    .map(({ index }) => index);

  if (
    startOfToday.value === undefined ||
    !filteredIndices.some((index) => dates[index])
  ) {
    return { filteredIndices, groups: null };
  }

  const yesterday = new Date(startOfToday.value);
  yesterday.setDate(yesterday.getDate() - 1);
  const startOfYesterday = yesterday.getTime();
  const time = (index: number) =>
    dates[index]?.getTime() ?? Number.MAX_SAFE_INTEGER;
  const sorted = [...filteredIndices].sort((a, b) => time(b) - time(a));
  const groups: { label: string; indices: number[] }[] = [];

  for (const index of sorted) {
    const label = dateGroupLabel(
      dates[index],
      startOfToday.value,
      startOfYesterday,
    );
    const lastGroup = groups[groups.length - 1];

    if (lastGroup?.label === label) {
      lastGroup.indices.push(index);
    } else {
      groups.push({ label, indices: [index] });
    }
  }

  return { filteredIndices, groups };
});

const visibleThreadGroups = computed(
  () =>
    threadListGroups.value.groups ?? [
      { label: undefined, indices: threadListGroups.value.filteredIndices },
    ],
);

function focusCurrent() {
  const element = root.value?.$el as HTMLElement | undefined;
  const row = element?.querySelector<HTMLElement>('button[aria-current="true"]:enabled');
  (row || element?.querySelector<HTMLElement>("input[type=search]:enabled, button:enabled"))?.focus({ preventScroll: true });
}
function focusEdge(event: KeyboardEvent) {
  if (!["Home", "End"].includes(event.key) || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey
      || !(event.target as HTMLElement).matches('[data-slot="aui_thread-list-item-trigger"]')) return;
  const rows = (root.value?.$el as HTMLElement | undefined)
    ?.querySelectorAll<HTMLElement>('[data-slot="aui_thread-list-item-trigger"]:enabled');
  const next = event.key === "Home" ? rows?.[0] : rows?.[rows.length - 1];
  if (next) { event.preventDefault(); next.focus(); }
}
defineExpose({ focusCurrent });
</script>

<template>
  <ThreadListPrimitiveRoot
    ref="root" role="region" aria-label="会话列表" @keydown="focusEdge"
    data-slot="aui_thread-list-root"
    class="flex flex-col gap-0.5"
  >
    <ThreadListPrimitiveNew
      data-slot="aui_thread-list-new" :disabled="disabled"
      class="hover:bg-muted data-active:bg-muted flex h-8 justify-start gap-2 rounded-md px-2.5 text-sm font-normal"
    >
      <PlusIcon data-slot="aui_thread-list-new-icon" class="size-4 shrink-0" />
      <span data-slot="aui_thread-list-new-label" class="whitespace-nowrap">
        新建会话
      </span>
    </ThreadListPrimitiveNew>
    <div
      v-if="hasThreads"
      data-slot="aui_thread-list-search"
      class="relative px-0.5 py-1"
    >
      <SearchIcon
        data-slot="aui_thread-list-search-icon"
        class="text-muted-foreground pointer-events-none absolute start-3 top-1/2 size-4 -translate-y-1/2"
      />
      <input
        v-model="search"
        type="search"
        aria-label="搜索会话"
        placeholder="搜索会话"
        :disabled="disabled"
        class="placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-ring/50 disabled:bg-input/50 aria-invalid:border-destructive aria-invalid:ring-destructive/20 dark:disabled:bg-input/80 dark:aria-invalid:border-destructive/50 dark:aria-invalid:ring-destructive/40 bg-muted/60 focus-visible:bg-background h-8 w-full min-w-0 rounded-lg border border-transparent px-3 py-1 ps-8 text-sm transition-colors outline-none focus-visible:ring-1 disabled:pointer-events-none disabled:cursor-not-allowed disabled:opacity-50 aria-invalid:ring-1"
      />
    </div>
    <div data-slot="aui_thread-list-items" class="flex flex-col gap-0.5" role="list">
      <AuiIf :condition="(s) => s.threads.isLoading">
        <div
          role="status"
          aria-label="正在读取会话"
          class="flex flex-col gap-0.5"
        >
          <div
            v-for="index in 5"
            :key="index"
            aria-hidden="true"
            data-slot="aui_thread-list-skeleton-wrapper"
            class="flex h-8 items-center px-2.5"
          >
            <div
              data-slot="aui_thread-list-skeleton"
              class="bg-accent h-3.5 w-full animate-pulse rounded-md"
            />
          </div>
        </div>
      </AuiIf>
      <AuiIf :condition="(s) => !s.threads.isLoading">
        <div
          v-if="query && threadListGroups.filteredIndices.length === 0"
          role="status"
          data-slot="aui_thread-list-empty"
          class="text-muted-foreground px-2.5 py-4 text-sm"
        >
          未找到匹配的会话
        </div>
        <template v-else>
          <template v-for="group in visibleThreadGroups" :key="group.label">
            <div
              v-if="group.label"
              data-slot="aui_thread-list-group-label"
              class="text-muted-foreground px-2.5 pt-3 pb-1 text-xs font-medium"
            >
              {{ group.label }}
            </div>
            <ThreadListItemByIndexProvider
              v-for="index in group.indices"
              :key="threadIds[index]"
              :index="index"
            >
              <ThreadListItemPrimitiveRoot role="listitem"
                data-slot="aui_thread-list-item"
                class="group hover:bg-muted focus-visible:bg-muted data-active:bg-muted has-focus-visible:bg-muted has-data-[state=open]:bg-muted relative flex h-8 items-center rounded-md transition-colors focus-visible:outline-none"
              >
                <ThreadListItemPrimitiveTrigger
                  :disabled="disabled" @click="threadIds[index] === currentId && emit('current')"
                  data-slot="aui_thread-list-item-trigger"
                  class="focus-visible:ring-ring/50 flex h-full min-w-0 flex-1 items-center rounded-md px-2.5 text-start text-sm outline-none group-hover:pe-9 group-has-focus-visible:pe-9 group-has-data-[state=open]:pe-9 group-data-active:pe-9 focus-visible:ring-1"
                >
                  <span
                    data-slot="aui_thread-list-item-title"
                    class="min-w-0 flex-1 truncate"
                  >
                    <ThreadListItemPrimitiveTitle fallback="新会话" />
                  </span>
                </ThreadListItemPrimitiveTrigger>
                <DropdownMenuRoot :modal="false">
                  <DropdownMenuTrigger
                    data-slot="aui_thread-list-item-more"
                    class="data-[state=open]:bg-accent focus-visible:ring-ring/50 absolute end-1.5 top-1/2 flex size-6 -translate-y-1/2 items-center justify-center rounded-md p-0 opacity-0 outline-none group-hover:opacity-100 group-has-focus-visible:opacity-100 group-data-active:opacity-100 focus-visible:ring-1 data-[state=open]:opacity-100"
                    :aria-label="`会话操作：${itemTitle(index)}`" :disabled="disabled"
                  >
                    <MoreHorizontalIcon class="size-3.5" />
                  </DropdownMenuTrigger>
                    <DropdownMenuContent
                      side="bottom"
                      align="end"
                      :side-offset="6"
                      data-slot="aui_thread-list-item-more-content"
                      class="bg-popover text-popover-foreground data-[state=open]:fade-in-0 data-[state=open]:zoom-in-95 data-[state=open]:animate-in data-[state=closed]:fade-out-0 data-[state=closed]:zoom-out-95 data-[state=closed]:animate-out data-[side=bottom]:slide-in-from-top-2 data-[side=left]:slide-in-from-right-2 data-[side=right]:slide-in-from-left-2 data-[side=top]:slide-in-from-bottom-2 z-50 min-w-32 overflow-hidden rounded-xl border p-1.5"
                    >
                      <DropdownMenuItem
                        :disabled="disabled"
                        class="hover:bg-accent hover:text-accent-foreground focus:bg-accent focus:text-accent-foreground flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-sm outline-none select-none"
                        @select="emit('rename', threadIds[index], itemTitle(index))"
                      >
                        <PencilIcon class="size-4" aria-hidden="true" />
                        重命名
                      </DropdownMenuItem>
                      <DropdownMenuItem as-child>
                        <ThreadListItemPrimitiveDelete
                          data-slot="aui_thread-list-item-more-item"
                          class="text-destructive hover:bg-destructive/10 hover:text-destructive focus:bg-destructive/10 focus:text-destructive flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-sm outline-none select-none"
                          :disabled="disabled" @click.prevent="emit('remove', threadIds[index], itemTitle(index))"
                        >
                          <TrashIcon class="size-4" />
                          删除
                        </ThreadListItemPrimitiveDelete>
                      </DropdownMenuItem>
                    </DropdownMenuContent>
                </DropdownMenuRoot>
              </ThreadListItemPrimitiveRoot>
            </ThreadListItemByIndexProvider>
          </template>
        </template>
      </AuiIf>
    </div>
  </ThreadListPrimitiveRoot>
</template>
