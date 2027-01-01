"""Multi-format dataset loader for Azure PostgreSQL and Azure Blob Storage / ADLS Gen2.

Supports:
- Formats: Parquet (.parquet), CSV (.csv), TSV (.tsv), JSON (.json),
           NDJSON/JSONL (.ndjson, .jsonl), Excel (.xlsx, .xls)
- Sources: Local filesystem directory OR Azure Blob Storage / ADLS Gen2 container
- Actions:
    1. Load files (from local or Azure Storage) into Azure PostgreSQL (`--source local|azure`)
    2. Upload local data files to Azure Blob Storage (`--upload-to-azure`)
    3. Download files from Azure Blob Storage to local (`--download-from-azure`)
"""

from __future__ import annotations

import argparse
import io
import logging
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Mapping

import polars as pl
import psycopg2
from azure.identity import DefaultAzureCredential
from azure.storage.blob import BlobServiceClient, ContainerClient
from dotenv import load_dotenv
from psycopg2 import sql
from psycopg2.extensions import connection as PgConnection
from psycopg2.extensions import cursor as PgCursor

# =====================================================
# LOGGING & CONFIGURATION
# =====================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = Path(os.getenv("ENV_FILE", str(PROJECT_ROOT / ".env")))
load_dotenv(ENV_FILE)

DEFAULT_DATA_DIR = PROJECT_ROOT / "data" / "raw"

# PostgreSQL Settings
HOST = os.getenv("PGHOST")
DATABASE = os.getenv("PGDATABASE")
USER = os.getenv("PGUSER")
PASSWORD = os.getenv("PGPASSWORD")
PORT = os.getenv("PGPORT", "5432")
SSLMODE = os.getenv("PGSSLMODE", "require")
CONNECT_TIMEOUT = int(os.getenv("PGCONNECT_TIMEOUT", "15"))

# Azure Storage Settings
AZURE_STORAGE_ACCOUNT_NAME = os.getenv("AZURE_STORAGE_ACCOUNT_NAME")
AZURE_STORAGE_ACCOUNT_KEY = os.getenv("AZURE_STORAGE_ACCOUNT_KEY")
AZURE_STORAGE_CONNECTION_STRING = os.getenv("AZURE_STORAGE_CONNECTION_STRING")
AZURE_STORAGE_CONTAINER_NAME = os.getenv("AZURE_STORAGE_CONTAINER_NAME")
AZURE_STORAGE_SAS_TOKEN = os.getenv("AZURE_STORAGE_SAS_TOKEN")
AZURE_STORAGE_PREFIX = os.getenv("AZURE_STORAGE_PREFIX", "")

# Loader Settings
DATA_SOURCE = os.getenv("DATA_SOURCE", "local").lower()
DATA_DIR = Path(os.getenv("DATA_DIR", str(DEFAULT_DATA_DIR)))
STREAM_THRESHOLD = int(os.getenv("STREAM_THRESHOLD", "5000000"))
STREAM_BATCH_SIZE = int(os.getenv("STREAM_BATCH_SIZE", "500000"))
MAX_RETRIES = int(os.getenv("PG_MAX_RETRIES", "3"))
RETRY_BACKOFF_SECONDS = float(os.getenv("PG_RETRY_BACKOFF", "2.0"))

SUPPORTED_EXTENSIONS: tuple[str, ...] = (
    ".parquet",
    ".csv",
    ".tsv",
    ".json",
    ".ndjson",
    ".jsonl",
    ".xlsx",
    ".xls",
)
LAZY_SCAN_EXTENSIONS: frozenset[str] = frozenset(
    {".parquet", ".csv", ".tsv", ".ndjson", ".jsonl"}
)
TABLE_NAME_OVERRIDES: dict[str, str] = {
    "finance_account_data_1": "account",
    "finance_customer_data_1": "customer",
    "finance_ledger_data_2": "ledger",
    "finance_loan_data_1": "loans",
    "finance_transaction_data_2": "transactions",
}

