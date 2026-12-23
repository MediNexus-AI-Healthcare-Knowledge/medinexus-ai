"""Runs the application in a Kubernetes cluster on this computer, to test the Kubernetes files.

Needs Docker, kind and kubectl, and the .env files from scripts/init_env.py. Stop Docker Compose first, because both use
port 8080. For daily work, Docker Compose or scripts/run_local.py is quicker.
Usage: python scripts/local_cluster.py [--node-image IMAGE]    To delete it: kind delete cluster --name medinexus
"""

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
LOCAL = ROOT / "infrastructure" / "kubernetes" / "local"
NAME = "medinexus"
CONTEXT = f"kind-{NAME}"
SERVICES = sorted(path.parent.name for path in ROOT.glob("services/*/Dockerfile"))


def run(*command: str, **options) -> subprocess.CompletedProcess:
    print("$", " ".join(command[:8]), "..." if len(command) > 8 else "", flush=True)
    return subprocess.run(command, cwd=ROOT, check=True, **options)


def apply(text: str) -> None:
    subprocess.run(
        ["kubectl", "--context", CONTEXT, "apply", "-f", "-"], input=text, text=True, encoding="utf-8", check=True
    )


def secret(name: str, env_file: Path) -> str:
    command = ["kubectl", "create", "secret", "generic", name, f"--namespace={NAME}", f"--from-env-file={env_file}"]
    return subprocess.run(
        [*command, "--dry-run=client", "--output=yaml"], capture_output=True, text=True, encoding="utf-8", check=True
    ).stdout


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--node-image", help="an image of kind for another Kubernetes version")
    options = parser.parse_args()
    if not (ROOT / ".env").exists():
        raise SystemExit("Run python scripts/init_env.py first")

    clusters = subprocess.run(["kind", "get", "clusters"], capture_output=True, text=True, check=True).stdout.split()
    if NAME not in clusters:
        image = ["--image", options.node_image] if options.node_image else []
        run("kind", "create", "cluster", "--name", NAME, "--config", str(LOCAL / "cluster.yaml"), *image)

    # Docker Compose builds the same images, so its cache is used.
    run("docker", "compose", "build", *SERVICES, "frontend")
    # The name of an image must change with its content, or Kubernetes keeps running the old one.
    images = {}
    for service in [*SERVICES, "frontend"]:
        image_id = subprocess.run(
            ["docker", "image", "inspect", "--format", "{{.Id}}", f"medinexus-{service}"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()  # fmt: skip
        images[service] = f"medinexus-{service}:{image_id.removeprefix('sha256:')[:12]}"
        run("docker", "tag", f"medinexus-{service}", images[service])
    run("kind", "load", "docker-image", "--name", NAME, *images.values())

    manifests = run("kubectl", "kustomize", str(LOCAL), capture_output=True, text=True, encoding="utf-8").stdout
    for service, image in images.items():
        manifests = manifests.replace(f"image: {service}\n", f"image: {image}\n")
    apply((LOCAL.parent / "base" / "namespace.yaml").read_text(encoding="utf-8"))
    apply(secret("postgres", ROOT / ".env"))
    for service in SERVICES:
        apply(secret(service, ROOT / "services" / service / ".env"))
    script = ROOT / "infrastructure" / "docker" / "postgres-init.sh"
    command = [
        "kubectl",
        "create",
        "configmap",
        "postgres-init",
        f"--namespace={NAME}",
        f"--from-file=init.sh={script}",
    ]
    apply(run(*command, "--dry-run=client", "--output=yaml", capture_output=True, text=True).stdout)
    apply(manifests)
    run("kubectl", "--context", CONTEXT, "--namespace", NAME, "wait", "deployment", "--all",
        "--for=condition=Available", "--timeout=300s")  # fmt: skip
    print("\nOpen http://localhost:8080   Load the samples with: python scripts/seed.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
