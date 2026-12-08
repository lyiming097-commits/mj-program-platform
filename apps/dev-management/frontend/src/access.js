export const APP_CAPABILITIES = {
  BUSINESS_ACCESS: "business.access",
  PERMISSION_MANAGE: "permission.manage",
  CONFIGURATION_MANAGE: "configuration.manage",
  PERSONNEL_MANAGE: "personnel.manage",
  AUDIT_VIEW: "audit.view",
  REQUIREMENT_VIEW: "requirement.view",
  REQUIREMENT_CREATE: "requirement.create",
  REQUIREMENT_EDIT: "requirement.edit",
  REQUIREMENT_EDIT_SCOPED: "requirement.edit.scoped",
  REQUIREMENT_REVIEW: "requirement.review",
  REQUIREMENT_CONVERT: "requirement.convert",
  PROJECT_EDIT: "project.edit",
  PROJECT_EDIT_PARTICIPATING: "project.edit.participating",
  PROJECT_PARTICIPANT_MANAGE: "project.participant.manage",
  TASK_EDIT: "task.edit",
  TASK_EDIT_SCOPED: "task.edit.scoped",
  TEMPLATE_VIEW: "template.view",
  TEMPLATE_MANAGE: "template.manage",
  VERSION_MANAGE: "version.manage",
  VERSION_VIEW: "version.view",
  ATTACHMENT_MANAGE_SCOPED: "attachment.manage.scoped",
  DIRECTORY_VIEW: "directory.view",
  DIRECTORY_REFRESH: "directory.refresh",
};

export function hasAppCapability(session, capability) {
  if (!session) return false;
  if (session.canUseSystemAdmin) return true;
  return Array.isArray(session.appCapabilities) && session.appCapabilities.includes(capability);
}