PLACEHOLDER_VALUES: frozenset[str] = frozenset(
    {
        "your-server-name.postgres.database.azure.com",
        "your_database_name",
        "your_username",
        "your_password",
        "your_storage_account_name",
        "your_storage_account_key",
        "your_container_name",
    }
)


def _is_configured(value: str | None) -> bool:
    """Return True if an environment variable is set and not a placeholder."""
    if not value:
        return False
    stripped = value.strip()
    if not stripped or stripped in PLACEHOLDER_VALUES:
        return False
    return not any(ph in stripped for ph in PLACEHOLDER_VALUES)


def sanitize_table_name(raw_name: str) -> str:
    """Normalize a file stem into a clean lowercase PostgreSQL table identifier."""
    cleaned = re.sub(r"[^a-zA-Z0-9_]+", "_", raw_name.strip().lower()).strip("_")
    if not cleaned:
        cleaned = "imported_table"
    elif cleaned[0].isdigit():
        cleaned = f"t_{cleaned}"
    return cleaned


def table_name_for_file(file_path: Path) -> str:
    """Return the configured table name for a file, with a safe fallback."""
    return TABLE_NAME_OVERRIDES.get(
        file_path.stem,
        sanitize_table_name(file_path.stem),
    )


# =====================================================
# POSTGRESQL CONFIGURATION & CONNECTION
# =====================================================


def validate_pg_config() -> None:
    """Validate that required PostgreSQL environment variables are set and non-placeholder."""
    required = {
        "PGHOST": HOST,
        "PGDATABASE": DATABASE,
        "PGUSER": USER,
        "PGPASSWORD": PASSWORD,
    }
    missing = [key for key, value in required.items() if not value]
    if missing:
        raise ValueError(
            f"Missing required PostgreSQL environment variables: {', '.join(missing)}. "
            "Check your .env file."
        )

    placeholders = [
        key for key, value in required.items() if not _is_configured(value)
    ]
    if placeholders:
        raise ValueError(
            f"Placeholder credentials detected in .env for: {', '.join(placeholders)}. "
            "Please update them with your real Azure PostgreSQL credentials."
        )


def get_connection() -> PgConnection:
    """Create and return a PostgreSQL database connection with exponential backoff retry."""
    validate_pg_config()

    last_error: Exception | None = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            return psycopg2.connect(
                host=HOST,
                database=DATABASE,
                user=USER,
                password=PASSWORD,
                port=PORT,
                sslmode=SSLMODE,
                connect_timeout=CONNECT_TIMEOUT,
            )
        except psycopg2.OperationalError as err:
            last_error = err
            if attempt < MAX_RETRIES:
                wait_time = RETRY_BACKOFF_SECONDS * (2 ** (attempt - 1))
                logger.warning(
                    "Connection attempt %d/%d failed (%s). Retrying in %.1fs...",
                    attempt,
                    MAX_RETRIES,
                    err,
                    wait_time,
                )
                time.sleep(wait_time)

    raise RuntimeError(
        f"Failed to connect to PostgreSQL after {MAX_RETRIES} attempts."
    ) from last_error


# =====================================================
# AZURE STORAGE CLIENT & SYNC HELPERS
# =====================================================


def get_azure_container_client(
    container_name: str | None = None,
) -> ContainerClient:
    """Create an Azure Blob Storage ContainerClient using connection string, key, SAS, or Entra ID."""
    target_container = container_name or AZURE_STORAGE_CONTAINER_NAME
    if not _is_configured(target_container):
        raise ValueError(
            "AZURE_STORAGE_CONTAINER_NAME is missing or set to a placeholder in .env."
        )

    if _is_configured(AZURE_STORAGE_CONNECTION_STRING):
        service_client = BlobServiceClient.from_connection_string(
            AZURE_STORAGE_CONNECTION_STRING  # type: ignore[arg-type]
        )
    elif _is_configured(AZURE_STORAGE_ACCOUNT_NAME):
        account_url = (
            f"https://{AZURE_STORAGE_ACCOUNT_NAME}.blob.core.windows.net"
        )
        if _is_configured(AZURE_STORAGE_ACCOUNT_KEY):
            credential: object = AZURE_STORAGE_ACCOUNT_KEY
        elif _is_configured(AZURE_STORAGE_SAS_TOKEN):
            sas = AZURE_STORAGE_SAS_TOKEN.lstrip("?")  # type: ignore[union-attr]
            credential = f"?{sas}"
        else:
            logger.info(
                "Using DefaultAzureCredential for storage account '%s'",
                AZURE_STORAGE_ACCOUNT_NAME,
            )
            credential = DefaultAzureCredential()
        service_client = BlobServiceClient(
            account_url=account_url,
            credential=credential,  # type: ignore[arg-type]
        )
    else:
        raise ValueError(
            "Azure Storage credentials are not configured. Set AZURE_STORAGE_CONNECTION_STRING "
            "or AZURE_STORAGE_ACCOUNT_NAME (+ KEY/SAS) in .env."
        )

    return service_client.get_container_client(target_container)  # type: ignore[arg-type]


