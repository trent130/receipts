"""Tests for the offline Bicep checker.

The real compiler is `az bicep build`; these tests pin the structural checks
that run without Azure CLI and prove each check can fail.
"""

from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

INFRA = Path(__file__).resolve().parents[1]
ROOT = INFRA.parent
sys.path.insert(0, str(INFRA / "tools"))

import check_bicep  # noqa: E402

SERVICE_FILES = (
    "services/common/src/receipts_common/store/migrations/002_grants.sql",
    "services/common/src/receipts_common/store/postgres.py",
)


def copy_infra(tmp_path: Path) -> Path:
    target = tmp_path / "infra"
    shutil.copytree(INFRA, target, ignore=shutil.ignore_patterns("tests", "__pycache__"))
    for relative in SERVICE_FILES:
        destination = tmp_path / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(INFRA.parent / relative, destination)
    return target


def errors(findings) -> list[str]:
    return [
        f"{finding.path}: {finding.message}" for finding in findings if finding.level == "error"
    ]


def test_repository_infra_has_no_errors():
    findings = check_bicep.check_bicep(INFRA)
    assert errors(findings) == []


def test_unbalanced_delimiters_is_an_error(tmp_path):
    infra = copy_infra(tmp_path)
    network = infra / "network.bicep"
    network.write_text(
        network.read_text(encoding="utf-8") + "\nresource broken 'x@2020-01-01' = {\n",
        encoding="utf-8",
    )
    assert any("unclosed" in error for error in errors(check_bicep.check_bicep(infra)))


def test_missing_module_file_is_an_error(tmp_path):
    infra = copy_infra(tmp_path)
    (infra / "network.bicep").unlink()
    assert any(
        "missing ./network.bicep" in error for error in errors(check_bicep.check_bicep(infra))
    )


def test_unreachable_bicep_file_is_an_error(tmp_path):
    infra = copy_infra(tmp_path)
    (infra / "orphan.bicep").write_text("param x string\n", encoding="utf-8")
    assert any("not reachable" in error for error in errors(check_bicep.check_bicep(infra)))


def test_secret_literal_is_an_error(tmp_path):
    infra = copy_infra(tmp_path)
    data = infra / "data.bicep"
    data.write_text(
        data.read_text(encoding="utf-8")
        + "\nvar leaked = 'DefaultEndpointsProtocol=https;AccountKey=abc123'\n",
        encoding="utf-8",
    )
    assert any(
        "secret-scan" in str(finding.check)
        for finding in check_bicep.check_bicep(infra)
        if finding.level == "error"
    )


def test_unapproved_role_assignment_is_an_error(tmp_path):
    infra = copy_infra(tmp_path)
    apps = infra / "apps.bicep"
    apps.write_text(
        apps.read_text(encoding="utf-8").replace(
            "var acrPullRole = '7f951dda-4ed3-4680-a7ca-43fe172d538d'",
            "var acrPullRole = '8e3af657-a8ff-443c-a75c-2fe8c4bcb635'",
        ),
        encoding="utf-8",
    )
    assert any(
        "role-allowlist" in str(finding.check)
        for finding in check_bicep.check_bicep(infra)
        if finding.level == "error"
    )


def test_missing_project_tag_is_an_error(tmp_path):
    infra = copy_infra(tmp_path)
    main = infra / "main.bicep"
    main.write_text(
        main.read_text(encoding="utf-8").replace(
            "project: projectName", "project: 'something-else'"
        ),
        encoding="utf-8",
    )
    assert any("project: projectName" in error for error in errors(check_bicep.check_bicep(infra)))


def test_worker_without_consumer_group_is_an_error(tmp_path):
    infra = copy_infra(tmp_path)
    apps = infra / "apps.bicep"
    text = apps.read_text(encoding="utf-8")
    marker = "name: 'stats'"
    start = text.index(marker)
    end = text.index("}", start)
    block = text[start:end]
    apps.write_text(
        text[:start] + block.replace("consumerGroup: 'stats'", "consumerGroup: ''") + text[end:],
        encoding="utf-8",
    )
    assert any(
        "without a consumer group" in error for error in errors(check_bicep.check_bicep(infra))
    )


