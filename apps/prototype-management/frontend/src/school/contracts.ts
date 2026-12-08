/** Wire contracts shared by the school BFF; identifiers remain UUID strings. */
export type UUID = string;
export type AppPermission = 'view' | 'edit' | 'admin' | 'internal-read';
export interface School { id: UUID; name: string; active: boolean; created_at: string }
export interface BusinessUser { id: UUID; role: 'admin' | 'school'; school_id: UUID | null; name: string; username: string; active: boolean; /** @deprecated Always false. */ readonly is_school_admin: false; school_identity?: string; identity_source: 'local' | 'platform'; platform_user_id: string | null }
export type BusinessPerson = Pick<BusinessUser, 'id' | 'name' | 'role' | 'active' | 'identity_source' | 'platform_user_id'>;
export interface PrototypePreviewSession { launch_url: string; close_url: string; close_token: string; expires_at: number }
export interface Attachment { id: UUID; name: string; type: string; size: number; kind: string; owner_type: 'version' | 'proposal'; owner_id: UUID; output_format?: 'single_html'; public_data?: boolean }
export interface AuditRecord { id: UUID; author_id: UUID; action: string; body: string; created_at: string; source_system: string; platform_user_id: string; operator_platform_user_id: string; operator_name: string }
export interface Version { source_type?: "upload" | "gitea"; remote_commit?: string; source_config?: Record<string, string>; id: UUID; revision: number; updated_at: string; updated_by_id: UUID | null; updated_by_name: string; deleted_at: string | null; deleted_by_id: UUID | null; deleted_by_name: string; attachments: Attachment[]; project_id: UUID; number: number | null; status: 'draft' | 'published'; notes: string; prototype_ids: UUID[]; other_ids: UUID[]; architecture_ids: UUID[]; published_at: string | null; published_by_id: UUID | null; created_by_id: UUID }
export interface Project extends ProjectSetup { visible_people?: VisiblePerson[]; can_create_proposal: boolean; proposal_recipients: BusinessPerson[]; project_type: 'school' | 'internal'; departments: { id: string; name: string; path: string }[]; department_id: string; department_name: string; department_path: string; id: UUID; school_id: UUID | null; school_name: string; name: string; owner_id: UUID; owner_platform_user_id: string | null; owner_name: string; revision: number; status: 'prototype' | 'developed' | 'abandoned'; description: string; remarks: string; version_count: number; proposal_count: number; latest_version: Version | null; latest_attachments: Attachment[]; updated_at: string; updated_by_name: string; activities: AuditRecord[] }
export interface VisiblePerson { platform_user_id: string; name: string; active: boolean }
export interface ProjectDetail extends Project { collaborators?: { user_id: string; name: string; active: boolean }[]; repository_enabled?: boolean; can_manage_collaborators?: boolean; versions: Version[]; attachments: Attachment[]; people: BusinessPerson[] }
export interface ProjectInput { project_type?: 'school' | 'internal'; department_ids?: string[]; department_id?: string; revision?: number; school_id: UUID; name: string; owner_id?: UUID; owner_platform_user_id?: string; status: Project['status']; description: string; remarks: string }
export type ProposalAction = 'accept' | 'assign' | 'complete' | 'confirm' | 'reopen' | 'return' | 'resubmit' | 'delete';
export interface SchoolAssignee { id: UUID; name: string; username: string }
export type ProposalType = 'annotation' | 'normal';
export interface Proposal { /** Missing only on older servers. */ readonly proposal_type?: ProposalType; revision: number; project_type: 'school' | 'internal'; departments: {id: string; name: string; path: string}[]; recipient_side: 'internal' | 'school'; allowed_actions: ProposalAction[]; assignees: BusinessPerson[]; id: UUID; created_by_id: UUID; version_id: UUID; version_label: string; title: string; project_id: UUID; project_name: string; school_id: UUID | null; school_name: string; status: 'pending' | 'returned' | 'processing' | 'review' | 'completed'; assigned_to_id: UUID | null; assigned_platform_user_id: string | null; assignee_name: string; creator_name: string; created_at: string; records: AuditRecord[] }
export interface ProposalDetail extends Proposal {can_edit_execution?: boolean; original_content?: ProposalContentRevision; effective_content?: ProposalContentRevision; content_revisions?: ProposalContentRevision[]; author_content?: {title: string; detail_html: string; attachments: Attachment[]}; preview_anchor?: PreviewAnchor | null; detail_html: string; expected_date: string | null; version_label: string; attachments: Attachment[]; people: BusinessPerson[] }
export interface Page<T> { capabilities?: {project_lifecycle?:string}; count: number; next: string | null; previous: string | null; results: T[] }

