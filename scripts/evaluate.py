"""Asks the questions of the evaluation dataset, and has the Audit & Evaluation Service score the answers.

The application must be running with the sample documents. Local development and CI only, as it uses the demo users.
Usage: python scripts/evaluate.py [address] [--minimum metric=value ...]
It ends with an error if a metric is below its minimum, for example: --minimum expected_outcome=0.9
"""

import argparse
import json
import secrets
import sys
import time
from pathlib import Path

import httpx

DATASET = Path(__file__).parent.parent / "tests" / "evaluation" / "dataset.json"
PASSAGES = 6  # As many as the Knowledge agent reads.


class User:
    def __init__(self, address: str, username: str):
        self.http = httpx.Client(base_url=f"{address}/api/v1", timeout=300, trust_env=False)
        token = self.call("POST", "/auth/dev-login", json={"username": username})["access_token"]
        self.http.headers["Authorization"] = f"Bearer {token}"

    def call(self, method: str, path: str, **kwargs):
        while True:
            response = self.http.request(method, path, **kwargs)
            if response.status_code != 429:
                break
            time.sleep(60 - time.time() % 60)  # The limit is counted per minute.
        if response.is_error:
            raise SystemExit(f"{method} {path} failed with {response.status_code}: {response.text}")
        return response.json()


def ask(user: User, sample: dict) -> tuple[dict, str]:
    question = sample["question"]
    trace_id = secrets.token_hex(16)
    # Choosing the trace here lets the scores be added to the same trace in Langfuse.
    headers = {"traceparent": f"00-{trace_id}-{secrets.token_hex(8)}-01"}
    message = user.call("POST", "/chat", json={"question": question}, headers=headers)["message"]
    hits = user.call("POST", "/search", json={"query": question, "top_k": PASSAGES})["hits"]
    scored = {
        "question": question,
        "answer": message["content"],
        "outcome": message["outcome"],
        "expected_outcome": sample["expected_outcome"],
        "reference": sample["reference"],
        "contexts": [hit["content"] for hit in hits],
        "sections": [f"{hit['title']} | {hit['section']}" for hit in hits],
        "reference_sections": sample["reference_sections"],
        "trace_id": trace_id,
    }
    return scored, message["generated_by"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("address", nargs="?", default="http://localhost:8080")
    parser.add_argument("--minimum", action="append", default=[], metavar="METRIC=VALUE")
    options = parser.parse_args()
    minimums = {name: float(value) for name, value in (item.split("=") for item in options.minimum)}

    dataset = json.loads(DATASET.read_text(encoding="utf-8"))
    users = {role: User(options.address, role) for role in {sample["role"] for sample in dataset["samples"]}}
    samples, writers = [], set()
    for number, sample in enumerate(dataset["samples"], 1):
        print(f"asking {number} of {len(dataset['samples'])}: {sample['question']}")
        scored, writer = ask(users[sample["role"]], sample)
        samples.append(scored)
        writers.add(writer)

    reviewer = User(options.address, "reviewer")
    body = {"dataset": dataset["name"], "answered_by": ", ".join(sorted(writers - {None})) or "none"}
    run = reviewer.call("POST", "/evaluations", json=body | {"samples": samples})
    print("scoring")
    while run["status"] == "running":
        time.sleep(2)
        run = reviewer.call("GET", f"/evaluations/{run['id']}")
    if run["status"] == "failed":
        raise SystemExit(run["error"])

    print(f"\nJudge: {run['judge']}")
    for name, value in run["averages"].items():
        print(f"  {name:20} {value:.2f}")
    for result in run["results"]:
        if result["outcome"] != result["expected_outcome"]:
            print(f"  expected {result['expected_outcome']}, got {result['outcome']}: {result['question']}")
    if run["averages"].get("section_recall") == 0:
        print("  No expected section was found. Load the samples first with: python scripts/seed.py")
    # A metric that is missing counts as failed, so that a broken judge can't pass the check.
    low = {name: value for name, value in minimums.items() if run["averages"].get(name, -1) < value}
    for name, value in low.items():
        print(f"BELOW THE MINIMUM: {name} is {run['averages'].get(name, 'missing')}, needed {value}")
    return int(bool(low))


if __name__ == "__main__":
    sys.exit(main())
