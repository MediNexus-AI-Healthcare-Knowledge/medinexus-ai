# Testing

| Kind | Command | Needs |
|---|---|---|
| Unit tests, all services and `azure.env` | `python scripts/test.py` | `requirements-dev.txt` installed |
| Unit tests, one service | `python scripts/test.py knowledge-service` | The same |
| Frontend | `npm test` and `npm run build` in `frontend/` | `npm install` |
| End to end | `pytest tests/e2e` | The application running |
| Browser | `pytest tests/browser` | The application running with samples, `pip install -r requirements-browser.txt` and `playwright install chromium` |
| Security | `pytest tests/security` | The application running. It fills the request limit, so it takes about a minute |
| Deployment files | `pytest tests/deployment` | kubectl |
| Answer quality | `python scripts/evaluate.py` | The application running with samples, and `pip install -r services/audit-evaluation-service/requirements-ragas.txt` without Docker |

Unit tests use in-memory stand-ins for the database, Redis and the event bus. The end-to-end tests use the real
containers, or the version without Docker. They add documents called "E2E visiting hours", so use them on a development database only.

## What the tests cover

- **Tokens:** expired, unsigned, wrong key, wrong issuer, wrong audience.
- **Permissions:** each role on each kind of endpoint, restricted documents, other people's conversations.
- **Documents:** bad files, versions that start today or later, approval by the wrong person, repeated and late events.
- **Search:** drafts, expired, superseded and restricted documents never appear.
- **Agents:** routing, rewriting a wrong draft, withholding an answer, prompt injection, patient decisions, outages.
- **Claims and prior authorization:** missing details, wrong role, double submission, payer outage, each payer decision.
- **Research:** no identifiers sent to PubMed, outages, no mixing with policy.
- **Events:** retry, dead letter, one delivery to each service.
- **Pages:** each role sees only its own pages, forms, search, no errors in the browser's console.
- **Sign-in with Entra ID:** the real Microsoft library in the browser, with a stand-in for Microsoft's pages: sign-in,
  token renewal and sign-out.
- **Audit chain:** changed and removed events are found.
- **Evaluation:** all RAGAS metrics, with a stand-in for the judge.
- **Attacks:** every endpoint without a token, forged tokens, other people's data, file names, search text, error messages,
  request limits.
- **Deployment files:** each service accepts the settings of staging and production, and no container has special rights.
- **Kubernetes:** on 2026-12-23 the end-to-end, browser and security tests passed on a local cluster, the network rules
  were checked, and a rolling restart lost none of 200 requests.
- **Whole path:** upload, approve, ask, cite, replace with a new version. Start a case, submit it, receive the decision.

## What they don't cover

- **Azure.** Only the chat and embedding models were used with real Azure, by hand on 2026-12-23. The end-to-end tests also pass with stand-in servers for AI Search, embeddings, Document Intelligence and
  Content Safety, with Azurite, and with Microsoft's Service Bus emulator. Key Vault, a real Entra ID tenant and managed
  identity have not been tried. All need a run against real resources.
- **PubMed itself.** The tests use a stand-in. The live service was checked by hand on 2026-12-23.
- **Windows.** The application was tried on Windows without Docker on 2026-12-23. The tests ran on Linux only. With Docker Desktop, the way logs reach Logstash is the part most likely to need a
  change.
- **Answer quality with a real language model.** The scores so far are for quoted answers, without a judge.
- **Load.** No performance tests exist yet.

## Evaluation

`scripts/evaluate.py` asks the 17 synthetic questions in `tests/evaluation/dataset.json` as the demo users, and shows the
scores here and on the Monitoring page. `--minimum expected_outcome=0.9` makes it fail below a value, for use in CI.

| Metric | Meaning | Needs a judge |
|---|---|---|
| `expected_outcome` | Answered, declined or referred as it should | No |
| `section_recall`, `section_precision` | Expected sections among those found, and found sections that were expected | No |
| `faithfulness` | Statements that the passages support | Yes |
| `answer_relevancy` | How well the answer fits the question | Yes, and an embedding model |
| `context_precision`, `context_recall` | Useful passages come first, and the correct answer is covered by them | Yes |

A low `section_precision` is normal: the search returns six passages, and most answers are in one section.
