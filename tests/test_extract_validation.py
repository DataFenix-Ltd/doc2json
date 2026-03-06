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

    assert "not found" in result.output.lower() or "not found" in (result.exception and str(result.exception) or "").lower()
    assert "doc2json define invoices" in result.output or "doc2json define invoices" in (result.exception and str(result.exception) or "")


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

    output = result.output + (str(result.exception) if result.exception else "")
    assert "sources/invoices" in output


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

    output = result.output + (str(result.exception) if result.exception else "")
    assert "no documents" in output.lower() or "add documents" in output.lower()
