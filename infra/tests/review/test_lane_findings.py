"""Lane-review tests for findings in .agent/REVIEW-lane.md.

Written by the independent lane reviewer. Each test pins a behavior the lane
must fix (or justify in the review file); none of them is satisfied by the
current code. They are static checks over the committed Bicep/YAML because
`az bicep build` and `azd` cannot run in this environment.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

INFRA = Path(__file__).resolve().parents[2]
ROOT = INFRA.parent
sys.path.insert(0, str(INFRA / "tools"))

import check_bicep  # noqa: E402


def service_order() -> list[str]:
    """Service names in the order apps.bicep builds the `services` array."""
    text = (INFRA / "apps.bicep").read_text(encoding="utf-8")
    api = [
        name
        for name, _ in check_bicep._object_blocks(
            check_bicep._section(text, r"var\s+apiSpec\s*=", "{")
        )
    ]
    workers = [
        name
        for name, _ in check_bicep._object_blocks(
            check_bicep._section(text, r"var\s+workerSpecs\s*=", "[")
        )
    ]
    return api + workers


def test_web_url_output_points_at_the_web_app():
    """F1: webUrl must use the web app's fqdn, not the last service in the array."""
    apps = (INFRA / "apps.bicep").read_text(encoding="utf-8")
    order = service_order()
    web_index = order.index("web")
    match = re.search(
        r"output\s+webUrl\s+string\s*=\s*helloWorld\s*\?\s*''\s*:\s*"
        r"'https://\$\{app\[(.+?)\]\.outputs\.fqdn\}'",
        apps,
    )
    assert match, "webUrl output not found in apps.bicep"
    expression = match.group(1).strip()
    if expression.isdigit():
        index = int(expression)
    else:
        length_minus = re.fullmatch(r"length\(services\)\s*-\s*(\d+)", expression)
        assert length_minus, f"unrecognised index expression: {expression!r}"
        index = len(order) - int(length_minus.group(1))
    assert index == web_index, (
        f"webUrl uses app[{index}] = {order[index]!r}, but web is app[{web_index}]"
    )


def test_zero_replica_workers_have_a_scale_trigger():
    """F2: a worker with minReplicas 0 and no ingress/Event Hub rule can never start."""
    text = (INFRA / "apps.bicep").read_text(encoding="utf-8")
    blocks = dict(
        check_bicep._object_blocks(check_bicep._section(text, r"var\s+workerSpecs\s*=", "["))
    )
    assert blocks
    for name, block in blocks.items():
        min_replicas = re.search(r"minReplicas:\s*(\w+)", block)
        if not min_replicas or min_replicas.group(1) != "0":
            continue
        topic = re.search(r"topic:\s*'([^']*)'", block)
        ingress = re.search(r"ingress:\s*(true|false)", block)
        has_trigger = bool(topic and topic.group(1)) or bool(ingress and ingress.group(1) == "true")
        assert has_trigger, (
            f"{name} has minReplicas 0 but no ingress and no Event Hubs scale rule; "
            "it scales to zero with nothing that can wake it"
        )


def test_docker_contexts_resolve_to_the_repository_root():
    """F3: azd resolves docker.context relative to the service path; '..' escapes the repo."""
    text = (INFRA / "azure.yaml").read_text(encoding="utf-8")
    parts = re.split(r"(?m)^  (\w+):\s*$", text)[1:]
    checked = 0
    for name, block in zip(parts[0::2], parts[1::2], strict=False):
        project = re.search(r"(?m)^\s+project:\s*(\S+)\s*$", block)
        context = re.search(r"(?m)^\s+context:\s*(\S+)\s*$", block)
        if project is None or context is None:
            continue
        service_path = (INFRA / project.group(1)).resolve()
        context_path = (service_path / context.group(1)).resolve()
        assert context_path == ROOT, (
            f"{name}: docker context {context.group(1)!r} resolves to {context_path}, "
            f"not the repository root {ROOT}"
        )
        checked += 1
    assert checked == 7, f"expected 7 services with a docker context, checked {checked}"


def test_cd_referenced_outputs_exist_with_the_same_case():
    """F4: azd env keys are case-sensitive and keep the Bicep output name."""
    cd = (ROOT / ".github" / "workflows" / "cd.yml").read_text(encoding="utf-8")
    main = (INFRA / "main.bicep").read_text(encoding="utf-8")
    outputs = set(re.findall(r"(?m)^output\s+(\w+)\s+", main))
    referenced = set(re.findall(r"azd env get-value ([A-Za-z0-9_]+)", cd))
    missing = referenced - outputs
    assert not missing, (
        f"cd.yml reads {sorted(missing)} but main.bicep only outputs {sorted(outputs)}; "
        "azd stores outputs under their exact Bicep name"
    )
