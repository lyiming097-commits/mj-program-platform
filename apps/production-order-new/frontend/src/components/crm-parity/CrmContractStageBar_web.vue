<script setup>
import { computed } from 'vue';

const props = defineProps({
  stage: { type: String, default: '合同' },
  editable: { type: Boolean, default: false },
});

const emit = defineEmits(['select-stage']);

const stageOptions = ['合同', '拆单'];
const stageIndex = computed(() => {
  const index = stageOptions.indexOf(String(props.stage || '').trim());
  return index >= 0 ? index : 0;
});

function stageLabelLines(stage) {
  return String(stage || '').match(/.{1,2}/g) || [];
}

function selectStage(stage) {
  if (!props.editable) return;
  emit('select-stage', stage);
}
</script>

<template>
  <section class="overflow-x-auto bg-white pt-2" style="scrollbar-width: none" aria-label="合同阶段">
    <div class="flex w-full items-center pb-1" role="list" aria-label="合同阶段进度">
      <template v-for="(item, index) in stageOptions" :key="item">
        <div
          class="flex min-w-[46px] shrink-0 items-center justify-center gap-1 rounded-lg px-2 py-1.5 text-center text-[12px] font-bold leading-none transition-all"
          :class="[
            index === stageIndex
              ? 'bg-blue-600 text-white shadow-[0_4px_12px_rgba(37,99,235,0.3)] ring-2 ring-blue-100 ring-offset-2'
              : index < stageIndex
                ? 'border border-blue-100 bg-blue-50 text-gray-500'
                : 'border border-gray-100 bg-gray-50 text-gray-400',
            editable ? 'cursor-pointer hover:brightness-95' : 'cursor-default',
          ]"
          :title="editable ? `切换到${item}` : undefined"
          @click="selectStage(item)"
          role="listitem"
          :aria-current="index === stageIndex ? 'step' : undefined"
        >
          <span class="flex flex-col items-center justify-center leading-[1.08]">
            <span v-for="(line, lineIndex) in stageLabelLines(item)" :key="`${line}-${lineIndex}`">{{ line }}</span>
          </span>
        </div>
        <div
          v-if="index < stageOptions.length - 1"
          class="mx-1.5 h-0 min-w-[8px] flex-1 border-t-2 transition-colors"
          :class="index < stageIndex ? 'border-solid border-blue-400' : 'border-dashed border-gray-200'"
          aria-hidden="true"
        />
      </template>
    </div>
  </section>
</template>
