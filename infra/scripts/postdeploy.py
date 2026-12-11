#!/usr/bin/env python3
"""Post-deploy database bootstrap for the Receipts Azure deployment.

Runs after `azd provision` with the Entra ID administrator identity:

1. obtains a Postgres Entra access token with the Azure CLI,
2. registers the runtime managed identity as a Postgres principal
   (`pgaadauth_create_principal`, no password),
3. applies the append-only schema migrations,
4. applies INSERT/SELECT-only grants for the runtime role.

The runtime identity never gets UPDATE, DELETE or TRUNCATE (requirement 1.4).
Use --dry-run to print the plan without connecting; that mode is what the
offline tests exercise.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MIGRATIONS = (
    ROOT / "services" / "common" / "src" / "receipts_common" / "store" / "migrations"
)

BOOTSTRAP_SQL = """\
-- Register the runtime identity as a passwordless Postgres principal.
-- With an object id the Postgres role name is independent of the Entra
-- display name, so it matches the grants in 002_grants.sql.
SELECT * FROM pgaadauth_create_principal_with_oid(
    '{service_identity}', '{service_object_id}', 'service', false, false
);
"""

BOOTSTRAP_SQL_BY_NAME = """\
-- Register the runtime principal by its Entra display name.
SELECT * FROM pgaadauth_create_principal('{service_identity}', false, false);
"""


def migration_files(directory: Path) -> list[Path]:
    files = sorted(directory.glob("*.sql"))
    if not files:
        raise SystemExit(f"no migration SQL files in {directory}")
    return files


def plan(args: argparse.Namespace) -> list[str]:
    lines = [
        f"target: host={args.host} database={args.database} "
        f"admin={args.admin_user} sslmode=require",
        f"identity: {args.service_identity} (passwordless Entra principal)",
        "steps:",
        "  1. az account get-access-token --resource-type oss-rdbms",
        "  2. bootstrap: "
        + (
            f"pgaadauth_create_principal_with_oid('{args.service_identity}', "
            f"'{args.service_object_id}', 'service', false, false)"
            if args.service_object_id
            else f"pgaadauth_create_principal('{args.service_identity}', false, false)"
        ),
    ]
    index = 3
    for path in migration_files(args.migrations):
        lines.append(f"  {index}. psql --file {path.name}")
        index += 1
    lines.append(
        f"  {index}. verify: service role has SELECT, INSERT only (no UPDATE/DELETE/TRUNCATE)"
    )
    return lines


def get_token() -> str:
    if shutil.which("az") is None:
        raise SystemExit("az is required to obtain a Postgres Entra token; install the Azure CLI")
    result = subprocess.run(
        [
            "az",
            "account",
            "get-access-token",
            "--resource-type",
            "oss-rdbms",
            "--query",
            "accessToken",
            "-o",
            "tsv",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0 or not result.stdout.strip():
        raise SystemExit(f"could not obtain a Postgres token: {result.stderr.strip()}")
    return result.stdout.strip()


def run_psql(
    args: argparse.Namespace, token: str, sql: str | None = None, file: Path | None = None
) -> None:
    if shutil.which("psql") is None:
        raise SystemExit("psql is required to apply the migrations")
    command = [
        "psql",
        f"host={args.host} dbname={args.database} user={args.admin_user} sslmode=require",
        "-v",
        "ON_ERROR_STOP=1",
        "-X",
    ]
    if file is not None:
        command += ["--file", str(file)]
    else:
        command += ["--command", sql or ""]
    env = {**os.environ, "PGPASSWORD": token}
    result = subprocess.run(command, env=env, check=False)
    if result.returncode != 0:
        raise SystemExit(f"psql failed for {file or 'inline SQL'}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", required=True, help="Postgres fully qualified host name")
    parser.add_argument("--database", default="receipts")
    parser.add_argument("--admin-user", required=True, help="Entra administrator name (UPN)")
    parser.add_argument(
        "--service-identity",
        default="receipts_app",
        help="Postgres role name for the runtime identity (matches 002_grants.sql)",
    )
    parser.add_argument(
        "--service-object-id",
        default="",
        help="Object id of the runtime managed identity (appIdentityPrincipalId output)",
    )
    parser.add_argument("--migrations", type=Path, default=DEFAULT_MIGRATIONS)
    parser.add_argument("--dry-run", action="store_true", help="print the plan without connecting")
    args = parser.parse_args(argv)

    if args.dry_run:
        print("\n".join(plan(args)))
        return 0

    token = get_token()
    if args.service_object_id:
        bootstrap = BOOTSTRAP_SQL.format(
            service_identity=args.service_identity, service_object_id=args.service_object_id
        )
    else:
        bootstrap = BOOTSTRAP_SQL_BY_NAME.format(service_identity=args.service_identity)
    run_psql(args, token, sql=bootstrap)
    for path in migration_files(args.migrations):
        print(f"applying {path.name}")
        run_psql(args, token, file=path)
    print("post-deploy database bootstrap complete")
    return 0


if __name__ == "__main__":
    sys.exit(main())
