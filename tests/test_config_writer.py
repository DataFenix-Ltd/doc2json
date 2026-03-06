import yaml
from pathlib import Path

from doc2json.config.writer import update_config_schema


def test_add_schema_to_config(tmp_path):
    config_path = tmp_path / "doc2json.yml"
    config_path.write_text("schemas:\n  - example\n\nllm:\n  provider: openai\n  model: gpt-4o-mini\n")
    update_config_schema("invoices", config_path=config_path)
    data = yaml.safe_load(config_path.read_text())
    names = [s["name"] if isinstance(s, dict) else s for s in data["schemas"]]
    assert "invoices" in names


def test_add_schema_with_chunk_strategy(tmp_path):
    config_path = tmp_path / "doc2json.yml"
    config_path.write_text("schemas:\n  - example\n\nllm:\n  provider: openai\n  model: gpt-4o-mini\n")
    update_config_schema("invoices", large_doc_strategy="chunk", config_path=config_path)
    data = yaml.safe_load(config_path.read_text())
    invoice_entry = [s for s in data["schemas"] if isinstance(s, dict) and s.get("name") == "invoices"][0]
    assert invoice_entry["large_doc_strategy"] == "chunk"


def test_update_existing_schema(tmp_path):
    config_path = tmp_path / "doc2json.yml"
    config_path.write_text("schemas:\n  - name: invoices\n\nllm:\n  provider: openai\n  model: gpt-4o-mini\n")
    update_config_schema("invoices", large_doc_strategy="chunk", config_path=config_path)
    data = yaml.safe_load(config_path.read_text())
    assert len(data["schemas"]) == 1
    assert data["schemas"][0]["large_doc_strategy"] == "chunk"


def test_normalizes_string_entries(tmp_path):
    config_path = tmp_path / "doc2json.yml"
    config_path.write_text("schemas:\n  - example\n\nllm:\n  provider: openai\n  model: gpt-4o-mini\n")
    update_config_schema("example", large_doc_strategy="chunk", config_path=config_path)
    data = yaml.safe_load(config_path.read_text())
    assert data["schemas"][0] == {"name": "example", "large_doc_strategy": "chunk"}


def test_preserves_llm_config(tmp_path):
    config_path = tmp_path / "doc2json.yml"
    config_path.write_text("schemas:\n  - example\n\nllm:\n  provider: lmstudio\n  model: qwen/qwen3-coder-30b\n")
    update_config_schema("invoices", config_path=config_path)
    data = yaml.safe_load(config_path.read_text())
    assert data["llm"]["provider"] == "lmstudio"
    assert data["llm"]["model"] == "qwen/qwen3-coder-30b"


def test_default_strategy_not_written(tmp_path):
    config_path = tmp_path / "doc2json.yml"
    config_path.write_text("schemas:\n  - example\n\nllm:\n  provider: openai\n  model: gpt-4o-mini\n")
    update_config_schema("invoices", large_doc_strategy="truncate", config_path=config_path)
    data = yaml.safe_load(config_path.read_text())
    invoice_entry = [s for s in data["schemas"] if isinstance(s, dict) and s.get("name") == "invoices"]
    if invoice_entry:
        assert "large_doc_strategy" not in invoice_entry[0]
    else:
        assert "invoices" in data["schemas"]
