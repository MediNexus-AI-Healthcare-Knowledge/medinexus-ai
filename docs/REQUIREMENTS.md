# Requirements

MediNexus AI helps healthcare staff find answers in approved clinical guidelines, medical policies, SOPs and
internal documents, and route claims and prior authorization work to the right place. It must cite its sources and
say so when the evidence is missing.

## Users

| Role | Role value in the token | Main needs |
|---|---|---|
| Doctor / nurse | `clinician` | Ask questions of guidelines, policies and SOPs |
| Medical researcher | `researcher` | The above, plus PubMed abstracts |
| Claims / billing staff | `claims_staff` | Claims policy answers, claims workflows |
| Authorization coordinator | `auth_coordinator` | Prior authorization policy answers and workflows |
| Knowledge manager | `knowledge_manager` | Upload, version and submit documents for approval |
| Reviewer / admin | `reviewer_admin` | Decide approvals, read audit events and knowledge gaps |

## Functional requirements

| ID | Requirement | Phase |
|---|---|---|
| F1 | Upload a PDF, text or Markdown document with metadata and allowed roles | Milestone 1 |
| F2 | Extract, clean, chunk, embed and index the document asynchronously | Milestone 1 |
| F3 | Require a second person to approve a version before it is used in answers | Milestone 1 |
| F4 | Answer questions only from approved, current documents the user may read | Milestone 1 |
| F5 | Verify each answer against its sources before showing it, with citations | Milestone 1 |
| F6 | Say so clearly when evidence is insufficient, and record a knowledge gap | Milestone 1 |
| F7 | Flag conflicting sources and documents past their review date | Milestone 1 |
| F8 | Keep conversation history and collect answer feedback | Milestone 1 |
| F9 | Search PubMed and keep research separate from institutional policy | Milestone 3 |
| F10 | Run claims and prior authorization workflows against a mock payer | Milestone 3 |
| F11 | Provide the full set of ten frontend pages | Milestone 4 |
| F12 | Evaluate answers with RAGAS on a synthetic dataset | Milestone 5. Four of the metrics need a judge model |

## Safety requirements

- The assistant does not diagnose, prescribe or make a treatment decision for a patient. It refers those requests to
  a qualified professional.
- No insurance or clinical decision is made automatically. A person decides every approval.
- Only synthetic or public documents are used in development. Real patient information is out of scope.
- An answer that fails verification is withheld, not shown with a warning.

## Quality requirements

- Every service exposes `/health`, `/health/ready`, `/metrics` and OpenAPI at `/docs`.
- Every request and event carries a correlation ID.
- Secrets never enter Git or the logs.
- The application runs locally without any Azure resource.