def discover_local_files(
    data_dir: Path,
    extensions: tuple[str, ...] = SUPPORTED_EXTENSIONS,
) -> list[Path]:
    """Return sorted list of supported data files in a local directory."""
    if not data_dir.exists():
        raise FileNotFoundError(
            f"Local data directory does not exist: {data_dir.resolve()}"
        )

    ext_set = {ext.lower() for ext in extensions}
    return sorted(
        path
        for path in data_dir.iterdir()
        if path.is_file() and path.suffix.lower() in ext_set
    )


def upload_directory_to_azure(
    local_dir: Path = DATA_DIR,
    prefix: str = AZURE_STORAGE_PREFIX,
    container_name: str | None = None,
) -> list[str]:
    """Upload all supported data files from a local directory to Azure Blob Storage."""
    files = discover_local_files(local_dir)
    if not files:
        logger.warning("No supported data files found in %s", local_dir.resolve())
        return []

    container_client = get_azure_container_client(container_name)
    if not container_client.exists():
        logger.info(
            "Creating Azure Storage container '%s'...",
            container_client.container_name,
        )
        container_client.create_container()

    uploaded: list[str] = []
    clean_prefix = prefix.strip("/")
    for file_path in files:
        blob_name = (
            f"{clean_prefix}/{file_path.name}" if clean_prefix else file_path.name
        )
        size_mb = file_path.stat().st_size / (1024 * 1024)
        logger.info(
            "Uploading %s (%.2f MB) -> container '%s' as '%s'",
            file_path.name,
            size_mb,
            container_client.container_name,
            blob_name,
        )
        with file_path.open("rb") as data:
            container_client.upload_blob(name=blob_name, data=data, overwrite=True)
        uploaded.append(blob_name)

    logger.info("Uploaded %d file(s) to Azure Storage.", len(uploaded))
    return uploaded


def download_blobs_from_azure(
    target_dir: Path,
    prefix: str = AZURE_STORAGE_PREFIX,
    container_name: str | None = None,
    extensions: tuple[str, ...] = SUPPORTED_EXTENSIONS,
) -> list[Path]:
    """Download supported data blobs from Azure Blob Storage into a local directory."""
    container_client = get_azure_container_client(container_name)
    target_dir.mkdir(parents=True, exist_ok=True)

    ext_set = {ext.lower() for ext in extensions}
    clean_prefix = prefix.strip("/")
    name_starts_with = f"{clean_prefix}/" if clean_prefix else None

    downloaded: list[Path] = []
    for blob in container_client.list_blobs(name_starts_with=name_starts_with):
        blob_path = Path(blob.name)
        if blob_path.suffix.lower() not in ext_set:
            continue

        local_file = target_dir / blob_path.name
        size_mb = (blob.size or 0) / (1024 * 1024)
        logger.info(
            "Downloading blob '%s' (%.2f MB) -> %s",
            blob.name,
            size_mb,
            local_file,
        )
        blob_client = container_client.get_blob_client(blob.name)
        with local_file.open("wb") as f:
            download_stream = blob_client.download_blob()
            download_stream.readinto(f)
        downloaded.append(local_file)

    downloaded.sort()
    logger.info("Downloaded %d file(s) from Azure Storage.", len(downloaded))
    return downloaded


