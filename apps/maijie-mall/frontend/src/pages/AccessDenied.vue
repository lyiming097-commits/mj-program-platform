<script setup>
import { ShieldX } from "lucide-vue-next";
</script>

<template>
  <section class="access-denied">
    <span class="access-denied-icon"><ShieldX :size="24" /></span>
    <h1>无访问权限</h1>
    <p>当前职务未开通此功能，请从左侧进入已授权模块。</p>
  </section>
</template>

<style scoped>
.access-denied {
  display: grid;
  min-height: 360px;
  place-items: center;
  align-content: center;
  gap: 10px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
  color: #64748b;
  text-align: center;
}

.access-denied-icon {
  display: grid;
  width: 48px;
  height: 48px;
  place-items: center;
  border-radius: 8px;
  background: #f1f5f9;
  color: #475569;
}

.access-denied h1,
.access-denied p {
  margin: 0;
}

.access-denied h1 {
  color: #172033;
  font-size: 18px;
}

.access-denied p {
  font-size: 13px;
}
</style>
