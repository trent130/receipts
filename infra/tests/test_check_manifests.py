"""Tests for the deployment manifest checker."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

INFRA = Path(__file__).resolve().parents[1]
ROOT = INFRA.parent
sys.path.insert(0, str(INFRA / "tools"))

import check_manifests  # noqa: E402


def copy_project(tmp_path: Path) -> Path:
    target = tmp_path / "project"
    shutil.copytree(INFRA, target / "infra", ignore=shutil.ignore_patterns("tests", "__pycache__"))
    shutil.copytree(ROOT / "make", target / "make", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(
        ROOT / ".github", target / ".github", ignore=shutil.ignore_patterns("__pycache__")
    )
    return target


def errors(root: Path) -> list[str]:
    return [
        f"{finding.path}: {finding.message}"
        for finding in check_manifests.check_manifests(root)
        if finding.level == "error"
    ]


def test_repository_manifests_pass():
    assert errors(ROOT) == []


def test_missing_service_in_azure_yaml_is_an_error(tmp_path):
    root = copy_project(tmp_path)
    azure_yaml = root / "infra" / "azure.yaml"
    text = azure_yaml.read_text(encoding="utf-8")
    start = text.index("  web:")
    end = text.index("  generator:")
    azure_yaml.write_text(text[:start] + text[end:], encoding="utf-8")
    assert any("missing services: web" in error for error in errors(root))


def test_missing_dockerfile_is_an_error(tmp_path):
    root = copy_project(tmp_path)
    (root / "infra" / "docker" / "stats.Dockerfile").unlink()
    assert any("stats.Dockerfile" in error for error in errors(root))


def test_dockerfile_running_as_root_is_an_error(tmp_path):
    root = copy_project(tmp_path)
    path = root / "infra" / "docker" / "api.Dockerfile"
    path.write_text(
        path.read_text(encoding="utf-8").replace("USER 65532:65532", "USER root"),
        encoding="utf-8",
    )
    assert any("runs as root" in error for error in errors(root))


def test_workbook_missing_metric_is_an_error(tmp_path):
    root = copy_project(tmp_path)
    path = root / "infra" / "monitoring" / "workbook.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    text = json.dumps(document).replace("receipts_judge_available", "something_else")
    path.write_text(text, encoding="utf-8")
    assert any("receipts_judge_available" in error for error in errors(root))


def test_judge_must_not_share_the_narrator_model(tmp_path):
    root = copy_project(tmp_path)
    path = root / "infra" / "main.parameters.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    deployments = document["parameters"]["modelDeployments"]["value"]
    narrator = next(item for item in deployments if item["deploymentName"] == "narrator")
    judge = next(item for item in deployments if item["deploymentName"] == "judge")
    judge["modelName"] = narrator["modelName"]
    path.write_text(json.dumps(document), encoding="utf-8")
    assert any("stronger model" in error for error in errors(root))


def test_accept_target_must_run_offline_checks(tmp_path):
    root = copy_project(tmp_path)
    path = root / "make" / "lane-azure.mk"
    path.write_text(
        path.read_text(encoding="utf-8").replace("check_bicep.py", "nothing.py"),
        encoding="utf-8",
    )
    assert any("offline Bicep" in error for error in errors(root))


def test_cd_without_oidc_is_an_error(tmp_path):
    root = copy_project(tmp_path)
    path = root / ".github" / "workflows" / "cd.yml"
    path.write_text(
        path.read_text(encoding="utf-8").replace("id-token: write", "id-token: none"),
        encoding="utf-8",
    )
    assert any("OIDC" in error for error in errors(root))


def test_cd_with_stored_secret_is_an_error(tmp_path):
    root = copy_project(tmp_path)
    path = root / ".github" / "workflows" / "cd.yml"
    path.write_text(
        path.read_text(encoding="utf-8") + "\n# ${{ secrets.AZURE_CREDENTIALS }}\n",
        encoding="utf-8",
    )
    assert any("stored secrets" in error for error in errors(root))


def test_cd_without_smoke_test_is_an_error(tmp_path):
    root = copy_project(tmp_path)
    path = root / ".github" / "workflows" / "cd.yml"
    path.write_text(
        path.read_text(encoding="utf-8").replace("scripts/smoke.py", "scripts/other.py"),
        encoding="utf-8",
    )
    assert any("smoke test" in error for error in errors(root))


def test_cd_without_database_bootstrap_is_an_error(tmp_path):
    root = copy_project(tmp_path)
    path = root / ".github" / "workflows" / "cd.yml"
    path.write_text(
        path.read_text(encoding="utf-8").replace("scripts/postdeploy.py", "scripts/other.py"),
        encoding="utf-8",
    )
    assert any("database bootstrap" in error for error in errors(root))