# =====================================================
# MULTI-FORMAT READER & METADATA INSPECTION
# =====================================================


def scan_data_file(file_path: Path) -> pl.LazyFrame | None:
    """Return a Polars LazyFrame for formats supporting lazy scan, or None for eager-only formats."""
    suffix = file_path.suffix.lower()
    if suffix == ".parquet":
        return pl.scan_parquet(file_path)
    if suffix == ".csv":
        return pl.scan_csv(file_path, try_parse_dates=True)
    if suffix == ".tsv":
        return pl.scan_csv(file_path, separator="\t", try_parse_dates=True)
    if suffix in {".ndjson", ".jsonl"}:
        return pl.scan_ndjson(file_path)
    return None


def read_data_file(file_path: Path) -> pl.DataFrame:
    """Eagerly read any supported file format into a Polars DataFrame."""
    suffix = file_path.suffix.lower()
    if suffix == ".parquet":
        return pl.read_parquet(file_path)
    if suffix == ".csv":
        return pl.read_csv(file_path, try_parse_dates=True)
    if suffix == ".tsv":
        return pl.read_csv(file_path, separator="\t", try_parse_dates=True)
    if suffix in {".ndjson", ".jsonl"}:
        return pl.read_ndjson(file_path)
    if suffix == ".json":
        return pl.read_json(file_path)
    if suffix in {".xlsx", ".xls"}:
        return pl.read_excel(file_path)
    raise ValueError(f"Unsupported file extension: '{suffix}' ({file_path.name})")


def inspect_data_file(
    file_path: Path,
) -> tuple[int, pl.Schema, pl.DataFrame | None]:
    """Return (row_count, schema, cached_df) for any supported file format.

    For lazy-capable formats (Parquet, CSV, TSV, NDJSON), inspects metadata/streams
    without keeping the full dataset in memory (`cached_df` is None).
    For eager-only formats (JSON, Excel), reads the DataFrame once and returns it
    so it does not need to be parsed a second time during loading.
    """
    lazy_df = scan_data_file(file_path)
    if lazy_df is not None:
        schema = lazy_df.collect_schema()
        row_count = int(lazy_df.select(pl.len()).collect().item())
        return row_count, schema, None

    df = read_data_file(file_path)
    return df.height, df.schema, df


# =====================================================
# POLARS -> POSTGRESQL TYPE MAPPING
# =====================================================


def polars_to_postgres(dtype: pl.DataType) -> str:
    """Map a Polars DataType (including parameterized and nested types) to a PostgreSQL SQL type."""
    if isinstance(dtype, pl.Decimal):
        precision = dtype.precision
        scale = dtype.scale
        if precision is not None and scale is not None:
            return f"NUMERIC({precision}, {scale})"
        return "NUMERIC"

    if isinstance(dtype, pl.Datetime):
        if dtype.time_zone:
            return "TIMESTAMPTZ"
        return "TIMESTAMP"

    if isinstance(dtype, pl.Time):
        return "TIME"

    if isinstance(dtype, pl.Duration):
        return "INTERVAL"

    if isinstance(dtype, (pl.Categorical, pl.Enum)):
        return "TEXT"

    if isinstance(dtype, (pl.List, pl.Array, pl.Struct)):
        return "JSONB"

    mapping: dict[type[pl.DataType] | pl.DataType, str] = {
        pl.Int8: "SMALLINT",
        pl.Int16: "SMALLINT",
        pl.Int32: "INTEGER",
        pl.Int64: "BIGINT",
        pl.UInt8: "SMALLINT",
        pl.UInt16: "INTEGER",
        pl.UInt32: "BIGINT",
        pl.UInt64: "NUMERIC(20, 0)",
        pl.Float32: "REAL",
        pl.Float64: "DOUBLE PRECISION",
        pl.Boolean: "BOOLEAN",
        pl.Date: "DATE",
        pl.String: "TEXT",
        pl.Binary: "BYTEA",
    }
    base_type = dtype if isinstance(dtype, type) else type(dtype)
    return mapping.get(dtype, mapping.get(base_type, "TEXT"))


