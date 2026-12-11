"""Offline checks for the deployment manifests: azd project, Dockerfiles,
Bicep parameter file and the operations workbook.

These are static checks only. `azd` is not required; anything that needs a
deployed environment is handled by the smoke test and skips without one.
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass
from pathlib import Path

EXPECTED_SERVICES = ("api", "web", "generator", "stats", "verifier", "agents", "overlay")
PYTHON_SERVICES = ("api", "generator", "stats", "verifier", "agents", "overlay")
REQUIRED_WORKBOOK_METRICS = (
    "receipts_documents_published_total",
    "receipts_documents_rejected_total",
    "receipts_documents_deadlettered_total",
    "receipts_verdicts_total",
    "receipts_overlay_latency_ms",
    "receipts_judge_available",
)


@dataclass(frozen=True)
class Finding:
    level: str
    check: str
    path: str
    message: str


def check_azure_yaml(infra: Path, findings: list[Finding]) -> None:
    path = infra / "azure.yaml"
    if not path.is_file():
        findings.append(Finding("error", "azd", "azure.yaml", "missing azure.yaml"))
        return
    text = path.read_text(encoding="utf-8")
    if not re.search(r"(?m)^name:\s*receipts\s*$", text):
        findings.append(Finding("error", "azd", "azure.yaml", "project name must be receipts"))
    if "provider: bicep" not in text or not re.search(r"(?m)^\s*path:\s*\.\s*$", text):
        findings.append(
            Finding("error", "azd", "azure.yaml", "infra provider bicep with path . required")
        )
    services = set(re.findall(r"(?m)^  (\w+):\s*$", text))
    missing = sorted(set(EXPECTED_SERVICES) - services)
    if missing:
        findings.append(
            Finding("error", "azd", "azure.yaml", f"missing services: {', '.join(missing)}")
        )
    for match in re.finditer(r"(?m)^\s+path:\s*(infra/docker/[\w.-]+\.Dockerfile)\s*$", text):
        if not (infra.parent / match.group(1)).is_file():
            findings.append(
                Finding(
                    "error", "azd", "azure.yaml", f"dockerfile does not exist: {match.group(1)}"
                )
            )
    if "host: containerapp" not in text:
        findings.append(
            Finding("error", "azd", "azure.yaml", "services must use host: containerapp")
        )


def check_parameters(infra: Path, findings: list[Finding]) -> None:
    path = infra / "main.parameters.json"
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        findings.append(
            Finding("error", "parameters", "main.parameters.json", f"invalid JSON: {exc}")
        )
        return
    parameters = document.get("parameters", {})
    for required in (
        "location",
        "environmentName",
        "modelAnalystDeployment",
        "modelNarratorDeployment",
        "modelJudgeDeployment",
        "modelTranslatorDeployment",
        "modelDeployments",
        "budgetAmountUsd",
        "budgetContactEmails",
    ):
        if required not in parameters:
            findings.append(
                Finding(
                    "error", "parameters", "main.parameters.json", f"missing parameter {required}"
                )
            )
    deployments = parameters.get("modelDeployments", {}).get("value", [])
    names = {entry.get("deploymentName") for entry in deployments}
    for expected in ("analyst", "narrator", "judge", "translator"):
        if expected not in names:
            findings.append(
                Finding(
                    "error",
                    "parameters",
                    "main.parameters.json",
                    f"missing model deployment {expected}",
                )
            )
    judge = next((entry for entry in deployments if entry.get("deploymentName") == "judge"), {})
    narrator = next(
        (entry for entry in deployments if entry.get("deploymentName") == "narrator"), {}
    )
    if judge and narrator and judge.get("modelName") == narrator.get("modelName"):
        findings.append(
            Finding(
                "error",
                "parameters",
                "main.parameters.json",
                "judge must use a stronger model than narrator to avoid correlated errors",
            )
        )


def check_workbook(infra: Path, findings: list[Finding]) -> None:
    path = infra / "monitoring" / "workbook.json"
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        findings.append(
            Finding("error", "workbook", "monitoring/workbook.json", f"invalid JSON: {exc}")
        )
        return
    if not document.get("items"):
        findings.append(
            Finding("error", "workbook", "monitoring/workbook.json", "workbook has no items")
        )
    text = json.dumps(document)
    for metric in REQUIRED_WORKBOOK_METRICS:
        if metric not in text:
            findings.append(
                Finding("error", "workbook", "monitoring/workbook.json", f"missing metric {metric}")
            )


def check_dockerfiles(infra: Path, findings: list[Finding]) -> None:
    docker_dir = infra / "docker"
    for service in PYTHON_SERVICES:
        path = docker_dir / f"{service}.Dockerfile"
        if not path.is_file():
            findings.append(Finding("error", "docker", f"docker/{service}.Dockerfile", "missing"))
            continue
        text = path.read_text(encoding="utf-8")
        checks = {
            f"COPY services/{service}": "does not copy its service",
            f"pip install ./services/{service}": "does not install its service",
            f'CMD ["python", "-m", "{service}"]': "does not start the service module",
            "USER 65532": "does not run as a non-root user",
            "pip install .": "does not install the shared foundation",
        }
        for needle, message in checks.items():
            if needle not in text:
                findings.append(Finding("error", "docker", path.name, message))
        if re.search(r"(?im)^USER\s+(root|0)\s*$", text):
            findings.append(Finding("error", "docker", path.name, "runs as root"))
    web = docker_dir / "web.Dockerfile"
    if not web.is_file():
        findings.append(Finding("error", "docker", "docker/web.Dockerfile", "missing"))
    else:
        text = web.read_text(encoding="utf-8")
        for needle in ("apps/web", "npm run build", "nginx"):
            if needle not in text:
                findings.append(Finding("error", "docker", web.name, f"missing {needle}"))


def check_accept_target(root: Path, findings: list[Finding]) -> None:
    path = root / "make" / "lane-azure.mk"
    if not path.is_file():
        findings.append(Finding("error", "accept", "make/lane-azure.mk", "missing"))
        return
    text = path.read_text(encoding="utf-8")
    if not re.search(r"(?m)^accept-azure:", text):
        findings.append(Finding("error", "accept", "make/lane-azure.mk", "no accept-azure target"))
    if "infra/tools/check_bicep.py" not in text or "infra/tools/check_grants.py" not in text:
        findings.append(
            Finding(
                "error",
                "accept",
                "make/lane-azure.mk",
                "accept-azure must run the offline Bicep and grants checks",
            )
        )


def check_cd_workflow(root: Path, findings: list[Finding]) -> None:
    path = root / ".github" / "workflows" / "cd.yml"
    if not path.is_file():
        findings.append(Finding("error", "cd", ".github/workflows/cd.yml", "missing"))
        return
    text = path.read_text(encoding="utf-8")
    required = {
        "workflow_dispatch:": "manual trigger missing",
        "tags:": "tag trigger missing",
        "id-token: write": "OIDC permission missing",
        "azure/login@": "azure login step missing",
        "client-id: ${{ vars.AZURE_CLIENT_ID }}": "federated client id missing",
        "az bicep build": "bicep build missing",
        "az bicep lint": "bicep lint missing",
        "scripts/smoke.py": "smoke test missing",
        "scripts/postdeploy.py": "database bootstrap missing before the smoke test",
        "azd up": "azd deployment missing",
    }
    for needle, message in required.items():
        if needle not in text:
            findings.append(Finding("error", "cd", ".github/workflows/cd.yml", message))
    if re.search(r"\bsecrets\.", text):
        findings.append(
            Finding(
                "error",
                "cd",
                ".github/workflows/cd.yml",
                "stored secrets are not allowed; use OIDC federated credentials",
            )
        )


def check_manifests(root: Path) -> list[Finding]:
    infra = root / "infra"
    findings: list[Finding] = []
    check_azure_yaml(infra, findings)
    check_parameters(infra, findings)
    check_workbook(infra, findings)
    check_dockerfiles(infra, findings)
    check_accept_target(root, findings)
    check_cd_workflow(root, findings)
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("root", nargs="?", default=".", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    findings = check_manifests(args.root.resolve())
    if args.json:
        print(json.dumps([finding.__dict__ for finding in findings], indent=2))
    else:
        for finding in findings:
            print(f"{finding.level}: {finding.path}: {finding.message} [{finding.check}]")
        errors = sum(1 for finding in findings if finding.level == "error")
        print(f"manifest checks: {len(findings)} finding(s), {errors} error(s)")
    return 1 if any(finding.level == "error" for finding in findings) else 0


if __name__ == "__main__":
    raise SystemExit(main())
