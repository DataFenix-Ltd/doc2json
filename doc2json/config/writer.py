"""Safe YAML config updates for doc2json.yml."""

import yaml
from pathlib import Path


# Commented-out destination templates for each connector type
DESTINATION_TEMPLATES = {
    "postgres": """\
  # destination:
  #   type: postgres
  #   host: localhost
  #   port: 5432
  #   database: my_database
  #   table: {name}
  #   # user: ${POSTGRES_USER}
  #   # password: ${POSTGRES_PASSWORD}
  #   # Or use a connection string instead:
  #   # connection_string: ${DATABASE_URL}
""",
    "mongodb": """\
  # destination:
  #   type: mongodb
  #   connection_string: ${MONGODB_URI}
  #   database: my_database
  #   collection: {name}
""",
    "snowflake": """\
  # destination:
  #   type: snowflake
  #   account: xy12345.us-east-2
  #   user: ${SNOWFLAKE_USER}
  #   password: ${SNOWFLAKE_PASSWORD}
  #   warehouse: my_warehouse
  #   database: my_database
  #   schema: public
  #   table: {name}
""",
    "bigquery": """\
  # destination:
  #   type: bigquery
  #   project_id: my-gcp-project
  #   dataset_id: my_dataset
  #   table_id: {name}
""",
}


def update_config_schema(
    name: str,
    large_doc_strategy: str = "truncate",
    destination_hint: str = None,
    config_path: Path = None,
):
    """Add or update a schema entry in doc2json.yml.

    Args:
        name: Schema name
        large_doc_strategy: Strategy for large documents
        destination_hint: If set, appends a commented-out destination template
        config_path: Path to config file (default: doc2json.yml)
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

    # Append commented-out destination template if requested
    if destination_hint and destination_hint in DESTINATION_TEMPLATES:
        template = DESTINATION_TEMPLATES[destination_hint].replace("{name}", name)
        with open(config_path) as f:
            content = f.read()

        # Insert template after the schema entry for this name
        # Find the line with this schema's name and insert after it
        lines = content.splitlines(keepends=True)
        insert_after = None
        for i, line in enumerate(lines):
            if f"name: {name}" in line:
                # Find the last line of this schema entry
                insert_after = i
                for j in range(i + 1, len(lines)):
                    stripped = lines[j].strip()
                    if stripped.startswith("-") or stripped == "" or not stripped.startswith("#") and ":" in stripped and not stripped.startswith(" "):
                        break
                    insert_after = j
                break

        if insert_after is not None:
            lines.insert(insert_after + 1, template)
            with open(config_path, "w") as f:
                f.writelines(lines)
