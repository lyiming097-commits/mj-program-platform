import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const componentsDirectory = path.dirname(fileURLToPath(import.meta.url));
const frontendDirectory = path.resolve(componentsDirectory, "..");

function source(relativePath) {
  return readFileSync(path.join(frontendDirectory, relativePath), "utf8");
}

test("shared layer motion exposes the agreed durations, directions and reduced-motion behavior", () => {
  const styles = source("styles.css");

  assert.match(styles, /--dev-management-motion-drawer-duration: 220ms/);
  assert.match(styles, /--dev-management-motion-dialog-duration: 160ms/);
  assert.match(styles, /--dev-management-motion-popover-duration: 120ms/);
  assert.match(styles, /dev-management-drawer-enter-from[^}]*[\s\S]*?translateX\(100%\)/);
  assert.match(styles, /dev-management-sheet-enter-from[^}]*[\s\S]*?translateX\(-100%\)/);
  assert.match(styles, /dev-management-dialog-enter-from[^}]*[\s\S]*?translateY\(6px\) scale\(0\.98\)/);
  assert.match(styles, /dev-management-popover-enter-from[^}]*[\s\S]*?--dev-management-popover-shift-y, -4px/);
  assert.match(styles, /@media \(prefers-reduced-motion: reduce\)[\s\S]*transition-duration: 1ms !important/);
  assert.match(styles, /@media \(prefers-reduced-motion: reduce\)[\s\S]*transform: none !important/);
  assert.doesNotMatch(styles, /app-drawer-slide-in|pd-version-detail-enter|pd-version-detail-leave/);
});

test("leaving shared layers become hidden and inert before after-leave cleanup", () => {
  const transition = source("components/DevManagementLayerTransition.vue");
  const drawer = source("components/DevManagementDetailDrawer.vue");

  assert.match(transition, /validator: \(value\) => \["drawer", "dialog", "popover", "sheet"\]\.includes\(value\)/);
  assert.match(transition, /function handleBeforeLeave[\s\S]*setAttribute\("aria-hidden", "true"\)[\s\S]*element\.inert = true/);
  assert.match(transition, /@after-leave="handleAfterLeave"/);
  assert.match(transition, /@leave-cancelled="handleLeaveCancelled"/);
  assert.match(drawer, /v-backdrop-dismiss="\(\) => \{ if \(closeOnBackdrop\) requestClose\(\); \}"/);
  assert.match(drawer, /event\.key === "Escape"[\s\S]*props\.closeOnEscape/);
  assert.match(drawer, /event\.key !== "Tab"[\s\S]*focusableElements/);
  assert.match(drawer, /BODY_LOCK_COUNT_ATTRIBUTE[\s\S]*lockCount \+ 1/);
  assert.match(drawer, /nextLockCount > 0[\s\S]*remove\("dev-management-detail-drawer-open"\)/);
  assert.match(drawer, /function handleAfterLeave\(\)[\s\S]*unlockBody\(\)[\s\S]*emit\("after-leave"\)/);
});

test("business drawers, dialogs and popovers use shared transitions", () => {
  const drawerFiles = [
    "components/AuditLogBoard.vue",
    "components/product-development/ProjectsBoard.vue",
    "components/product-development/RequirementsBoard.vue",
    "components/product-development/SoftwareDefectsBoard.vue",
    "components/product-development/VersionTreeCanvas.vue",
  ];
  drawerFiles.forEach((file) => assert.match(source(file), /<DevManagementDetailDrawer/));

  const dialogFiles = [
    "components/AdminPermissionSettings.vue",
    "components/UnsavedChangesDialog.vue",
    "components/product-development/CustomProductFormDialog.vue",
    "components/product-development/ProductAttachmentPreview.vue",
    "components/product-development/ProjectCreateDialog.vue",
    "components/product-development/ProjectsBoard.vue",
    "components/product-development/RequirementsBoard.vue",
    "components/product-development/SoftwareDefectsBoard.vue",
    "components/product-development/TasksBoard.vue",
    "components/product-development/VersionsBoard.vue",
  ];
  dialogFiles.forEach((file) => assert.match(source(file), /<DevManagementLayerTransition kind="dialog"/));

  const popoverFiles = [
    "components/product-development/ProductCommentPopover.vue",
    "components/product-development/ProductDatePicker.vue",
    "components/product-development/ProductFilterSelect.vue",
    "components/product-development/RequirementMindMapCanvas.vue",
    "components/product-development/RequirementProductDirectoryFilter.vue",
    "components/product-development/SoftwareDefectMindMapCanvas.vue",
    "components/product-development/SoftwareDefectProductDirectoryFilter.vue",
  ];
  popoverFiles.forEach((file) => assert.match(source(file), /<DevManagementLayerTransition kind="popover"/));

  assert.doesNotMatch(source("App.vue"), /kind="sheet"|app-mobile-sidebar/);
});

test("dialog and drawer cleanup waits for the shared leave lifecycle", () => {
  const preview = source("components/product-development/ProductAttachmentPreview.vue");
  const projectCreate = source("components/product-development/ProjectCreateDialog.vue");
  const versions = source("components/product-development/VersionsBoard.vue");
  const requirements = source("components/product-development/RequirementsBoard.vue");

  assert.match(preview, /@after-leave="handleAfterLeave"/);
  assert.match(preview, /function handleAfterLeave\(\)[\s\S]*document\.body\.style\.overflow = previousBodyOverflow[\s\S]*focusTarget\.focus/);
  assert.match(projectCreate, /@after-leave="handleAfterLeave"/);
  assert.match(versions, /@after-leave="handleVersionDialogAfterLeave"/);
  assert.match(versions, /@after-leave="handleBranchDialogAfterLeave"/);
  assert.match(requirements, /@after-leave="finishCloseDetail"/);
});