def test_missing_hub_is_an_error(tmp_path):
    infra = copy_infra(tmp_path)
    messaging = infra / "messaging.bicep"
    text = messaging.read_text(encoding="utf-8")
    start = text.index("name: 'recaps'")
    end = text.index("}", start) + 1
    messaging.write_text(text[:start] + text[end:], encoding="utf-8")
    assert any("missing hub recaps" in error for error in errors(check_bicep.check_bicep(infra)))


def test_missing_notices_hub_is_an_error(tmp_path):
    infra = copy_infra(tmp_path)
    messaging = infra / "messaging.bicep"
    text = messaging.read_text(encoding="utf-8")
    start = text.index("name: 'notices'")
    end = text.index("}", start) + 1
    messaging.write_text(text[:start] + text[end:], encoding="utf-8")
    assert any("missing hub notices" in error for error in errors(check_bicep.check_bicep(infra)))


def test_notices_hub_has_the_overlay_consumer_group():
    text = (INFRA / "messaging.bicep").read_text(encoding="utf-8")
    start = text.index("name: 'notices'")
    block = text[start : text.index("}", start)]
    assert "groups: ['overlay']" in block


def test_api_must_not_scale_on_a_topic(tmp_path):
    infra = copy_infra(tmp_path)
    apps = infra / "apps.bicep"
    text = apps.read_text(encoding="utf-8")
    start = text.index("var apiSpec = {")
    end = text.index("}", start)
    apps.write_text(
        text[:start] + text[start:end].replace("topic: ''", "topic: 'events'") + text[end:],
        encoding="utf-8",
    )
    assert any(
        "api must not scale on a topic" in error for error in errors(check_bicep.check_bicep(infra))
    )


def test_unreviewed_sku_is_an_error(tmp_path):
    infra = copy_infra(tmp_path)
    apps = infra / "apps.bicep"
    apps.write_text(
        apps.read_text(encoding="utf-8").replace(
            "sku: {\n    name: 'Basic'\n  }", "sku: {\n    name: 'Premium'\n  }", 1
        ),
        encoding="utf-8",
    )
    assert any("unreviewed SKU" in error for error in errors(check_bicep.check_bicep(infra)))


def test_event_hubs_capacity_above_one_is_an_error(tmp_path):
    infra = copy_infra(tmp_path)
    messaging = infra / "messaging.bicep"
    messaging.write_text(
        messaging.read_text(encoding="utf-8").replace("capacity: 1", "capacity: 4"),
        encoding="utf-8",
    )
    assert any("1 TU" in error for error in errors(check_bicep.check_bicep(infra)))


def test_auto_inflate_is_an_error(tmp_path):
    infra = copy_infra(tmp_path)
    messaging = infra / "messaging.bicep"
    messaging.write_text(
        messaging.read_text(encoding="utf-8").replace(
            "isAutoInflateEnabled: false", "isAutoInflateEnabled: true"
        ),
        encoding="utf-8",
    )
    assert any("auto-inflate" in error for error in errors(check_bicep.check_bicep(infra)))


def test_missing_budget_threshold_is_an_error(tmp_path):
    infra = copy_infra(tmp_path)
    main = infra / "main.bicep"
    main.write_text(
        main.read_text(encoding="utf-8").replace("threshold: 80", "threshold: 50"),
        encoding="utf-8",
    )
    assert any("threshold" in error for error in errors(check_bicep.check_bicep(infra)))


def test_postgres_high_availability_is_an_error(tmp_path):
    infra = copy_infra(tmp_path)
    data = infra / "data.bicep"
    data.write_text(
        data.read_text(encoding="utf-8").replace("mode: 'Disabled'", "mode: 'ZoneRedundant'"),
        encoding="utf-8",
    )
    assert any("high availability" in error for error in errors(check_bicep.check_bicep(infra)))


