# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

doc2json is a CLI tool that extracts structured data from documents (PDF, DOCX, HTML, text) using LLM providers (Anthropic, OpenAI, Gemini, Ollama) and outputs to various destinations (JSONL, PostgreSQL, MongoDB, Snowflake, BigQuery). Users define Pydantic schemas and the tool handles document parsing, LLM extraction, and output routing.

## Commands

```bash
# Install for development
pip install -e ".[all,dev]"

# Run all tests
pytest

# Run a single test file
pytest tests/test_extraction.py

# Run a specific test
pytest tests/test_extraction.py::test_function_name -v

# CLI usage
doc2json extract --schema NAME     # Run extraction
doc2json define NAME --sample FILE # Create schema via LLM
doc2json preview --schema NAME     # Preview schema fields
doc2json validate --schema NAME    # Validate configuration
doc2json improve --schema NAME     # Generate schema improvements from assessments
doc2json apply --schema NAME       # Apply suggested schema (backs up current)
doc2json review --schema NAME    # Generate HTML review of extractions
```

No linter or formatter is configured.

## Architecture

### Data Flow

```
CLI (Click) → SchemaTool (engine.py) → SourceConnector → ParserRegistry → ExtractionEngine (LLM) → DestinationConnector
```

**SchemaTool** (`core/engine.py`) is the orchestrator. For each schema, it: loads the Pydantic schema from `schemas/{name}.py`, iterates documents from the source connector, parses text via the parser registry, sends text + schema to the LLM via `ExtractionEngine`, optionally assesses quality, and writes results to the destination connector.

### Registry Pattern

Three registries drive extensibility without modifying core code:

- **ParserRegistry** (`core/parsers/__init__.py`) — selects parser by file extension (PDF, DOCX, HTML, text)
- **SourceRegistry** (`connectors/__init__.py`) — local filesystem, S3, Google Drive, Azure Blob
- **DestinationRegistry** (`connectors/__init__.py`) — JSONL, PostgreSQL, MongoDB, Snowflake, BigQuery, SQLAlchemy

All connectors implement Protocol-based interfaces: `SourceConnector`, `DestinationConnector`, `DocumentParser`.

### LLM Abstraction

`ExtractionEngine` (`core/extraction/__init__.py`) wraps all LLM providers behind a unified interface using the `instructor` library for structured Pydantic output. Clients are lazily initialized on first extraction. Retry logic with exponential backoff is built in.

### Convention-Driven Paths

Schema name drives default paths: schema file at `schemas/{name}.py`, source documents at `sources/{name}/`, output at `outputs/{name}.jsonl`. All overridable in `doc2json.yml`.

### Schema Evolution

Extraction with `assess: true` collects LLM quality assessments and schema suggestions. `doc2json improve` generates an updated schema; `doc2json apply` backs up the current version (v1, v2, etc.) and promotes the new one. All JSONL records carry `_schema_version` for traceability.

### Document Size Handling

Default limit: 100,000 characters. Large doc threshold: 30,000 chars or 20 pages. Strategies per schema: `full`, `truncate` (with marker), `fail`, or `chunk` (split at paragraph boundaries, extract each chunk, LLM merge).

## Key Files

| File | Role |
|------|------|
| `doc2json/cli/main.py` | All CLI commands (Click) |
| `doc2json/core/engine.py` | SchemaTool orchestrator |
| `doc2json/core/extraction/__init__.py` | LLM provider abstraction |
| `doc2json/core/parsers/__init__.py` | Parser registry + protocol |
| `doc2json/connectors/__init__.py` | Source/destination registries + protocols |
| `doc2json/config/loader.py` | YAML config parsing with env var substitution |
| `doc2json/core/schema_generator.py` | LLM-powered schema creation |
| `doc2json/models/` | Pydantic models: DocumentInfo, ExtractionResult, ExtractionMetadata, TokenUsage |
| `doc2json/core/exceptions.py` | Exception hierarchy rooted at Doc2JsonError |
| `doc2json/core/chunking.py` | Smart text chunking for large documents |
| `doc2json/core/visualization.py` | HTML review page generation |

## Configuration

Main config is `doc2json.yml`. Environment variables (API keys, credentials) are loaded from `.env` via python-dotenv and can be referenced in YAML as `${VAR_NAME}`.

## Dependencies

Python >=3.11. Core deps include click, pyyaml, pydantic, instructor, pdfplumber, pytesseract, python-docx, beautifulsoup4. LLM providers and connectors are optional extras (e.g., `pip install doc2json[anthropic,s3,postgres]`).
