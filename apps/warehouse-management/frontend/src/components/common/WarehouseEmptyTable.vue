<script setup>
import { Inbox } from "@lucide/vue";

defineProps({
  columns: { type: Array, required: true },
  emptyText: { type: String, default: "暂无数据" },
  minWidth: { type: String, default: "720px" },
});
</script>

<template>
  <div class="wm-table-scroll" tabindex="0" aria-label="数据表格">
    <table class="wm-table" :style="{ minWidth }">
      <thead>
        <tr>
          <th v-for="column in columns" :key="column">{{ column }}</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td :colspan="columns.length" class="wm-table-empty-cell">
            <div class="wm-empty-state">
              <Inbox class="h-5 w-5" aria-hidden="true" />
              <span>{{ emptyText }}</span>
            </div>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
