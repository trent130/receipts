"""Policy check for the Postgres audit schema grants.

Requirement 1.4 of spec 07: the role used by services has INSERT and SELECT
only on audit tables (no UPDATE, DELETE or TRUNCATE). This checker reads the
migration SQL and fails if the runtime role can do anything else. It is pure
text analysis and runs without a database; the live proof is the Docker-backed
test in services/common/tests/conformance/test_postgres_grants.py.
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass
from pathlib import Path

DEFAULT_SERVICE_ROLE = "receipts_app"
ALLOWED_PRIVILEGES = {"SELECT", "INSERT", "USAGE"}
FORBIDDEN_PRIVILEGES = {
    "UPDATE",
    "DELETE",
    "TRUNCATE",
    "REFERENCES",
    "TRIGGER",
    "ALL",
    "ALL PRIVILEGES",
}
REQUIRED_REVOKES = {"UPDATE", "DELETE", "TRUNCATE"}

DOLLAR = re.compile(r"\$(\w*)\$")
GRANT_RE = re.compile(
    r"^\s*(GRANT|REVOKE)\s+(?P<privileges>.+?)\s+ON\s+(?P<object>.+?)\s+(?P<direction>TO|FROM)\s+(?P<grantees>.+?)\s*$",
    re.IGNORECASE | re.DOTALL,
)
CREATE_TABLE_RE = re.compile(r"(?i)\bCREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([\w.]+)")
CREATE_ROLE_RE = re.compile(r"(?is)\bCREATE\s+ROLE\s+(\w+)(.*?);")
ALTER_ROLE_RE = re.compile(r"(?is)\bALTER\s+ROLE\s+(\w+)(.*?);")
OWNER_RE = re.compile(r"(?i)\bOWNER\s+TO\s+(\w+)")


@dataclass(frozen=True)
class Finding:
    level: str
    check: str
    path: str
    message: str


def split_statements(sql: str) -> list[str]:
    """Split SQL on top-level semicolons, keeping dollar-quoted bodies intact."""
    statements: list[str] = []
    buffer: list[str] = []
    index = 0
    length = len(sql)
    tag: str | None = None
    while index < length:
        if tag is not None:
            closing = f"${tag}$"
            if sql.startswith(closing, index):
                buffer.append(closing)
                index += len(closing)
                tag = None
            else:
                buffer.append(sql[index])
                index += 1
            continue
        ch = sql[index]
        if sql.startswith("--", index):
            newline = sql.find("\n", index)
            index = length if newline == -1 else newline
            continue
        if sql.startswith("/*", index):
            end = sql.find("*/", index + 2)
            index = length if end == -1 else end + 2
            continue
        if ch == "'":
            buffer.append(ch)
            index += 1
            while index < length:
                buffer.append(sql[index])
                if sql[index] == "'":
                    if index + 1 < length and sql[index + 1] == "'":
                        buffer.append(sql[index + 1])
                        index += 2
                        continue
                    index += 1
                    break
                index += 1
            continue
        match = DOLLAR.match(sql, index)
        if match:
            tag = match.group(1)
            buffer.append(match.group(0))
            index = match.end()
            continue
        if ch == ";":
            statement = "".join(buffer).strip()
            if statement:
                statements.append(statement)
            buffer = []
        else:
            buffer.append(ch)
        index += 1
    tail = "".join(buffer).strip()
    if tail:
        statements.append(tail)
    return statements


def _privileges(text: str) -> set[str]:
    return {part.strip().upper() for part in text.split(",") if part.strip()}


def _grantees(text: str) -> set[str]:
    return {part.strip().strip('"') for part in text.split(",") if part.strip()}


def check_sql(
    sql: str, *, path: str = "<sql>", service_role: str = DEFAULT_SERVICE_ROLE
) -> list[Finding]:
    findings: list[Finding] = []
    statements = split_statements(sql)
    table_grant: dict[str, set[str]] = {}
    all_tables_privileges: set[str] = set()
    revoked_from_service: set[str] = set()

    for statement in statements:
        upper = statement.upper()
        if (
            upper.startswith("DO ")
            or upper.startswith("CREATE FUNCTION")
            or upper.startswith("CREATE OR REPLACE FUNCTION")
        ):
            continue
        match = GRANT_RE.match(statement)
        if not match:
            continue
        action = match.group(1).upper()
        privileges = _privileges(match.group("privileges"))
        target = match.group("object").strip()
        grantees = _grantees(match.group("grantees"))
        if service_role not in grantees:
            if "PUBLIC" in grantees and action == "GRANT":
                findings.append(
                    Finding(
                        "error", "grants", path, f"privileges granted to PUBLIC: {statement[:120]}"
                    )
                )
            continue
        if action == "REVOKE":
            revoked_from_service |= privileges
            continue
        forbidden = privileges & FORBIDDEN_PRIVILEGES
        if forbidden:
            findings.append(
                Finding(
                    "error",
                    "grants",
                    path,
                    f"{service_role} is granted {', '.join(sorted(forbidden))} on {target}",
                )
            )
        unexpected = privileges - ALLOWED_PRIVILEGES
        if unexpected:
            findings.append(
                Finding(
                    "error",
                    "grants",
                    path,
                    f"{service_role} is granted unexpected "
                    f"{', '.join(sorted(unexpected))} on {target}",
                )
            )
        upper_target = target.upper()
        if "ALL TABLES" in upper_target:
            all_tables_privileges |= privileges
        elif (
            "ALL SEQUENCES" in upper_target
            or "SEQUENCE" in upper_target
            or "SCHEMA" in upper_target
        ):
            continue
        else:
            table = target.split()[-1]
            table_grant.setdefault(table, set()).update(privileges)

    missing_revokes = REQUIRED_REVOKES - revoked_from_service
    if missing_revokes:
        findings.append(
            Finding(
                "error",
                "grants",
                path,
                f"no explicit REVOKE of {', '.join(sorted(missing_revokes))} from {service_role}",
            )
        )

    if all_tables_privileges:
        missing = {"SELECT", "INSERT"} - all_tables_privileges
        if missing:
            findings.append(
                Finding(
                    "error", "grants", path, f"ALL TABLES grant misses {', '.join(sorted(missing))}"
                )
            )
    else:
        tables = {name.split(".")[-1] for name in CREATE_TABLE_RE.findall(sql)}
        for table in sorted(tables):
            privileges = table_grant.get(table, set())
            missing = {"SELECT", "INSERT"} - privileges
            if missing:
                findings.append(
                    Finding(
                        "error",
                        "grants",
                        path,
                        f"table {table} misses {', '.join(sorted(missing))}",
                    )
                )

    for match in CREATE_ROLE_RE.finditer(sql):
        role, attributes = match.group(1), match.group(2).upper()
        if role != service_role:
            continue
        for attribute in ("SUPERUSER", "CREATEDB", "CREATEROLE", "BYPASSRLS", "REPLICATION"):
            if re.search(rf"(?<!NO )\b{attribute}\b", attributes):
                findings.append(
                    Finding("error", "grants", path, f"{service_role} must not have {attribute}")
                )

    for match in ALTER_ROLE_RE.finditer(sql):
        role, attributes = match.group(1), match.group(2).upper()
        if role == service_role and re.search(
            r"(?i)\b(SUPERUSER|CREATEDB|CREATEROLE|BYPASSRLS)\b", attributes
        ):
            findings.append(
                Finding(
                    "error", "grants", path, f"ALTER ROLE gives {service_role} elevated attributes"
                )
            )

    for owner in OWNER_RE.findall(sql):
        if owner == service_role:
            findings.append(
                Finding("error", "grants", path, f"{service_role} must not own audit objects")
            )

    return findings


def check_migrations(directory: Path, *, service_role: str = DEFAULT_SERVICE_ROLE) -> list[Finding]:
    files = sorted(directory.glob("*.sql"))
    if not files:
        return [Finding("error", "grants", str(directory), "no migration SQL files")]
    combined = "\n".join(path.read_text(encoding="utf-8") for path in files)
    return check_sql(combined, path=str(directory), service_role=service_role)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "migrations",
        nargs="?",
        default="services/common/src/receipts_common/store/migrations",
        type=Path,
    )
    parser.add_argument("--service-role", default=DEFAULT_SERVICE_ROLE)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    findings = check_migrations(args.migrations, service_role=args.service_role)
    if args.json:
        print(json.dumps([finding.__dict__ for finding in findings], indent=2))
    else:
        for finding in findings:
            print(f"{finding.level}: {finding.path}: {finding.message} [{finding.check}]")
        errors = sum(1 for finding in findings if finding.level == "error")
        print(f"grant checks: {len(findings)} finding(s), {errors} error(s)")
    return 1 if any(finding.level == "error" for finding in findings) else 0


if __name__ == "__main__":
    raise SystemExit(main())
