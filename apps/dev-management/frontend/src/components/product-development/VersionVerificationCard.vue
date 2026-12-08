<script setup>
import { computed } from "vue";
import { VERSION_VERIFICATION_LABELS, verificationTime } from "./version-verification";

const props = defineProps({
  version: { type: Object, required: true },
  readOnly: { type: Boolean, default: false },
  busy: { type: Boolean, default: false },
  error: { type: String, default: "" },
});
const emit = defineEmits(["change"]);
const rows = computed(() => Object.entries(VERSION_VERIFICATION_LABELS).map(([kind, label]) => ({
  kind, label, ...(props.version.verifications || []).find((row) => row.kind === kind),
})));

function change(event, row) {
  const verified = event.target.checked;
  // The saved state remains visible until the server succeeds or revocation is confirmed.
  event.target.checked = row.verified === true;
  if (!props.busy && !props.readOnly) emit("change", { version: props.version, kind: row.kind, verified });
}
</script>

<template>
  <section class="pd-version-detail-card pd-version-verification" aria-label="版本核验" :aria-busy="busy">
    <div class="pd-version-detail-card-head"><h4>版本核验</h4><span v-if="busy" role="status">正在保存核验…</span></div>
    <ul class="pd-version-verification-list">
      <li v-for="row in rows" :key="row.kind">
        <label>
          <input type="checkbox" :checked="row.verified === true" :disabled="readOnly || busy"
            :aria-label="row.label" :data-ai-action="`version.detail.verification.${row.kind}`"
            @change="change($event, row)" />
          <span>{{ row.label }}</span>
        </label>
        <span v-if="!row.verified" class="pd-version-verification-status">未核验</span>
        <span v-else class="pd-version-verification-status verified">
          <span>{{ row.userName || row.userId || "核验人未记录" }}</span>
          <time :datetime="row.verifiedAt">{{ verificationTime(row.verifiedAt) }}（北京时间）</time>
        </span>
      </li>
    </ul>
    <p class="pd-version-verification-hint">修改版本内容、关联需求或附件后，核验会自动重置</p>
    <p v-if="error" class="pd-version-verification-error" role="alert">{{ error }}</p>
  </section>
</template>

<style scoped>
.pd-version-detail-card.pd-version-verification { display: none; }
.pd-version-detail-card-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 8px; }
.pd-version-detail-card-head h4 { margin: 0; color: #334155; font-size: 13px; font-weight: 800; }
.pd-version-detail-card-head > span { color: #718096; font-size: 11px; }
.pd-version-verification-list { display: grid; list-style: none; margin: 0; padding: 0; }
.pd-version-verification-list li { display: flex; min-width: 0; align-items: center; justify-content: space-between; gap: 12px; padding: 10px 0; border-bottom: 1px solid #edf1f5; }
.pd-version-verification-list li:last-child { border-bottom: 0; }
.pd-version-verification-list label { display: inline-flex; flex: 0 0 auto; align-items: center; gap: 8px; color: #334155; font-size: 12px; cursor: pointer; }
.pd-version-verification-list input { width: 16px; height: 16px; margin: 0; accent-color: #246bdb; }
.pd-version-verification-list input:focus-visible { outline: 2px solid #2563eb; outline-offset: 3px; }
.pd-version-verification-status { display: flex; min-width: 0; flex-wrap: wrap; justify-content: flex-end; gap: 4px 8px; color: #718096; font-size: 12px; overflow-wrap: anywhere; }
.pd-version-verification-status.verified { color: #15803d; }
.pd-version-verification-hint { margin: 8px 0 0; color: #718096; font-size: 12px; line-height: 1.6; }
.pd-version-verification-error { margin: 6px 0 0; color: #b91c1c; font-size: 12px; }
.pd-version-detail-card.pd-version-verification { display: block; }
</style>
