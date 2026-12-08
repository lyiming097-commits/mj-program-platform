<script setup>
import { computed } from "vue";

const props = defineProps({
  rows: { type: Array, default: () => [] },
  counts: {
    type: Object,
    default: () => ({ extra: 0, different: 0, missing: 0 }),
  },
  selectedCount: { type: Number, default: 0 },
});
const emit = defineEmits(["select-source", "toggle"]);

const summary = computed(() => {
  const parts = [
    props.counts.extra ? `多出 ${props.counts.extra} 项` : "",
    props.counts.different ? `不同 ${props.counts.different} 项` : "",
    props.counts.missing ? `缺少 ${props.counts.missing} 项` : "",
  ].filter(Boolean);
  return parts.length ? parts.join("，") : "参数内容一致";
});
</script>

<template>
  <section class="parameter-comparison">
    <header class="parameter-title">
      <div>
        <h3>竞品参数</h3>
        <p>按换行和数字前缀拆分后逐项匹配；忽略标点差异，相似度达到 70% 的内容会配对比较。</p>
      </div>
      <strong>{{ selectedCount }} 项纳入结果</strong>
    </header>

    <div class="comparison-toolbar">
      <div class="comparison-legend" aria-label="参数差异颜色说明">
        <span class="is-extra"><i></i>新采集多出</span>
        <span class="is-different"><i></i>内容不同</span>
        <span class="is-missing"><i></i>新采集缺少</span>
      </div>
      <span class="comparison-summary" aria-live="polite">{{ summary }}</span>
    </div>

    <div class="selection-toolbar">
      <span>两侧参数可自由勾选，确认后按所选内容自动重新编号</span>
      <div>
        <button type="button" @click="emit('select-source', 'existing')">全部已有</button>
        <button type="button" @click="emit('select-source', 'incoming')">全部新采集</button>
        <button type="button" @click="emit('select-source', 'none')">清空</button>
      </div>
    </div>

    <div class="comparison-scroll" tabindex="0">
      <table class="comparison-table">
        <caption class="sr-only">已有竞品参数与新采集参数逐项对比</caption>
        <thead>
          <tr>
            <th scope="col"><strong>已有竞品参数</strong><small>当前所选版本</small></th>
            <th scope="col"><strong>新采集参数</strong><small>本次提交内容</small></th>
          </tr>
        </thead>
        <tbody v-if="rows.length">
          <tr
            v-for="row in rows"
            :key="row.key"
            :class="[
              `is-${row.status}`,
              {
                'has-existing-missing': row.existingStatus === 'missing',
                'has-incoming-extra': row.incomingStatus === 'extra',
              },
            ]"
          >
            <td>
              <label
                v-if="row.existingItem"
                class="parameter-item selectable"
                :class="{ selected: row.existingItem.included }"
              >
                <input
                  type="checkbox"
                  :checked="row.existingItem.included"
                  :aria-label="`纳入已有竞品参数第 ${row.existingItem.sourceIndex} 项`"
                  @change="emit('toggle', row, 'existing', $event.target.checked)"
                />
                <span class="item-index">{{ row.existingItem.sourceIndex }}</span>
                <p>
                  <template v-for="(segment, index) in row.existingItem.segments" :key="`${row.key}-existing-${index}`">
                    <mark v-if="segment.changed && row.status === 'different'">{{ segment.text }}</mark>
                    <span v-else>{{ segment.text }}</span>
                  </template>
                </p>
                <em v-if="row.existingStatus === 'missing'">新采集缺少</em>
                <em v-else-if="row.status === 'different'">内容不同</em>
              </label>
              <div v-else class="parameter-item empty"><p>已有竞品中无此项</p></div>
            </td>
            <td>
              <label
                v-if="row.incomingItem"
                class="parameter-item selectable"
                :class="{ selected: row.incomingItem.included }"
              >
                <input
                  type="checkbox"
                  :checked="row.incomingItem.included"
                  :aria-label="`纳入新采集参数第 ${row.incomingItem.sourceIndex} 项`"
                  @change="emit('toggle', row, 'incoming', $event.target.checked)"
                />
                <span class="item-index">{{ row.incomingItem.sourceIndex }}</span>
                <p>
                  <template v-for="(segment, index) in row.incomingItem.segments" :key="`${row.key}-incoming-${index}`">
                    <mark v-if="segment.changed && row.status === 'different'">{{ segment.text }}</mark>
                    <span v-else>{{ segment.text }}</span>
                  </template>
                </p>
                <em v-if="row.incomingStatus === 'extra'">新采集多出</em>
                <em v-else-if="row.status === 'different'">内容不同</em>
              </label>
              <div v-else class="parameter-item empty"><p>本次采集中无此项</p></div>
            </td>
          </tr>
        </tbody>
        <tbody v-else>
          <tr><td colspan="2"><div class="parameter-item empty"><p>暂无可归并的参数内容</p></div></td></tr>
        </tbody>
      </table>
    </div>
  </section>
</template>

