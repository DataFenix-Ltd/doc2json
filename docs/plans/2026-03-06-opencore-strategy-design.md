# doc2json Open-Core Strategy Design

**Date:** 2026-03-06
**Status:** Approved

## Context

doc2json is currently a fully open-source (MIT) CLI tool that extracts structured data from documents using LLMs. The target audience is individual developers and small teams who would otherwise write brittle DIY extraction scripts (pdfplumber + GPT calls). The goal is to develop an open-core version that provides enough free value to drive adoption while gating features that matter once doc2json becomes part of a user's infrastructure.

## Strategy: "Infrastructure Wall"

**Principle:** Free tier is a complete, genuinely useful local extraction tool. Pro tier is everything you need when doc2json becomes part of your workflow — enterprise destinations, cloud sources, quality management, and operational features.

**Gating mechanism:** License key with local validation. No cloud dependency, no separate package.

## Feature Classification

### Open (Free, MIT)

Everything needed to go from documents to structured JSON on a local machine.

| Feature | Category |
|---------|----------|
| CLI framework (all commands) | Core |
| All parsers (PDF with OCR, DOCX, HTML, text) | Parsing |
| All LLM providers (Anthropic, OpenAI, Gemini, Ollama, LM Studio) | Extraction |
| JSONL destination | Output |
| Local filesystem source | Input |
| Schema define (interactive LLM-powered design) | Schema |
| Schema preview and validate | Schema |
| Dry-run mode (cost estimation) | Operations |
| Chunking and large document strategies | Extraction |
| Basic assessment (runs during extract, shows summary in output) | Quality |
| Config system (doc2json.yml, env vars, .env) | Config |
| Convention-driven paths | DX |
| Retry logic with exponential backoff | Reliability |

### Pro (Paid) — Reclassified Existing Features

| Feature | Category | Rationale |
|---------|----------|-----------|
| PostgreSQL destination | Output | Infrastructure integration |
| MongoDB destination | Output | Infrastructure integration |
| Snowflake destination | Output | Infrastructure integration |
| BigQuery destination | Output | Infrastructure integration |
| SQLAlchemy destination | Output | Infrastructure integration |
| S3 source | Input | Cloud/scale trigger |
| Google Drive source | Input | Cloud/scale trigger |
| Azure Blob source | Input | Cloud/scale trigger |
| Schema evolution (`improve` + `apply`) | Quality | High-value quality loop |
| HTML review visualization (`review`) | Quality | Time-saving polish feature |
| Grounding metadata (field-level source tracking) | Quality | Advanced quality feature |

**Design choice:** Assessment *runs* in the free tier (users see quality summaries and per-record `_assessment` in JSONL). But `improve`, `apply`, and `review` — the tools that *act on* assessment data — are Pro. This creates a natural "taste then buy" trigger.

### Pro (Paid) — New Features

#### Operational Features

| Feature | Description |
|---------|-------------|
| Watch mode | `doc2json watch --schema NAME` — monitor source directory, auto-extract new files as they appear |
| Parallel batch processing | Process multiple documents concurrently with configurable worker count (currently sequential) |
| Extraction caching / dedup | Hash documents, skip re-extraction if content unchanged. Saves LLM costs. |
| API server mode | `doc2json serve` — HTTP API wrapping the extraction pipeline. POST a doc, get JSON back. |
| Cron-style scheduling | `doc2json schedule --schema NAME --cron "0 */6 * * *"` — run extractions on a schedule. Lightweight built-in scheduler. |
| Named environments | `doc2json extract --schema NAME --env staging` — switch between config profiles. Different LLM providers, destinations, API keys per environment. |

#### Quality and Reliability Features

| Feature | Description |
|---------|-------------|
| Field-level confidence scores | LLM returns confidence per field (0-1). Enables automated routing: high-confidence auto-accept, low-confidence human review. |
| Data tests / contracts | Post-extraction assertions: not-null, value ranges, enum membership, cross-field rules. Defined in config per schema, run automatically, fail the run if violated. Inspired by dbt tests. |
| Custom validation rules | Per-field validators: regex patterns, value ranges, required-if-present, cross-field constraints. Runs post-extraction. |
| Schema diff and rollback | `doc2json diff --schema NAME` shows field-by-field changes between versions. `doc2json rollback --schema NAME` reverts to previous version. |
| Extraction accuracy benchmarks | Define ground-truth files, run `doc2json benchmark --schema NAME` to measure extraction accuracy over time. |

