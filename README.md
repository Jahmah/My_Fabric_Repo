# My Fabric Repo

Multi-format dataset ingestion utility for **Azure PostgreSQL** and **Azure Blob Storage / ADLS Gen2**, alongside Microsoft Fabric and Power BI reference guides.

## Supported File Formats

The loader automatically detects and ingests any of the following file formats from a local directory or an Azure Storage container:
- **Parquet** (`.parquet`)
- **CSV / TSV** (`.csv`, `.tsv`) — with automatic date/timestamp parsing
- **NDJSON / JSON Lines** (`.ndjson`, `.jsonl`)
- **JSON** (`.json`) — including nested structs/lists (mapped to PostgreSQL `JSONB`)
- **Excel** (`.xlsx`, `.xls`)

## Project Structure

```text
My_Fabric_Repo/
├── .env                         # Local credentials (ignored by git)
├── .env.example                 # Template for database, Azure Storage, and loader settings
├── .gitignore                   # Standard Python, environment, and OS ignore rules
├── README.md                    # Project overview and usage instructions
├── pyproject.toml               # Python project metadata, dependencies, and linter settings
├── requirements.txt             # Pip requirements list
├── data/
│   └── raw/                     # Source datasets (.parquet, .csv, .tsv, .json, .ndjson, .xlsx)
│       ├── finance_account_data_1.parquet
│       ├── finance_customer_data_1.parquet
│       ├── finance_ledger_data_2.parquet
│       ├── finance_loan_data_1.parquet
│       └── finance_transaction_data_2.parquet
├── docs/                        # Microsoft Fabric & Power BI documentation
│   ├── Microsoft Fabric Quick Reference Guide.docx
│   ├── PowerBI_Dashboard_Recreation_Guide_Corrected.docx
│   └── power_bi_native_kpi_card_guide.md
└── src/                         # Application source code
    ├── __init__.py
    └── load_data.py             # Multi-format Local/Azure-to-PostgreSQL bulk COPY loader
```

## Setup

1. **Sync or install dependencies into `.venv`:**

   ```bash
   uv sync
   # or with pip:
   .venv/bin/pip install -r requirements.txt
   ```

2. **Configure environment variables:**

   Update `.env` with your Azure PostgreSQL and Azure Storage Account credentials.

## Usage

### 1. Load local files (`data/raw/`) into Azure PostgreSQL
```bash
.venv/bin/python -m src.load_data
```

The database load is idempotent: each source file maps to a deterministic table
name, the existing table is refreshed inside a transaction, and a failed load
rolls back its truncate/create/load changes. If a source file's schema changes,
the loader stops before changing the existing table and reports the mismatch.
The included finance files map to the tables `account`, `customer`, `ledger`,
`loans`, and `transactions`.

### 2. Load files directly from Azure Blob Storage into Azure PostgreSQL
```bash
.venv/bin/python -m src.load_data --source azure
```
*(Or set `DATA_SOURCE=azure` in `.env`.)*

### 3. Upload local files (`data/raw/`) to Azure Blob Storage
```bash
# Upload only (skip PostgreSQL load):
.venv/bin/python -m src.load_data --upload-to-azure --skip-db-load

# Upload to Azure Storage AND load into PostgreSQL in one run:
.venv/bin/python -m src.load_data --upload-to-azure
```

### 4. Download files from Azure Blob Storage to `data/raw/`
```bash
.venv/bin/python -m src.load_data --download-from-azure --skip-db-load
```

### 5. Check database and storage connections
```bash
# Check both PostgreSQL and Azure Blob Storage:
.venv/bin/python -m src.check_connections

# Check only one service:
.venv/bin/python -m src.check_connections --database-only
.venv/bin/python -m src.check_connections --storage-only
```

The checker is read-only. It reports PostgreSQL databases, user tables and row
counts, plus the Azure container and blob inventory. It returns a nonzero exit
code if a check fails.

### 6. Run common workflows with Make
```bash
make check
make check-db
make check-storage
make load-azure
```

Commands read connection values from `.env` by default. To test or load against
another environment, keep its values in a separate file and select it without
editing the scripts:

```bash
make check ENV_FILE=.env.dev
make load-azure ENV_FILE=.env.prod
```
