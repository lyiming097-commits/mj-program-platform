<script setup>
import { computed } from "vue";
import { ArrowRight, Box, CircleMinus, CirclePlus, PencilLine } from "lucide-vue-next";

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  loading: { type: Boolean, default: false },
  diffData: { type: Object, default: () => ({ changes: [] }) },
  title: { type: String, default: "版本变更对比" },
  productBusiness: { type: Boolean, default: false },
});
const emit = defineEmits(["update:modelValue"]);

const visible = computed({
  get: () => props.modelValue,
  set: value => emit("update:modelValue", value),
});
const changes = computed(() => props.diffData?.changes || []);
const summary = computed(() => changes.value.reduce((result, change) => {
  const key = change.change_type || "modified";
  result[key] = (result[key] || 0) + 1;
  return result;
}, { added: 0, modified: 0, removed: 0 }));

const internalKeys = new Set([
  "id", "solution_id", "product_id", "lineage_key", "created_at", "updated_at",
  "snapshot_json", "subtotal", "sort_order", "media", "image_url", "sku",
]);
const fieldLabels = {
  product_name: "商品", classroom_type: "所属教室", quantity: "数量", unit_price: "单价",
  cost_price: "成本价", discount: "折扣", remark: "备注", brand: "品牌", model: "型号",
  name: "名称", unit: "单位", count: "教室数量",
};

function statusMeta(type) {
  return {
    added: { label: "新增", icon: CirclePlus },
    removed: { label: "删除", icon: CircleMinus },
    modified: { label: "修改", icon: PencilLine },
  }[type] || { label: "修改", icon: PencilLine };
}

function isEmpty(value) {
  return value == null || value === "" || (Array.isArray(value) && !value.length)
    || (typeof value === "object" && !Array.isArray(value) && !Object.keys(value).length);
}

function isStructured(value) {
  return value && typeof value === "object";
}

function isProductChange(change, value) {
  return change.section === "商品" && isStructured(value)
    && ("product_name" in value || "snapshot_json" in value || "classroom_type" in value);
}

function productFields(value) {
  if (!isStructured(value)) return [];
  const snapshot = isStructured(value.snapshot_json) ? value.snapshot_json : {};
  const merged = { ...snapshot, ...value };
  const keys = props.productBusiness
    ? ["brand", "model", "quantity", "unit_price", "discount", "remark"]
    : ["brand", "model", "classroom_type", "quantity", "unit_price", "discount", "remark"];
  return keys
    .filter(key => !isEmpty(merged[key]))
    .map(key => ({ key, label: fieldLabels[key], value: formatValue(merged[key], key) }));
}

function productName(value, fallback) {
  const snapshot = isStructured(value?.snapshot_json) ? value.snapshot_json : {};
  return value?.product_name || snapshot.name || value?.name || fallback || "未命名商品";
}

function objectFields(value) {
  if (!isStructured(value)) return [];
  return Object.entries(value)
    .filter(([key, item]) => !internalKeys.has(key) && !isEmpty(item)
      && !(props.productBusiness && ["classroom_type", "classroom_configs", "count"].includes(key)))
    .map(([key, item]) => ({ key, label: fieldLabels[key] || key, value: formatValue(item, key) }));
}

