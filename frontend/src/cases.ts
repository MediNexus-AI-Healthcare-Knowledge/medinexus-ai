import type { CaseStatus, Role } from "./api/types";

/** What differs between claims and prior authorization requests. The pages are the same. */
export interface CaseKind {
  path: "/claims" | "/authorizations";
  title: string;
  one: string;
  start: string;
  roles: Role[];
}

export const CLAIMS: CaseKind = {
  path: "/claims",
  title: "Claims",
  one: "claim",
  start: "New claim",
  roles: ["claims_staff", "reviewer_admin"],
};

export const AUTHORIZATIONS: CaseKind = {
  path: "/authorizations",
  title: "Prior authorization requests",
  one: "prior authorization request",
  start: "New request",
  roles: ["auth_coordinator", "reviewer_admin"],
};

export const CASE_STATUS: Record<CaseStatus, { label: string; tone: string; sentence: string }> = {
  draft: { label: "Draft", tone: "neutral", sentence: "Draft, not sent" },
  submitting: { label: "Being submitted", tone: "wait", sentence: "Being submitted" },
  pending: { label: "Waiting for payer", tone: "wait", sentence: "Sent. Waiting for the payer's decision" },
  needs_information: { label: "Needs information", tone: "wait", sentence: "The payer needs more information" },
  approved: { label: "Approved", tone: "good", sentence: "Approved by the payer" },
  denied: { label: "Denied", tone: "bad", sentence: "Denied by the payer" },
};
