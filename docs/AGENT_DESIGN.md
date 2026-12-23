# Agent design

Seven agents run as nodes of one LangGraph graph inside the Agent Orchestration Service.

```mermaid
flowchart TD
  S([Question]) --> G[Input screening]
  G -->|blocked| F[Finalize]
  G --> O{Orchestrator}
  O -->|knowledge| K[Knowledge agent<br/>retrieve and draft]
  O -->|clinical decision| F
  O -->|agent not enabled yet| F
  K -->|no evidence| F
  K --> V{Verification agent}
  V -->|supported| F
  V -->|unsupported, first time| K
  V -->|unsupported again| F
  F --> E([Answer, citations, trace])
  O -.->|Phase 5| D[Document agent]
  O -.->|Phase 5| R[Research agent]
  O -.->|Phase 5| C[Claims agent]
  O -.->|Phase 5| A[Authorization agent]
```

| Agent | Role | Tools | Status |
|---|---|---|---|
| Orchestrator | Classifies the request, rewrites follow-ups, picks the next agent | LLM | Milestone 1 |
| Knowledge | Retrieves passages and drafts a cited answer | Knowledge `/search`, LLM | Milestone 1 |
| Verification | Checks every statement against its cited passage, finds conflicts | LLM, deterministic checks | Milestone 1 |
| Document | Finds documents and reports processing status | Document API | Phase 5 |
| Research | Finds and summarizes PubMed abstracts, labelled as research | PubMed E-utilities | Phase 5 |
| Claims | Finds claims policy, starts and tracks claims | Knowledge, Workflow `/claims` | Phase 5 |
| Authorization | Finds prior authorization policy, starts and tracks requests | Knowledge, Workflow `/authorizations` | Phase 5 |

Until Phase 5, a request meant for one of the last four agents gets a plain statement that the function isn't available
yet. Policy questions about claims or prior authorization already work, because the Knowledge agent answers them.

## Shared state

`question`, `standalone_question`, `history`, `intent`, `passages`, `draft`, `verification`, `attempts`, `outcome`,
`answer`, `citations`, `notices` and `trace`. Each node returns only the fields it changes. `trace` is append-only and
records the agent, what it decided and how long it took.

## Verification rules

1. Every statement needs a citation, and the citation must point to a retrieved passage.
2. Every number in a statement must appear in a passage it cites.
3. Enough of the statement's meaningful words must appear in the cited passages.
4. With an LLM configured, a second model call judges whether each statement follows from its sources.
5. Similar statements with different numbers in different documents are reported as a possible conflict.

A failed draft is rewritten once with the reasons. If it fails again, the user is told there isn't enough evidence, and
a `knowledge.gap` event is published.

## Failure handling

If Knowledge or the LLM is unreachable, the user gets an error that says the service is unavailable. It is never
reported as missing evidence, because that would be misleading.
