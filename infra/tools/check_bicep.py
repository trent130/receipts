"""Offline structural checks for the Receipts Bicep deployment.

`az bicep build` is the real compiler and remains the acceptance step when the
Azure CLI is available. This checker runs without it and catches the class of
mistakes that would otherwise only surface at deploy time:

- unbalanced delimiters after comments and strings are removed,
- a module that references a missing file, or a file not reachable from main,
- missing concern modules or missing tag propagation,
- literal keys/connection strings in Bicep,
- role assignments outside the approved data-plane allowlist,
- missing Event Hubs topics, or worker apps without a consumer group,
- a missing cost budget or the required project tag.

Exit code is 1 when any error-level finding exists.
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass
from pathlib import Path

PROJECT_TAG = "project: projectName"
REQUIRED_CONCERN_MODULES = ("monitoring", "network", "data", "messaging", "ai", "apps")
REQUIRED_HUBS = (
    "events",
    "snapshots",
    "notices",
    "claims",
    "verdicts",
    "overlays",
    "matchstate",
    "recaps",
    "deadletter",
)

# Data-plane roles only. Control-plane roles (Owner, Contributor, User Access
# Administrator) must never be assigned to the service identities.
APPROVED_ROLE_IDS = {
    "acrPullRole": "7f951dda-4ed3-4680-a7ca-43fe172d538d",
    "keyVaultSecretsUserRole": "4633458b-17de-408a-b874-0445c86b69e6",
    "eventHubsSenderRole": "2b629674-e913-4c01-ae53-ef4638d8f975",
    "eventHubsReceiverRole": "a638d3c7-ab3a-418d-83e6-5f17a39d4fde",
    "storageBlobDataContributorRole": "ba92f5b4-2d11-453d-a403-e96b0029c9fe",
    "monitoringMetricsPublisherRole": "3913510d-42f4-4e42-8a64-420c390055eb",
    "azureAiDeveloperRole": "64702f94-c441-49e6-a78b-ef80e0188fee",
    "cognitiveServicesOpenAiUserRole": "5e0bd9bd-7b93-4f28-af87-19fc36ad61bd",
}

SECRET_PATTERNS = (
    (re.compile(r"(?i)(accountkey|sharedaccesskey|sharedaccesssignature)\s*="), "storage/SAS key"),
    (
        re.compile(r"(?i)\b(password|pwd|apikey|api_key|clientsecret)\s*[:=]\s*'[^']"),
        "literal credential",
    ),
    (re.compile(r"(?i)(endpoint=(sb|https?)://|;entitypath=)"), "connection string"),
    (re.compile(r"(?i)instrumentationkey\s*[:=]\s*'[0-9a-f-]{8,}"), "instrumentation key"),
)

GUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")

# Resources that do not expose a tags property (or are references to one).
UNTAGGED_RESOURCE_TYPES = (
    "Microsoft.Authorization/roleAssignments",
    "Microsoft.Consumption/budgets",
    "Microsoft.Insights/diagnosticSettings",
)


@dataclass(frozen=True)
class Finding:
    level: str  # error | warning
    check: str
    path: str
    message: str


def _strip_non_code(text: str) -> str:
    """Replace comments and string literals with spaces, keeping newlines."""
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            while i < n and text[i] != "\n":
                out.append(" ")
                i += 1
        elif ch == "/" and i + 1 < n and text[i + 1] == "*":
            out.append("  ")
            i += 2
            while i < n and not (text[i] == "*" and i + 1 < n and text[i + 1] == "/"):
                out.append("\n" if text[i] == "\n" else " ")
                i += 1
            if i < n:
                out.append("  ")
                i += 2
        elif ch == "'":
            if text.startswith("'''", i):
                out.append("   ")
                i += 3
                while i < n and not text.startswith("'''", i):
                    out.append("\n" if text[i] == "\n" else " ")
                    i += 1
                if i < n:
                    out.append("   ")
                    i += 3
                continue
            out.append(" ")
            i += 1
            while i < n:
                if text[i] == "\\" and i + 1 < n:
                    out.append("  ")
                    i += 2
                    continue
                if text[i] == "'":
                    out.append(" ")
                    i += 1
                    break
                out.append("\n" if text[i] == "\n" else " ")
                i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _matching_brace(stripped: str, start: int) -> int:
    """Return the index of the closing brace matching the one at `start`."""
    depth = 0
    for index in range(start, len(stripped)):
        if stripped[index] == "{":
            depth += 1
        elif stripped[index] == "}":
            depth -= 1
            if depth == 0:
                return index
    return -1


def check_delimiters(path: Path, findings: list[Finding]) -> None:
    stripped = _strip_non_code(path.read_text(encoding="utf-8"))
    pairs = {")": "(", "]": "[", "}": "{"}
    stack: list[tuple[str, int]] = []
    for index, ch in enumerate(stripped):
        if ch in "([{":
            stack.append((ch, index))
        elif ch in ")]}":
            if not stack or stack[-1][0] != pairs[ch]:
                findings.append(
                    Finding(
                        "error", "delimiters", path.name, f"unexpected {ch!r} at offset {index}"
                    )
                )
                return
            stack.pop()
    if stack:
        opener, offset = stack[-1]
        findings.append(
            Finding("error", "delimiters", path.name, f"unclosed {opener!r} at offset {offset}")
        )


def check_modules(path: Path, findings: list[Finding]) -> set[Path]:
    text = path.read_text(encoding="utf-8")
    referenced: set[Path] = set()
    for match in re.finditer(r"(?m)^\s*module\s+(\w+)\s+'([^']+)'\s*=", text):
        name, target = match.group(1), match.group(2)
        resolved = (path.parent / target).resolve()
        if not resolved.is_file():
            findings.append(
                Finding(
                    "error", "module-graph", path.name, f"module {name} references missing {target}"
                )
            )
        else:
            referenced.add(resolved)
    return referenced


def check_module_graph(infra: Path, findings: list[Finding]) -> None:
    main = infra / "main.bicep"
    seen: set[Path] = set()
    pending = [main.resolve()]
    while pending:
        current = pending.pop()
        if current in seen or not current.is_file():
            continue
        seen.add(current)
        pending.extend(check_modules(current, findings))
    for path in sorted(infra.glob("*.bicep")):
        if path.resolve() not in seen:
            findings.append(
                Finding("error", "module-graph", path.name, "not reachable from main.bicep")
            )


def check_composition(infra: Path, findings: list[Finding]) -> None:
    text = (infra / "main.bicep").read_text(encoding="utf-8")
    for concern in REQUIRED_CONCERN_MODULES:
        if not re.search(rf"(?m)^\s*module\s+{concern}\s+'\./{concern}\.bicep'", text):
            findings.append(
                Finding("error", "composition", "main.bicep", f"missing concern module {concern}")
            )
    if "targetScope = 'resourceGroup'" not in text:
        findings.append(
            Finding("error", "composition", "main.bicep", "targetScope must be resourceGroup")
        )
    if "project: projectName" not in text:
        findings.append(
            Finding(
                "error",
                "cost-tags",
                "main.bicep",
                "resource tags must include project: projectName",
            )
        )
    if "Microsoft.Consumption/budgets" not in text:
        findings.append(Finding("error", "cost-budget", "main.bicep", "no cost budget resource"))


def check_tags(path: Path, findings: list[Finding]) -> None:
    text = path.read_text(encoding="utf-8")
    stripped = _strip_non_code(text)
    for match in re.finditer(
        r"(?m)^\s*resource\s+(\w+)\s+'([^']+)'\s*=\s*(?:if\s*\([^)]*\)\s*)?(\{|existing|\[for)",
        text,
    ):
        name, resource_type = match.group(1), match.group(2).split("@")[0]
        marker = match.group(3)
        if marker == "existing" or resource_type in UNTAGGED_RESOURCE_TYPES:
            continue
        brace = stripped.find("{", match.start())
        end = _matching_brace(stripped, brace)
        block = stripped[brace:end]
        if re.search(r"(?m)^\s*tags\s*:", block):
            continue
        # Child entities (databases, subnets, hub entities, containers) often do
        # not expose a tags property; report them as warnings, never errors.
        level = "warning" if resource_type.count("/") > 1 else "error"
        findings.append(
            Finding(
                level, "resource-tags", path.name, f"resource {name} ({resource_type}) has no tags"
            )
        )


def check_module_tags(path: Path, findings: list[Finding]) -> None:
    text = path.read_text(encoding="utf-8")
    stripped = _strip_non_code(text)
    for match in re.finditer(r"(?m)^\s*module\s+(\w+)\s+'[^']+'\s*=\s*\{", text):
        name = match.group(1)
        brace = stripped.find("{", match.start())
        end = _matching_brace(stripped, brace)
        if not re.search(r"(?m)^\s*tags\s*:", stripped[brace:end]):
            findings.append(
                Finding("error", "module-tags", path.name, f"module {name} does not receive tags")
            )


def _declared_params(path: Path) -> dict[str, bool]:
    """Map parameter name to whether it is required (no default value)."""
    declared: dict[str, bool] = {}
    for match in re.finditer(
        r"(?m)^\s*param\s+(\w+)\s+\w+([^\n]*)", path.read_text(encoding="utf-8")
    ):
        declared[match.group(1)] = "=" not in match.group(2)
    return declared


def _declared_outputs(path: Path) -> set[str]:
    return set(re.findall(r"(?m)^\s*output\s+(\w+)\s+", path.read_text(encoding="utf-8")))


def _passed_param_keys(stripped_block: str) -> set[str]:
    match = re.search(r"params\s*:\s*\{", stripped_block)
    if not match:
        return set()
    start = stripped_block.find("{", match.start())
    end = _matching_brace(stripped_block, start)
    body = stripped_block[start + 1 : end]
    keys: set[str] = set()
    depth = 0
    index = 0
    while index < len(body):
        ch = body[index]
        if ch in "{[":
            depth += 1
        elif ch in "}]":
            depth -= 1
        elif depth == 0:
            key = re.match(r"(\w+)\s*:", body[index:])
            if key:
                keys.add(key.group(1))
                index += key.end()
                continue
        index += 1
    return keys


def check_module_interfaces(path: Path, findings: list[Finding]) -> None:
    """Every module argument exists in the callee, required params are passed, outputs exist."""
    text = path.read_text(encoding="utf-8")
    stripped = _strip_non_code(text)
    for match in re.finditer(r"(?m)^\s*module\s+(\w+)\s+'([^']+)'\s*=", text):
        symbol, target = match.group(1), match.group(2)
        target_path = (path.parent / target).resolve()
        if not target_path.is_file():
            continue  # module-graph check reports the missing file
        brace = stripped.find("{", match.start())
        end = _matching_brace(stripped, brace)
        passed = _passed_param_keys(stripped[brace:end])
        declared = _declared_params(target_path)
        for extra in sorted(passed - declared.keys()):
            findings.append(
                Finding(
                    "error",
                    "module-interface",
                    path.name,
                    f"module {symbol} passes undeclared parameter {extra} to {target}",
                )
            )
        for missing in sorted(
            name for name, required in declared.items() if required and name not in passed
        ):
            findings.append(
                Finding(
                    "error",
                    "module-interface",
                    path.name,
                    f"module {symbol} misses required parameter {missing} of {target}",
                )
            )
        outputs = _declared_outputs(target_path)
        for output in set(
            re.findall(rf"\b{re.escape(symbol)}(?:\[[^\]]+\])?\.outputs\.(\w+)", text)
        ):
            if output not in outputs:
                findings.append(
                    Finding(
                        "error",
                        "module-interface",
                        path.name,
                        f"module {symbol} has no output {output} in {target}",
                    )
                )


def check_secrets(path: Path, findings: list[Finding]) -> None:
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        for pattern, label in SECRET_PATTERNS:
            if pattern.search(line):
                findings.append(
                    Finding(
                        "error", "secret-scan", path.name, f"{label} literal at line {line_number}"
                    )
                )


def check_role_allowlist(path: Path, findings: list[Finding]) -> None:
    text = path.read_text(encoding="utf-8")
    declared = dict(re.findall(r"(?m)^\s*var\s+(\w+Role)\s*=\s*'([0-9a-fA-F-]{36})'", text))
    for name, role_id in declared.items():
        expected = APPROVED_ROLE_IDS.get(name)
        if expected is None:
            findings.append(
                Finding(
                    "error",
                    "role-allowlist",
                    path.name,
                    f"{name} is not an approved data-plane role",
                )
            )
        elif role_id.lower() != expected:
            findings.append(
                Finding(
                    "error",
                    "role-allowlist",
                    path.name,
                    f"{name} = {role_id}, expected {expected}",
                )
            )
    for guid in GUID.findall(text):
        if guid in declared.values():
            continue
        if guid in APPROVED_ROLE_IDS.values():
            findings.append(
                Finding(
                    "warning",
                    "role-allowlist",
                    path.name,
                    f"role id {guid} inlined instead of a named variable",
                )
            )


def check_messaging(path: Path, findings: list[Finding]) -> None:
    text = path.read_text(encoding="utf-8")
    for hub in REQUIRED_HUBS:
        if not re.search(rf"name:\s*'{re.escape(hub)}'", text):
            findings.append(Finding("error", "event-hubs", path.name, f"missing hub {hub}"))
    if "disableLocalAuth: true" not in text:
        findings.append(
            Finding("error", "event-hubs", path.name, "disableLocalAuth must be true (Entra-only)")
        )


def _matching(stripped: str, start: int, opener: str, closer: str) -> int:
    depth = 0
    for index in range(start, len(stripped)):
        if stripped[index] == opener:
            depth += 1
        elif stripped[index] == closer:
            depth -= 1
            if depth == 0:
                return index
    return -1


def _section(text: str, start_pattern: str, opener: str) -> str:
    """Return the source of the balanced section starting at a pattern."""
    stripped = _strip_non_code(text)
    match = re.search(start_pattern, text)
    if not match:
        return ""
    start = stripped.find(opener, match.start())
    if start == -1:
        return ""
    end = _matching(stripped, start, opener, "}" if opener == "{" else "]")
    return text[start : end + 1] if end != -1 else ""


def _object_blocks(section: str) -> list[tuple[str, str]]:
    """Return (name, block) for each top-level object with a name in a section."""
    stripped = _strip_non_code(section)
    blocks: list[tuple[str, str]] = []
    index = 0
    while True:
        brace = stripped.find("{", index)
        if brace == -1:
            break
        end = _matching(stripped, brace, "{", "}")
        if end == -1:
            break
        block = section[brace : end + 1]
        name = re.search(r"name:\s*'([^']+)'", block)
        if name:
            blocks.append((name.group(1), block))
        index = end + 1
    return blocks


def check_scale_policy(infra: Path, findings: list[Finding]) -> None:
    apps = infra / "apps.bicep"
    app_module = infra / "containerApp.bicep"
    text = apps.read_text(encoding="utf-8")
    if not re.search(r"@minValue\(1\)\s*\n\s*param\s+apiMinReplicas\s+int\s*=\s*1", text):
        findings.append(
            Finding(
                "error",
                "scale-policy",
                apps.name,
                "apiMinReplicas must default to 1 with @minValue(1)",
            )
        )
    specs = dict(
        _object_blocks(_section(text, r"var\s+apiSpec\s*=", "{"))
        + _object_blocks(_section(text, r"var\s+workerSpecs\s*=", "["))
    )
    if not specs.get("api"):
        findings.append(Finding("error", "scale-policy", apps.name, "apiSpec not found"))
    elif "topic: ''" not in specs["api"]:
        findings.append(
            Finding("error", "scale-policy", apps.name, "api must not scale on a topic")
        )
    for name, block in specs.items():
        if name == "api":
            continue
        topic = re.search(r"topic:\s*'([^']*)'", block)
        group = re.search(r"consumerGroup:\s*'([^']*)'", block)
        min_replicas = re.search(r"minReplicas:\s*(\w+)", block)
        ingress = re.search(r"ingress:\s*(true|false)", block)
        has_trigger = bool(topic and topic.group(1)) or bool(ingress and ingress.group(1) == "true")
        if min_replicas and min_replicas.group(1) == "0" and not has_trigger:
            findings.append(
                Finding(
                    "error",
                    "scale-policy",
                    apps.name,
                    f"{name} scales to zero but has no ingress and no Event Hubs trigger",
                )
            )
        if min_replicas and min_replicas.group(1) != "0" and has_trigger:
            findings.append(
                Finding(
                    "error",
                    "scale-policy",
                    apps.name,
                    f"{name} has a trigger and must scale to zero when idle",
                )
            )
        if topic and topic.group(1) and (not group or not group.group(1)):
            findings.append(
                Finding(
                    "error",
                    "scale-policy",
                    apps.name,
                    f"{name} consumes {topic.group(1)} without a consumer group",
                )
            )
    module_text = app_module.read_text(encoding="utf-8")
    if "azure-eventhub" not in module_text or "identity: identityId" not in module_text:
        findings.append(
            Finding(
                "error",
                "scale-policy",
                app_module.name,
                "Event Hubs KEDA rule must use managed identity",
            )
        )


def check_web_url(infra: Path, findings: list[Finding]) -> None:
    """webUrl must index the web service, and that service must have ingress."""
    text = (infra / "apps.bicep").read_text(encoding="utf-8")
    order = ["api"] + [
        name for name, _ in _object_blocks(_section(text, r"var\s+workerSpecs\s*=", "["))
    ]
    specs = dict(_object_blocks(_section(text, r"var\s+workerSpecs\s*=", "[")))
    match = re.search(r"(?s)output\s+webUrl\s+string\s*=.*?app\[(\d+)\]", text)
    if not match:
        findings.append(Finding("error", "web-url", "apps.bicep", "webUrl output not found"))
        return
    index = int(match.group(1))
    if index >= len(order) or order[index] != "web":
        target = order[index] if index < len(order) else "out of range"
        findings.append(
            Finding(
                "error", "web-url", "apps.bicep", f"webUrl indexes app[{index}] = {target}, not web"
            )
        )
        return
    if "ingress: true" not in specs.get("web", ""):
        findings.append(Finding("error", "web-url", "apps.bicep", "web service has no ingress"))


def check_runtime_role_wiring(infra: Path, findings: list[Finding]) -> None:
    """The deployed identity, the Postgres role and the grants must be one chain."""
    root = infra.parent
    role = "receipts_app"
    apps = (infra / "apps.bicep").read_text(encoding="utf-8")
    if not re.search(rf"name:\s*'POSTGRES_USER'\s*\n\s*value:\s*'{role}'", apps):
        findings.append(
            Finding("error", "runtime-role", "apps.bicep", f"POSTGRES_USER must be set to {role}")
        )
    checks = [
        (
            root / "services/common/src/receipts_common/store/migrations/002_grants.sql",
            f"CREATE ROLE {role}",
            "grants do not create the runtime role",
        ),
        (
            root / "services/common/src/receipts_common/store/postgres.py",
            r"os\.environ\.get\(\s*[\"']POSTGRES_USER[\"']",
            "the Postgres store does not read POSTGRES_USER from the environment",
        ),
        (
            infra / "scripts/postdeploy.py",
            role,
            "postdeploy does not register the runtime role",
        ),
    ]
    for path, needle, message in checks:
        if not path.is_file():
            findings.append(Finding("error", "runtime-role", str(path), "required file missing"))
        elif not re.search(needle, path.read_text(encoding="utf-8")):
            findings.append(Finding("error", "runtime-role", path.name, message))


def check_hello_slice(infra: Path, findings: list[Finding]) -> None:
    main = (infra / "main.bicep").read_text(encoding="utf-8")
    for module in ("messaging", "apps"):
        block = re.search(rf"module\s+{module}\b", main)
        if not block or "helloWorld: helloWorld" not in main[block.start() :]:
            findings.append(
                Finding(
                    "error", "hello-slice", "main.bicep", f"{module} does not receive helloWorld"
                )
            )


APPROVED_SKU_NAMES = {
    "Basic",
    "Standard",
    "Standard_B1ms",
    "S0",
    "PerGB2018",
    "Standard_LRS",
    "standard",
}


def check_cost_controls(infra: Path, findings: list[Finding]) -> None:
    """Smallest reviewed SKUs, zone-redundancy off, no auto-inflate, budget alert."""
    main = (infra / "main.bicep").read_text(encoding="utf-8")
    if "Microsoft.Consumption/budgets" not in main:
        findings.append(Finding("error", "cost-budget", "main.bicep", "no cost budget resource"))
    if "threshold: 80" not in main:
        findings.append(
            Finding("error", "cost-budget", "main.bicep", "budget alert threshold must be 80")
        )
    if "amount: budgetAmountUsd" not in main:
        findings.append(
            Finding("error", "cost-budget", "main.bicep", "budget amount must be a parameter")
        )
    data = (infra / "data.bicep").read_text(encoding="utf-8")
    if "param postgresSkuName string = 'Standard_B1ms'" not in data:
        findings.append(
            Finding(
                "error",
                "cost-sku",
                "data.bicep",
                "Postgres default SKU must be the smallest burstable B1ms",
            )
        )
    if "param postgresSkuTier string = 'Burstable'" not in data:
        findings.append(
            Finding("error", "cost-sku", "data.bicep", "Postgres default tier must be Burstable")
        )
    if not re.search(r"mode:\s*'Disabled'", data):
        findings.append(
            Finding("error", "cost-sku", "data.bicep", "Postgres high availability must be off")
        )
    messaging = (infra / "messaging.bicep").read_text(encoding="utf-8")
    if not re.search(r"capacity:\s*1\b", messaging):
        findings.append(
            Finding("error", "cost-sku", "messaging.bicep", "Event Hubs must start at 1 TU")
        )
    if "isAutoInflateEnabled: false" not in messaging:
        findings.append(
            Finding("error", "cost-sku", "messaging.bicep", "Event Hubs auto-inflate must be off")
        )
    apps = (infra / "apps.bicep").read_text(encoding="utf-8")
    for path, text in (("apps.bicep", apps), ("messaging.bicep", messaging)):
        if "zoneRedundant: false" not in text:
            findings.append(Finding("error", "cost-sku", path, "zone redundancy must be off"))
    for path in sorted(infra.glob("*.bicep")):
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r"\bsku\s*:\s*\{[^}]*?\bname\s*:\s*'([^']+)'", text, re.DOTALL):
            if match.group(1) not in APPROVED_SKU_NAMES:
                findings.append(
                    Finding("error", "cost-sku", path.name, f"unreviewed SKU {match.group(1)!r}")
                )


def check_bicep(infra: Path) -> list[Finding]:
    findings: list[Finding] = []
    files = sorted(infra.glob("*.bicep"))
    if not files:
        return [Finding("error", "layout", str(infra), "no Bicep files")]
    for path in files:
        check_delimiters(path, findings)
        check_secrets(path, findings)
        check_tags(path, findings)
    check_module_graph(infra, findings)
    check_composition(infra, findings)
    for path in files:
        check_module_tags(path, findings)
        check_module_interfaces(path, findings)
    check_role_allowlist(infra / "apps.bicep", findings)
    check_messaging(infra / "messaging.bicep", findings)
    check_scale_policy(infra, findings)
    check_hello_slice(infra, findings)
    check_runtime_role_wiring(infra, findings)
    check_web_url(infra, findings)
    check_cost_controls(infra, findings)
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("infra", nargs="?", default="infra", type=Path)
    parser.add_argument("--json", action="store_true", help="emit findings as JSON")
    args = parser.parse_args(argv)
    findings = check_bicep(args.infra)
    if args.json:
        print(json.dumps([finding.__dict__ for finding in findings], indent=2))
    else:
        for finding in findings:
            print(f"{finding.level}: {finding.path}: {finding.message} [{finding.check}]")
        errors = sum(1 for finding in findings if finding.level == "error")
        print(f"bicep checks: {len(findings)} finding(s), {errors} error(s)")
    return 1 if any(finding.level == "error" for finding in findings) else 0


if __name__ == "__main__":
    raise SystemExit(main())
