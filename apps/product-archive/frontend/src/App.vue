<script setup>
import SessionGuard from "@/components/layout/SessionGuard.vue";
import ProductArchiveWorkspace from "@/components/product-archive/ProductArchiveModules_web.vue";
</script>

<template>
  <div class="flex h-screen min-h-screen flex-col overflow-hidden bg-slate-100 text-slate-900">
    <SessionGuard />
    <ProductArchiveWorkspace />
  </div>
</template>
