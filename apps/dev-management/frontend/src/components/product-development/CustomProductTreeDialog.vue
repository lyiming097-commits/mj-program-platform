<script setup>
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from "vue";
import { Code2, Cpu } from "@lucide/vue";

import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import {
  CUSTOM_PRODUCT_TREE_TYPE_HARDWARE,
  CUSTOM_PRODUCT_TREE_TYPE_OPTIONS,
  CUSTOM_PRODUCT_TREE_TYPE_SOFTWARE,
  customProductTreeTypeLabel,
} from "@/data/custom-product-tree-type";
import { dialogDraftSnapshot } from "@/data/dialog-draft-state";
import CustomProductFormDialog from "./CustomProductFormDialog.vue";

const props = defineProps({
  open: { type: Boolean, default: false },
  tree: { type: Object, default: null },
  saving: { type: Boolean, default: false },
  error: { type: String, default: "" },
  allowProductTypeEdit: { type: Boolean, default: false },
});
const emit = defineEmits(["close", "submit"]);

const nameInput = ref(null);
const form = reactive({ name: "", description: "", productType: "", sortOrder: 0 });
const initialSnapshot = ref("");
const exitConfirmOpen = ref(false);
const typeChangeConfirmOpen = ref(false);
const nameTouched = ref(false);
const productTypeTouched = ref(false);
let returnFocusTarget = null;
let pendingLeaveAction = null;
const formDirty = computed(() => props.open
  && dialogDraftSnapshot(form) !== initialSnapshot.value);
const formValid = computed(() => Boolean(
  form.name.trim()
  && (!props.allowProductTypeEdit || CUSTOM_PRODUCT_TREE_TYPE_OPTIONS.some(
    (option) => option.value === form.productType,
  )),
));
const nameError = computed(() => (
  nameTouched.value && !form.name.trim() ? "请填写产品目录树名称" : ""
));
const productTypeError = computed(() => (
  props.allowProductTypeEdit && productTypeTouched.value && !form.productType
    ? "请选择产品目录树适用类型"
    : ""
));
const productTypeChanged = computed(() => Boolean(
  props.allowProductTypeEdit
  && props.tree
  && form.productType !== props.tree.productType,
));
const originalProductTypeLabel = computed(() => customProductTreeTypeLabel(props.tree?.productType));
const nextProductTypeLabel = computed(() => customProductTreeTypeLabel(form.productType));
const typeChangeMessage = computed(() => (
  `将“${props.tree?.name || "当前产品目录树"}”从${originalProductTypeLabel.value}切换为${nextProductTypeLabel.value}后，`
  + `它将不再出现在${originalProductTypeLabel.value}需求的新建选择中。已有${originalProductTypeLabel.value}需求关联仍作为历史记录保留，但不能在该目录树内重新选择节点。`
));
const dialogContext = computed(() => {
  if (!props.tree) return "";
  return [props.tree.treeNo, props.tree.name].filter(Boolean).join(" · ");
});

function resetForm() {
  Object.assign(form, {
    name: props.tree?.name || "",
    description: props.tree?.description || "",
    productType: props.tree?.productType || "",
    sortOrder: Number(props.tree?.sortOrder || 0),
  });
}

function requestClose() {
  if (props.saving || exitConfirmOpen.value || typeChangeConfirmOpen.value) return;
  if (formDirty.value) exitConfirmOpen.value = true;
  else finishClose();
}

function requestLeave(action) {
  if (!props.open || props.saving || exitConfirmOpen.value || typeChangeConfirmOpen.value) return false;
  pendingLeaveAction = action;
  requestClose();
  return true;
}

function finishClose() {
  exitConfirmOpen.value = false;
  typeChangeConfirmOpen.value = false;
  emit("close");
}

function submitValues() {
  const values = {
    name: form.name,
    description: form.description,
    sortOrder: Number(form.sortOrder || 0),
  };
  if (props.allowProductTypeEdit) values.productType = form.productType;
  emit("submit", values);
}

