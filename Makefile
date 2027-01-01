.DEFAULT_GOAL := help

PYTHON ?= .venv/bin/python
ENV_FILE ?= .env

export ENV_FILE

.PHONY: help check check-db check-storage load-local load-azure download-azure upload-azure

help:
	@printf '%s\n' \
		'make check          Check PostgreSQL and Azure Blob Storage' \
		'make check-db       Check PostgreSQL and list databases/tables' \
		'make check-storage  Check Azure Storage and list blobs' \
		'make load-local     Load files from data/raw into PostgreSQL' \
		'make load-azure     Load files from Azure Storage into PostgreSQL' \
		'make download-azure Download supported Azure blobs into data/raw' \
		'make upload-azure   Upload data/raw files to Azure Storage'
	@printf '%s\n' \
		'' \
		'Use a different connection configuration with:' \
		'  make check ENV_FILE=.env.dev' \
		'  make load-azure ENV_FILE=.env.prod'

check:
	$(PYTHON) -m src.check_connections

check-db:
	$(PYTHON) -m src.check_connections --database-only

check-storage:
	$(PYTHON) -m src.check_connections --storage-only

load-local:
	$(PYTHON) -m src.load_data --source local

load-azure:
	$(PYTHON) -m src.load_data --source azure

download-azure:
	$(PYTHON) -m src.load_data --download-from-azure --skip-db-load

upload-azure:
	$(PYTHON) -m src.load_data --upload-to-azure --skip-db-load
