<script setup>

import { computed, useId } from "vue";


import ProcurementFilterControl from "./ProcurementFilterControl.vue";
import { enabledLedgers, validLedgerScope } from "../../domain/ledger-context.js";

const props = defineProps({
  state: { type: Object, required: true },
  page: { type: String, default: "" },
  loading: { type: Boolean, default: false },
  loadError: { type: String, default: "" },
  saving: { type: Boolean, default: false },
  busy: { type: Boolean, default: false },
  switching: { type: Boolean, default: false },
  error: { type: String, default: "" },
  sharedScopeHint: { type: String, default: "" },
});

const emit = defineEmits(["select"]);
const inputId = `procurement-ledger-scope-${useId()}`;
const statusId = `procurement-ledger-status-${useId()}`;

const sharedWorkspace = computed(() => ['supplierRelations','workshopScheduling'].includes(props.page));
const permissionPage = computed(() => props.page === "permissions");
const accounts = computed(() => enabledLedgers(props.state?.server?.ledgers).map(ledger => ({
  value: String(ledger.id), label: ledger.name || ledger.id,
})));
const options = computed(() => accounts.value.length ? [
  { value: "all", label: "全部账套", description: props.sharedScopeHint || (("汇总查看，按单据所属公司账套办理")) },
  ...accounts.value,
] : []);
const account = computed(() => !props.loadError && validLedgerScope(props.state?.server?.ledgers, props.state?.context?.account)
  ? String(props.state.context.account) : "");
const placeholder = computed(() => props.loading ? "正在加载账套…"
  : props.loadError ? "账套加载失败" : accounts.value.length ? "选择账套" : "暂无账套");
const disabled = computed(() => Boolean(permissionPage.value || props.loading || props.loadError || !accounts.value.length || props.saving || props.busy || props.switching));
const disabledReason = computed(() => {
  if (permissionPage.value) return "权限分配属于整个 App，不按账套切换";
  if (props.switching || props.saving) return "正在保存默认账套，请稍候";
  if (props.busy) return "当前页面正在办理业务，请稍候";
  if (props.loading) return "正在加载采购数据，请稍候";
  if (props.loadError) return "账套加载失败，请稍后重试。";
  if (!accounts.value.length) return "请由应用管理员在设置 → 账套维护中新增账套";
  return "";
});

function selectAccount(value) {
  if (disabled.value || !validLedgerScope(props.state?.server?.ledgers, value) || value === account.value) return;
  emit("select", String(value));
}
</script>

<template>
  <div class="procurement-ledger-switcher" role="group" aria-label="账套范围">
    <p v-if="page === 'workshopScheduling'" class="procurement-ledger-hint">生产排程统一工作区</p>
    <p v-else-if="page === 'supplierRelations'" class="procurement-ledger-hint">全部账套共用</p>
    <label v-else :for="inputId">当前账套</label>
    <ProcurementFilterControl v-if="!sharedWorkspace" :disabled-reason="disabledReason" type="select" v-validation-field="{ key: 'account', value: account }"
      :input-id="inputId"
      class="procurement-ledger-select"
      :model-value="account"
      :options="options"
      aria-label="账套范围"
      :placeholder="placeholder"
      :title="disabledReason || '账套范围'"
      :disabled="disabled"
      :aria-describedby="disabledReason ? statusId : undefined"
      :clearable="false"
      :searchable="false"
      size="filter"
      :menu-z-index="180"
      @update:model-value="selectAccount"
    />
    <p v-if="permissionPage" class="procurement-ledger-hint">权限分配属于整个 App，不按账套切换。</p>
    <p v-else-if="sharedScopeHint && !sharedWorkspace" class="procurement-ledger-hint">{{ sharedScopeHint }}</p>
    <p v-else-if="account === 'all' && !sharedWorkspace" class="procurement-ledger-hint">{{ ('已有单据按所属账套办理，新建单据请选择公司账套。') }}</p>
    <p v-if="disabledReason && !sharedWorkspace" :id="statusId" class="procurement-ledger-status" role="status">{{ disabledReason }}</p>
    <p v-if="error && !sharedWorkspace" class="procurement-ledger-error" role="alert">{{ error }}</p>
    <p v-if="loadError && !sharedWorkspace" class="procurement-ledger-error" role="alert">{{ loadError }}</p>
  </div>
</template>
