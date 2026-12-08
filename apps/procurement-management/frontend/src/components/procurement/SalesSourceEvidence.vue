<script setup>
import { computed } from 'vue';
const props = defineProps({ recognition: Object, supplements: Array, lines: Array, originalUrl: String });
const records = computed(() => [
  ...(props.supplements || []).map(row => ({...row, owner:'单据附页'})),
  ...(props.lines || []).flatMap((line,index) => (line.supplements || []).map(row => ({...row, owner:`产品 ${index+1} · ${line.itemName || line.name || ''}`}))),
]);
const types = {parameters:'参数资料',drawing:'图纸',continuation:'续页内容',header:'原单信息'};
function sourceUrl(page) { return `${props.originalUrl}#page=${page}`; }
</script>
<template>
  <section v-if="recognition" class="pm-info-section pm-sales-source-evidence" aria-label="识别核对与附页资料">
    <p role="status">已读取 {{ recognition.pageCount }} 页，识别 {{ recognition.parsedRows }} 条产品明细<span v-if="recognition.issues?.length">，{{ recognition.issues.length }} 项需核对</span>。</p>
    <details v-if="recognition.issues?.length"><summary>查看需核对内容</summary><ul><li v-for="(item,index) in recognition.issues" :key="index">{{ item.message }} <a v-if="originalUrl" :href="sourceUrl(item.page)" target="_blank" rel="noopener">查看第 {{ item.page }} 页</a></li></ul></details>
    <details v-if="lines?.some(line => line.sourcePages?.length)"><summary>查看产品来源页码</summary><ul><li v-for="(line,index) in lines" :key="index">产品 {{ index+1 }} · {{ line.itemName || line.name || '待补充名称' }}：<template v-for="page in line.sourcePages || []" :key="page"><a v-if="originalUrl" :href="sourceUrl(page)" target="_blank" rel="noopener">第 {{ page }} 页</a><span v-else>第 {{ page }} 页</span>{{ ' ' }}</template></li></ul></details>
    <details v-for="(row,index) in records" :key="index"><summary>{{ row.owner }} · 第 {{ row.page }} 页 · {{ types[row.kind] || '附页资料' }}</summary><a v-if="originalUrl" :href="sourceUrl(row.page)" target="_blank" rel="noopener">打开原件第 {{ row.page }} 页</a><pre v-if="row.text">{{ row.text }}</pre><p v-else class="pm-muted">图纸内容请查看原件对应页。</p></details>
    <p v-if="!records.length" class="pm-muted">无独立附页资料。识别结果请对照原件核对。</p>
  </section>
</template>
<style scoped>
.pm-sales-source-evidence { min-width: 0; }
.pm-sales-source-evidence details { margin-block: calc(var(--mj-space) * 2 / 3); }
.pm-sales-source-evidence summary { cursor: pointer; overflow-wrap: anywhere; }
.pm-sales-source-evidence pre { font: inherit; white-space: pre-wrap; overflow-wrap: anywhere; }
.pm-sales-source-evidence a { color: var(--mj-primary); }
</style>
