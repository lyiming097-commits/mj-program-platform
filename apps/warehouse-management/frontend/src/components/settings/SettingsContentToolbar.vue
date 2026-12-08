<script setup>
defineProps({
  title: { type: String, required: true },
  scope: { type: String, required: true },
  description: { type: String, default: "" },
  readOnly: Boolean,
});
</script>

<template>
  <header class="wm-settings-content-toolbar">
    <div class="wm-settings-content-heading">
      <div class="wm-settings-title-line">
        <h2 id="warehouse-settings-content-title">{{ title }}</h2>
        <span class="wm-settings-scope" :class="{ 'is-readonly': readOnly }">{{ scope }}</span>
      </div>
      <p class="wm-settings-description">
        <span v-if="readOnly" id="warehouse-settings-scope-note" class="wm-settings-scope-note">请选择具体公司后维护配置。</span>
        {{ description }}
      </p>
    </div>
    <div class="wm-page-toolbar-actions wm-settings-content-actions">
      <slot />
    </div>
  </header>
</template>
