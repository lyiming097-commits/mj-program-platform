<script setup>
import MovementToolbarPopover from './MovementToolbarPopover.vue';
defineProps({ fields: Array, selected: Array, expanded: Boolean });
const emit = defineEmits(['change', 'update:expanded']);
</script>
<template>
  <MovementToolbarPopover label="字段设置">
    <fieldset class="wm-movement-menu-section">
      <legend>显示字段</legend>
      <label v-for="field in fields" :key="field.key" class="wm-movement-menu-option">
        <input type="checkbox" :checked="selected.includes(field.key)" @change="emit('change', field.key)" />{{ field.label }}
      </label>
    </fieldset>
    <fieldset class="wm-movement-menu-section">
      <legend>高级字段</legend>
      <label class="wm-movement-menu-option"><input type="checkbox" :checked="expanded" @change="emit('update:expanded', $event.target.checked)" />显示高级字段</label>
    </fieldset>
  </MovementToolbarPopover>
</template>
