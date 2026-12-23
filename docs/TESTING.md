# Testing

| Kind | Command | Needs |
|---|---|---|
| Unit tests, all services | `python scripts/test.py` | `requirements-dev.txt` installed |
| Unit tests, one service | `python scripts/test.py knowledge-service` | The same |
| Frontend | `npm test` and `npm run build` in `frontend/` | `npm install` |
| End to end | `pytest tests/e2e` | The application running |
| Browser | `pytest tests/browser` | The application running with samples, `pip install -r requirements-browser.txt` and `playwright install chromium` |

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
- **Whole path:** upload, approve, ask, cite, replace with a new version. Start a case, submit it, receive the decision.

## What they don't cover

- **Azure.** Request building for AI Search, Content Safety and the model API is tested with stand-ins. Document
  Intelligence, Service Bus and managed identity have no tests yet. All need a run against real resources.
- **PubMed itself.** The tests use a stand-in. The live service was checked by hand on 2026-12-23.
- **Windows.** All tests ran on Linux.
- **Answer quality with a real language model.** RAGAS evaluation comes in Phase 7.
- **Load.** No performance tests exist yet.
