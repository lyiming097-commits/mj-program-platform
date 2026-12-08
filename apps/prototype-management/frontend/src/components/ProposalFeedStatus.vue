<script setup>
defineProps({ feed: { type: Object, required: true } });
</script>
<template>
  <div data-proposal-feed-end class="proposal-feed-status" :aria-busy="feed.loadingMore || undefined">
    <template v-if="feed.items.length && !feed.error">
      <p v-if="feed.moreError" role="alert">{{ feed.moreError }} <button type="button" @click="feed.retry()">重试</button></p>
      <p v-else-if="feed.loadingMore" role="status">正在加载更多…</p>
      <p v-else-if="!feed.loading && !feed.hasMore" role="status">已加载全部提议</p>
    </template>
  </div>
</template>
<style scoped>
.proposal-feed-status{min-height:1px;text-align:center;color:var(--mj-muted,#64748b);font-size:12px;cursor:default}
.proposal-feed-status p{margin:0;padding:12px}
.proposal-feed-status button{font:inherit;border:0;background:transparent;color:var(--mj-primary,#2563eb);cursor:pointer;padding:4px 8px;border-radius:4px}
.proposal-feed-status button:focus-visible{outline:2px solid var(--mj-primary,#2563eb);outline-offset:2px}
</style>