function submit() {
  nameTouched.value = true;
  productTypeTouched.value = true;
  if (props.saving || !formValid.value) return;
  if (productTypeChanged.value) {
    typeChangeConfirmOpen.value = true;
    return;
  }
  submitValues();
}

function submitFromExit() {
  exitConfirmOpen.value = false;
  submit();
}

function continueEditing() {
  exitConfirmOpen.value = false;
  pendingLeaveAction = null;
}

function cancelProductTypeChange() {
  if (props.saving) return;
  typeChangeConfirmOpen.value = false;
  pendingLeaveAction = null;
}

function confirmProductTypeChange() {
  if (props.saving) return;
  submitValues();
}

watch(() => props.open, (open) => {
  if (open) {
    returnFocusTarget = document.activeElement instanceof HTMLElement
      ? document.activeElement
      : null;
    resetForm();
    nameTouched.value = false;
    productTypeTouched.value = false;
    initialSnapshot.value = dialogDraftSnapshot(form);
    return;
  }
  const focusTarget = returnFocusTarget;
  const leaveAction = pendingLeaveAction;
  returnFocusTarget = null;
  pendingLeaveAction = null;
  initialSnapshot.value = "";
  exitConfirmOpen.value = false;
  typeChangeConfirmOpen.value = false;
  nameTouched.value = false;
  productTypeTouched.value = false;
  void nextTick(() => {
    if (typeof leaveAction !== "function" && focusTarget?.isConnected) focusTarget.focus();
    if (typeof leaveAction === "function") leaveAction();
  });
});

watch(() => props.tree, () => {
  if (props.open) {
    resetForm();
    nameTouched.value = false;
    productTypeTouched.value = false;
    typeChangeConfirmOpen.value = false;
    initialSnapshot.value = dialogDraftSnapshot(form);
  }
});

onBeforeUnmount(() => {
  returnFocusTarget = null;
  pendingLeaveAction = null;
});

defineExpose({
  hasPendingChanges: () => formDirty.value,
  requestLeave,
});
</script>