function formatValue(value, field = "") {
  if (isEmpty(value)) return "无";
  if (["unit_price", "cost_price", "subtotal"].includes(field)) {
    return `¥${Number(value || 0).toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }
  if (["sales_margin_rate", "dealer_margin_rate", "budget_discount_rate", "discount"].includes(field)) {
    const number = Number(value);
    if (Number.isFinite(number)) return `${Number((number * 100).toFixed(2))}%`;
  }
  if (typeof value === "boolean") return value ? "是" : "否";
  if (typeof value === "number") return value.toLocaleString("zh-CN");
  if (Array.isArray(value)) return value.length ? `${value.length} 项` : "无";
  if (isStructured(value)) return objectFields(value).map(item => `${item.label}：${item.value}`).join("；") || "已设置";
  return String(value);
}

function versionLabel(version, fallback) {
  return version?.version_no != null ? `V${version.version_no}` : fallback;
}
</script>

<template>
  <el-dialog v-model="visible" :title="title" width="min(960px, 94vw)" class="solution-diff-dialog" append-to-body destroy-on-close>
    <div v-loading="loading" class="diff-shell">
      <header class="diff-summary">
        <div class="version-route">
          <strong>{{ versionLabel(diffData?.base, "初始状态") }}</strong>
          <ArrowRight :size="16" />
          <strong class="target-version">{{ versionLabel(diffData?.version, "提交版本") }}</strong>
        </div>
        <div class="summary-counts" aria-label="变更统计">
          <span v-if="summary.added" class="is-added">新增 {{ summary.added }}</span>
          <span v-if="summary.modified" class="is-modified">修改 {{ summary.modified }}</span>
          <span v-if="summary.removed" class="is-removed">删除 {{ summary.removed }}</span>
        </div>
      </header>

      <div v-if="!changes.length && !loading" class="diff-empty">
        <Box :size="30" />
        <strong>两个版本内容一致</strong>
        <span>没有需要审核的字段变化</span>
      </div>

      <div v-else class="diff-list">
        <article v-for="change in changes" :key="change.field" class="diff-card" :class="`is-${change.change_type}`">
          <header class="change-head">
            <div>
              <span class="section-name">{{ change.section }}</span>
              <strong>{{ change.label }}</strong>
            </div>
            <span class="change-status" :class="`is-${change.change_type}`">
              <component :is="statusMeta(change.change_type).icon" :size="14" />
              {{ statusMeta(change.change_type).label }}
            </span>
          </header>

          <div class="compare-grid">
            <section class="value-panel before" :class="{ empty: isEmpty(change.before) }">
              <span class="value-label">原版本</span>
              <div v-if="isEmpty(change.before)" class="empty-value">无此内容</div>
              <template v-else-if="isProductChange(change, change.before)">
                <strong class="product-name">{{ productName(change.before, change.label) }}</strong>
                <dl class="field-grid">
                  <div v-for="item in productFields(change.before)" :key="item.key"><dt>{{ item.label }}</dt><dd>{{ item.value }}</dd></div>
                </dl>
              </template>
              <dl v-else-if="isStructured(change.before)" class="field-grid">
                <div v-for="item in objectFields(change.before)" :key="item.key"><dt>{{ item.label }}</dt><dd>{{ item.value }}</dd></div>
              </dl>
              <strong v-else class="plain-value">{{ formatValue(change.before, change.field.split('.').at(-1)) }}</strong>
            </section>

            <div class="compare-arrow"><ArrowRight :size="17" /></div>

            <section class="value-panel after" :class="{ empty: isEmpty(change.after) }">
              <span class="value-label">提交版本</span>
              <div v-if="isEmpty(change.after)" class="empty-value">已删除</div>
              <template v-else-if="isProductChange(change, change.after)">
                <strong class="product-name">{{ productName(change.after, change.label) }}</strong>
                <dl class="field-grid">
                  <div v-for="item in productFields(change.after)" :key="item.key"><dt>{{ item.label }}</dt><dd>{{ item.value }}</dd></div>
                </dl>
              </template>
              <dl v-else-if="isStructured(change.after)" class="field-grid">
                <div v-for="item in objectFields(change.after)" :key="item.key"><dt>{{ item.label }}</dt><dd>{{ item.value }}</dd></div>
              </dl>
              <strong v-else class="plain-value">{{ formatValue(change.after, change.field.split('.').at(-1)) }}</strong>
            </section>
          </div>
        </article>
      </div>
    </div>
  </el-dialog>
</template>

<style scoped>
.diff-shell { min-height: 220px; }
.diff-summary { min-height: 58px; display: flex; align-items: center; justify-content: space-between; gap: 18px; margin-bottom: 12px; padding: 10px 14px; border: 1px solid #dbe5ef; border-radius: 7px; background: #f8fafc; }
.version-route, .summary-counts, .change-status { display: flex; align-items: center; }
.version-route { gap: 10px; color: #64748b; }
.version-route strong { color: #475569; font-size: 13px; }
.version-route .target-version { color: #155eef; }
.summary-counts { flex-wrap: wrap; justify-content: flex-end; gap: 6px; }
.summary-counts span { padding: 4px 8px; border-radius: 5px; font-size: 11px; font-weight: 700; }
.summary-counts .is-added { color: #047857; background: #ecfdf5; }
.summary-counts .is-modified { color: #b45309; background: #fff7ed; }
.summary-counts .is-removed { color: #be123c; background: #fff1f2; }
.diff-list { max-height: 66vh; overflow-y: auto; padding-right: 4px; }
.diff-card { margin-bottom: 10px; overflow: hidden; border: 1px solid #dbe5ef; border-left: 3px solid #f59e0b; border-radius: 7px; background: #fff; }
.diff-card.is-added { border-left-color: #10b981; }
.diff-card.is-removed { border-left-color: #ef4444; }
.change-head { min-height: 46px; display: flex; align-items: center; justify-content: space-between; gap: 14px; padding: 8px 12px; border-bottom: 1px solid #e8eef5; background: #fbfdff; }
.change-head > div { display: flex; min-width: 0; align-items: center; gap: 9px; }
.change-head strong { overflow: hidden; color: #1e293b; font-size: 13px; text-overflow: ellipsis; white-space: nowrap; }
.section-name { flex: 0 0 auto; padding: 3px 6px; border-radius: 4px; color: #64748b; background: #eaf0f6; font-size: 10px; font-weight: 700; }
.change-status { flex: 0 0 auto; gap: 4px; color: #b45309; font-size: 11px; font-weight: 700; }
.change-status.is-added { color: #047857; }
.change-status.is-removed { color: #be123c; }
.compare-grid { display: grid; grid-template-columns: minmax(0, 1fr) 34px minmax(0, 1fr); align-items: stretch; }
.value-panel { min-width: 0; padding: 11px 12px 13px; }
.value-panel.after { background: #f8fbff; }
.value-label { display: block; margin-bottom: 8px; color: #94a3b8; font-size: 10px; font-weight: 700; }
.product-name, .plain-value { display: block; color: #243044; font-size: 13px; line-height: 1.6; overflow-wrap: anywhere; }
.plain-value { font-variant-numeric: tabular-nums; }
.field-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px 14px; margin: 8px 0 0; }
.field-grid div { min-width: 0; }
.field-grid dt { margin-bottom: 2px; color: #94a3b8; font-size: 10px; }
.field-grid dd { margin: 0; color: #334155; font-size: 12px; line-height: 1.45; overflow-wrap: anywhere; }
.compare-arrow { display: grid; place-items: center; color: #94a3b8; background: #f1f5f9; }
.empty-value { color: #94a3b8; font-size: 12px; }
.diff-empty { min-height: 260px; display: flex; align-items: center; justify-content: center; flex-direction: column; gap: 7px; color: #94a3b8; }
.diff-empty strong { color: #475569; font-size: 14px; }
.diff-empty span { font-size: 11px; }
@media (max-width: 700px) {
  .diff-summary { align-items: flex-start; flex-direction: column; }
  .summary-counts { justify-content: flex-start; }
  .compare-grid { grid-template-columns: 1fr; }
  .compare-arrow { min-height: 28px; transform: rotate(90deg); }
  .field-grid { grid-template-columns: 1fr; }
}
</style>