export interface IntegrationSession { user: BusinessUser; permission: AppPermission }
/** Initial recipients are assigned by the service from current project owners. */
export interface ProposalInput { project_id: UUID; version_id: UUID; version_label: string; title: string; detail_html: string; expected_date: string | null }

/** Normal project filters; dates use the source service's Asia/Shanghai day boundaries. */
export interface ProjectListQuery { project_view?: 'drafts' | 'mine' | 'all'; project_type?: 'school' | 'internal'; department?: string; q?: string; name?: string; school?: UUID; owner?: UUID; remarks?: string; status?: Project['status']; latest_prototype?: string; latest_notes?: string; version_count_min?: string; version_count_max?: string; updated_from?: string; updated_to?: string; updated_by?: UUID; sort?: 'updated_desc' | 'updated_asc' | 'name_asc'; page?: number }
export interface ProposalPersonOption extends BusinessPerson { username: string; school_id?: UUID | null }

/** Read-only lifecycle metadata; ownership is completed through the existing project PATCH. */
export interface ProjectSetup { lifecycle_state?: 'draft' | 'active'; capabilities?: { project_lifecycle?: string }; /** @deprecated Only specified is supported; school responses omit it. */ internal_scope_mode?: 'specified'; setup_state: 'pending' | 'ready'; created_by_id: UUID | null }
export interface DeferredProjectCreate { defer_ownership: true; project_type: 'school' | 'internal'; name: string; owner_ids?: UUID[]; owner_platform_user_ids?: string[] }
export interface ProjectSaveReceipt { id: UUID; revision: number; setup_state: 'pending' | 'ready'; lifecycle_state?: 'draft' | 'active'; access_lost: true }

/** Only current eligible members of this project; a read does not provision identities. */
export interface ProposalAssigneeOption { id: UUID | null; platform_user_id: string | null; name: string; username: string; active: boolean }

/** Optional version is applied on the source before pagination and summary counts. */
export interface ProposalListQuery { proposal_type?: ProposalType; project_type?: 'school' | 'internal'; project?: UUID; version?: UUID; creator?: UUID; project_scope?: 'deleted'; q?: string; status?: Proposal['status']; scope?: 'all' | 'mine' | 'assigned'; page?: number }

/** Stored location contains no DOM markup, field values, credentials or resource URLs. */
export interface PreviewAnchor { schema: 1; attachmentId: UUID; kind: 'element' | 'region'; format: 'html' | 'folder' | 'pdf' | 'image' | 'video' | 'text' | 'docx' | 'spreadsheet'; pagePath?: string; route?: string; [key: string]: unknown }
export interface SelectionBatchInput { request_id: UUID; project_id: UUID; version_id: UUID; items: { client_id: UUID; description: string; anchor: PreviewAnchor }[] }
export interface SelectionBatchResult { request_id: UUID; results: { client_id: UUID; proposal_id: UUID }[]; replayed: boolean }

export interface ProposalContentRevision {id: UUID; number: number; source: "initial" | "execution" | "resubmission"; provenance: "submitted" | "historical_snapshot" | "migration_current"; title: string; detail_html: string; detail_text: string; attachments: Attachment[]; editor_id: UUID; editor_name: string; note: string; created_at: string}
export interface ProposalExportCandidate extends Proposal {preview_anchor: PreviewAnchor}
export interface ProposalExportCandidates extends Page<ProposalExportCandidate> {can_export: boolean; max_proposals: number; max_evidence_bytes: number; creators: {id: UUID; name: string}[]}
export interface ProposalExportRequest {proposals: {id: UUID; revision: number}[]; include_evidence: boolean}

/** Attachment-scoped location snapshot; retained only in the active preview's memory. */
export interface ProposalLocations {
  attachment_id: UUID; project_id: UUID; version_id: UUID; source_signature: string;
  items: { id: UUID; revision: number; number: number; title: string; created_at: string;
    created_by_id: UUID; creator_name: string; preview_anchor: PreviewAnchor; scene_source_signature: string }[];
}
