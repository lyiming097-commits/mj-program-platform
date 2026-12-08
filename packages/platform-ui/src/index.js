import "./app-shell.css";

export { default as PlatformSidebar } from "./PlatformSidebar.vue";
export { default as PlatformActionToast } from "./PlatformActionToast.vue";
export { default as PlatformTopBar } from "./PlatformTopBar.vue";
export { default as PlatformNotificationReminder } from "./PlatformNotificationReminder.vue";
export { default as PlatformFeedbackDrawer } from "./PlatformFeedbackDrawer.vue";
export { default as PlatformFeedbackTaskDrawer } from "./PlatformFeedbackTaskDrawer.vue";
export { default as PlatformFeedbackTitleSuggestions } from "./PlatformFeedbackTitleSuggestions.vue";
export { default as PlatformRecentSelections } from "./PlatformRecentSelections.vue";
export { useFeedbackRecentSelections } from "./feedback-recent-selections.js";
export { default as PlatformDetailDrawer } from "./PlatformDetailDrawer.vue";
export { default as PlatformConfirmDialog } from "./PlatformConfirmDialog.vue";
export { default as PlatformSoftwareSuggestions } from "./PlatformSoftwareSuggestions.vue";
export { isSoftwareSuggestionsPath, useSoftwareSuggestionsContext, useSoftwareSuggestionsGuard, useSoftwareSuggestionsTabNavigation } from "./software-suggestions-context.js";
export { default as PlatformUnsavedChangesDialog } from "./PlatformUnsavedChangesDialog.vue";
export { default as PlatformEmployeePicker } from "./PlatformEmployeePicker.vue";
export { default as PlatformSearchSelect } from "./PlatformSearchSelect.vue";
export { default as PlatformSelect } from "./PlatformSelect.vue";
export { default as PlatformDatePicker } from "./PlatformDatePicker.vue";
export { default as PlatformTableFilterMenu } from "./PlatformTableFilterMenu.vue";
export { default as PlatformPickerFrame } from "./PlatformPickerFrame.vue";
export { default as PlatformRichTextEditor } from "./PlatformRichTextEditor.vue";
export { default as PlatformImagePreviewDialog } from "./PlatformImagePreviewDialog.vue";
export { default as PlatformVideoAttachmentField } from "./PlatformVideoAttachmentField.vue";
export { backdropDismiss, bindBackdropDismiss, createBackdropDismissHandlers } from "./backdrop-dismiss.js";
export { preparePastedImage, richTextToPlainText, sanitizeRichHtml } from "./platform-rich-text.js";
export {
  buildPlatformFeedbackLatestItemsUrl,
  buildPlatformFeedbackSourceSummariesUrl,
  inferPlatformFeedbackAppId,
  indexPlatformFeedbackBySource,
  loadPlatformFeedbackLatestItems,
  loadPlatformFeedbackSourceSummaries,
  normalizePlatformFeedbackContext,
  PLATFORM_FEEDBACK_CREATE_EVENT,
  PLATFORM_FEEDBACK_CREATED_EVENT,
  PLATFORM_FEEDBACK_DEFAULT_LIMIT,
  PLATFORM_FEEDBACK_MAX_LIMIT,
  PLATFORM_FEEDBACK_MAX_SOURCE_SUMMARIES,
  requestPlatformFeedback,
} from "./feedback-source.js";
export { loginSessionIdentityKey, startSessionKeepAlive } from "./session-keepalive.js";
export { createPlatformApiClient, AUTH_FAILURE_CODES } from "./api-client.js";
export { createPlatformSessionStore, PLATFORM_SESSION_KEYS } from "./session-store.js";
export {
  matchesDirectorySearchKeyword,
  normalizeDirectoryPinyin,
  normalizeDirectorySearchKeyword,
} from "./directory-search.js";

export { default as PlatformDetailEditPicker } from "./PlatformDetailEditPicker.vue";
export { default as PlatformDateField } from "./PlatformDateField.vue";
export { default as PlatformAttachmentField } from "./PlatformAttachmentField.vue";
