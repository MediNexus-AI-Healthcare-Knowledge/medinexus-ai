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
  last_seen_at: string;
}

export type AuthConfig =
  | { mode: "dev"; dev_users: { username: string; display_name: string; role: Role; description: string }[] }
  | { mode: "entra"; tenant_id: string; client_id: string; api_scope: string };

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

export type CaseStatus = "draft" | "submitting" | "pending" | "needs_information" | "approved" | "denied";

export interface WorkflowCase {
  id: string;
  number: string;
  status: CaseStatus;
  status_reason: string | null;
  member_reference: string;
  service_code: string;
  description: string;
  payer_reference: string | null;
  created_by_name: string;
  created_at: string;
  updated_at: string;
  history: { status: CaseStatus; note: string | null; actor: string; created_at: string }[];
  /** Claims only. */
  amount?: string;
  date_of_service?: string;
  authorization_number?: string | null;
  /** Prior authorization requests only. */
  urgent?: boolean;
  supporting_information?: string;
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

export interface KnowledgeGap {
  id: string;
  question: string;
  reason: string;
  status: "open" | "resolved";
  created_at: string;
}

export interface AuditEvent {
  event_id: string;
  event_type: string;
  producer: string;
  actor_id: string | null;
  correlation_id: string;
  occurred_at: string;
  payload: Record<string, unknown>;
}

export interface ActivitySummary {
  days: number;
  answers: number;
  per_day: { day: string; count: number }[];
  by_outcome: Record<string, number>;
  by_intent: Record<string, number>;
  median_latency_ms: number | null;
  p95_latency_ms: number | null;
  events: Record<string, number>;
  open_knowledge_gaps: number;
}

export interface ChainCheck {
  intact: boolean;
  checked: number;
  broken_at: number | null;
  last_hash: string;
}

export interface EvaluationRun {
  id: string;
  dataset: string;
  answered_by: string;
  judge: string | null;
  sample_count: number;
  status: "running" | "completed" | "failed";
  error: string | null;
  averages: Record<string, number>;
  created_at: string;
}

export interface EvaluationRunDetail extends EvaluationRun {
  results: {
    position: number;
    question: string;
    answer: string;
    outcome: string;
    expected_outcome: string;
    scores: Record<string, number | null>;
  }[];
}
