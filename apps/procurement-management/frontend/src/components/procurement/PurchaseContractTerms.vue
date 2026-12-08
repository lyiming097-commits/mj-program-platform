<script setup>
import { computed } from 'vue';
import { contractGroups } from '../../domain/contracts.js';

const props = defineProps({ purchase: { type: Object, required: true } });
const groups = computed(() => contractGroups(props.purchase).slice(2));
</script>

<template>
  <details class="pm-contract-fold pm-contract-terms">
    <summary>合同条款与签章</summary>
    <section v-for="[title, fields] in groups" :key="title" class="pm-info-section">
      <h3>{{ title }}</h3>
      <dl class="pm-fields-grid">
        <div v-for="[key, label, , type] in fields" :key="key" :class="{ 'pm-contract-wide-field': type === 'textarea' }">
          <dt>{{ label }}</dt><dd>{{ purchase[key] || '未注明' }}</dd>
        </div>
      </dl>
    </section>
  </details>
</template>
