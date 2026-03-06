# Define Command UX Redesign — Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Make `doc2json define` a complete setup command so the user only needs to add documents afterwards.

**Architecture:** Replace fragile YAML line injection with PyYAML round-trip load/save. Collapse 3 confirmation prompts into 1. Add large_doc_strategy wizard step. Add upfront validation to `extract`.

**Tech Stack:** Click (CLI), PyYAML, existing config loader

---

### Task 1: Add `_update_config_schema` helper function

**Files:**
- Create: `doc2json/config/writer.py`
- Test: `tests/test_config_writer.py`

**Step 1: Write the failing tests**

```python
# tests/test_config_writer.py
import yaml
from pathlib import Path

from doc2json.config.writer import update_config_schema


def test_add_schema_to_config(tmp_path):
    """Adding a new schema creates a proper entry."""
    config_path = tmp_path / "doc2json.yml"
    config_path.write_text("schemas:\n  - example\n\nllm:\n  provider: openai\n  model: gpt-4o-mini\n")

    update_config_schema("invoices", config_path=config_path)

    data = yaml.safe_load(config_path.read_text())
    names = [s["name"] if isinstance(s, dict) else s for s in data["schemas"]]
    assert "invoices" in names


def test_add_schema_with_chunk_strategy(tmp_path):
    """Adding a schema with chunk strategy includes it in config."""
    config_path = tmp_path / "doc2json.yml"
    config_path.write_text("schemas:\n  - example\n\nllm:\n  provider: openai\n  model: gpt-4o-mini\n")

    update_config_schema("invoices", large_doc_strategy="chunk", config_path=config_path)

    data = yaml.safe_load(config_path.read_text())
    invoice_entry = [s for s in data["schemas"] if isinstance(s, dict) and s.get("name") == "invoices"][0]
    assert invoice_entry["large_doc_strategy"] == "chunk"


def test_update_existing_schema(tmp_path):
    """Updating an existing schema modifies it in place."""
    config_path = tmp_path / "doc2json.yml"
    config_path.write_text("schemas:\n  - name: invoices\n\nllm:\n  provider: openai\n  model: gpt-4o-mini\n")

    update_config_schema("invoices", large_doc_strategy="chunk", config_path=config_path)

    data = yaml.safe_load(config_path.read_text())
    assert len(data["schemas"]) == 1
    assert data["schemas"][0]["large_doc_strategy"] == "chunk"


def test_normalizes_string_entries(tmp_path):
    """String schema entries get normalized to dicts."""
    config_path = tmp_path / "doc2json.yml"
    config_path.write_text("schemas:\n  - example\n\nllm:\n  provider: openai\n  model: gpt-4o-mini\n")

    update_config_schema("example", large_doc_strategy="chunk", config_path=config_path)

    data = yaml.safe_load(config_path.read_text())
    assert data["schemas"][0] == {"name": "example", "large_doc_strategy": "chunk"}


def test_preserves_llm_config(tmp_path):
    """Config update preserves LLM and other sections."""
    config_path = tmp_path / "doc2json.yml"
    config_path.write_text("schemas:\n  - example\n\nllm:\n  provider: lmstudio\n  model: qwen/qwen3-coder-30b\n")

    update_config_schema("invoices", config_path=config_path)

    data = yaml.safe_load(config_path.read_text())
    assert data["llm"]["provider"] == "lmstudio"
    assert data["llm"]["model"] == "qwen/qwen3-coder-30b"


def test_default_strategy_not_written(tmp_path):
    """Truncate (default) strategy is not written to keep config minimal."""
    config_path = tmp_path / "doc2json.yml"
    config_path.write_text("schemas:\n  - example\n\nllm:\n  provider: openai\n  model: gpt-4o-mini\n")

    update_config_schema("invoices", large_doc_strategy="truncate", config_path=config_path)

    data = yaml.safe_load(config_path.read_text())
    invoice_entry = [s for s in data["schemas"] if isinstance(s, dict) and s.get("name") == "invoices"]
    if invoice_entry:
        assert "large_doc_strategy" not in invoice_entry[0]
    else:
        # Added as simple string (also acceptable for default strategy)
        assert "invoices" in data["schemas"]
```