def test_undeclared_module_parameter_is_an_error(tmp_path):
    infra = copy_infra(tmp_path)
    main = infra / "main.bicep"
    text = main.read_text(encoding="utf-8")
    anchor = "    dataSubnetId: network.outputs.dataSubnetId\n"
    main.write_text(text.replace(anchor, anchor + "    bogusParameter: 1\n", 1), encoding="utf-8")
    assert any(
        "undeclared parameter bogusParameter" in error
        for error in errors(check_bicep.check_bicep(infra))
    )


def test_missing_required_module_parameter_is_an_error(tmp_path):
    infra = copy_infra(tmp_path)
    main = infra / "main.bicep"
    text = main.read_text(encoding="utf-8")
    main.write_text(
        text.replace("    dataSubnetId: network.outputs.dataSubnetId\n", "", 1),
        encoding="utf-8",
    )
    assert any(
        "misses required parameter dataSubnetId" in error
        for error in errors(check_bicep.check_bicep(infra))
    )


def test_unknown_module_output_is_an_error(tmp_path):
    infra = copy_infra(tmp_path)
    main = infra / "main.bicep"
    text = main.read_text(encoding="utf-8")
    main.write_text(
        text.replace("apps.outputs.apiBaseUrl", "apps.outputs.notAnOutput", 1), encoding="utf-8"
    )
    assert any(
        "has no output notAnOutput" in error for error in errors(check_bicep.check_bicep(infra))
    )


def test_web_url_index_must_point_at_web(tmp_path):
    infra = copy_infra(tmp_path)
    apps = infra / "apps.bicep"
    apps.write_text(
        apps.read_text(encoding="utf-8").replace("app[1].outputs.fqdn", "app[0].outputs.fqdn"),
        encoding="utf-8",
    )
    assert any("webUrl indexes" in error for error in errors(check_bicep.check_bicep(infra)))


def test_worker_with_a_trigger_must_scale_to_zero(tmp_path):
    infra = copy_infra(tmp_path)
    apps = infra / "apps.bicep"
    text = apps.read_text(encoding="utf-8")
    marker = "name: 'stats'"
    start = text.index(marker)
    end = text.index("}", start)
    block = text[start:end]
    apps.write_text(
        text[:start] + block.replace("minReplicas: 0", "minReplicas: 2") + text[end:],
        encoding="utf-8",
    )
    assert any("must scale to zero" in error for error in errors(check_bicep.check_bicep(infra)))


def test_missing_postgres_user_wiring_is_an_error(tmp_path):
    infra = copy_infra(tmp_path)
    apps = infra / "apps.bicep"
    text = apps.read_text(encoding="utf-8")
    block = """  {
    // The runtime role mapped to this identity's object id by postdeploy.py.
    name: 'POSTGRES_USER'
    value: 'receipts_app'
  }
"""
    assert block in text
    apps.write_text(text.replace(block, ""), encoding="utf-8")
    assert any("POSTGRES_USER" in error for error in errors(check_bicep.check_bicep(infra)))


def test_postgres_admin_principal_type_accepts_an_empty_mapping():
    """R3: an unset repo variable reaches data.bicep as '' and must not fail @allowed."""
    data = (INFRA / "data.bicep").read_text(encoding="utf-8")
    cd = (ROOT / ".github" / "workflows" / "cd.yml").read_text(encoding="utf-8")
    assert not re.search(r"@allowed\([\s\S]*?\)\s*param postgresAdminPrincipalType", data)
    assert "empty(postgresAdminPrincipalType) ? 'User'" in data
    assert "vars.POSTGRES_ADMIN_PRINCIPAL_TYPE || 'User'" in cd


def test_store_env_lookup_is_required_structurally(tmp_path):
    """R4: removing the real lookup must fail even though messages mention POSTGRES_USER."""
    infra = copy_infra(tmp_path)
    store = tmp_path / "services/common/src/receipts_common/store/postgres.py"
    text = store.read_text(encoding="utf-8")
    assert 'os.environ.get("POSTGRES_USER", "")' in text
    store.write_text(text.replace('os.environ.get("POSTGRES_USER", "")', '""'), encoding="utf-8")
    assert any(
        "does not read POSTGRES_USER from the environment" in error
        for error in errors(check_bicep.check_bicep(infra))
    )
