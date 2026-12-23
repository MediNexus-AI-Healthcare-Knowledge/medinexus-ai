export type Role =
  | "clinician"
  | "researcher"
  | "claims_staff"
  | "auth_coordinator"
  | "knowledge_manager"
  | "reviewer_admin";

export const ROLE_NAMES: Record<Role, string> = {
  clinician: "Doctor / nurse",
  researcher: "Medical researcher",
  claims_staff: "Claims / billing staff",
  auth_coordinator: "Authorization coordinator",
  knowledge_manager: "Knowledge manager",
  reviewer_admin: "Reviewer / admin",
};

export const CATEGORY_NAMES: Record<string, string> = {
  clinical_guideline: "Clinical guideline",
  medical_policy: "Medical policy",
  sop: "SOP",
  internal_document: "Internal document",
};

export interface UserProfile {
  subject: string;
  display_name: string;
  email: string | null;
  roles: Role[];
}

export interface AuthConfig {
  mode: "dev" | "entra";
  dev_users: { username: string; display_name: string; role: Role; description: string }[];
}

export interface Citation {
  number: number;
  document_id: string;
  version_id: string;
  version_number: number;
  title: string;
  category: string;
  section: string | null;
  page_start: number;
  page_end: number;
  effective_date: string;
  review_overdue: boolean;
  excerpt: string;
  source_type?: "document" | "research";
  url?: string | null;
  publication?: string | null;
}

export interface TraceStep {
  agent: string;
  action: string;
  duration_ms: number;
}

export type Outcome =
  | "answered"
  | "insufficient_evidence"
  | "needs_professional"
  | "not_available"
  | "blocked"
  | "completed"
  | "needs_information"
  | "not_found"
  | "not_permitted"
  | "update";

export interface CaseAction {
  type: "submit_claim" | "submit_authorization";
  case_id: string;
  number: string;
  label: string;
}

export interface WorkflowCase {
  id: string;
  number: string;
  status: "draft" | "submitting" | "pending" | "needs_information" | "approved" | "denied";
  status_reason: string | null;
}

export interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  outcome: Outcome | null;
  generated_by: string | null;
  citations: Citation[] | null;
  notices: string[] | null;
  actions: CaseAction[] | null;
  trace: TraceStep[] | null;
}

export interface Conversation {
  id: string;
  title: string;
  updated_at: string;
}

export interface DocumentVersion {
  id: string;
  version_number: number;
  effective_date: string;
  review_date: string | null;
  expiry_date: string | null;
  superseded_on: string | null;
  processing_status: "uploaded" | "extracting" | "extracted" | "indexed" | "failed";
  processing_error: string | null;
  chunk_count: number | null;
  page_count: number | null;
  approval_status: "draft" | "pending" | "approved" | "rejected";
  approval_note: string | null;
  file_name: string;
  uploaded_by: string;
  is_current: boolean;
}

export interface MediDocument {
  id: string;
  title: string;
  category: string;
  department: string;
  allowed_roles: Role[];
  versions: DocumentVersion[];
}

export interface Approval {
  id: string;
  subject_id: string;
  title: string;
  status: "pending" | "approved" | "rejected";
  requested_by: string;
  requested_by_name: string;
  requested_at: string;
}
