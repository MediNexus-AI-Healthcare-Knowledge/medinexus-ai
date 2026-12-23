import re
import shutil
import subprocess

import check_azure
import pytest

ROOT = check_azure.ROOT
SEARCH = "AZURE_SEARCH_ENDPOINT=https://x.search.windows.net/\nAZURE_SEARCH_KEY=key-1\n"


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A copy of the project's settings files, with the .env files that Docker uses."""
    shutil.copy(ROOT / "azure.env.example", tmp_path)
    for example in ROOT.glob("services/*/.env.example"):
        folder = tmp_path / "services" / example.parent.name
        folder.mkdir(parents=True)
        shutil.copy(example, folder / ".env.example")
        shutil.copy(example, folder / ".env")
    monkeypatch.setattr(check_azure, "ROOT", tmp_path)
    monkeypatch.setattr(check_azure, "FILE", tmp_path / "azure.env")
    monkeypatch.setattr(check_azure, "EXAMPLE", tmp_path / "azure.env.example")
    monkeypatch.setattr(check_azure, "APPLIED", tmp_path / "data" / "azure-applied.json")
    return tmp_path


def setting(project, service, name):
    text = (project / "services" / service / ".env").read_text(encoding="utf-8")
    return re.search(rf"^{name}=(.*)$", text, re.MULTILINE)[1]


def fill(project, text, encoding="utf-8"):
    (project / "azure.env").write_text(text, encoding=encoding)
    values = check_azure.read_values()
    check_azure.apply(values)
    return values


def test_file_is_created_with_a_blank_for_every_needed_value(project):
    values = check_azure.read_values()
    assert (project / "azure.env").exists()
    assert set(values) == {name for connection in check_azure.CONNECTIONS for name in connection.needs}
    assert not any(values.values())


def test_values_survive_notepad_quotes_and_spaces(project):
    text = ' AZURE_SEARCH_ENDPOINT = "https://x.search.windows.net/" \r\n'
    text += "AZURE_AI_ENDPOINT=x.cognitiveservices.azure.com\r\n"
    values = fill(project, text, "utf-8-sig")
    assert values["AZURE_SEARCH_ENDPOINT"] == "https://x.search.windows.net"
    assert values["AZURE_AI_ENDPOINT"] == "https://x.openai.azure.com/openai/v1/"


def test_only_complete_services_are_switched(project):
    fill(project, SEARCH + "AZURE_CONTENT_SAFETY_KEY=key-2\n")
    assert setting(project, "knowledge-service", "SEARCH_PROVIDER") == "azure"
    assert setting(project, "knowledge-service", "SEARCH_API_KEY") == "key-1"
    assert setting(project, "agent-orchestration-service", "CONTENT_SAFETY_PROVIDER") == "rules"


def test_emptied_values_restore_the_stand_in_and_leave_other_settings(project):
    fill(project, SEARCH)
    file = project / "services" / "knowledge-service" / ".env"
    file.write_text(file.read_text().replace("EMBEDDING_PROVIDER=hashing", "EMBEDDING_PROVIDER=openai_compatible"))
    fill(project, "")
    assert setting(project, "knowledge-service", "SEARCH_PROVIDER") == "local"
    assert setting(project, "knowledge-service", "SEARCH_API_KEY") == ""
    assert setting(project, "knowledge-service", "EMBEDDING_PROVIDER") == "openai_compatible"


def test_every_written_setting_exists_in_the_service(project):
    for connection in check_azure.CONNECTIONS:
        for service, settings in connection.settings.items():
            for name in settings:
                setting(project, service, name)


def test_a_failed_check_does_not_show_the_key(project, monkeypatch):
    values = fill(project, SEARCH)
    output = '{"type": "HttpResponseError", "status": 403, "message": "key-1 was refused"}\n'
    result = subprocess.CompletedProcess([], 1, stdout=output, stderr="")
    monkeypatch.setattr(check_azure.subprocess, "run", lambda *a, **k: result)
    (project / "samples").mkdir()
    (project / "samples" / "a.pdf").touch()
    connection = next(c for c in check_azure.CONNECTIONS if c.name == "Azure AI Search")
    problem = check_azure.check(connection, values)
    assert "admin key" in problem
    assert "key-1" not in problem


@pytest.mark.skipif(not (ROOT / ".git").exists() or not shutil.which("git"), reason="needs Git")
def test_git_ignores_the_files_with_keys():
    files = ["azure.env", "azure.env.txt", "services/knowledge-service/.env", "data/azure-applied.json"]
    result = subprocess.run(["git", "check-ignore", *files], cwd=ROOT, capture_output=True, text=True, check=False)
    assert result.stdout.split() == files
    example = subprocess.run(["git", "check-ignore", "azure.env.example"], cwd=ROOT, check=False)
    assert example.returncode == 1
