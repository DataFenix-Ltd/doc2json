"""Safe YAML config updates for doc2json.yml."""

import yaml
from pathlib import Path


def update_config_schema(
    name: str,
    large_doc_strategy: str = "truncate",
    config_path: Path = None,
):
    """Add or update a schema entry in doc2json.yml."""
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
