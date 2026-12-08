<script setup>
import { computed, ref, watch } from 'vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
const props=defineProps({line:Object,editor:Object});
const quantityConfirmed=ref(false),obsoleteConfirmed=ref(false);
const item=computed(()=>props.line.matchCandidate);
const original=computed(()=>props.editor.originalValues(props.line));
const unitDiff=computed(()=>Boolean(original.value.unit&&original.value.unit.trim()!==item.value?.unit));
watch([item,()=>props.line.quantity],()=>{quantityConfirmed.value=false;obsoleteConfirmed.value=false;});
const ready=computed(()=>Number(props.line.quantity)>0&&(!unitDiff.value||quantityConfirmed.value)&&(!item.value?.product.obsolete||obsoleteConfirmed.value));
</script>
<template>
  <section v-if="item" class="pm-sales-field-card" aria-label="确认产品档案匹配">
    <h4>请核对产品档案</h4>
    <p class="pm-muted">{{ item.model || '未填型号' }} · {{ item.brand || '未填品牌' }} · {{ item.product.categoryPath.map(c=>c.name).join(' / ') }} · {{ item.product.lifecycle || item.product.status }}</p>
    <table class="pm-table"><thead><tr><th>信息</th><th>原单值</th><th>档案标准值</th></tr></thead><tbody>
      <tr><th>编码</th><td>{{ original.itemCode || '未填写' }}</td><td>{{ item.code || '无编码' }}</td></tr>
      <tr><th>名称</th><td>{{ original.itemName || '未填写' }}</td><td>{{ item.name }}</td></tr>
      <tr><th>单位</th><td>{{ original.unit || '未填写' }}</td><td>{{ item.unit }}</td></tr>
    </tbody></table>
    <label v-if="unitDiff" class="pm-checkbox-label"><input type="checkbox" v-model="quantityConfirmed" /><span>已核对数量 {{ line.quantity || '（请先填写数量）' }} {{ item.unit }}，无需自动换算</span></label>
    <label v-if="item.product.obsolete" class="pm-checkbox-label"><input type="checkbox" v-model="obsoleteConfirmed" /><span>已知此产品已淘汰，确认继续使用</span></label>
    <ProcurementDisabledHint :disabled="!ready || editor.blocked" :reason="editor.blocked ? '正在处理请求，请稍候。' : '请填写有效数量并完成产品及单位差异确认。'"><button type="button" class="pm-button pm-primary" :disabled="!ready || editor.blocked" @click="editor.confirmItem(line,{quantityConfirmed,obsoleteConfirmed})">确认采用档案值</button></ProcurementDisabledHint>
  </section>
</template>
