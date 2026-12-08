<script setup>
import { computed, ref, watch } from 'vue';
import { MapPin, SquarePen, X } from '@lucide/vue';

const props = defineProps({ session: { type: Object, required: true }, disabled: Boolean });
const emit = defineEmits(['locate-annotation', 'edit-annotation', 'reselect-annotation', 'remove-annotation']);
const { state, feedbackOptions } = props.session;
const annotationLimit = 5;
const expanded = ref(false);
const annotations = computed(() => expanded.value ? state.value.annotations : state.value.annotations.slice(0, annotationLimit));
watch([props.session.currentId, () => state.value.annotations.length > annotationLimit], () => { expanded.value = false; });
function choose(id, checked) {
  const ids = state.value.feedbackIds;
  if (checked && ids.length < 10 && !ids.includes(id)) ids.push(id);
  else if (!checked) state.value.feedbackIds = ids.filter(value => value !== id);
}
</script>

<template>
  <div v-if="state.annotations.length || feedbackOptions.length || state.feedbackIds.length"
    class="border-border/60 max-h-40 overflow-auto rounded-lg border px-2.5 py-1.5 text-xs">
    <section v-if="state.annotations.length" aria-label="待发送标注">
      <p class="py-1 font-medium">待发送标注（{{ state.annotations.length }} / 20）</p>
      <ol class="divide-border/60 divide-y">
        <li v-for="(item, index) in annotations" :key="item.id" class="flex flex-wrap items-center justify-between gap-1 py-1">
          <div class="min-w-0 flex-1 break-words">
            <span>{{ index + 1 }}. {{ item.description }}</span>
            <p v-if="session.needsReselect(item)" class="text-muted-foreground">需要重选</p>
            <p v-else-if="item.mappingReason" class="text-muted-foreground">{{ item.mappingReason }}</p>
          </div>
          <div class="flex shrink-0 gap-0.5">
            <button v-if="session.needsReselect(item)" type="button" class="hover:bg-muted rounded px-1.5 py-1 disabled:opacity-50"
              :disabled="disabled" :aria-label="`重新选择标注 ${index + 1}`"
              @click="emit('reselect-annotation', item, $event.currentTarget)">重选</button>
            <template v-else>
              <button type="button" class="hover:bg-muted grid size-6 place-items-center rounded disabled:opacity-50"
                :disabled="disabled" :aria-label="`定位标注 ${index + 1}`"
                @click="emit('locate-annotation', item, $event.currentTarget)"><MapPin :size="14" aria-hidden="true" /></button>
              <button type="button" class="hover:bg-muted grid size-6 place-items-center rounded disabled:opacity-50"
                :disabled="disabled" :aria-label="`编辑标注 ${index + 1}`"
                @click="emit('edit-annotation', item, $event.currentTarget)"><SquarePen :size="14" aria-hidden="true" /></button>
            </template>
            <button type="button" class="hover:bg-muted grid size-6 place-items-center rounded disabled:opacity-50"
              :disabled="disabled" :aria-label="`删除标注 ${index + 1}`" data-edit-annotation-remove
              @click="emit('remove-annotation', item)"><X :size="14" aria-hidden="true" /></button>
          </div>
        </li>
      </ol>
      <button v-if="state.annotations.length > annotationLimit" type="button"
        :aria-expanded="expanded" class="hover:bg-muted rounded px-1.5 py-1"
        @click="expanded = !expanded">{{ expanded ? '收起' : `展开其余 ${state.annotations.length - annotationLimit} 条` }}</button>
    </section>
    <details v-if="feedbackOptions.length || state.feedbackIds.length">
      <summary class="cursor-pointer py-1 font-medium">引用提议<template v-if="state.feedbackIds.length">（{{ state.feedbackIds.length }} / 10）</template></summary>
      <fieldset class="space-y-1" :disabled="disabled">
        <legend class="sr-only">引用提议</legend>
        <label v-for="item in feedbackOptions" :key="item.id" class="flex items-start gap-2 break-words">
          <input type="checkbox" :checked="state.feedbackIds.includes(item.id)"
            :disabled="state.feedbackIds.length >= 10 && !state.feedbackIds.includes(item.id)"
            @change="choose(item.id, $event.currentTarget.checked)" />
          <span>{{ item.title }}</span>
        </label>
        <label v-for="id in state.feedbackIds.filter(id => !feedbackOptions.some(item => item.id === id))"
          :key="id" class="flex items-start gap-2">
          <input type="checkbox" checked @change="choose(id, false)" />已失效的提议引用
        </label>
      </fieldset>
    </details>
  </div>
</template>