def prepare_dataframe_for_csv(dataframe: pl.DataFrame) -> pl.DataFrame:
    """Serialize nested List/Struct/Array columns to JSON strings so CSV COPY succeeds."""
    nested_exprs: list[pl.Expr] = []
    for col_name, dtype in dataframe.schema.items():
        if isinstance(dtype, pl.Struct):
            nested_exprs.append(
                pl.col(col_name).struct.json_encode().alias(col_name)
            )
        elif isinstance(dtype, (pl.List, pl.Array)):
            nested_exprs.append(
                pl.col(col_name)
                .map_elements(
                    lambda v: None if v is None else pl.Series([v]).to_list()[0],
                    return_dtype=pl.Object,
                )
                .map_elements(
                    lambda v: __import__("json").dumps(v) if v is not None else None,
                    return_dtype=pl.String,
                )
                .alias(col_name)
            )

    if not nested_exprs:
        return dataframe
    return dataframe.with_columns(nested_exprs)


# =====================================================
# TABLE CREATION & IN-MEMORY COPY LOAD
# =====================================================


def create_table(
    cursor: PgCursor,
    table_name: str,
    schema: Mapping[str, pl.DataType],
) -> None:
    """Create a PostgreSQL table matching the Polars schema if it does not exist."""
    column_definitions = [
        sql.SQL("{} {}").format(
            sql.Identifier(column_name),
            sql.SQL(polars_to_postgres(column_type)),
        )
        for column_name, column_type in schema.items()
    ]

    ddl = sql.SQL("CREATE TABLE IF NOT EXISTS {} ({})").format(
        sql.Identifier(table_name),
        sql.SQL(", ").join(column_definitions),
    )
    cursor.execute(ddl)


def normalize_postgres_type(type_name: str) -> str:
    """Normalize equivalent PostgreSQL type spellings for schema comparison."""
    normalized = " ".join(type_name.upper().split()).replace(", ", ",")
    aliases = {
        "TIMESTAMP": "TIMESTAMP WITHOUT TIME ZONE",
        "TIMESTAMPTZ": "TIMESTAMP WITH TIME ZONE",
        "TIME": "TIME WITHOUT TIME ZONE",
    }
    return aliases.get(normalized, normalized)


def validate_table_schema(
    cursor: PgCursor,
    table_name: str,
    schema: Mapping[str, pl.DataType],
) -> None:
    """Reject schema drift before an idempotent table refresh can change data."""
    cursor.execute(
        """
        SELECT
            attribute.attname,
            pg_catalog.format_type(attribute.atttypid, attribute.atttypmod)
        FROM pg_catalog.pg_attribute AS attribute
        JOIN pg_catalog.pg_class AS relation
            ON relation.oid = attribute.attrelid
        JOIN pg_catalog.pg_namespace AS namespace
            ON namespace.oid = relation.relnamespace
        WHERE relation.relname = %s
          AND namespace.nspname = pg_catalog.current_schema()
          AND attribute.attnum > 0
          AND NOT attribute.attisdropped
        ORDER BY attribute.attnum
        """,
        (table_name,),
    )
    actual_schema = {
        column_name: normalize_postgres_type(column_type)
        for column_name, column_type in cursor.fetchall()
    }
    expected_schema = {
        column_name: normalize_postgres_type(polars_to_postgres(column_type))
        for column_name, column_type in schema.items()
    }

    if actual_schema != expected_schema:
        raise RuntimeError(
            f"Schema mismatch for '{table_name}'. Existing columns: "
            f"{actual_schema}; source columns: {expected_schema}. "
            "No existing rows were changed."
        )


