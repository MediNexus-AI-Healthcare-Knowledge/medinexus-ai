"""Prints the Kubernetes files of staging or production, with the values of the Azure deployment filled in.

Needs kubectl. VALUES is the file that this command writes:
  az deployment group show -g <resource group> -n main --query properties.outputs > values.json
Usage: python scripts/render_kubernetes.py staging values.json <image tag> | kubectl apply -f -
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

FOLDER = Path(__file__).parent.parent / "infrastructure" / "kubernetes"
PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")
# Nothing that could change the meaning of the YAML around it.
SAFE = re.compile(r"[A-Za-z0-9./:_-]+")


def fill(text: str, values: dict[str, str]) -> str:
    missing = sorted(name for name in set(PLACEHOLDER.findall(text)) if not values.get(name))
    if missing:
        raise SystemExit(f"These values are missing: {', '.join(missing)}")
    unsafe = sorted(name for name in set(PLACEHOLDER.findall(text)) if not SAFE.fullmatch(values[name]))
    if unsafe:
        raise SystemExit(f"These values hold unexpected characters: {', '.join(unsafe)}")
    return PLACEHOLDER.sub(lambda match: values[match.group(1)], text)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("environment", choices=["staging", "production"])
    parser.add_argument("values", type=Path)
    parser.add_argument("tag")
    options = parser.parse_args()
    outputs = json.loads(options.values.read_text(encoding="utf-8"))
    values = {name: str(output["value"]) for name, output in outputs.items()} | {"tag": options.tag}
    manifests = subprocess.run(
        ["kubectl", "kustomize", str(FOLDER / options.environment)], stdout=subprocess.PIPE, check=True
    ).stdout.decode()
    sys.stdout.write(fill(manifests, values))
    return 0


if __name__ == "__main__":
    sys.exit(main())
