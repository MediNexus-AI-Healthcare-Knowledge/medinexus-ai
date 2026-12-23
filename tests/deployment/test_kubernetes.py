"""Checks the Kubernetes files of staging and production without a cluster or Azure. Needs kubectl."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).parents[2]
SETTINGS = """
import json, sys
from medinexus_shared.utilities import key_vault

def read_secrets(url, names):
    secrets = {"database_url": "postgresql+psycopg://user:password@server/medinexus", "payer_api_key": "key"}
    return {name: value for name, value in secrets.items() if name in names}

key_vault.read_secrets = read_secrets
from app.config import Settings
print(Settings(_env_file=None).model_dump_json())
"""


@pytest.fixture(scope="module", params=["staging", "production"])
def deployed(request, tmp_path_factory):
    """The environment's name and its Kubernetes objects, with an invented value for each output of main.bicep."""
    bicep = (ROOT / "infrastructure" / "azure" / "main.bicep").read_text(encoding="utf-8")
    outputs = {
        name: {"value": f"https://{name.lower()}.example/" if name.endswith("Url") else name.lower()}
        for name in re.findall(r"^output (\w+)", bicep, re.MULTILINE)
    }
    values = tmp_path_factory.mktemp("values") / "values.json"
    values.write_text(json.dumps(outputs), encoding="utf-8")
    script = ROOT / "scripts" / "render_kubernetes.py"
    text = subprocess.run(
        [sys.executable, str(script), request.param, str(values), "commit"], capture_output=True, text=True, check=True
    ).stdout
    return request.param, [item for item in yaml.safe_load_all(text) if item]


def of_kind(objects, kind):
    return {item["metadata"]["name"]: item for item in objects if item["kind"] == kind}


def pods(objects):
    return {name: item["spec"]["template"]["spec"] for name, item in of_kind(objects, "Deployment").items()}


def test_each_service_accepts_its_settings(deployed):
    environment, objects = deployed
    settings = {name: item["data"] for name, item in of_kind(objects, "ConfigMap").items()}
    services = [name for name in pods(objects) if name.endswith("-service")]
    assert len(services) == 6
    for name in services:
        used = [source["configMapRef"]["name"] for source in pods(objects)[name]["containers"][0]["envFrom"][:2]]
        values = {key: value for source in used for key, value in settings[source].items()}
        result = subprocess.run(
            [sys.executable, "-c", SETTINGS],
            cwd=ROOT / "services" / name,
            env={"PATH": os.environ["PATH"], "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""), **values},
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        accepted = json.loads(result.stdout)
        assert (accepted["environment"], accepted["auth_mode"]) == (environment, "entra")
        assert accepted["key_vault_prefix"] == name


def test_no_container_has_special_rights(deployed):
    _, objects = deployed
    for name, pod in pods(objects).items():
        assert pod["securityContext"]["runAsNonRoot"], name
        assert pod["automountServiceAccountToken"] is False, name
        for container in [*pod["containers"], *pod.get("initContainers", [])]:
            rights = container["securityContext"]
            assert rights["readOnlyRootFilesystem"] and not rights["allowPrivilegeEscalation"], name
            assert rights["capabilities"]["drop"] == ["ALL"], name


def test_our_images_come_from_the_registry_with_the_tag_of_the_commit(deployed):
    _, objects = deployed
    images = {
        c["image"] for pod in pods(objects).values() for c in [*pod["containers"], *pod.get("initContainers", [])]
    }
    ours = {image for image in images if not image.startswith("nginxinc/")}
    assert len(ours) == 7
    assert all(image.startswith("registry/") and image.endswith(":commit") for image in ours)


def test_the_pretend_payer_is_not_in_production(deployed):
    environment, objects = deployed
    assert ("mock-payer" in pods(objects)) == (environment == "staging")


def test_nothing_is_reachable_from_outside_the_network(deployed):
    _, objects = deployed
    public = [item for item in of_kind(objects, "Service").values() if item["spec"].get("type")]
    assert [item["metadata"]["name"] for item in public] == ["gateway"]
    annotations = public[0]["metadata"]["annotations"]
    assert annotations["service.beta.kubernetes.io/azure-load-balancer-internal"] == "true"
    assert not of_kind(objects, "Secret"), "secrets belong in Key Vault"
