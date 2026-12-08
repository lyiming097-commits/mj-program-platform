import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const componentsDirectory = path.dirname(fileURLToPath(import.meta.url));

function componentSource(relativePath) {
  return readFileSync(path.join(componentsDirectory, relativePath), "utf8");
}

test("permitted business backdrops close through existing close commands", () => {
  const audit = componentSource("AuditLogBoard.vue");
  const preview = componentSource("product-development/ProductAttachmentPreview.vue");
  const versionCanvas = componentSource("product-development/VersionTreeCanvas.vue");
  const requirements = componentSource("product-development/RequirementsBoard.vue");
  const tasks = componentSource("product-development/TasksBoard.vue");
  const projects = componentSource("product-development/ProjectsBoard.vue");

  assert.match(audit, /<DevManagementDetailDrawer[\s\S]*:close-on-backdrop="true"[\s\S]*@close="closeDetails"/);
  assert.match(preview, /class="attachment-preview-layer" v-backdrop-dismiss="close"/);
  assert.match(versionCanvas, /<DevManagementDetailDrawer[\s\S]*@close="closeDetails"/);
  assert.match(versionCanvas, /class="pd-version-detail-panel[^"]*"[\s\S]*data-dev-management-layer-panel[\s\S]*@click\.stop/);
  assert.match(requirements, /<DevManagementDetailDrawer[\s\S]*@close="handleDetailBackdropClick"/);
  assert.match(requirements, /function handleDetailBackdropClick\(\) \{[\s\S]*?drawerEditing\.value \|\| deleteConfirmOpen\.value[\s\S]*?requestCloseDetail\(\)/);
  assert.match(tasks, /class="pd-modal-layer" v-backdrop-dismiss="handleTaskBackdropClick"/);
  assert.match(tasks, /function handleTaskBackdropClick\(\) \{[\s\S]*?taskModalEditable\.value[\s\S]*?requestCloseTask\(\)/);
  assert.match(projects, /<DevManagementDetailDrawer[\s\S]*@close="handleProjectBackdropClick"/);
  assert.match(projects, /function handleProjectBackdropClick\(\) \{\s*closeProject\(\);\s*\}/);
  assert.match(projects, /class="pd-project-drawer"[^>]*data-dev-management-layer-panel[^>]*@click\.stop/);
  assert.match(projects, /v-if="taskModalOpen" class="pd-modal-layer" v-backdrop-dismiss="handleTaskBackdropClick"/);
  assert.match(projects, /function handleTaskBackdropClick\(\) \{[\s\S]*?taskModalEditable\.value[\s\S]*?requestCloseTask\(\)/);
});

test("navigation always uses the desktop sidebar without phone overlays or scroll locks", () => {
  const app = componentSource("../App.vue");
  assert.match(app, /<PlatformSidebar\s+fixed/);
  assert.doesNotMatch(app, /mobileMenuOpen|closeMobileMenu|app-mobile-sidebar|handleResize/);
});

test("editable, selection and confirmation backdrops remain inert", () => {
  const app = componentSource("../App.vue");
  const unsaved = componentSource("UnsavedChangesDialog.vue");
  const projectCreate = componentSource("product-development/ProjectCreateDialog.vue");
  const requirements = componentSource("product-development/RequirementsBoard.vue");
  const versions = componentSource("product-development/VersionsBoard.vue");
  const projects = componentSource("product-development/ProjectsBoard.vue");
  const permissions = componentSource("AdminPermissionSettings.vue");

  assert.doesNotMatch(unsaved, /@click\.self|@click="cancel"[^\n]*class="fixed inset-0/);
  assert.doesNotMatch(projectCreate, /<div v-if="open" class="project-create-layer"[^>]*@click/);
  assert.doesNotMatch(requirements, /<div v-if="(?:newRequirementOpen|convertProjectOpen)[^>]*@click/);
  assert.doesNotMatch(versions, /<div v-if="(?:versionModalOpen|branchCreateOpen|branchRenameOpen)[^>]*@click/);
  assert.doesNotMatch(projects, /<div v-if="(?:progressLogOpen|outputOpen|participantPickerOpen|requirementPickerOpen)[^>]*@click/);
  assert.doesNotMatch(permissions, /v-if="sourcePicker\.open"[^>]*@click/);
  assert.match(app, /<UnsavedChangesDialog[\s\S]*:open="participantPermissionNoticeOpen"/);
});

test("unsaved changes confirmation owns escape, focus and busy state at the highest business layer", () => {
  const dialog = componentSource("UnsavedChangesDialog.vue");

  assert.match(dialog, /<Teleport to="body">/);
  assert.match(dialog, /zIndex: \{ type: \[Number, String\], default: 2300 \}/);
  assert.match(dialog, /confirmDisabled: \{ type: Boolean/);
  assert.match(dialog, /busy: \{ type: Boolean/);
  assert.doesNotMatch(dialog, /@click\.self|@click="cancel"[^\n]*class="fixed inset-0/);
  assert.match(dialog, /event\.key === "Escape"[\s\S]*stopImmediatePropagation\(\)[\s\S]*cancel\(\)/);
  assert.match(dialog, /querySelectorAll\("button:not\(\[disabled\]\)"\)/);
  assert.match(dialog, /:disabled="busy \|\| confirmDisabled"/);
  assert.match(dialog, /errorMessage: \{ type: String, default: "" \}/);
  assert.match(dialog, /v-if="errorMessage"[^>]*role="alert"/);
  assert.match(dialog, /disabled:cursor-not-allowed disabled:opacity-50/);
});

test("editable business dialogs route explicit exit through dirty guards", () => {
  const expectations = [
    ["product-development/ProjectCreateDialog.vue", /projectDraftDirty/, /requestClose/, /discard-text="放弃创建"/],
    ["product-development/RequirementsBoard.vue", /newRequirementDirty/, /closeNewRequirement/, /newRequirementExitConfirmOpen/],
    ["product-development/TasksBoard.vue", /taskDraftDirty/, /requestCloseTask/, /taskExitConfirmOpen/],
    ["product-development/VersionsBoard.vue", /versionEditDirty/, /requestCloseVersionModal/, /versionEditConfirmOpen/],
    ["product-development/ProjectTemplatesBoard.vue", /newTypeDirty/, /requestCloseNewType/, /newTypeExitConfirmOpen/],
    ["product-development/ProjectsBoard.vue", /participantDirty/, /requestCloseParticipantPicker/, /draftExitTarget/],
    ["product-development/CustomProductTreesWorkspace.vue", /formDirty/, /requestCloseForm/, /formExitConfirmOpen/],
    ["product-development/CustomProductTreeDialog.vue", /formDirty/, /requestClose/, /exitConfirmOpen/],
  ];

  for (const [file, dirty, requestClose, confirmation] of expectations) {
    const source = componentSource(file);
    assert.match(source, dirty, `${file} has no dirty-state comparison`);
    assert.match(source, requestClose, `${file} has no guarded close command`);
    assert.match(source, confirmation, `${file} has no exit confirmation`);
  }
});

test("escape closes only the uppermost attachment or version detail layer", () => {
  const preview = componentSource("product-development/ProductAttachmentPreview.vue");
  const versionCanvas = componentSource("product-development/VersionTreeCanvas.vue");
  const drawer = componentSource("DevManagementDetailDrawer.vue");

  assert.match(preview, /addEventListener\("keydown", handleKeydown, true\)/);
  assert.match(preview, /event\.stopImmediatePropagation\(\)/);
  assert.match(versionCanvas, /<DevManagementDetailDrawer[\s\S]*@close="closeDetails"/);
  assert.match(drawer, /event\.key === "Escape"[\s\S]*event\.stopPropagation\(\)[\s\S]*requestClose\(\)/);
  assert.doesNotMatch(versionCanvas, /@pane-click="closeDetails"/);
});

test("workspace navigation and browser unload include every editable board", () => {
  const app = componentSource("../App.vue");
  const stack = componentSource("product-development/WorkspacePageStack.vue");
  const requirements = componentSource("product-development/RequirementsBoard.vue");
  const versions = componentSource("product-development/VersionsBoard.vue");
  const general = componentSource("GeneralSettingsBoard.vue");

  for (const page of ["requirements", "schedule", "projects", "tasks", "versions", "templates"]) {
    assert.match(stack, new RegExp(`page === "${page}"`));
  }
  assert.match(stack, /hasPendingChanges: \(page\) => Boolean\(pageEditor\(page\)\?\.hasPendingChanges/);
  assert.match(stack, /pageEditor\(page\)\?\.requestLeave/);
  assert.match(app, /function currentWorkspaceEditor\(\)/);
  assert.match(app, /currentPage\.value === "general"[\s\S]*generalSettingsRef\.value/);
  assert.match(app, /const workspaceDirty = hasCurrentWorkspaceChanges\(\)/);
  assert.match(requirements, /newRequirementDirty\.value[\s\S]*convertProjectDirty\.value[\s\S]*customTreeWorkspace\.value\?\.hasPendingChanges/);
  assert.match(general, /defineExpose\(\{ hasPendingChanges, requestLeave \}\)/);
  assert.match(general, /customTreeCreateDialogRef\.value\?\.requestLeave\?\.\(action\)/);
  assert.match(versions, /requirementIds: \[\.\.\.new Set[\s\S]*\.sort\(\)/);
  assert.match(versions, /pendingFiles: versionPendingFiles\.value\.map\(fileKey\)\.sort\(\)/);
});
