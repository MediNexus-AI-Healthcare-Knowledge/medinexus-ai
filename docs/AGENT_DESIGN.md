# Agent design

Seven agents run as nodes of one LangGraph graph inside the Agent Orchestration Service.

```mermaid
flowchart TD
  S([Question]) --> G[Input screening]
  G -->|blocked| F[Finalize]
  G --> O{Orchestrator}
  O -->|clinical decision, greeting| F
  O --> K[Knowledge agent]
  O --> R[Research agent]
  O --> D[Document agent]
  O --> C[Claims agent]
  O --> A[Authorization agent]
  C & A -->|draft created| K
  C & A -->|status, or details missing| F
  D --> F
  K & R -->|no evidence| F
  K & R --> V{Verification agent}
  V -->|unsupported, first time| K & R
  V -->|supported, or unsupported again| F
  F --> E([Answer, citations, buttons, trace])
```

| Agent | Role | Tools |
|---|---|---|
| Orchestrator | Classifies the request, rewrites follow-ups, picks the next agent | LLM |
| Knowledge | Retrieves passages and drafts a cited answer. Says so when there are no documents yet | Knowledge `/search`, Document `/documents`, LLM |
| Verification | Checks every statement against its cited passage, finds conflicts | LLM, deterministic checks |
| Document | Finds documents and reports their processing and approval status | Document `/documents` |
| Research | Finds PubMed abstracts and drafts a cited answer from them | PubMed E-utilities, LLM |
| Claims | Creates claim drafts and reports a claim's status | Workflow `/claims`, LLM |
| Authorization | Creates prior authorization drafts and reports their status | Workflow `/authorizations`, LLM |

Questions about claims or prior authorization *policy* go to the Knowledge agent. The Claims and Authorization agents act
only on a request to start a case or check one.

## Claims and prior authorization

1. The agent reads the member reference, code, amount and date from the message. If something is missing, it asks for it.
   It never fills in a value itself.
2. It creates a draft, then hands over to the Knowledge agent for the policy that applies.
3. The answer carries a button. **Only a person can send a case to the payer.** No agent has a tool for it.
4. When the payer decides, the Workflow Service publishes `approval.decided`, and the decision appears as a new message in
   the same conversation.

Only synthetic member references such as `TEST-1234` are accepted. The calls use the person's own token, so the Workflow
Service applies its own role checks: claims staff can't open authorization requests, and the reverse.

## Research

PubMed receives only topic words from the question. Numbers and identifiers are removed first. Names are removed only
where the wording shows them, such as after "patient" or "Dr", so staff must not type them. Research answers
are labelled as published research, not institutional policy, and the two are never mixed in one answer. An abstract is
not the full article, and the answer links to each one.

## Shared state

`question`, `standalone_question`, `history`, `intent`, `passages`, `draft`, `sources_disagree`, `attempts`, `problems`, `case_answer`,
`actions`, `outcome`, `gap_reason`, `answer`, `citations`, `notices` and `trace`. Each node returns only the fields it changes. `trace` is append-only and
records the agent, what it decided and how long it took.

## Verification rules

1. Every statement needs a citation, and the citation must point to a retrieved passage.
2. Every number in a statement must appear in a passage it cites.
3. Enough of the statement's meaningful words must appear in the cited passages.
4. With an LLM configured, a second model call judges whether each statement follows from its sources.
5. A remark that the sources disagree is taken out, because no source can support it, and is shown as a notice instead.
   The version number of a cited document is not treated as a fact.
6. Similar statements with different numbers in different documents are reported as a possible conflict.

A failed draft is rewritten once with the reasons. If it fails again, the user is told there isn't enough evidence, and
a `knowledge.gap` event is published. Greetings, and questions asked while there are no documents at all, are not gaps.

## Traces

Each question becomes one trace with a span for every agent and every model call. A model call records the model, the
tokens and the prompt version, which is `VERSION` in `app/prompts`. Change it whenever a prompt changes, so that Langfuse
can compare the versions. The scores of an evaluation are attached to the same trace.

## Failure handling

If a service, PubMed or the LLM is unreachable, the user gets an error that says so. It is never
reported as missing evidence, because that would be misleading.