**Step 2: Run tests to verify they fail**

Run: `pytest tests/test_config_writer.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'doc2json.config.writer'`

**Step 3: Write the implementation**

```python
# doc2json/config/writer.py
"""Safe YAML config updates for doc2json.yml."""

import yaml
from pathlib import Path


def update_config_schema(
    name: str,
    large_doc_strategy: str = "truncate",
    config_path: Path = None,
):
    """Add or update a schema entry in doc2json.yml.

    Loads the full config, normalizes schema entries to dicts,
    adds/updates the named schema, and writes back valid YAML.
    """
    if config_path is None:
        config_path = Path("doc2json.yml")

    with open(config_path) as f:
        config = yaml.safe_load(f)

    schemas = config.get("schemas", [])

    # Normalize all entries to dicts
    normalized = []
    for s in schemas:
        if isinstance(s, str):
            normalized.append({"name": s})
        elif isinstance(s, dict):
            normalized.append(s)

    # Find existing or create new
    existing = next((s for s in normalized if s["name"] == name), None)
    if existing:
        if large_doc_strategy != "truncate":
            existing["large_doc_strategy"] = large_doc_strategy
        elif "large_doc_strategy" in existing:
            del existing["large_doc_strategy"]
    else:
        entry = {"name": name}
        if large_doc_strategy != "truncate":
            entry["large_doc_strategy"] = large_doc_strategy
        normalized.append(entry)

    config["schemas"] = normalized

    with open(config_path, "w") as f:
        yaml.dump(config, f, default_flow_style=False, sort_keys=False)
```

**Step 4: Run tests to verify they pass**

Run: `pytest tests/test_config_writer.py -v`
Expected: All 6 PASS

**Step 5: Commit**

```bash
git add doc2json/config/writer.py tests/test_config_writer.py
git commit -m "feat: add safe YAML config writer for schema entries"
```

---

### Task 2: Rewrite `define` command

**Files:**
- Modify: `doc2json/cli/main.py:428-557`

**Step 1: Replace the `define` function**

Replace lines 428-557 of `doc2json/cli/main.py` with:

```python
@cli.command()
@click.argument("name")
@click.option("--sample", "-f", type=click.Path(exists=True), help="Sample document to analyze")
def define(name, sample):
    """Design a new Pydantic schema interactively."""
    from doc2json.core.schema_generator import design_initial_schema
    from doc2json.core.archetypes import ARCHETYPES
    from doc2json.core.parsers import parse_document
    from doc2json.core.utils.fs import ensure_directory
    from doc2json.config.writer import update_config_schema

    try:
        config = load_config()
        llm_config = config.llm

        click.echo(f"\n--- Designing schema for '{name}' ---")

        # 1. Archetype
        archetype = None
        available_archetypes = list(ARCHETYPES.keys())
        click.echo(f"\n[1/5] Select a document archetype to guide design:")
        for i, arch in enumerate(available_archetypes, 1):
            desc = ARCHETYPES[arch]["description"]
            click.echo(f"  {i}. {arch} - {desc}")
        click.echo(f"  {len(available_archetypes) + 1}. Other (start from scratch)")

        choice = click.prompt("\nSelect an archetype", type=int, default=len(available_archetypes) + 1)

        doc_type = ""
        if 0 < choice <= len(available_archetypes):
            archetype = available_archetypes[choice - 1]
            doc_type = archetype
            click.echo(f"Using archetype: {archetype}")
        else:
            doc_type = click.prompt("\nWhat type of document is this? (e.g. Purchase Order, Legal Waiver)")

        # 2. Specificity
        click.echo(f"\n[2/5] Add specificity:")
        specificity = click.prompt("Any specific domain, industry, or country context? (e.g. UK law, Real Estate, Healthcare)", default="General", show_default=True)

        # 3. Description
        click.echo(f"\n[3/5] Describe requirements:")
        description = click.prompt("Briefly describe what information you want to extract")
        full_description = f"{description}. Context: {specificity}"

        # 4. Large document strategy
        click.echo(f"\n[4/5] How should large documents be handled?")
        click.echo("  1. truncate - Cut to size limit (fastest, may miss data)")
        click.echo("  2. chunk    - Split and extract each part, then merge (thorough)")
        click.echo("  3. fail     - Stop if document exceeds limit")
        strategy = click.prompt("Strategy", type=click.Choice(["truncate", "chunk", "fail"]), default="truncate")

        # 5. Sample document
        sample_text = ""
        if sample:
            click.echo(f"\n[5/5] Parsing sample document: {sample}...")
            sample_text = parse_document(str(sample))
            click.echo(f"Extracted {len(sample_text)} characters.")
        else:
            click.echo(f"\n[5/5] No sample document provided. Proceeding with description only.")

        # Generate schema
        click.echo("\n--- Generating Pydantic schema via LLM ---")
        click.echo("This may take a moment...")
        schema_code = design_initial_schema(
            document_type=doc_type,
            description=full_description,
            sample_text=sample_text,
            archetype=archetype,
            provider=llm_config.provider,
            model=llm_config.model,
            api_key=llm_config.api_key,
            base_url=llm_config.base_url,
        )

        if not schema_code:
            click.echo("Failed to generate schema code.", err=True)
            return

        # Preview
        click.echo("\n--- Generated Schema ---")
        click.echo(schema_code)
        click.echo("------------------------")

        schema_path = Path(f"schemas/{name}.py")
        if schema_path.exists():
            if not click.confirm(f"\n{schema_path} already exists. Overwrite?"):
                click.echo("Aborted.")
                return
        elif not click.confirm(f"\nSave?", default=True):
            click.echo("Aborted.")
            return

        # Create everything
        ensure_directory("schemas")
        schema_path.write_text(schema_code)

        sources_path = Path(f"sources/{name}")
        ensure_directory(str(sources_path))

        update_config_schema(name, large_doc_strategy=strategy)

        # Summary
        click.echo(f"\nCreated:")
        click.echo(f"  schemas/{name}.py")
        click.echo(f"  sources/{name}/          (add your documents here)")
        click.echo(f"  Updated doc2json.yml")
        click.echo(f"\nNext: Add documents to sources/{name}/ then run:")
        click.echo(f"  doc2json extract --schema {name}")

    except Exception as e:
        click.echo(f"Error: {e}", err=True)
```

Key changes:
- Step numbering now 1-5 (was 1-5 with confusing skip for step 2)
- Added step 4: large document strategy choice
- Single confirmation prompt ("Save?") instead of 3 separate ones
- Always creates sources dir (no prompt)
- Always updates config (no prompt) via `update_config_schema`
- Clean summary output with copy-pasteable next command

**Step 2: Run existing tests**

Run: `pytest -v`
Expected: All passing tests still pass (191 pass, 2 pre-existing fail)

**Step 3: Commit**

```bash
git add doc2json/cli/main.py
git commit -m "feat: redesign define command as complete setup"
```

---

### Task 3: Add upfront validation to `extract`

**Files:**
- Modify: `doc2json/cli/main.py:107-128`
- Test: `tests/test_extract_validation.py`

**Step 1: Write the failing tests**

```python
# tests/test_extract_validation.py
from pathlib import Path
from click.testing import CliRunner
from doc2json.cli.main import cli


def test_extract_missing_schema_file(tmp_path, monkeypatch):
    """Extract gives actionable error when schema file missing."""
    monkeypatch.chdir(tmp_path)
    config = tmp_path / "doc2json.yml"
    config.write_text("schemas:\n  - name: invoices\n\nllm:\n  provider: openai\n  model: gpt-4o-mini\n")
    (tmp_path / "sources" / "invoices").mkdir(parents=True)

    runner = CliRunner()
    result = runner.invoke(cli, ["extract", "--schema", "invoices"])

    assert result.exit_code != 0 or "not found" in result.output.lower()
    assert "doc2json define invoices" in result.output


def test_extract_missing_sources_dir(tmp_path, monkeypatch):
    """Extract gives actionable error when sources dir missing."""
    monkeypatch.chdir(tmp_path)
    config = tmp_path / "doc2json.yml"
    config.write_text("schemas:\n  - name: invoices\n\nllm:\n  provider: openai\n  model: gpt-4o-mini\n")
    (tmp_path / "schemas").mkdir()
    (tmp_path / "schemas" / "invoices.py").write_text(
        "__version__ = '1'\nfrom pydantic import BaseModel\nclass Schema(BaseModel):\n    title: str = ''\n"
    )

    runner = CliRunner()
    result = runner.invoke(cli, ["extract", "--schema", "invoices"])

    assert "sources/invoices" in result.output


def test_extract_empty_sources_dir(tmp_path, monkeypatch):
    """Extract gives actionable error when sources dir is empty."""
    monkeypatch.chdir(tmp_path)
    config = tmp_path / "doc2json.yml"
    config.write_text("schemas:\n  - name: invoices\n\nllm:\n  provider: openai\n  model: gpt-4o-mini\n")
    (tmp_path / "schemas").mkdir()
    (tmp_path / "schemas" / "invoices.py").write_text(
        "__version__ = '1'\nfrom pydantic import BaseModel\nclass Schema(BaseModel):\n    title: str = ''\n"
    )
    (tmp_path / "sources" / "invoices").mkdir(parents=True)

    runner = CliRunner()
    result = runner.invoke(cli, ["extract", "--schema", "invoices"])

    assert "no documents" in result.output.lower() or "add documents" in result.output.lower()
```