def copy_load(
    cursor: PgCursor,
    dataframe: pl.DataFrame,
    table_name: str,
) -> None:
    """Bulk-load a Polars DataFrame into a PostgreSQL table via an in-memory CSV buffer."""
    prepared_df = prepare_dataframe_for_csv(dataframe)
    columns = [sql.Identifier(col) for col in prepared_df.columns]
    copy_query = sql.SQL(
        "COPY {} ({}) FROM STDIN WITH (FORMAT CSV, HEADER TRUE)"
    ).format(
        sql.Identifier(table_name),
        sql.SQL(", ").join(columns),
    )

    buffer = io.BytesIO()
    prepared_df.write_csv(buffer)
    buffer.seek(0)

    cursor.copy_expert(copy_query.as_string(cursor), buffer)


# =====================================================
# STREAMING LOAD FOR VERY LARGE FILES
# =====================================================


def stream_load(
    cursor: PgCursor,
    file_path: Path,
    table_name: str,
    batch_size: int = STREAM_BATCH_SIZE,
) -> None:
    """Stream a large dataset into PostgreSQL in fixed-size batches."""
    logger.info(
        "Large dataset detected. Using batch streaming mode (batch_size=%s).",
        f"{batch_size:,}",
    )

    lazy_df = scan_data_file(file_path)
    if lazy_df is None:
        df = read_data_file(file_path)
        for offset in range(0, df.height, batch_size):
            batch = df.slice(offset, batch_size)
            copy_load(cursor, batch, table_name)
            logger.info(
                "%s rows loaded into '%s'",
                f"{min(offset + batch.height, df.height):,}",
                table_name,
            )
        return

    offset = 0
    while True:
        batch = lazy_df.slice(offset, batch_size).collect()
        if batch.height == 0:
            break

        copy_load(cursor, batch, table_name)
        offset += batch.height
        logger.info("%s rows loaded into '%s'", f"{offset:,}", table_name)


# =====================================================
# LOAD SINGLE FILE
# =====================================================


def load_file(conn: PgConnection, file_path: Path) -> int:
    """Idempotently replace one PostgreSQL table with the file's current contents."""
    table_name = table_name_for_file(file_path)
    start_time = time.perf_counter()

    logger.info("=" * 65)
    logger.info(
        "Processing [%s]: %s -> table '%s'",
        file_path.suffix.lower().lstrip(".").upper(),
        file_path.name,
        table_name,
    )
    logger.info("=" * 65)

    row_count, schema, cached_df = inspect_data_file(file_path)
    logger.info(
        "Detected %s rows, %d columns",
        f"{row_count:,}",
        len(schema),
    )

    try:
        with conn.cursor() as cursor:
            create_table(cursor, table_name, schema)
            validate_table_schema(cursor, table_name, schema)
            cursor.execute(
                sql.SQL("TRUNCATE TABLE {}").format(sql.Identifier(table_name))
            )

            if row_count == 0:
                logger.warning(
                    "File '%s' has 0 rows. Table '%s' created/truncated (empty).",
                    file_path.name,
                    table_name,
                )
            elif row_count > STREAM_THRESHOLD:
                stream_load(cursor, file_path, table_name)
            else:
                df = cached_df if cached_df is not None else read_data_file(file_path)
                copy_load(cursor, df, table_name)

            cursor.execute(
                sql.SQL("SELECT COUNT(*) FROM {}").format(
                    sql.Identifier(table_name)
                )
            )
            result = cursor.fetchone()
            loaded_rows = int(result[0]) if result else 0

            if loaded_rows != row_count:
                raise RuntimeError(
                    f"Row count mismatch for '{table_name}': "
                    f"expected {row_count:,}, found {loaded_rows:,} in database."
                )

        conn.commit()
        elapsed = time.perf_counter() - start_time
        logger.info(
            "Validation successful: %s rows committed to '%s' in %.2fs.",
            f"{loaded_rows:,}",
            table_name,
            elapsed,
        )
        return loaded_rows

    except Exception:
        conn.rollback()
        logger.exception(
            "Failed loading '%s' into '%s'. Rolled back table transaction.",
            file_path.name,
            table_name,
        )
        raise


# =====================================================
# VALIDATION REPORT
# =====================================================