#### Output and Integration Features

| Feature | Description |
|---------|-------------|
| Export templates | `doc2json export --schema NAME --format csv/xlsx/xml` — transform JSONL output into common formats for non-technical stakeholders. |
| Webhook notifications | POST to a URL on extraction completion or failure. Enables integration with Slack, Zapier, n8n, etc. |
| Multi-schema pipelines | Define ordered pipelines: classify document type first, then route to appropriate extraction schema. |

#### dbt-Inspired Features

| Feature | Description |
|---------|-------------|
| Run history and artifacts | Every extraction run is a first-class object. `doc2json runs --schema NAME` to list, inspect per-file results, token costs, durations, errors. Currently metadata exists in `.meta.jsonl` but isn't queryable. |
| Source freshness monitoring | Monitor sources for staleness. Config: `freshness: warn_after: 48h, error_after: 7d`. Alert via webhook or log. |
| Auto-generated docs | `doc2json docs --serve` — generates a browsable site showing each schema's fields, types, descriptions, sample extracted values, extraction stats, version history. Like `dbt docs generate`. |
| Cost tracking / observability | Token spend over time, per-schema cost breakdown, cost-per-document trends. `doc2json costs --schema NAME --last 30d`. |

#### Dashboard

| Feature | Description |
|---------|-------------|
| Web dashboard | `doc2json dashboard` — local web UI showing extraction history, schema performance over time, cost tracking, quality trends, document queue status, source freshness, and browsable docs. Unifies run history, cost tracking, freshness, and docs into one interface. |

## Gating Implementation

### License Key System

- `doc2json activate <key>` stores key in `~/.doc2json/license`
- Signed JWT with expiry — validated locally, no network call per invocation
- Lightweight license server for key issuance and renewal
- Graceful degradation: Pro features show clear message, e.g. `"Schema evolution requires doc2json Pro. See doc2json.dev/pro"`
- No obfuscation or DRM — honest gating for a developer audience

### Codebase Structure

```
doc2json/
  pro/
    __init__.py          # require_pro() decorator/function
    licensing.py         # Key validation, JWT parsing
    watch.py             # Watch mode
    server.py            # API server
    scheduler.py         # Cron scheduling
    dashboard/           # Web dashboard
    tests/               # Data tests/contracts
    exports.py           # CSV/XLSX/XML export
    benchmarks.py        # Accuracy benchmarking
    freshness.py         # Source freshness monitoring
    docs_generator.py    # Auto-generated docs site
    costs.py             # Cost tracking
    pipelines.py         # Multi-schema pipelines
```

- Pro features live in `doc2json/pro/` — clearly separated, same package
- `require_pro(feature_name)` decorator applied at CLI command level and connector registration
- Existing enterprise connectors add `require_pro()` check before lazy import
- Config extensions (`environments:`, `freshness:`, `tests:`, `schedule:`) parse through existing loader with Pro gate

### Config Extensions

```yaml
# Environments (Pro)
environments:
  dev:
    llm:
      provider: ollama
    destination:
      type: jsonl
  production:
    llm:
      provider: anthropic
      model: claude-sonnet-4-20250514
    destination:
      type: snowflake
      # ...

schemas:
  - name: invoices
    assess: true
    # Scheduling (Pro)
    schedule: "0 */6 * * *"
    # Source freshness (Pro)
    freshness:
      warn_after: 48h
      error_after: 7d
    # Data tests (Pro)
    tests:
      - not_null: [invoice_number, total_amount]
      - accepted_values:
          field: currency
          values: [USD, EUR, GBP]
      - custom:
          expr: "total_amount > 0"
```

## Future: Cloud Tier

Not in scope for this design, but the natural evolution:

1. **Now:** `doc2json Pro` = license-gated local features
2. **Later:** `doc2json Cloud` = hosted service (managed scheduling, dashboard-as-a-service, team collaboration, hosted API endpoint, managed source freshness monitoring)

The cloud tier is where recurring revenue scales, but it's a different product and a much larger build.

## Summary

The open-core split is designed around a single principle: **free for local extraction, paid for infrastructure and operations.** The free tier is genuinely better than a DIY script. The Pro tier is everything you need when doc2json becomes part of your workflow. The upgrade trigger is natural — "I need this in Postgres" or "I want to run this on a schedule" — rather than artificial limits.