<style scoped>
.parameter-comparison{display:grid;gap:10px;border-top:1px solid #dfe6ee;padding-top:16px}.parameter-title{display:flex;align-items:center;justify-content:space-between;gap:16px}.parameter-title h3{margin:0;color:#253b56;font-size:14px}.parameter-title p{margin:4px 0 0;color:#64748b;font-size:11px;line-height:1.5}.parameter-title>strong{flex:0 0 auto;color:#2563eb;font-size:11px}.comparison-toolbar,.selection-toolbar{display:flex;min-height:30px;align-items:center;justify-content:space-between;gap:12px}.comparison-legend{display:flex;align-items:center;flex-wrap:wrap;gap:12px}.comparison-legend>span{display:inline-flex;align-items:center;gap:5px;color:#64748b;font-size:11px}.comparison-legend i{width:9px;height:9px;border:2px solid currentColor;border-radius:3px;background:#fff}.comparison-legend .is-extra{color:#047857}.comparison-legend .is-different{color:#b45309}.comparison-legend .is-missing{color:#be123c}.comparison-summary{flex:0 0 auto;color:#52657a;font-size:11px;font-variant-numeric:tabular-nums}.selection-toolbar>span{color:#52657a;font-size:11px}.selection-toolbar>div{display:flex;align-items:center;gap:6px}.selection-toolbar button{min-height:28px;border:1px solid #cbd8e6;border-radius:6px;background:#fff;padding:0 9px;color:#40556d;font-size:11px;font-weight:700}.selection-toolbar button:hover{border-color:#93c5fd;background:#eff6ff;color:#1d4ed8}.selection-toolbar button:focus-visible,.comparison-scroll:focus-visible{outline:2px solid #93c5fd;outline-offset:1px}.comparison-scroll{max-height:min(520px,55vh);overflow:auto;border:1px solid #dbe4ee;border-radius:7px;background:#f8fafc;overscroll-behavior:contain}.comparison-table{width:100%;min-width:680px;border-spacing:0;table-layout:fixed}.comparison-table th{position:sticky;z-index:1;top:0;padding:9px 12px;border-bottom:1px solid #dbe4ee;background:#f4f7fa;text-align:left}.comparison-table th+th,.comparison-table td+td{border-left:1px solid #e2e8f0}.comparison-table th strong,.comparison-table th small{display:block}.comparison-table th strong{color:#334155;font-size:12px}.comparison-table th small{margin-top:2px;color:#7b8b9d;font-size:10px;font-weight:500}.comparison-table td{vertical-align:top;border-bottom:1px solid #e7edf4;background:#fff;padding:5px}.comparison-table tbody tr:last-child td{border-bottom:0}.parameter-item{position:relative;display:grid;min-height:48px;grid-template-columns:16px 21px minmax(0,1fr);align-content:start;align-items:start;gap:7px;box-sizing:border-box;border:1px solid transparent;border-radius:6px;background:#fff;padding:8px 9px}.parameter-item.selectable{cursor:pointer;transition:border-color .15s ease,box-shadow .15s ease}.parameter-item.selectable:hover{box-shadow:inset 3px 0 0 #93c5fd}.parameter-item.selectable.selected{box-shadow:inset 3px 0 0 #2563eb}.parameter-item>input{width:15px;height:15px;margin:3px 0 0;accent-color:#2563eb;cursor:pointer}.item-index{display:inline-flex;width:20px;height:20px;align-items:center;justify-content:center;border-radius:50%;background:#edf2f7;color:#52657a;font-size:10px;font-weight:800;font-variant-numeric:tabular-nums}.parameter-item>p{min-width:0;margin:0;padding-right:82px;color:#243b53;font-size:12px;line-height:1.55;overflow-wrap:anywhere;white-space:pre-wrap}.parameter-item>p mark{border:1px solid #f59e0b;border-radius:2px;background:#fde68a;padding:0 1px;color:#854d0e}.parameter-item>em{position:absolute;top:7px;right:8px;border-radius:4px;padding:2px 5px;font-size:10px;font-style:normal;font-weight:700}.parameter-item.empty{display:flex;align-items:center;background:#f8fafc}.parameter-item.empty>p{padding-right:0;color:#94a3b8}.comparison-table tr.has-incoming-extra td:last-child .parameter-item{border-color:#86d8b7;background:#f0fdf7}.comparison-table tr.has-incoming-extra td:last-child .parameter-item>em{background:#dff7eb;color:#047857}.comparison-table tr.is-different .parameter-item{border-color:#f2c879;background:#fffbeb}.comparison-table tr.is-different .parameter-item>em{background:#fef0c7;color:#9a5700}.comparison-table tr.has-existing-missing td:first-child .parameter-item{border-color:#f3a8b4;background:#fff1f2}.comparison-table tr.has-existing-missing td:first-child .parameter-item>em{background:#ffe4e6;color:#be123c}
@media(max-width:767px){.parameter-comparison{gap:9px;border:1px solid #dfe6ee;border-radius:6px;padding:11px}.parameter-title{align-items:flex-start;flex-direction:column;gap:7px}.parameter-title h3{font-size:13px}.parameter-title p{font-size:9px}.parameter-title>strong{align-self:flex-end;font-size:9px}.comparison-toolbar,.selection-toolbar{align-items:flex-start;flex-direction:column;gap:7px}.comparison-legend{gap:8px}.comparison-legend>span,.comparison-summary,.selection-toolbar>span{font-size:9px}.comparison-summary{align-self:flex-end}.selection-toolbar>div{width:100%}.selection-toolbar button{min-height:36px;flex:1;padding:0 5px;font-size:10px}.comparison-table{min-width:600px}.parameter-item>p{font-size:11px}.comparison-scroll{max-height:430px}}
</style>
