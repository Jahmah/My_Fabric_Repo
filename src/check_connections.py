"""Read-only connectivity and inventory checks for PostgreSQL and Azure Blob Storage."""

from __future__ import annotations

import argparse
import logging
import os
from pathlib import Path

import psycopg2
from dotenv import load_dotenv
from psycopg2 import sql

from .load_data import (
    AZURE_STORAGE_PREFIX,
    SUPPORTED_EXTENSIONS,
    get_azure_container_client,
)


logging.basicConfig(
    level=logging.WARNING,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)
logging.getLogger("azure").setLevel(logging.WARNING)
logging.getLogger("azure.core.pipeline.policies.http_logging_policy").setLevel(
    logging.WARNING
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = Path(os.getenv("ENV_FILE", str(PROJECT_ROOT / ".env")))
load_dotenv(ENV_FILE)


def check_database() -> bool:
    """Connect to PostgreSQL and print server, database, and table inventory."""
    host = os.getenv("PGHOST")
    database = os.getenv("PGDATABASE") or "postgres"
    user = os.getenv("PGUSER")
    password = os.getenv("PGPASSWORD")
    port = os.getenv("PGPORT", "5432")
    sslmode = os.getenv("PGSSLMODE", "require")

    missing = [
        name
        for name, value in {
            "PGHOST": host,
            "PGUSER": user,
            "PGPASSWORD": password,
        }.items()
        if not value
    ]
    if missing:
        print(f"[DATABASE] FAIL - missing configuration: {', '.join(missing)}")
        return False

    try:
        with psycopg2.connect(
            host=host,
            database=database,
            user=user,
            password=password,
            port=port,
            sslmode=sslmode,
            connect_timeout=int(os.getenv("PGCONNECT_TIMEOUT", "15")),
        ) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT
                        current_database(),
                        current_user,
                        current_setting('server_version'),
                        (SELECT rolcreatedb
                         FROM pg_roles
                         WHERE rolname = current_user)
                    """
                )
                current_db, current_user, version, can_create_db = cursor.fetchone()

                cursor.execute(
                    """
                    SELECT datname
                    FROM pg_database
                    WHERE datallowconn
                    ORDER BY datname
                    """
                )
                databases = [row[0] for row in cursor.fetchall()]

                cursor.execute(
                    """
                    SELECT table_schema, table_name
                    FROM information_schema.tables
                    WHERE table_type = 'BASE TABLE'
                      AND table_schema NOT IN ('pg_catalog', 'information_schema')
                    ORDER BY table_schema, table_name
                    """
                )
                tables = cursor.fetchall()

                print("[DATABASE] PASS")
                print(f"  host: {host}")
                print(f"  database: {current_db}")
                print(f"  user: {current_user}")
                print(f"  PostgreSQL: {version}")
                print(f"  CREATEDB: {bool(can_create_db)}")
                print(f"  databases ({len(databases)}): {', '.join(databases)}")
                print(f"  user tables ({len(tables)}):")

                for schema_name, table_name in tables:
                    cursor.execute(
                        sql.SQL("SELECT COUNT(*) FROM {}.{}").format(
                            sql.Identifier(schema_name),
                            sql.Identifier(table_name),
                        )
                    )
                    row_count = cursor.fetchone()[0]
                    print(f"    - {schema_name}.{table_name}: {row_count:,} rows")

        return True
    except Exception as exc:
        print(f"[DATABASE] FAIL - {type(exc).__name__}: {exc}")
        return False


def check_storage() -> bool:
    """Connect to Azure Blob Storage and print container and blob inventory."""
    account_name = os.getenv("AZURE_STORAGE_ACCOUNT_NAME")
    container_name = os.getenv("AZURE_STORAGE_CONTAINER_NAME")
    if not account_name or not container_name:
        missing = [
            name
            for name, value in {
                "AZURE_STORAGE_ACCOUNT_NAME": account_name,
                "AZURE_STORAGE_CONTAINER_NAME": container_name,
            }.items()
            if not value
        ]
        print(f"[STORAGE] FAIL - missing configuration: {', '.join(missing)}")
        return False

    try:
        container = get_azure_container_client(container_name)
        exists = container.exists()
        if not exists:
            print(f"[STORAGE] FAIL - container does not exist: {container_name}")
            return False

        blobs = list(container.list_blobs(name_starts_with=AZURE_STORAGE_PREFIX))
        supported = [
            blob
            for blob in blobs
            if Path(blob.name).suffix.lower() in SUPPORTED_EXTENSIONS
        ]

        print("[STORAGE] PASS")
        print(f"  account: {account_name}")
        print(f"  container: {container_name}")
        print(f"  prefix: {AZURE_STORAGE_PREFIX or '<root>'}")
        print(f"  blobs ({len(blobs)} total, {len(supported)} supported):")
        for blob in blobs:
            marker = "supported" if blob in supported else "ignored"
            size = blob.size if blob.size is not None else 0
            print(f"    - {blob.name}: {size:,} bytes ({marker})")

        return True
    except Exception as exc:
        print(f"[STORAGE] FAIL - {type(exc).__name__}: {exc}")
        return False


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse optional checks to run."""
    parser = argparse.ArgumentParser(
        description="Run read-only PostgreSQL and Azure Blob Storage checks."
    )
    checks = parser.add_mutually_exclusive_group()
    checks.add_argument(
        "--database-only",
        action="store_true",
        help="Check PostgreSQL only.",
    )
    checks.add_argument(
        "--storage-only",
        action="store_true",
        help="Check Azure Blob Storage only.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run selected checks and return a failing exit code if any check fails."""
    args = parse_args(argv)
    results = []

    if not args.storage_only:
        results.append(check_database())
    if not args.database_only:
        results.append(check_storage())

    passed = all(results)
    print(f"\nOverall result: {'PASS' if passed else 'FAIL'}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