**Step 2: Run tests to verify they fail**

Run: `pytest tests/test_extract_validation.py -v`
Expected: FAIL — errors are not actionable yet

**Step 3: Add validation to extract command**

Replace the extract command (lines 107-128) in `doc2json/cli/main.py`:

```python
@cli.command()
@click.option("--schema", "-s", help="Run only this schema (default: all)")
@click.option("--dry-run", is_flag=True, help="Analyze schemas and documents without calling LLM")
def extract(schema, dry_run):
    """Run the extraction pipeline."""
    try:
        config = load_config()

        # Upfront validation for single-schema runs
        if schema:
            schema_config = config.get_schema(schema)
            if not schema_config:
                available = [s.name for s in config.schemas]
                raise click.ClickException(
                    f"Schema '{schema}' not found in doc2json.yml. "
                    f"Available: {', '.join(available)}" if available else
                    f"Run: doc2json define {schema}"
                )

            schema_path = Path(f"schemas/{schema}.py")
            if not schema_path.exists():
                raise click.ClickException(
                    f"Schema file not found: {schema_path}\n"
                    f"Run: doc2json define {schema}"
                )

            sources_path = Path(f"sources/{schema}")
            if not sources_path.exists():
                raise click.ClickException(
                    f"Sources directory not found: {sources_path}/\n"
                    f"Create it and add your documents:\n"
                    f"  mkdir -p {sources_path} && cp your_docs/* {sources_path}/"
                )

            SKIP_FILES = {".gitkeep", ".gitignore", ".DS_Store"}
            docs = [f for f in sources_path.iterdir() if f.is_file() and f.name not in SKIP_FILES] if sources_path.exists() else []
            if not docs:
                raise click.ClickException(
                    f"No documents found in {sources_path}/\n"
                    f"Add documents before extracting:\n"
                    f"  cp your_docs/* {sources_path}/"
                )

        engine = SchemaTool(config)
        if dry_run:
            engine.dry_run(schema_name=schema)
            click.echo("\n✨ Dry-run complete. No documents were extracted.")
            click.echo("Run without --dry-run to start real extraction.")
        else:
            engine.run(schema_name=schema)
            schema_config = _get_schema_config(config, schema)
            output_path = f"outputs/{schema_config.name}.jsonl"
            click.echo(f"\n✨ Extraction complete! Results saved to: {output_path}")
            click.echo(f"  - View results:  cat {output_path} | head -n 5")
            click.echo(f"  - Refine schema: doc2json improve --schema {schema_config.name}")
    except click.ClickException:
        raise
    except Exception as e:
        click.echo(f"Error: {e}", err=True)
```

**Step 4: Run tests to verify they pass**

Run: `pytest tests/test_extract_validation.py -v`
Expected: All 3 PASS

**Step 5: Run full test suite**

Run: `pytest -v`
Expected: No regressions

**Step 6: Commit**

```bash
git add doc2json/cli/main.py tests/test_extract_validation.py
git commit -m "feat: add upfront validation with actionable errors to extract"
```