<template>
  <CustomProductFormDialog
    :open="open"
    :title="tree ? '编辑产品目录树' : '新建产品目录树'"
    context-label="目录树"
    :context="dialogContext"
    :status="tree ? (tree.active ? '启用' : '已停用') : ''"
    :status-tone="tree?.active === false ? 'inactive' : 'default'"
    :saving="saving"
    :suspended="exitConfirmOpen || typeChangeConfirmOpen"
    :error="error"
    :submit-label="tree ? '保存' : '创建'"
    :busy-label="tree ? '保存中' : '创建中'"
    :submit-disabled="!formValid"
    :action="tree ? 'save' : 'create'"
    :action-id="tree ? 'custom-product-tree.update' : 'custom-product-tree.create'"
    initial-focus-selector="[name='customProductTreeName']"
    @close="requestClose"
    @submit="submit"
  >
    <section class="custom-product-form-section" data-custom-product-tree-dialog>
      <header class="custom-product-form-section-head"><h3>基本信息</h3></header>
      <div class="custom-product-form-grid">
        <fieldset
          v-if="allowProductTypeEdit"
          class="custom-product-tree-type-fieldset custom-product-form-field--wide"
          :aria-invalid="Boolean(productTypeError)"
          :aria-describedby="productTypeError ? 'custom-product-tree-type-error' : 'custom-product-tree-type-help'"
        >
          <legend>适用类型 <em>*</em></legend>
          <div class="custom-product-tree-type-options">
            <label :class="{ 'is-selected': form.productType === CUSTOM_PRODUCT_TREE_TYPE_HARDWARE }">
              <input
                v-model="form.productType"
                type="radio"
                name="customProductTreeProductType"
                :value="CUSTOM_PRODUCT_TREE_TYPE_HARDWARE"
                required
                @change="productTypeTouched = true"
              />
              <Cpu :size="16" aria-hidden="true" />
              <span>硬件</span>
            </label>
            <label :class="{ 'is-selected': form.productType === CUSTOM_PRODUCT_TREE_TYPE_SOFTWARE }">
              <input
                v-model="form.productType"
                type="radio"
                name="customProductTreeProductType"
                :value="CUSTOM_PRODUCT_TREE_TYPE_SOFTWARE"
                required
                @change="productTypeTouched = true"
              />
              <Code2 :size="16" aria-hidden="true" />
              <span>软件</span>
            </label>
          </div>
          <small id="custom-product-tree-type-help">决定该目录树可用于硬件需求还是软件需求。</small>
          <small v-if="productTypeError" id="custom-product-tree-type-error" class="custom-product-form-field-error">{{ productTypeError }}</small>
        </fieldset>
        <label class="custom-product-form-field custom-product-form-field--wide">
          <span>名称 <em>*</em></span>
          <input
            ref="nameInput"
            v-model="form.name"
            name="customProductTreeName"
            maxlength="255"
            required
            autocomplete="off"
            :aria-invalid="Boolean(nameError)"
            :aria-describedby="nameError ? 'custom-product-tree-name-error' : undefined"
            @blur="nameTouched = true"
          />
          <small v-if="nameError" id="custom-product-tree-name-error" class="custom-product-form-field-error">{{ nameError }}</small>
        </label>
        <label class="custom-product-form-field custom-product-form-field--wide">
          <span>说明</span>
          <textarea v-model="form.description" name="customProductTreeDescription" rows="4" />
        </label>
        <label class="custom-product-form-field">
          <span>排序值</span>
          <input v-model.number="form.sortOrder" name="customProductTreeSortOrder" type="number" />
        </label>
      </div>
    </section>
  </CustomProductFormDialog>

  <UnsavedChangesDialog
    :open="exitConfirmOpen"
    :title="tree ? '保存产品目录树修改？' : '创建产品目录树？'"
    :message="tree ? '当前表单有未保存的修改。保存后关闭，或不保存并关闭。' : '表单中有未提交的内容。可以创建、放弃草稿或继续填写。'"
    :cancel-text="tree ? '继续编辑' : '继续填写'"
    :discard-text="tree ? '不保存' : '放弃创建'"
    :confirm-text="tree ? '保存' : '创建'"
    confirm-tone="primary"
    :confirm-disabled="!formValid"
    :busy="saving"
    :z-index="2300"
    @cancel="continueEditing"
    @discard="finishClose"
    @confirm="submitFromExit"
  />

  <UnsavedChangesDialog
    :open="typeChangeConfirmOpen"
    title="切换产品目录树适用类型？"
    :message="typeChangeMessage"
    :error-message="error"
    cancel-text="继续编辑"
    confirm-text="确认切换并保存"
    confirm-tone="primary"
    appearance="dev-management"
    :busy="saving"
    :restore-focus="false"
    :z-index="2400"
    @cancel="cancelProductTypeChange"
    @confirm="confirmProductTypeChange"
  />
</template>

<style scoped>
.custom-product-tree-type-fieldset { min-width: 0; margin: 0; border: 0; padding: 0; }
.custom-product-tree-type-fieldset > legend { margin: 0 0 6px; padding: 0; color: #475569; font-size: 11px; font-weight: 750; line-height: 16px; }
.custom-product-tree-type-fieldset em { color: #dc2626; font-style: normal; }
.custom-product-tree-type-fieldset > small { display: block; margin-top: 6px; color: #94a3b8; font-size: 10px; font-weight: 600; line-height: 16px; }
.custom-product-tree-type-options { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.custom-product-tree-type-options label { display: flex; min-height: 42px; align-items: center; gap: 8px; border: 1px solid #dbe5ef; border-radius: 6px; background: #fff; padding: 0 11px; color: #64748b; cursor: pointer; font-size: 12px; font-weight: 700; }
.custom-product-tree-type-options label:hover { border-color: #93c5fd; background: #f8fbff; color: #1d4ed8; }
.custom-product-tree-type-options label.is-selected { border-color: #93c5fd; background: #eff6ff; color: #1d4ed8; box-shadow: inset 3px 0 0 #2563eb; }
.custom-product-tree-type-options input { width: 15px; height: 15px; flex: 0 0 15px; margin: 0; accent-color: #2563eb; }
</style>