def validate_tables(conn: PgConnection, data_files: list[Path]) -> None:
    """Log final row counts for all loaded PostgreSQL tables."""
    logger.info("-" * 50)
    logger.info("Final Validation Summary")
    logger.info("-" * 50)

    with conn.cursor() as cursor:
        for file_path in data_files:
            table_name = table_name_for_file(file_path)
            cursor.execute(
                sql.SQL("SELECT COUNT(*) FROM {}").format(
                    sql.Identifier(table_name)
                )
            )
            result = cursor.fetchone()
            count = int(result[0]) if result else 0
            logger.info("%-35s %12s rows", table_name, f"{count:,}")


# =====================================================
# CLI & MAIN ENTRY POINT
# =====================================================


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line options for multi-format and Azure Storage workflows."""
    parser = argparse.ArgumentParser(
        description=(
            "Load multi-format datasets (Parquet, CSV, TSV, JSON, NDJSON, Excel) "
            "from local storage or Azure Blob Storage into Azure PostgreSQL."
        )
    )
    parser.add_argument(
        "--source",
        choices=("local", "azure"),
        default=DATA_SOURCE if DATA_SOURCE in {"local", "azure"} else "local",
        help="Where to read input files from before loading into PostgreSQL (default: %(default)s).",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DATA_DIR,
        help="Local data directory for reading or downloading files (default: %(default)s).",
    )
    parser.add_argument(
        "--container",
        default=AZURE_STORAGE_CONTAINER_NAME,
        help="Azure Blob Storage container name (default: from AZURE_STORAGE_CONTAINER_NAME).",
    )
    parser.add_argument(
        "--prefix",
        default=AZURE_STORAGE_PREFIX,
        help="Optional blob prefix/folder inside the Azure container (default: '%(default)s').",
    )
    parser.add_argument(
        "--upload-to-azure",
        action="store_true",
        help="Upload local data files from --data-dir to Azure Blob Storage.",
    )
    parser.add_argument(
        "--download-from-azure",
        action="store_true",
        help="Download supported data files from Azure Blob Storage into --data-dir.",
    )
    parser.add_argument(
        "--skip-db-load",
        action="store_true",
        help="Perform only Azure Storage upload/download without loading into PostgreSQL.",
    )
    return parser.parse_args(argv)


def run_db_load(data_files: list[Path]) -> None:
    """Connect to PostgreSQL and load a list of local or staged files."""
    if not data_files:
        logger.warning("No supported data files found to load.")
        return

    conn = get_connection()
    try:
        logger.info(
            "Connected to PostgreSQL (%s/%s). Found %d data file(s) (%s).",
            HOST,
            DATABASE,
            len(data_files),
            ", ".join(sorted({f.suffix.lower() for f in data_files})),
        )

        for file_path in data_files:
            load_file(conn, file_path)

        validate_tables(conn, data_files)
        logger.info("All files loaded and verified successfully.")
    finally:
        conn.close()
        logger.info("Connection closed.")


def main(argv: list[str] | None = None) -> None:
    """CLI entry point supporting local loads, Azure Blob loads, and Azure Storage sync."""
    args = parse_args(argv)

    if args.upload_to_azure:
        upload_directory_to_azure(
            local_dir=args.data_dir,
            prefix=args.prefix,
            container_name=args.container,
        )

    if args.download_from_azure:
        download_blobs_from_azure(
            target_dir=args.data_dir,
            prefix=args.prefix,
            container_name=args.container,
        )

    if args.skip_db_load:
        return

    if args.source == "azure" and not args.download_from_azure:
        with tempfile.TemporaryDirectory(prefix="azure_stage_") as tmp_dir:
            staged_files = download_blobs_from_azure(
                target_dir=Path(tmp_dir),
                prefix=args.prefix,
                container_name=args.container,
            )
            run_db_load(staged_files)
    else:
        data_files = discover_local_files(args.data_dir)
        if not data_files:
            logger.warning(
                "No supported data files (%s) found in %s",
                ", ".join(SUPPORTED_EXTENSIONS),
                args.data_dir.resolve(),
            )
            return
        run_db_load(data_files)


if __name__ == "__main__":
    main()
